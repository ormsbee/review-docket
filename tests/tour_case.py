"""A made-up pull request with a tour of it, for the tests of tours and for the demo server.

`make_tree` lays the pull request out as checkout.prepare leaves one: a working tree at its newest commit, with the
branch it targets as origin/main. `OUTLINE` and `STOPS` are what Claude might write for it, every line of which holds.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

PARSER = '''\
"""Read widgets from their text form."""

from .errors import ParseError


def parse(text):
    """Turn a widget's text into a dictionary."""
    fields = {}
    for line in text.splitlines():
        name, found, value = line.partition(":")
        if not found:
            raise ParseError(line)
        fields[name.strip()] = value.strip()
    return fields
'''
PARSER_AFTER = '''\
"""Read widgets from their text form."""

from .cache import remembered
from .errors import ParseError


@remembered
def parse(text):
    """Turn a widget's text into a dictionary."""
    fields = {}
    for line in text.splitlines():
        name, found, value = line.partition(":")
        if not found:
            raise ParseError(line)
        fields[name.strip()] = value.strip()
    return fields
'''
CACHE_FIRST = '''\
"""Remember what has been parsed."""

_seen = {}


def remembered(parse):
    def parse_once(text):
        if text not in _seen:
            _seen[text] = parse(text)
        return _seen[text]

    return parse_once
'''
CACHE = '''\
"""Remember what has been parsed."""

from collections import OrderedDict

MOST = 500
_seen = OrderedDict()


def remembered(parse):
    def parse_once(text):
        if text in _seen:
            _seen.move_to_end(text)
        else:
            _seen[text] = parse(text)
            if len(_seen) > MOST:
                _seen.popitem(last=False)
        return dict(_seen[text])

    return parse_once
'''
TESTS = '''\
from widgets import cache
from widgets.parser import parse


def test_a_widget_is_parsed_once():
    first = parse("size: 3")
    assert parse("size: 3") == first and len(cache._seen) == 1


def test_a_caller_cannot_change_what_is_remembered():
    parse("size: 4")["size"] = "9"
    assert parse("size: 4") == {"size": "4"}
'''
# A removed line that began "-- " prints as the name of a file does, and so does an added one that began "++ ".
SCHEMA = "-- widgets, one to a row\nCREATE TABLE widgets (id INTEGER, body TEXT);\n"
SCHEMA_AFTER = "CREATE TABLE widgets (id INTEGER, body TEXT);\n++ not SQL either, but it begins as the name of a file does\n"

TALK = {
    "title": "perf: remember parsed widgets",
    "body": "Parsing the same widget again and again is most of the time a page takes. This remembers the last 500.",
    "author": {"login": "alice"},
    "comments": {"nodes": [
        {"author": {"__typename": "User", "login": "alice"}, "createdAt": "2030-01-01T09:00:00Z", "body": "The page is four times as fast."},
        {"author": {"__typename": "Bot", "login": "ci"}, "createdAt": "2030-01-01T09:01:00Z", "body": "All checks passed."},
    ]},
    "reviews": {"nodes": [
        {"author": {"__typename": "User", "login": "me"}, "submittedAt": "2030-01-01T10:00:00Z", "state": "CHANGES_REQUESTED",
         "body": "One worry, inline."},
    ]},
    "reviewThreads": {"nodes": [
        {"path": "widgets/cache.py", "line": None, "originalLine": 3, "isResolved": False, "comments": {"nodes": [
            {"author": {"__typename": "Bot", "login": "lint"}, "body": "Missing docstring.", "url": "https://github.com/acme/widgets/pull/7#discussion_r1"},
        ]}},
        {"path": "widgets/cache.py", "line": 6, "originalLine": 3, "isResolved": True, "comments": {"nodes": [
            {"author": {"__typename": "User", "login": "me"}, "body": "This grows forever. Can it have a limit?",
             "url": "https://github.com/acme/widgets/pull/7#discussion_r2"},
            {"author": {"__typename": "User", "login": "alice"}, "body": "Yes: 500, and the oldest goes first.",
             "url": "https://github.com/acme/widgets/pull/7#discussion_r3"},
        ]}},
    ]},
}

OUTLINE = {
    "summary": "Pages parse the same widgets many times over. This remembers the 500 parsed last, so that each is parsed once.",
    "map": {
        "groups": [{"id": "callers", "label": "What asks"}, {"id": "parsing", "label": "Parsing"}],
        "nodes": [
            {"id": "page", "group": "callers", "label": "A page", "note": "Asks for its widgets", "stop": 1},
            {"id": "parse", "group": "parsing", "label": "parse", "note": "Now wrapped, otherwise as it was", "stop": 1},
            {"id": "cache", "group": "parsing", "label": "remembered", "note": "Keeps the last 500", "stop": 2},
        ],
        "edges": [
            {"from": "page", "to": "parse", "label": "a widget's text"},
            {"from": "parse", "to": "cache", "label": "every call goes through it"},
        ],
    },
    "order_why": "It starts where callers come in, and then follows a call into the new code.",
    "stops": [
        {"n": 1, "title": "Parsing goes through a cache", "why_here": "It is the one line that turns the rest on.", "tag": "", "covers": [
            {"path": "widgets/parser.py", "side": "new", "start": 1, "end": 8},
        ]},
        {"n": 2, "title": "What the cache keeps, and for how long", "why_here": "This is the new code.", "tag": "Hardest part", "covers": [
            {"path": "widgets/cache.py", "side": "new", "start": 1, "end": 19},
            {"path": "tests/test_cache.py", "side": "new", "start": 1, "end": 12},
        ]},
    ],
    "left_out": [
        {"path": "schema.sql", "side": "old", "start": 1, "end": 1, "reason": "a comment"},
        {"path": "schema.sql", "side": "new", "start": 2, "end": 2, "reason": "a comment"},
    ],
}
STOPS = {
    1: {
        "n": 1,
        "explain": "`parse` is wrapped by `remembered`, and nothing else in it changes.\n\nEvery caller gets the cache without asking.",
        "sources": [{"kind": "code", "ref": "widgets/parser.py:7"}, {"kind": "description", "ref": ""}],
        "places": [{"path": "widgets/parser.py", "side": "new", "start": 3, "end": 9, "note": "The decorator is the whole change here."}],
        "whys": [{"question": "Why wrap `parse` and not have callers ask the cache?", "place": 0,
                  "answer": "Nobody says. It keeps every caller as it was.", "sources": [{"kind": "inference", "ref": ""}]}],
        "diagram": None,
        "ask_author": [],
    },
    2: {
        "n": 2,
        "explain": "The cache is an ordered dictionary, by the widget's text. Using an entry moves it to the end, so the first is the "
                   "one unused for longest.",
        "sources": [{"kind": "commit", "ref": "SECOND"}],
        "places": [
            {"path": "widgets/cache.py", "side": "new", "start": 9, "end": 17, "note": "A hit, a miss, and the limit."},
            {"path": "widgets/errors.py", "side": "new", "start": 1, "end": 2, "note": "Existing code: a widget that does not parse raises this."},
        ],
        "whys": [
            {"question": "Why is there a limit?", "answer": "The first version had none. The reviewer pointed out that it grew forever.",
             "place": 0, "sources": [{"kind": "thread", "ref": "1"}, {"kind": "commit", "ref": "SECOND"}]},
            {"question": "Why return a copy?", "answer": "A caller that changed its widget would otherwise change everyone's.",
             "place": 0, "sources": [{"kind": "code", "ref": "tests/test_cache.py:10-12"}]},
        ],
        "diagram": {"title": "What a second call finds", "rows": [
            {"label": "The first version", "steps": ["A page parses 600 widgets", "All 600 are kept", "Memory grows without end"], "end": "bad"},
            {"label": "Now", "steps": ["A page parses 600 widgets", "The oldest 100 go", "The last 500 are kept"], "end": "good"},
        ]},
        "ask_author": [{"text": "A widget that fails to parse is not remembered, so it is parsed, and fails, every time. Is that meant?", "place": 1}],
    },
}


def git(directory: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=Alice", "-c", "user.email=alice@example.com", *args], capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def make_tree(tree: Path) -> Path:
    """The made-up pull request, checked out in `tree`."""
    def write(**files: str) -> None:
        for name, text in files.items():
            path = tree / name.replace("__", "/").replace("_dot_", ".")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    tree.mkdir(parents=True, exist_ok=True)
    git(tree, "init", "--quiet", "--initial-branch=main")
    write(widgets__parser_dot_py=PARSER, widgets__errors_dot_py="class ParseError(Exception):\n    pass\n", uv_dot_lock="version = 1\n",
          schema_dot_sql=SCHEMA)
    git(tree, "add", ".")
    git(tree, "commit", "--quiet", "-m", "Start")
    git(tree, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tree, "checkout", "--quiet", "-b", "pr-7")
    write(widgets__parser_dot_py=PARSER_AFTER, widgets__cache_dot_py=CACHE_FIRST, uv_dot_lock="version = 2\n", schema_dot_sql=SCHEMA_AFTER)
    git(tree, "add", ".")
    git(tree, "commit", "--quiet", "-m", "perf: remember parsed widgets")
    write(widgets__cache_dot_py=CACHE, tests__test_cache_dot_py=TESTS)
    git(tree, "add", ".")
    git(tree, "commit", "--quiet", "-m", "fix: keep only the last 500")
    return tree


def as_written(tree: Path) -> tuple[dict, dict[int, dict]]:
    """The outline and stops, with the hash the second commit has in `tree` put in: yours to change."""
    second = git(tree, "rev-parse", "--short=10", "HEAD")
    outline, stops = json.loads(json.dumps([OUTLINE, STOPS]).replace("SECOND", second))
    return outline, {int(number): stop for number, stop in stops.items()}


def write_tour(folder: Path, outline: dict, stops: dict[int, dict]) -> None:
    """Put a tour where Claude would write it."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "outline.json").write_text(json.dumps(outline))
    for number, stop in stops.items():
        (folder / f"stop-{number}.json").write_text(json.dumps(stop))


def talk() -> dict:
    return copy.deepcopy(TALK)
