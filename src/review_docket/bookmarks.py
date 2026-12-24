"""Your bookmarks: pages you go back to often from the desktop window, such as a local LMS and Studio, each by a name you give it.

They are one short list, the same for every pull request and every browser panel, in alphabetical order. A
page is bookmarked once, by its address. The list is kept in bookmarks.json in the data directory, on this machine
only, and written the moment it changes.

Everything here is about the list itself. How it is shown, and how a page is added to it, is the window's: see
Browser in desktop.py.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

NAME_LONGEST = 100          # characters: the most a bookmark's name may have, as a tab's name
ADDRESS_LONGEST = 8000      # characters: the longest address the window opens again


@dataclass(frozen=True)
class Bookmark:
    name: str
    address: str


def is_web_page(address: str) -> bool:
    """Say whether `address` is one the window may keep, to open again later: a web page's, with no name and password in it."""
    try:
        there = urlparse(address)
        return (
            0 < len(address) <= ADDRESS_LONGEST and there.scheme in ("http", "https") and bool(there.hostname)
            and not (there.username or there.password)
        )
    except ValueError:              # such as a bracket left open where an IPv6 address goes
        return False


def tidy(name: str) -> str:
    """A name as it is kept: its words with one space between them, and no longer than a name may be."""
    return " ".join(name.split())[:NAME_LONGEST].rstrip()


class Bookmarks:
    """The list, in alphabetical order whatever the case of a name, and the file it is kept in. `changed` is called after
    each change to it."""

    def __init__(self, path: Path, changed: Callable[[], None] | None = None) -> None:
        self.path = path
        self._changed = changed
        self._kept: dict[str, str] = _read(path)         # each one's name by its address

    def __iter__(self) -> Iterator[Bookmark]:
        return iter(sorted((Bookmark(name, address) for address, name in self._kept.items()), key=_in_order))

    def __len__(self) -> int:
        return len(self._kept)

    def at(self, address: str) -> Bookmark | None:
        """The bookmark of just this page, if it has one."""
        return Bookmark(self._kept[address], address) if address in self._kept else None

    def put(self, address: str, name: str) -> None:
        """Bookmark a page by this name; or give one that is bookmarked already this name in place of its own.

        A name with nothing in it changes nothing, and nor does an address that is no web page's.
        """
        name = tidy(name)
        if name and is_web_page(address) and self._kept.get(address) != name:
            self._kept[address] = name
            self._save()

    def remove(self, address: str) -> None:
        if self._kept.pop(address, None) is not None:
            self._save()

    def matching(self, typed: str) -> list[Bookmark]:
        """The bookmarks that what is typed in an address may mean, by name: those whose name starts with it, then those
        with a later word that does, each in alphabetical order. Case does not count. None for nothing typed."""
        typed = " ".join(typed.lower().split())
        if not typed:
            return []
        named = [each for each in self if each.name.lower().startswith(typed)]
        within = [each for each in self if each not in named and f" {typed}" in each.name.lower()]
        return named + within

    def name_for(self, address: str) -> str:
        """What a tab on this page is called for its bookmark, or "" for a page none of them names.

        A page's own bookmark names it. So does the bookmark of another page of the same site: an LMS goes by the
        name you gave it wherever you are in it. Of several there, it is the one whose page this one is under, the
        nearest if there is more than one; with none, the page has no name from them, as nothing says which it
        belongs to. GitHub's pages have names of their own that tell one from another (see tab_name in desktop.py), so
        there only the page itself counts.
        """
        own = self.at(address)
        if own is not None:
            return own.name
        site = _site(address)
        if site is None or site[1] in ("github.com", "www.github.com"):
            return ""
        there = [each for each in self if _site(each.address) == site]
        if len(there) == 1:
            return there[0].name
        path = urlparse(address).path
        over = [each for each in there if _is_under(path, urlparse(each.address).path)]
        return max(over, key=lambda each: len(urlparse(each.address).path)).name if over else ""

    def _save(self) -> None:
        """Write the list down, whole or not at all, and say that it has changed."""
        written = [{"name": each.name, "address": each.address} for each in self]
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(written, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError as problem:
            # They work until the window closes all the same. Into the journal, for a window opened from the desktop.
            print(f"Your bookmarks could not be written to {self.path}: {problem}", file=sys.stderr, flush=True)
        if self._changed is not None:
            self._changed()


def _in_order(bookmark: Bookmark) -> tuple[str, str, str]:
    """What puts bookmarks in alphabetical order: the name in one case, and then what tells apart two that have the same."""
    return bookmark.name.casefold(), bookmark.name, bookmark.address


def _read(path: Path) -> dict[str, str]:
    """The bookmarks an earlier run wrote down. Only whole ones are taken: a name, and the address of a web page."""
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    kept: dict[str, str] = {}
    for each in held if isinstance(held, list) else ():
        name, address = (each.get("name"), each.get("address")) if isinstance(each, dict) else (None, None)
        if isinstance(name, str) and tidy(name) and isinstance(address, str) and is_web_page(address):
            kept.setdefault(address, tidy(name))
    return kept


def _site(address: str) -> tuple[str, str, int | None] | None:
    """The site a page is of: its scheme, host, and port."""
    try:
        there = urlparse(address)
        return (there.scheme, (there.hostname or "").lower(), there.port)
    except ValueError:
        return None


def _is_under(path: str, over: str) -> bool:
    """Say whether a page at `path` is the one at `over`, or somewhere below it on its site."""
    over = over.rstrip("/")
    return path == over or path.startswith(over + "/")
