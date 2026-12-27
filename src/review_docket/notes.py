"""Your own notes on a pull request: what you write in its Notes tab, kept as a Markdown file.

Each pull request has one file, pr-<number>-my-notes.md, in the folder that Claude's notes and drafts for the
same pull request go in: <notes folder>/<repository name>/. You can open it in your own editor, and a session
started there can read it. The notes folder goes by whether the pull request is sensitive, as Claude's do:
notes_dir for most, and for sensitive ones a folder that never leaves this machine. With no notes_dir set,
every pull request's notes stay in that local folder, and setting it later leaves them there.

The Notes tab saves as you type, and the file can change under it: in your editor, from another machine your
notes folder is shared with, or by Claude. So each save names the version of the file it was written over,
and is refused if the file has changed since. Nothing is written over unseen.

The app adds to the notes itself when you ask it to, as with an answer from a pull request's guide: always at the end, with
nothing before it touched. You may be typing in the Notes tab at that moment. So a save from a page that has not seen the
addition yet is not refused for it. It is saved with the addition after it, and the page is told what that was.

Notes left empty are no file at all.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from .config import Config

SUFFIX = "-my-notes.md"
MOST = 1_000_000            # characters: the longest notes a save may hold
MOST_ADDED = 200            # how many additions to one file are remembered, for the pages that have not seen them
_SAFE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
# Read, compare and write as one step, so that two saves of the same notes cannot both pass the check.
_lock = threading.Lock()


@dataclass
class _Trail:
    """How a file came to hold what it does, for as long as this app alone has written it."""

    writer: str = ""                    # the page that last saved it, and the number of that save: see write_notes
    sequence: int = 0
    versions: list[str] = field(default_factory=list)            # what that save made of it, and then what each addition did
    added: list[tuple[int, str]] = field(default_factory=list)   # the additions, by number: a later one has a higher number


_trails: dict[Path, _Trail] = {}        # kept only while the app runs


@dataclass(frozen=True)
class Notes:
    text: str
    version: str             # names what the file holds; "" for no file
    path: Path
    added: int = 0           # the number of the latest addition the app made to it, if it has made any while it ran
    more: tuple[tuple[int, str], ...] = ()       # from a save: the additions its page has not seen, each with its number


class NotesChanged(Exception):
    """The file changed after the save's page last read it. `current` is what it holds now."""

    def __init__(self, current: Notes) -> None:
        super().__init__("These notes have changed since they were loaded.")
        self.current = current


def notes_folder(config: Config, *, sensitive: bool) -> Path:
    """The folder that holds pull requests' notes, one folder in it for each repository.

    It is the folder Claude's review notes go in. With no notes_dir set, it is the one that holds sensitive
    pull requests' review notes, which never leaves this machine.
    """
    return config.notes_dir_for(sensitive=sensitive) or config.sessions.sensitive_notes_dir or config.data_dir / "notes"


def notes_path(config: Config, repo: str, number: int, *, sensitive: bool, suffix: str = SUFFIX) -> Path:
    """Where a pull request's notes are kept: beside Claude's notes and drafts for it. Something else of its that is
    kept there, such as its guide (see guide.py), has a `suffix` of its own."""
    owner, _, name = repo.partition("/")
    if not (_SAFE_NAME.fullmatch(owner) and _SAFE_NAME.fullmatch(name)) or int(number) < 1:
        raise ValueError(f"Not a pull request reference: {repo}#{number}")
    return notes_folder(config, sensitive=sensitive) / name / f"pr-{int(number)}{suffix}"


def notes_file(config: Config, repo: str, number: int, *, sensitive: bool) -> Path:
    """Where a pull request's notes are, or will be once written, as a review is told: see _settled."""
    with _lock:
        return _settled(config, repo, number, sensitive)


def beside_notes(config: Config, repo: str, number: int, *, sensitive: bool, suffix: str) -> Path:
    """Where something else of a pull request's is kept, under the same rules as its notes: see _settled."""
    with _lock:
        return _settled(config, repo, number, sensitive, suffix)


def read_notes(config: Config, repo: str, number: int, *, sensitive: bool) -> Notes:
    """A pull request's notes as the file has them now. No file is empty notes."""
    with _lock:
        return _read(_settled(config, repo, number, sensitive))


def write_notes(
    config: Config, repo: str, number: int, *, sensitive: bool, text: str, base: str, writer: str = "", sequence: int = 0, taken: int = 0,
) -> Notes:
    """Save a pull request's notes over the version named `base`, and say what the file holds now.

    Raises NotesChanged if the file holds something else by now, unless what it holds is what `writer`, the
    page saving, wrote there last: a save sent before that one's answer came back names the version before
    it, and nobody else has changed the file since. A page numbers its saves in `sequence`; one that arrives
    after a later one from the same page is too late, and writes nothing. Empty notes take the file away.

    What add_to_notes put there since is no such change. `taken` is the number of the latest addition that `text` was
    written with, and those after it are saved after the text: the page finds them in what this returns.
    """
    if len(text) > MOST:
        raise ValueError("These notes are too long to save.")
    with _lock:
        path = _settled(config, repo, number, sensitive)
        current = _read(path)
        trail = _trails.get(path) or _Trail()
        ours = bool(writer) and trail.writer == writer
        alone = trail.versions[-1:] == [current.version]          # nobody but this app has written it since
        more = tuple((at, said) for at, said in trail.added if at > taken) if alone else ()
        if ours and sequence <= trail.sequence:
            return replace(current, more=more)
        if current.version != base and not (alone and (ours or base in trail.versions)):
            raise NotesChanged(current)
        for _, said in more:
            text = joined(text, said)
        saved = _write(path, text)
        _trails[path] = _Trail(writer, sequence, [saved.version], trail.added if alone else [])
        return replace(saved, more=more)


def add_to_notes(config: Config, repo: str, number: int, *, sensitive: bool, said: str) -> bool:
    """Put something at the end of a pull request's notes, and say whether that was needed: not if they have it already,
    word for word."""
    with _lock:
        path = _settled(config, repo, number, sensitive)
        current = _read(path)
        if said in current.text:
            return False
        text = joined(current.text, said)
        if len(text) > MOST:
            raise ValueError("Your notes on this pull request are too long to add to.")
        trail = _trails.get(path)
        if trail is None or trail.versions[-1:] != [current.version]:
            trail = _Trail(versions=[current.version])
        saved = _write(path, text)
        # By the clock, so that a page still open from before the app was restarted does not take a new one for one it has.
        at = max(time.time_ns() // 1_000_000, trail.added[-1][0] + 1 if trail.added else 0)
        _trails[path] = _Trail(trail.writer, trail.sequence, [*trail.versions, saved.version], [*trail.added, (at, said)][-MOST_ADDED:])
        return True


def joined(text: str, said: str) -> str:
    """Notes with something put at the end, a blank line before it. What was there stays as it was, to the letter: you may
    be typing in it. notes.js does the same."""
    ends = len(text) - len(text.rstrip("\n"))
    gap = "\n" * max(0, 2 - ends) if text else ""
    return f"{text}{gap}{said}\n"


def _settled(config: Config, repo: str, number: int, sensitive: bool, suffix: str = SUFFIX) -> Path:
    """Where a pull request's notes are, allowing for its sensitivity having changed since they were written.

    A repository can go private or public. The notes of a pull request that has become sensitive move to the
    folder that stays on this machine. Those written while a pull request was sensitive stay there when it stops
    being so: the app never moves them anywhere that is shared. Nothing moves over notes already in place.
    """
    path = notes_path(config, repo, number, sensitive=sensitive, suffix=suffix)
    other = notes_path(config, repo, number, sensitive=not sensitive, suffix=suffix)
    if other == path or path.exists() or not other.exists():
        return path
    if not sensitive:
        return other
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(other, path)
    return path


def _read(path: Path) -> Notes:
    trail = _trails.get(path)
    added = trail.added[-1][0] if trail and trail.added else 0
    try:
        held = path.read_bytes()
    except FileNotFoundError:
        return Notes("", "", path, added)
    return Notes(held.decode("utf-8", errors="replace"), _version(held), path, added)


def _write(path: Path, text: str) -> Notes:
    if text.strip():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_bytes(text.encode("utf-8"))
        os.replace(temporary, path)
    else:
        path.unlink(missing_ok=True)
    return _read(path)


def _version(held: bytes) -> str:
    return hashlib.sha256(held).hexdigest()[:20]
