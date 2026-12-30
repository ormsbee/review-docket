"""Source files for a page: what some lines are inside of, and how their code is colored."""

from pathlib import Path

import pytest

from review_docket import source


def inside(path, text, line):
    lines = text.split("\n")
    return [lines[at - 1].strip() for at in source.around(path, text, line)]


PYTHON = '''\
"""A module."""
SETTINGS = {
    "one": 1,
    "two": 2,
}


@decorated
class Backend(Model):
    """Its docstring.

def not_a_function():
    """
    class Status(TextChoices):
        LEGACY = "legacy"
        MIGRATED = "migrated"

    CHOICES = [
        1,
    ]

    # About saving.
    @atomic
    def save(self, *args) -> None:
        if args:
            def inner():
                return 1
            inner()
        super().save()


def after():
    total = [
        2,
    ]
    return total
'''


def test_lines_of_python_are_inside_the_class_and_function_they_are_in():
    at = {line.strip(): number for number, line in enumerate(PYTHON.split("\n"), 1)}
    assert inside("a.py", PYTHON, at['MIGRATED = "migrated"']) == ["class Backend(Model):", "class Status(TextChoices):"]
    assert inside("a.py", PYTHON, at["return 1"]) == ["class Backend(Model):", "def save(self, *args) -> None:", "def inner():"]
    # A line that begins something, and the decorators and comments before it, are in what is around that.
    for line in ("def save(self, *args) -> None:", "@atomic", "# About saving."):
        assert inside("a.py", PYTHON, at[line]) == ["class Backend(Model):"]
    assert inside("a.py", PYTHON, at["class Backend(Model):"]) == inside("a.py", PYTHON, at["def after():"]) == []
    # What only looks like a function, in a string, is none. A long setting or list says what its lines are part of.
    assert inside("a.py", PYTHON, at["def not_a_function():"] + 1) == ["class Backend(Model):"]
    assert inside("a.py", PYTHON, at['"two": 2,']) == ["SETTINGS = {"]
    assert inside("a.py", PYTHON, at["CHOICES = ["] + 1) == ["class Backend(Model):", "CHOICES = ["]
    assert inside("a.py", PYTHON, at["return total"] - 2) == ["def after():"]


def test_python_this_one_cannot_read_goes_by_its_indentation():
    old = "class Old:\n    def go(self):\n        print \"no parentheses\"\n        return 1\n\nprint 2\n"
    assert source._in_python(old) is None
    assert inside("old.py", old, 4) == ["class Old:", "def go(self):"] and inside("old.py", old, 6) == []


JAVASCRIPT = """\
import x from "y";

export class Loader extends Base {
  async load(
    keys,
    attempt = 1,
  ) {
    if (attempt > 3) {
      return null;
    }
    return this.fetch(keys);
  }

  get size() {
    return 1;
  }
}

const retry = async (keys) => {
  await wait(1);
};

$(function () {
  var a = 1;
});

describe("the loader", () => {
  it("loads", () => {
    expect(1).toBe(1);
  });
});
"""


def test_other_languages_go_by_what_looks_like_the_start_of_something():
    at = {line.strip(): number for number, line in enumerate(JAVASCRIPT.split("\n"), 1)}
    assert inside("a.ts", JAVASCRIPT, at["return null;"]) == ["export class Loader extends Base {"]
    assert inside("a.ts", JAVASCRIPT, at["return 1;"]) == ["export class Loader extends Base {", "get size() {"]
    assert inside("a.ts", JAVASCRIPT, at["await wait(1);"]) == ["const retry = async (keys) => {"]
    assert inside("a.ts", JAVASCRIPT, at["expect(1).toBe(1);"]) == ['describe("the loader", () => {', 'it("loads", () => {']
    assert inside("a.ts", JAVASCRIPT, at["var a = 1;"]) == ["$(function () {"] and inside("a.ts", JAVASCRIPT, 1) == []
    go = "func (s *Store) Get(key string) (string, error) {\n\tif key == \"\" {\n\t\treturn \"\", nil\n\t}\n\treturn s.m[key], nil\n}\n"
    assert inside("a.go", go, 5) == ["func (s *Store) Get(key string) (string, error) {"]
    assert inside("a.scss", ".card {\n  .title {\n    margin: 0;\n  }\n}\n", 3) == [".card {", ".title {"]
    assert inside("a.yml", "jobs:\n  test:\n    steps:\n      - run: x\n", 4) == ["jobs:", "test:", "steps:"]


def test_a_template_has_named_blocks_and_the_functions_of_its_scripts():
    mako = '<%block name="content">\n<div>\n<script>\n  function go() {\n    return 1;\n  }\n</script>\n</div>\n</%block>\n<p>\n'
    assert inside("a.html", mako, 5) == ['<%block name="content">', "function go() {"]
    assert inside("a.html", mako, 2) == ['<%block name="content">'] and inside("a.html", mako, 10) == []
    django = "{% block body %}\n{% if x %}\nx\n{% endif %}\n{% endblock %}\ny\n"
    assert inside("a.html", django, 3) == ["{% block body %}"] and inside("a.html", django, 6) == []


def names(path, text, whole=True):
    return list(source.names_on(path, enumerate(text.split("\n"), 1), text if whole else None).values())


def test_functions_and_classes_have_the_names_they_are_begun_with():
    # A setting that runs over several lines is there, too. What only looks like a function, in a string, is not.
    assert names("a.py", PYTHON) == ["SETTINGS", "Backend", "Status", "CHOICES", "save", "inner", "after"]
    assert "not_a_function" in names("a.py", PYTHON, whole=False)             # with no file to go by, a line goes by its shape
    assert names("a.ts", JAVASCRIPT) == ["Loader", "size", "retry", "the loader", "loads"]
    assert names("a.go", "func (s *Store) Get(key string) (string, error) {\n\treturn s.m[key], nil\n}\nfunc main() {\n}\n") == ["Get", "main"]
    assert names("a.html", '<%block name="content">\n<script>\n  function go() {\n  }\n</script>\n</%block>\n{% macro row(x) %}\n') == ["content", "go", "row"]
    # What has no name of its own is not called what it is, and what is no code has no functions.
    assert names("a.js", "$(function () {\n  go();\n});\nif (x) {\n}\n") == []
    assert names("a.scss", ".card {\n}\n") == names("a.md", "# Title\n") == names("a.yml", "jobs:\n  test:\n") == []


def test_a_document_goes_by_its_headings():
    rst = "Title\n=====\n\nText.\n\nDecision\n--------\n\nWe will.\n\nOther\n-----\n"
    assert inside("adr.rst", rst, 9) == ["Title", "Decision"] and inside("adr.rst", rst, 4) == ["Title"]
    md = "# One\n\n```\n# not a heading\n```\n\n## Two\n\ntext\n\n# Three\n\nend\n"
    assert inside("a.md", md, 9) == ["# One", "## Two"] and inside("a.md", md, 5) == ["# One"] and inside("a.md", md, 13) == ["# Three"]


# --------------------------------------------------------------- colors


def colors(path, text):
    """What has a color, by line."""
    return [{said: color for color, said in line if color} for line in source.paint(path, text)]


def test_code_has_githubs_colors():
    first, second, third, fourth = colors("a.py", 'from a.b import Thing  # why\nMOST = 5\ndef go(x):\n    return Thing(self.size, self.find("k"), None)')
    assert first == {"from": "k", "import": "k", "Thing": "t", "# why": "c"}
    assert second == {"MOST": "n", "=": "n", "5": "n"} and third == {"def": "k", "go": "f"}
    assert fourth == {"return": "k", "Thing": "f", "size": "n", "find": "n", '"k"': "s", "None": "n"}


@pytest.mark.parametrize("path, text, expected", [
    # A type that is one name has no color, and the names in a longer one do.
    ("a.py", "def go(a: Thing, b: str) -> Thing:", {"def": "k", "go": "f", "->": "n"}),
    ("a.py", "def go(a: Thing | None) -> list[Thing]:", {"def": "k", "go": "f", "Thing": "t", "|": "n", "None": "n", "->": "n"}),
    ("a.py", "x = {a: Thing}", {"=": "n", "Thing": "t"}),
    ("a.py", "@once(size=5)", {"@once(size": "f", "=5": "n", ")": "f"}),
    ("a.py", "x = y is not None and len(z)", {"=": "n", "is": "n", "not": "n", "None": "n", "and": "n", "len": "f"}),
    ("a.py", "f'{x} is' '%s'", {"f'": "s", " is'": "s", "'%s'": "s"}),
    ("a.tsx", "const go = (x: string) => this.find(x);", {"const": "k", "go": "f", "=": "n", "=>": "n", "find": "f"}),
    ("a.tsx", "const x = { size: 5, go: () => 1, ...rest };", {"const": "k", "=": "n", "size": "n", "5": "n", "go": "f", "=>": "n", "1": "n"}),
    ("a.tsx", "interface Thing { go: () => void; size?: string; }", {"interface": "k", "go": "n", "=>": "n", "void": "k", "size": "n"}),
    ("a.tsx", "useState<Thing>(a.b)", {"useState": "f", "<": "n", ">": "n", "b": "n"}),
    ("a.tsx", 'x = <Form size="5"><div /></Form>', {"=": "n", "<": "n", "Form": "t", "size=": "n", '"5"': "s", "><": "n", ">": "n"}),
    ("a.scss", ".thing { color: $red; margin: 3px; }", {".thing": "f", "color": "n", "$red": "t", "margin": "n", "3": "n", "px": "k"}),
    ("a.css", "ul .thing { color: #fff; }", {"ul": "g", "thing": "n", "color": "n", "#fff": "s"}),
    ("a.yml", "name: a thing", {"name": "g", "a thing": "s"}),
    ("a.toml", "[tool.x]", {"tool": "f", "x": "f"}),
    ("a.ini", "[tox]\nsize = 5", {"[tox]": "f"}),
    ("a.md", "# Title\n", {"# Title": "h"}),
])
def test_each_language_has_the_colors_it_has_on_github(path, text, expected):
    found = colors(path, text)[0]
    assert {said.strip(" "): color for said, color in found.items()} == {said.strip(" "): color for said, color in expected.items()}


def test_every_color_is_in_the_stylesheet():
    style = (Path(source.__file__).parent / "static" / "app.css").read_text()
    uses = {"name", "type", "operator", "hole", "word", "value", "setting", "style", ""}
    named = {color for table in (source.COLORS, *source.COLORS_IN.values()) for _, color in table} - uses
    assert named and all(f".hl-{color} {{" in style for color in named)


def test_a_name_after_a_sentence_is_not_something_of_an_objects():
    assert colors("a.py", "# It ends here.\ncache = 1")[1] == {"=": "n", "1": "n"}


def test_a_line_is_colored_by_the_whole_file():
    text = '"""\nif this were code\n"""\nif x: pass\n'
    _, inside_a_string, _, code = source.paint("a.py", text)
    assert inside_a_string == (("s", "if this were code"),) and code[0] == ("k", "if")
    # A template's contents say what it is written in: its name does not.
    assert {"if": "k"}.items() <= colors("a.html", "% if x:\n<p>\n% endif\n")[0].items()


@pytest.mark.parametrize("path, text", [
    ("a.py", "x = 1\r\ny = 2\r\n"), ("a.py", "def broken(:\n\t\x00 é 🎉\n\n"), ("a.unknown", "anything\n<b>at</b> all"), ("Makefile", "all:\n\techo $@\n"),
    ("a.js", "`open ${"), ("a.py", ""), ("a.py", "\n\n"), ("a.html", "<%\n<script>\n{% if"), ("a.json", '{"a": [1, null]}'), ("a.py", "x" * 1_100_000),
])
def test_nothing_of_a_file_is_lost_in_coloring_it(path, text):
    painted = source.paint(path, text)
    assert ["".join(said for _, said in line) for line in painted] == source.lines_of(text)


def test_a_lexer_that_fails_costs_only_the_colors(monkeypatch):
    class Broken:
        def get_tokens_unprocessed(self, text):
            raise RuntimeError("no")

    monkeypatch.setattr(source, "_lexer", lambda path, text: Broken())
    assert source.paint("broken.py", "if x:\n    pass") == ((("", "if x:"),), (("", "    pass"),))
