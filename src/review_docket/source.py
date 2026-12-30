"""Source files for a page: what some lines are inside of, and how their code is colored.

A guide shows a few lines at a time (see guide.py). `around` says which class and function those are in, by the lines
that begin them, and `paint` colors code much as GitHub does. Both go by the whole file, since a few lines alone cannot
say whether they are in a string. Everything here reads text and never runs any of it: the files are other people's.

Python is read by its own parser. For the rest there is no parser here, only the shape of the text: a line that looks like
the start of a function holds the lines after it that are indented further. That is right for code laid out as people lay
code out, and says nothing for code that is not.
"""

from __future__ import annotations

import ast
import re
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

from pygments.lexers import get_lexer_by_name, get_lexer_for_filename
from pygments.token import Token
from pygments.util import ClassNotFound

from .checkout import ask_git

MOST_PAINTED = 1_000_000        # characters of a file, past which its code is left in one color
MOST_AROUND = 4                 # of the lines that begin what others are in, the innermost this many


@lru_cache(maxsize=256)
def text_at(tree: Path, commit: str, path: str) -> str:
    """A file as it was at a commit. Kept, since a commit never changes. Raises CheckoutError if there is none.

    From git and never from the working tree, where a link in place of a file could lead anywhere.
    """
    return ask_git(tree, "cat-file", "blob", f"{commit}:{path}")


def lines_of(text: str) -> list[str]:
    return text.removesuffix("\n").split("\n")


# --------------------------------------------------- what lines are inside of


@dataclass(frozen=True)
class Scope:
    """A class, a function, or something else that holds lines, all numbered from 1."""

    first: int            # its decorators come before the line that names it
    line: int             # the line that names it
    last: int


def around(path: str, text: str, line: int) -> list[int]:
    """The lines that begin what a line is in, outermost first. A line that itself begins something is not in that."""
    held = [scope for scope in scopes(path, text) if scope.line < line <= scope.last]
    return [scope.line for scope in sorted(held, key=lambda scope: (scope.line, -scope.last))][-MOST_AROUND:]


@lru_cache(maxsize=256)
def scopes(path: str, text: str) -> tuple[Scope, ...]:
    """Everything in a file that holds lines and has a name, in order."""
    kind = PurePosixPath(path).suffix.lower()
    if kind in (".py", ".pyi"):
        found = _in_python(text)
        if found is not None:
            return found
    lines = lines_of(text)
    if kind in (".md", ".markdown", ".rst"):
        return tuple(_under_headings(lines, rst=kind == ".rst"))
    found = _by_indentation(lines, kind)
    if kind in (".html", ".htm", ".mako", ".xml", ".underscore"):
        found += _in_templates(lines)
    return tuple(sorted(found, key=lambda scope: (scope.line, -scope.last)))


def _in_python(text: str) -> tuple[Scope, ...] | None:
    """The classes and functions of a Python file, and the settings and lists of one that run over several lines. None if
    this Python cannot read it."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")            # a stray backslash in someone's file is nothing to print
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    found = []

    def look(node, named: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                found.append(Scope(min([child.lineno, *(each.lineno for each in child.decorator_list)]), child.lineno, child.end_lineno))
                look(child, isinstance(child, ast.ClassDef))
            elif isinstance(child, (ast.Assign, ast.AnnAssign)) and named:
                if child.end_lineno > child.lineno:
                    found.append(Scope(child.lineno, child.lineno, child.end_lineno))
            elif isinstance(child, ast.stmt):
                look(child, named)
            elif isinstance(child, (ast.ExceptHandler, ast.match_case)):
                look(child, named)

    try:
        look(tree, True)
    except RecursionError:
        return None
    return tuple(found)


_NOT_A_NAME = r"(?!(?:if|for|while|switch|catch|return|else|do|with|try|new|throw|await|typeof|and|or|not|elif)\b)"
_BEGINS = re.compile(
    r"(?:export\s+|default\s+|declare\s+|abstract\s+|async\s+|public\s+|private\s+|protected\s+|static\s+|final\s+|pub(?:\([^)]*\))?\s+|unsafe\s+)*"
    r"(?:"
    r"(?:function|class|interface|enum|namespace|module|trait|struct|impl|fn|func|def|sub|object)\b[\s*]*[\w$(<\[]"
    r"|(?:const|let|var)\s+[\w$]+\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[\w$]+\s*=>|\([^)]*$|\w+\(\s*(?:async\s*)?(?:function\b|\())"
    r"|(?:[\w$.]+\s*[:=]\s*(?:async\s*)?function\b)"
    r"|(?:describe|context|it|test|suite)(?:\.\w+)*\s*\("
    r"|" + _NOT_A_NAME + r"(?:[\w<>\[\],.?&*]+\s+)*(?:get\s+|set\s+|\*\s*)?[\w$#]+\s*\([^;]*\)\s*(?:(?::|->|throws)[^{;]+)?\{\s*$"
    r")"
)
_STYLES = (".css", ".scss", ".less", ".sass")


def _by_indentation(lines: list[str], kind: str) -> list[Scope]:
    """What looks like it begins something, with the lines after it that are indented further, and the bracket that ends it."""
    begins = re.compile(r"[^{}]*\{\s*$|@") if kind in _STYLES else re.compile(r"[\w\"'.-]+:\s*(?:#.*)?$") if kind in (".yml", ".yaml") else _BEGINS
    found: list[Scope] = []
    open_ones: list[tuple[int, int]] = []         # (indentation, line), innermost last
    last = 0                                      # the last line that had anything on it

    def close(depth: int, at: int) -> None:
        while open_ones and open_ones[-1][0] >= depth:
            _, began = open_ones.pop()
            if at > began:
                found.append(Scope(began, began, at))

    for number, raw in enumerate(lines, 1):
        said = raw.strip()
        if not said:
            continue
        line = raw.expandtabs(4)
        depth = len(line) - len(line.lstrip())
        if said[0] in ")]}" or said.startswith(("end", "</")):
            # What closes a bracket belongs to what opened it. One that opens another goes on: ") {" ends a long list of
            # arguments, and the function's body is still to come.
            if not (said[0] == ")" and said.endswith("{")):
                close(depth, number if open_ones and open_ones[-1][0] == depth else last)
        else:
            close(depth, last)
            if begins.match(said):
                open_ones.append((depth, number))
        last = number
    close(0, last)
    return found


_BLOCK = re.compile(
    r"<%(?P<mako>def|block)\b[^>]*\bname=|</%(?P<endmako>def|block)>"
    r"|\{%-?\s*(?P<block>block|macro)\s+\w+|\{%-?\s*end(?P<endblock>block|macro)\b"
)


def _in_templates(lines: list[str]) -> list[Scope]:
    """The named blocks of a Mako, Django, or Jinja template."""
    found: list[Scope] = []
    open_ones: list[tuple[str, int]] = []
    for number, line in enumerate(lines, 1):
        for match in _BLOCK.finditer(line):
            if begun := match["mako"] or match["block"]:
                open_ones.append((begun, number))
            elif open_ones and open_ones[-1][0] == (match["endmako"] or match["endblock"]):
                began = open_ones.pop()[1]
                if number > began:
                    found.append(Scope(began, began, number))
    return found


def _under_headings(lines: list[str], *, rst: bool) -> list[Scope]:
    """The sections of a document, by their headings."""
    found: list[Scope] = []
    open_ones: list[tuple[int, int]] = []
    levels: list[str] = []                       # the characters reStructuredText headings are underlined with, as they come
    fenced = False
    for number, line in enumerate(lines, 1):
        level = 0
        if rst:
            under = lines[number].strip() if number < len(lines) else ""
            if line.strip() and not line[0].isspace() and re.fullmatch(r"([=\-~^\"'`#*+.:_])\1{2,}", under) and len(under) >= len(line.strip()):
                if under[0] not in levels:
                    levels.append(under[0])
                level = levels.index(under[0]) + 1
        else:
            fenced ^= line.lstrip().startswith(("```", "~~~"))
            match = None if fenced else re.match(r"(#{1,6})\s+\S", line)
            level = len(match[1]) if match else 0
        if level:
            while open_ones and open_ones[-1][0] >= level:
                began = open_ones.pop()[1]
                found.append(Scope(began, began, number - 1))
            open_ones.append((level, number))
    found += [Scope(began, began, len(lines)) for _, began in open_ones]
    return sorted(found, key=lambda scope: (scope.line, -scope.last))


# ------------------------------------------- what functions and classes are called

_NAMED = (
    re.compile(r"func\s+\([^)]*\)\s*(?P<name>\w+)"),                                      # a method in Go, after what it is of
    re.compile(r"(?:[\w()]+\s+)*?(?:function|class|interface|enum|namespace|module|trait|struct|impl|fn|func|def|sub|object)\b[\s*]+(?P<name>[\w$]+)"),
    re.compile(r"(?:export\s+|declare\s+)*(?:const|let|var)\s+(?P<name>[\w$]+)"),
    re.compile(r"(?:[\w$]+\.)*(?P<name>[\w$]+)\s*[:=]\s*(?:async\s*)?function\b"),
    re.compile(r"(?:describe|context|it|test|suite)(?:\.\w+)*\s*\(\s*([\"'`])(?P<name>.+?)\1"),       # a test, by what it says
    re.compile(r"<%(?:def|block)\b[^>]*\bname=[\"'](?P<name>\w+)|\{%-?\s*(?:block|macro)\s+(?P<block>\w+)"),
    re.compile(r"[^(=]*?(?P<name>[\w$#]+)\s*\("),                                           # a method, by what is before its arguments
    re.compile(r"(?P<name>\w+)\s*(?::[^=]+)?="),                                            # a setting of several lines, in Python
)
_BEGINS_PYTHON = re.compile(r"(?:async\s+)?(?:def|class)\s+\w")
_NOT_CODE = (*_STYLES, ".yml", ".yaml", ".toml", ".ini", ".cfg", ".json", ".lock", ".txt", ".md", ".markdown", ".rst", ".xml", ".svg", ".po", ".csv")


def names_on(path: str, lines: Iterable[tuple[int, str]], text: str | None = None) -> dict[int, str]:
    """What the functions and classes are called that some lines of a file begin, by the number of the line.

    `text` is the whole file, by which Python is read right, a string that looks like code and all. Without it, and in other
    languages, a line goes by its shape. A file that is no code has none: its headings and settings are not functions.
    """
    kind = PurePosixPath(path).suffix.lower()
    if kind in _NOT_CODE:
        return {}
    begun = {scope.line for scope in scopes(path, text)} if kind in (".py", ".pyi") and text is not None else None
    found = {}
    for number, line in lines:
        said = line.strip()
        begins = number in begun if begun is not None else (_BEGINS_PYTHON if kind in (".py", ".pyi") else _BEGINS).match(said) or _BLOCK.search(said)
        match = next(filter(None, (each.match(said) for each in _NAMED)), None) if begins else None
        name = match and (match["name"] or match.groupdict().get("block"))
        if name and re.search(r"\w", name) and name not in ("function", "class", "async", "default"):      # or it has none of its own
            found[number] = name
    return found


# --------------------------------------------------------- the colors of code

# What each kind of thing in code is called in the stylesheet, which has a color for each: a letter, or "" for none. The
# first that a token is a kind of is the one. A word in place of a letter is for what has its color by how it is used, as
# GitHub has it: see _by_use.
COLORS = (
    (Token.Comment.Preproc, "k"), (Token.Comment.PreprocFile, "s"), (Token.Comment, "c"),
    (Token.Keyword.Constant, "n"), (Token.Keyword.Type, "t"), (Token.Keyword, "k"), (Token.Operator.Word, "k"), (Token.Operator, "operator"),
    (Token.Literal.String.Interpol, "hole"), (Token.Literal.String.Affix, "k"), (Token.Literal.String, "s"), (Token.Literal, "n"),
    (Token.Name.Function, "f"), (Token.Name.Class, "t"), (Token.Name.Decorator, "f"), (Token.Name.Namespace, ""),
    (Token.Name.Tag, "g"), (Token.Name.Attribute, "n"), (Token.Name.Constant, "n"), (Token.Name.Builtin.Pseudo, ""), (Token.Name, "name"),
    (Token.Generic.Heading, "h"), (Token.Generic.Subheading, "h"),
)
# What GitHub colors another way in some languages, and what Pygments has another name for in them. These go before COLORS.
# Worked out by comparing whole files of Open edX with the same files on GitHub, in December 2026.
_SCRIPT = ((Token.Keyword.Type, "type"), (Token.Punctuation, "operator"), (Token.Name.Tag, "name"))
_MARKUP = ((Token.Operator, ""),)
COLORS_IN = {
    "python": ((Token.Operator.Word, "n"), (Token.Literal.String.Affix, "s")),
    "javascript": _SCRIPT, "jsx": _SCRIPT, "typescript": _SCRIPT, "tsx": _SCRIPT,
    "html": _MARKUP, "html+mako": _MARKUP, "html+django": _MARKUP,
    "css": (
        (Token.Name.Class, "n"), (Token.Name.Decorator, "n"), (Token.Name.Builtin, "f"), (Token.Name.Function, "f"), (Token.Name.Variable, ""),
        (Token.Name.Tag, "g"), (Token.Name, "n"), (Token.Keyword.Constant, ""), (Token.Keyword.Type, ""), (Token.Keyword, "n"), (Token.Literal.Number.Hex, "s"),
    ),
    "scss": (
        (Token.Name.Tag, "style"), (Token.Name.Class, "style"), (Token.Name.Decorator, "word"), (Token.Name.Variable, "t"), (Token.Name, "n"),
        (Token.Keyword.Type, "k"), (Token.Literal.String.Interpol, "n"),
    ),
    "yaml": ((Token.Literal, "value"), (Token.Name.Constant, "s"), (Token.Name.Variable, "s")),
    "toml": ((Token.Keyword.Constant, "n"), (Token.Keyword, "word"), (Token.Name, ""), (Token.Operator, "")),
    "ini": ((Token.Name.Attribute, "setting"), (Token.Keyword, "f"), (Token.Literal.String, ""), (Token.Operator, "")),
    "bash": ((Token.Name.Builtin, "n"), (Token.Name, ""), (Token.Operator, ""), (Token.Literal.String.Escape, "")),
    "make": ((Token.Name.Function, "f"), (Token.Name, ""), (Token.Operator, ""), (Token.Literal.String.Escape, "")),
    "restructuredtext": (
        (Token.Literal.String.Escape, ""), (Token.Literal.String.Interpol, "s"), (Token.Literal.String, "n"), (Token.Literal.Number, ""),
        (Token.Name.Variable, "s"), (Token.Name.Tag, "f"), (Token.Name.Attribute, "k"), (Token.Operator.Word, "n"),
    ),
    "markdown": ((Token.Literal.String.Backtick, "n"), (Token.Name.Attribute, "s"), (Token.Name.Tag, ""), (Token.Keyword, "t")),
}
OPERATOR = re.compile(r"(?!</)[-+*/%=<>!&|^~@]+")
# What comes after a name in JavaScript that is called, and after one that is a function's. Most functions there are kept in a
# constant or by a key. A key in an interface says only what kind of function goes there, and its line ends with a semicolon.
CALLED = re.compile(r"\s*(?:\?\.)?(?:<[^()=;]{1,80}>)?\(")
_FUNCTION = r"\s*(?:async\s*)?(?:function\b|\w+\s*=>|\([^()]{0,2000}\)\s*(?::[^=;{]{1,200})?=>)"
IS_FUNCTION = re.compile(rf"\s*(?:={_FUNCTION}|:{_FUNCTION}(?![^\n{{}}(]*;))")
LIKE_JAVASCRIPT = ("javascript", "jsx", "typescript", "tsx")
Painted = tuple[tuple[str, str], ...]          # a line of code in pieces, each with the name of its color, "" for none


@lru_cache(maxsize=64)
def paint(path: str, text: str) -> tuple[Painted, ...]:
    """A file's lines, each in pieces with a color. What cannot be colored comes back whole, and nothing of it is lost."""
    lines = lines_of(text)
    plain = tuple((("", line),) if line else () for line in lines)
    lexer = _lexer(path, text) if len(text) <= MOST_PAINTED else None
    if lexer is None:
        return plain
    painted: list[list[tuple[str, str]]] = [[]]
    try:
        for color, piece in _by_use(lexer, text):
            for index, part in enumerate(piece.split("\n")):
                if index:
                    painted.append([])
                if part:
                    if painted[-1] and painted[-1][-1][0] == color:
                        painted[-1][-1] = (color, painted[-1][-1][1] + part)
                    else:
                        painted[-1].append((color, part))
    except Exception:  # noqa: BLE001 - a lexer that trips over someone's file costs its colors, and not the page
        return plain
    return tuple(
        tuple(painted[index]) if index < len(painted) and "".join(part for _, part in painted[index]) == line else plain[index]
        for index, line in enumerate(lines)
    )


@dataclass
class _Place:
    """Where a piece of code is: what is around it says how it is used."""

    language: str
    before: str = ""            # the last thing said that was not space, a comment, or a string
    earlier: str = ""           # and the one before that
    after: str = ""             # some of the text that follows, from the first of it that is not space
    within: str = ""            # the innermost bracket that is open


def _by_use(lexer, text: str) -> Iterator[tuple[str, str]]:
    """The text in pieces, each with its color. Pygments calls nearly every name just that, and GitHub tells them apart: a
    call, something of an object's, a constant, a class, or a plain name, which has no color."""
    place = _Place(lexer.aliases[0])
    held: list[str] = []                          # the brackets that are open
    decorated: int | None = None                  # in a decorator, how many were open before it
    for at, color, said in _pieces(lexer, text):
        end = at + len(said)
        place.after, place.within = text[end: end + 40].lstrip(), held[-1] if held else ""
        if color in ("name", "type"):
            color = _name(said, place, text, end, is_type=color == "type")
        elif color == "operator":
            color = "n" if OPERATOR.fullmatch(said) and "/>" not in text[max(0, at - 1): end + 1] else ""
        elif color == "hole":                     # the brackets around code in a string, or a %s, which is only a string
            color = "" if said in ("{", "}", "${", "#{") else "s"
        elif color == "word":
            color = "f" if re.search(r"\w", said) else ""
        elif color == "value":
            color = "n" if re.fullmatch(r"true|false|null|~|[-+]?\d[\d_.]*", said) else "s"
        elif color == "setting":                  # the lines that go on with a value are given as names too
            color = "k" if place.after.startswith(("=", ":")) else ""
        elif color == "style":
            color = _style(said, place, text, at)
        elif said in ("this", "super"):
            color = ""
        if place.language == "python":            # a decorator is all one color, but for what has one of its own
            if said.startswith("@") and color == "f":
                decorated = len(held)
            elif decorated == len(held) and "\n" in said:
                decorated = None
            elif decorated is not None and not color:
                color = "f"
        yield color, said
        if said.strip() and color in ("c", "s"):
            place.before, place.earlier = "", place.before
        elif said.strip():
            place.before, place.earlier = said.strip(), place.before
            for each in said:
                if each in "([{":
                    held.append(each)
                elif each in ")]}" and held:
                    held.pop()


def _pieces(lexer, text: str) -> Iterator[tuple[int, str, str]]:
    """What the lexer finds in the text: where each piece is, what COLORS says of it, and what it says."""
    table = COLORS_IN.get(lexer.aliases[0], ()) + COLORS
    colors: dict = {}
    for at, kind, said in lexer.get_tokens_unprocessed(text):
        if kind not in colors:
            colors[kind] = next((color for each, color in table if kind in each), "")
        color = colors[kind]
        if color in ("name", "type"):             # which in TypeScript can be a whole a.b?.c
            yield from ((at + part.start(), color, part[0]) for part in re.finditer(r"[\w$]+|[^\w$]+", said))
        elif color == "style" and (size := re.fullmatch(r"([-+]?[\d.]+)([a-z]+|%)", said)):
            yield from ((at, "n", size[1]), (at + size.start(2), "k", size[2]))
        elif said:
            yield at, color, said


def _name(said: str, place: _Place, text: str, end: int, *, is_type: bool) -> str:
    """The color of a name, by what is on either side of it. `end` is where in the text it ends."""
    if not re.match(r"[\w$]", said):
        return ""
    before, after = place.before, place.after
    of_an_object = before.endswith(".") and not before.endswith("...")
    if place.language == "python":
        if of_an_object:
            return "n"
        if after.startswith("("):
            return "f"
        # GitHub gives a type that is a name and nothing else no color, unlike the names in a longer one.
        begins = text[max(0, end - len(said) - 9): end - len(said)].rstrip().endswith("->") or (
            before == ":" and place.earlier.isidentifier() and place.within in ("", "("))
        if (begins and not after.startswith(("[", ".", "|"))) or (said.isupper() and said[0] == "_"):
            return ""
    elif place.language in LIKE_JAVASCRIPT:
        # Pygments takes whatever comes after a colon in TypeScript for a type.
        if is_type and said in ("async", "typeof"):
            return "k"
        if is_type and re.fullmatch(r"\d+|true|false|null|undefined", said):
            return "n"
        if IS_FUNCTION.match(text, end) or CALLED.match(text, end):
            return "t" if _is_class(said) else "f"
        if place.within == "{" and before != "?" and after.startswith((":", "?:")):
            return "n"
        # What an interface is called, Thing<...>, what is in those brackets unless they are a tag's, and }: Thing or ): Thing.
        is_type = (is_type or before in ("interface", "type") or after.startswith("<") or (before == ":" and place.earlier[-1:] in (")", "}"))
                   or bool(re.search(r"\w<$", text[max(0, end - len(said) - 2): end - len(said)])))
    elif after.startswith("("):
        return "t" if _is_class(said) else "f"
    if said.isupper():
        return "n"
    if _is_class(said):
        return "" if is_type else "t"
    return "n" if of_an_object else ""


def _style(said: str, place: _Place, text: str, at: int) -> str:
    """The color of a word in Sass. What a rule is for comes before its bracket, and what it says does not."""
    if place.before in ("@", "!"):
        return "k"
    if said.startswith("--"):
        return "t"
    if re.match(r"\.?\d", said):
        return "n"
    if place.before in (".", "%") or said[0] in ".%":
        return "f"
    ends = re.compile(r"[;{}]").search(text, at, at + 500)
    return "g" if ends and ends[0] == "{" else "n"


def _is_class(name: str) -> bool:
    return name[:1].isupper() and not name.isupper()


def _lexer(path: str, text: str):
    name = PurePosixPath(path).name.lower()
    try:
        if name.endswith((".html", ".htm", ".mako", ".underscore")):
            # A template's name does not say what it is written in, and its contents do.
            within = "mako" if re.search(r"<%[!@\w ]|</%|^\s*%\s*(?:if|for|end)", text, re.M) else "django" if re.search(r"\{%|\{\{", text) else ""
            return get_lexer_by_name(f"html+{within}" if within else "html")
        return get_lexer_for_filename(name)
    except ClassNotFound:
        return None
