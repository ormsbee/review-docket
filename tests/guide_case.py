"""A made-up pull request with a guide to it, for the tests of guides and for the demo server.

`make_tree` lays the pull request out as checkout.prepare leaves one: a working tree at its newest commit, with the
branch it targets as origin/main. `OUTLINE` and `STEPS` are what Claude might write for it, every line of which holds.

`push` and `rebase` are what its author might do next, and `updated` is what Claude might write to bring the guide up to date
with `BIGGER`, the commit that raises the limit and adds a way to forget.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

LOOKUP = '''\
"""Find content libraries."""

from .errors import LibraryNotFound


def find(key):
    """A library by its key, as a dictionary."""
    with open("catalog.txt") as catalog:
        for line in catalog:
            name, _, title = line.partition(" ")
            if name == key:
                return {"key": key, "title": title.strip()}

    raise LibraryNotFound(key)
'''
LOOKUP_AFTER = '''\
"""Find content libraries."""

from .cache import remembered
from .errors import LibraryNotFound


@remembered
def find(key):
    """A library by its key, as a dictionary."""
    with open("catalog.txt") as catalog:
        for line in catalog:
            name, _, title = line.partition(" ")
            if name == key:
                return {"key": key, "title": title.strip()}

    raise LibraryNotFound(key)
'''
CACHE_FIRST = '''\
"""Remember what has been looked up."""

_seen = {}


def remembered(find):
    def find_once(key):
        if key not in _seen:
            _seen[key] = find(key)
        return _seen[key]

    return find_once
'''
CACHE = '''\
"""Remember what has been looked up."""

from collections import OrderedDict

MOST = 500
_seen = OrderedDict()


def remembered(find):
    def find_once(key):
        if key in _seen:
            _seen.move_to_end(key)
        else:
            _seen[key] = find(key)
            if len(_seen) > MOST:
                _seen.popitem(last=False)
        return dict(_seen[key])

    return find_once
'''
TESTS = '''\
from libraries import cache
from libraries.lookup import find


def test_a_library_is_looked_up_once():
    first = find("lib:math")
    assert find("lib:math") == first and len(cache._seen) == 1


def test_a_caller_cannot_change_what_is_remembered():
    find("lib:art")["title"] = "Mine"
    assert find("lib:art")["title"] == "Art"
'''
# A removed line that began "-- " prints as the name of a file does, and so does an added one that began "++ ".
SCHEMA = "-- libraries, one to a row\nCREATE TABLE libraries (id INTEGER, body TEXT);\n"
SCHEMA_AFTER = "CREATE TABLE libraries (id INTEGER, body TEXT);\n++ not SQL either, but it begins as the name of a file does\n"

TALK = {
    "title": "feat: add a cache for content libraries",
    "body": "Adds a small cache in front of the library lookups. A page looks the same library up again and again, which is most of the time it takes.",
    "author": {"login": "alice"},
    "comments": {"nodes": [
        {"author": {"__typename": "User", "login": "alice"}, "createdAt": "2030-01-01T09:00:00Z", "url": "https://github.com/acme/widgets/pull/7#issuecomment-1", "body": "The page is four times as fast."},
        {"author": {"__typename": "Bot", "login": "ci"}, "createdAt": "2030-01-01T09:01:00Z", "body": "All checks passed."},
    ]},
    "reviews": {"nodes": [
        {"author": {"__typename": "User", "login": "me"}, "submittedAt": "2030-01-01T10:00:00Z", "state": "CHANGES_REQUESTED", "url": "https://github.com/acme/widgets/pull/7#pullrequestreview-2",
         "body": "One worry, inline."},
    ]},
    "reviewThreads": {"nodes": [
        {"path": "libraries/cache.py", "line": None, "originalLine": 3, "isResolved": False, "comments": {"nodes": [
            {"author": {"__typename": "Bot", "login": "lint"}, "body": "Missing docstring.", "url": "https://github.com/acme/widgets/pull/7#discussion_r1"},
        ]}},
        {"path": "libraries/cache.py", "line": 6, "originalLine": 3, "isResolved": True, "comments": {"nodes": [
            {"author": {"__typename": "User", "login": "me"}, "body": "This grows forever. Can it have a limit?",
             "url": "https://github.com/acme/widgets/pull/7#discussion_r2"},
            {"author": {"__typename": "User", "login": "alice"}, "body": "Yes: 500, and the oldest goes first.",
             "url": "https://github.com/acme/widgets/pull/7#discussion_r3"},
        ]}},
    ]},
}

OUTLINE = {
    "summary": "Finding a library reads the whole catalog, and a page looks the same few up many times. This remembers the 500 used last, so that each is looked up once.",
    "map": {
        "groups": [{"id": "callers", "label": "What asks"}, {"id": "finding", "label": "Finding libraries"}],
        "nodes": [
            {"id": "page", "group": "callers", "label": "A page", "note": "Asks for its libraries", "step": 1},
            {"id": "find", "group": "finding", "label": "find", "note": "Now wrapped, otherwise as it was", "step": 1},
            {"id": "cache", "group": "finding", "label": "remembered", "note": "Keeps the last 500", "step": 2},
        ],
        "edges": [
            {"from": "page", "to": "find", "label": "a library's key"},
            {"from": "find", "to": "cache", "label": "every call goes through it"},
        ],
    },
    "order_why": "It starts where callers come in, and then follows a call into the new code.",
    "steps": [
        {"n": 1, "title": "Every lookup goes through a cache", "why_here": "It is the one line that turns the rest on.", "tag": "", "covers": [
            {"path": "libraries/lookup.py", "side": "new", "start": 1, "end": 8},
        ]},
        {"n": 2, "title": "What the cache keeps, and for how long", "why_here": "This is the new code.", "tag": "Hardest part", "covers": [
            {"path": "libraries/cache.py", "side": "new", "start": 1, "end": 19},
            {"path": "tests/test_cache.py", "side": "new", "start": 1, "end": 12},
        ]},
    ],
    "left_out": [
        {"path": "schema.sql", "side": "old", "start": 1, "end": 1, "reason": "a comment"},
        {"path": "schema.sql", "side": "new", "start": 2, "end": 2, "reason": "a comment"},
    ],
}
STEPS = {
    1: {
        "n": 1,
        "explain": "`find` is wrapped by `remembered`, and nothing else in it changes.\n\nEvery caller gets the cache without asking.",
        "sources": [{"kind": "code", "ref": "libraries/lookup.py:7"}, {"kind": "description", "ref": ""}],
        "places": [{"path": "libraries/lookup.py", "side": "new", "start": 3, "end": 9, "note": "The decorator is the whole change here."}],
        "whys": [{"question": "Why wrap `find` and not have callers ask the cache?", "place": 0,
                  "answer": "Nobody says. It keeps every caller as it was.", "sources": [{"kind": "inference", "ref": ""}]}],
        "diagram": None,
        "ask_author": [],
    },
    2: {
        "n": 2,
        "explain": "The cache is an ordered dictionary, by the library's key. Using an entry moves it to the end, so the first is the "
                   "one unused for longest.",
        "sources": [{"kind": "commit", "ref": "SECOND"}],
        "places": [
            {"path": "libraries/cache.py", "side": "new", "start": 9, "end": 17, "note": "A hit, a miss, and the limit."},
            {"path": "libraries/errors.py", "side": "new", "start": 1, "end": 2, "note": "Existing code: a key with no library raises this."},
        ],
        "whys": [
            {"question": "Why is there a limit?", "answer": "The first version had none. @me pointed out that it grew forever, and @alice chose 500.",
             "place": 0, "sources": [{"kind": "thread", "ref": "1"}, {"kind": "commit", "ref": "SECOND"}]},
            {"question": "Why return a copy?", "answer": "A caller that changed its library would otherwise change everyone's.",
             "place": 0, "sources": [{"kind": "code", "ref": "tests/test_cache.py:10-12"}]},
        ],
        "diagram": {"title": "What a second call finds", "rows": [
            {"label": "The first version", "boxes": ["Pages look 600 libraries up", "All 600 are kept", "Memory grows without end"], "end": "bad"},
            {"label": "Now", "boxes": ["Pages look 600 libraries up", "The oldest 100 go", "The last 500 are kept"], "end": "good"},
        ]},
        "ask_author": [{"text": "A key with no library is not remembered, so the whole catalog is read for it every time. Is that meant?", "place": 1}],
    },
}


def git(directory: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=Alice", "-c", "user.email=alice@example.com", *args], capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def write_files(tree: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def push(tree: Path, files: dict[str, str], message: str = "More", *, renamed: dict[str, str] | None = None) -> str:
    """Another commit on the pull request. Says which."""
    for was, now in (renamed or {}).items():
        git(tree, "mv", was, now)
    write_files(tree, files)
    git(tree, "add", "--all")
    git(tree, "commit", "--quiet", "-m", message)
    return git(tree, "rev-parse", "HEAD")


def rebase(tree: Path, files: dict[str, str]) -> str:
    """Change files on the branch the pull request targets, and put the pull request on top of that, as a force push."""
    branch = git(tree, "symbolic-ref", "--short", "HEAD")
    git(tree, "checkout", "--quiet", "main")
    push(tree, files, "On main")
    git(tree, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tree, "checkout", "--quiet", branch)
    git(tree, "rebase", "--quiet", "main")
    return git(tree, "rev-parse", "HEAD")


# What a new commit does to the made-up pull request: the limit is higher, and there is a way to forget.
BIGGER = {"libraries/cache.py": CACHE.replace("MOST = 500", "MOST = 1000") + '''

def forget(key):
    """For when a library has changed."""
    _seen.pop(key, None)
'''}


def updated(tree: Path) -> tuple[dict, dict[int, dict]]:
    """What Claude might write to bring the guide up to date with BIGGER: the outline, and the one step that changed."""
    newest = git(tree, "rev-parse", "--short=10", "HEAD")
    first, second = OUTLINE["steps"]
    outline = {
        **copy.deepcopy(OUTLINE), "left_out": [], "changed": "The cache keeps 1,000 libraries, and one can be forgotten.",
        "steps": [
            {"n": 1, "was": 1, "keep": True, "title": first["title"], "why_here": first["why_here"], "tag": ""},
            {**second, "was": 2, "covers": [
                {"path": "libraries/cache.py", "side": "new", "start": 1, "end": 24}, {"path": "tests/test_cache.py", "side": "new", "start": 1, "end": 12},
            ]},
        ],
    }
    step = json.loads(json.dumps(STEPS[2]).replace("SECOND", git(tree, "rev-parse", "--short=10", "HEAD~1")))
    step["changed"] = "The limit went from 500 to 1,000, and `forget` is new."
    step["places"].append({"path": "libraries/cache.py", "side": "new", "start": 22, "end": 24, "note": "Takes one library out."})
    step["whys"][0] = {
        "question": "Why is there a limit?", "answer": "The first version had none, and @me pointed out that it grew forever. @alice raised it to 1,000.",
        "place": 0, "sources": [{"kind": "thread", "ref": "1"}, {"kind": "commit", "ref": newest}],
    }
    return outline, {2: step}


def make_tree(tree: Path) -> Path:
    """The made-up pull request, checked out in `tree`."""
    def write(**files: str) -> None:
        write_files(tree, {name.replace("__", "/").replace("_dot_", "."): text for name, text in files.items()})

    tree.mkdir(parents=True, exist_ok=True)
    git(tree, "init", "--quiet", "--initial-branch=main")
    write(libraries__lookup_dot_py=LOOKUP, libraries__errors_dot_py="class LibraryNotFound(Exception):\n    pass\n", uv_dot_lock="version = 1\n",
          schema_dot_sql=SCHEMA)
    git(tree, "add", ".")
    git(tree, "commit", "--quiet", "-m", "Start")
    git(tree, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tree, "checkout", "--quiet", "-b", "pr-7")
    write(libraries__lookup_dot_py=LOOKUP_AFTER, libraries__cache_dot_py=CACHE_FIRST, uv_dot_lock="version = 2\n", schema_dot_sql=SCHEMA_AFTER)
    git(tree, "add", ".")
    git(tree, "commit", "--quiet", "-m", "feat: add a cache for content libraries")
    write(libraries__cache_dot_py=CACHE, tests__test_cache_dot_py=TESTS)
    git(tree, "add", ".")
    git(tree, "commit", "--quiet", "-m", "fix: keep only the last 500")
    return tree


def as_written(tree: Path) -> tuple[dict, dict[int, dict]]:
    """The outline and steps, with the hash the second commit has in `tree` put in: yours to change."""
    second = git(tree, "rev-parse", "--short=10", "HEAD")
    outline, steps = json.loads(json.dumps([OUTLINE, STEPS]).replace("SECOND", second))
    return outline, {int(number): step for number, step in steps.items()}


def write_guide(folder: Path, outline: dict, steps: dict[int, dict]) -> None:
    """Put a guide where Claude would write it."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "outline.json").write_text(json.dumps(outline))
    for number, step in steps.items():
        (folder / f"step-{number}.json").write_text(json.dumps(step))


def talk() -> dict:
    return copy.deepcopy(TALK)


# What Claude might answer about lines of the second step, in the form it is asked for.
ANSWER = """\
The first look at a library reads the catalog, and the next ones do not. `move_to_end` is what keeps a library in use
from being dropped.

I worked out the last part myself: @me asked only for a limit.

Drawing: {"title": "A library in use", "rows": [{"label": "", "boxes": ["Asked for again", "Moves to the end", "Stays"], "end": "good"}]}
From: thread 1; code libraries/cache.py:12; commit SECOND; code libraries/nowhere.py:3; inference
"""


def answer(tree: Path) -> str:
    return ANSWER.replace("SECOND", git(tree, "rev-parse", "--short=10", "HEAD"))


# What Claude might write when it is asked for an interactive about those lines, and say of it.
INTERACTIVE = """\
<style>
.shelf { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
.shelf span { padding: 6px 12px; border: 1px solid var(--rule); border-radius: 6px; background: var(--surface); }
.shelf .is-new { border-color: var(--iris); background: var(--iris-wash); color: var(--iris); }
</style>
<p>The cache keeps the last <b>4</b> libraries asked for. In the code it is 500.</p>
<div id="ask"></div>
<div class="shelf" id="kept"></div>
<p id="said" aria-live="polite">Pick a library to look it up.</p>
<script>
const MOST = 4, seen = [];
const say = (id) => document.getElementById(id);
for (const key of ["algebra", "biology", "chemistry", "drama", "economics", "french"]) {
  const button = document.createElement("button");
  button.textContent = key;
  button.onclick = () => {
    const at = seen.indexOf(key);
    if (at >= 0) seen.splice(at, 1);
    seen.push(key);
    const gone = seen.length > MOST ? seen.shift() : "";
    say("said").textContent = (at >= 0 ? key + " was there, and moves to the end." : key + " is read from the catalog, and kept.") + (gone ? " " + gone + " is dropped." : "");
    say("kept").replaceChildren(...seen.map((each) => Object.assign(document.createElement("span"), { textContent: each, className: each === key ? "is-new" : "" })));
  };
  say("ask").append(button, " ");
}
</script>
"""
INTERACTIVE_ANSWER = """\
Each library you look up goes to the end of the row. Once there are more than the limit, the first one goes.

Look one up twice, and see that `move_to_end` keeps it.

Interactive: What the cache keeps
From: code libraries/cache.py:12; inference
"""
