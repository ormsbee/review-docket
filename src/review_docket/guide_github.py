"""Where GitHub has the lines that a guide shows (see guide.py): for a link to them, and for a review comment on them.

A guide can show any code, as it was at one commit. GitHub shows a pull request as it is now, and of its files only the lines
that changed and a few around them. It takes a review comment on those lines alone, or on a file of the pull request as a
whole. So before a link or a comment is made, the lines are looked for in the pull request's diff as GitHub has it.

A comment never goes on other lines than the ones you were looking at. The lines a comment is on are named by their numbers,
and what numbers they have goes by the commit. So the lines are found again at the commit GitHub has the pull request at, and
they have to say there what they say in the guide, with nothing new between them. If you have a pending review, it was begun at
some commit, too, which may be an older one, and GitHub does not say which of the two it goes by. Then they have to have the
same numbers at both. Where any of that is not so, the comment goes on the file, with a link in it to the lines.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import guide
from .checkout import CheckoutError
from .guide import Change, FileChange, Files, numbers_said
from .guide_since import Since, Versions

# Why a comment goes on a file and not on lines of it, or on neither, for the page to say. See comment_says in web.py.
OUTSIDE, CHANGED, REVIEW, AWAY, UNCHANGED = "outside", "changed", "review", "away", "unchanged"


@dataclass(frozen=True)
class Spot:
    """Where a review comment can go: some lines of a file, or, where `why` says why not, the file as a whole. With no
    path, it can go nowhere."""

    path: str
    line: int | None = None
    side: str = "RIGHT"
    start_line: int | None = None
    start_side: str | None = None
    why: str = ""

    @property
    def lines(self) -> str:
        """'line 12', 'lines 12 to 15', 'removed lines 12 to 15', or 'removed line 12 to line 15'."""
        if self.line is None:
            return ""
        removed = [side == "LEFT" for side in (self.start_side or self.side, self.side)]
        if self.start_line is None:
            return f"{'removed ' if removed[1] else ''}line {self.line}"
        if removed[0] != removed[1]:                       # by its old number at one end, and its new one at the other
            return " to ".join(f"{'removed ' if gone else ''}line {line}" for gone, line in zip(removed, (self.start_line, self.line), strict=True))
        return f"{'removed ' if removed[1] else ''}lines {self.start_line} to {self.line}"

    def on_github(self, repo: str, number: int) -> str | None:
        """Where GitHub shows it among the pull request's changed files."""
        file = guide.changed_on_github(repo, number, self.path)
        if file is None or self.line is None:
            return file
        ends = [(self.start_side, self.start_line)] if self.start_line is not None else []
        return file + "-".join(f"{side[0]}{line}" for side, line in (*ends, (self.side, self.line)))


@lru_cache(maxsize=4)
def diff_at(tree: str, base: str, head: str) -> dict[str, FileChange]:
    """What a pull request changes between two commits, which is always the same."""
    return guide.diff_of(Path(tree), base, head)


def _hunks(file: FileChange) -> list[list[tuple]]:
    hunks: list[list[tuple]] = []
    for row in file.rows:
        if row[0] == "@":
            hunks.append([])
        else:
            hunks[-1].append(row)
    return hunks


# ------------------------------------------------------------ for a comment


def find(files: Files, path: str, rows: list, *, base: str, head: str) -> Spot:
    """Where a comment on some lines of a guide can go, with the pull request at the commit `head`. `rows` are the lines as the
    guide shows them, and `base` is where the pull request leaves the branch it targets."""
    tree, was = files.tree, diff_at(str(files.tree), files.base, files.head)
    now = was if head == files.head else diff_at(str(tree), base, head)
    lines = [(path, "new", row[2]) if row[2] is not None else (path, "old", row[1]) for row in rows]
    if now is not was:
        versions = Versions(tree, Change(files.base, files.head, was), Change(base, head, now), [path])
        there = [versions.now(line) for line in lines]
        path = versions.name(path)
        # A blank line that has gone makes no difference.
        if any(at is None and row[3].strip() for at, row in zip(there, rows, strict=True)) or not any(there):
            return Spot(path, why=CHANGED) if path in now else Spot("", why=UNCHANGED)
        lines = [at for at in there if at is not None]
    if path not in now or not now[path].rows:
        return Spot("", why=UNCHANGED)
    for hunk in _hunks(now[path]):
        ends = [_index(hunk, line) for line in (lines[0], lines[-1])]
        if None in ends:
            continue
        first, last = ends
        if first > last or not _same(rows, hunk[first: last + 1]):
            return Spot(path, why=CHANGED)
        (side, line), (start_side, start) = _numbered(hunk[last]), _numbered(hunk[first])
        return Spot(path, line, side) if first == last else Spot(path, line, side, start, start_side)
    return Spot(path, why=OUTSIDE)


def _index(hunk: list[tuple], line: tuple) -> int | None:
    side = 1 if line[1] == "old" else 2
    return next((index for index, row in enumerate(hunk) if row[side] == line[2]), None)


def _numbered(row: tuple) -> tuple[str, int]:
    """A line as GitHub names it in a diff: by its old number if the pull request removes it, and otherwise by its new one."""
    return ("LEFT", row[1]) if row[0] == "-" else ("RIGHT", row[2])


def _same(rows: list, found: list[tuple]) -> bool:
    """Whether a part of the diff says what the guide showed. An excerpt that was not all in the diff leaves out the lines
    that were removed among its own."""
    def told(rows: Iterable, removed: bool) -> list[str]:
        return [row[3] for row in rows if (row[0] == "-") == removed and row[3].strip()]

    return told(rows, False) == told(found, False) and (told(rows, True) == told(found, True) or not told(rows, True))


def agreed(spots: list[Spot]) -> Spot:
    """Where a comment can go when it is not known which of several commits its lines are counted by: on them only if they
    have the same numbers at every one. The first is at the pull request's newest commit."""
    first = spots[0]
    if first.line is None or all(spot == first for spot in spots):
        return first
    return Spot(first.path, why=REVIEW)


# --------------------------------------------------------------- for a link


class Places:
    """Where GitHub shows the places of a guide: among the pull request's changed files where it does, and otherwise in the
    file at the guide's commit. With no clone that has the commit, there is no telling which lines are in the diff."""

    def __init__(self, kept: dict, repo: str, number: int, files: Files | None, since: Since | None = None) -> None:
        self.kept, self.repo, self.number, self.files, self.since = kept, repo, number, files, since
        self.touched = guide.changed_files(kept)
        try:
            self.diff = since.now.files if since is not None else diff_at(str(files.tree), files.base, files.head) if files is not None else None
        except CheckoutError:
            self.diff = None                               # the clone does not have all that it takes

    def __call__(self, place: dict) -> dict | None:
        path, now = str(place["path"]), place
        if self.since is not None:
            now = self.since.place(place)                  # with the numbers its lines have in the newest commits
            path = self.since.versions.name(path)
        if self.diff is None:
            return guide.in_the_diff(self.repo, self.number, place) if path in self.touched else self._in_the_file(place)
        if path not in self.diff or not self.diff[path].rows:
            return self._in_the_file(place)
        part = shown_part(self.diff[path], now) if now is not None else None
        if part is not None:
            return guide.in_the_diff(self.repo, self.number, {**now, **part})
        href = guide.changed_on_github(self.repo, self.number, path)
        why = "New commits have changed these lines" if now is None else "These lines are not in the part of it that GitHub shows"
        return href and {"href": href, "says": f"Show this file on GitHub. {why}.", "on_pr": True}

    def _in_the_file(self, place: dict) -> dict | None:
        old = place["side"] == "old"
        commit = str(self.kept["base"] if old else self.kept["head"])
        name = self.files.before(place["path"]) if old and self.files is not None else str(place["path"])
        href = guide.file_on_github(self.repo, commit, name, place["start"], place["end"])
        said = numbers_said(place)
        return href and {"href": href, "says": f"Show line{'s' if '-' in said else ''} {said.replace('-', ' to ')} in the whole file on GitHub. The pull request does not change it.", "on_pr": False}


def shown_part(file: FileChange, place: dict) -> dict | None:
    """The part of a place that the diff has on show, all in one stretch of it. None if it has none."""
    side = 1 if place["side"] == "old" else 2
    for hunk in _hunks(file):
        lines = [row[side] for row in hunk if row[side] and place["start"] <= row[side] <= place["end"]]
        if lines:
            return {"start": lines[0], "end": lines[-1]}
    return None
