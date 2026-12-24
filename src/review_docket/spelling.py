"""Words of your own that the desktop window's spellcheck is to take as right, such as XBlock.

They are kept in words.txt in the data directory, one to a line, for you to edit as well as the window. Qt's web view
has no way to be told a word, but it checks against as many dictionaries as it is given, and a word is right if any of
them has it. So your words are written out as a dictionary too, beside the one that comes with this app, in the form
Chromium reads (see bdic). Both are in one folder, since Qt looks in only one. The folder can be deleted: the window
fills it again each time it opens.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import sys
from pathlib import Path

ENGLISH = "en-US"           # the dictionary that comes with this app, and
OWN = "en-x-own"            # the one made of your words, each by its file's name: a language, as Qt has it
BUNDLED = Path(__file__).parent / "dictionaries"
WORD_LONGEST = 99           # bytes: Hunspell takes nothing longer for a word
HEADING = "# Words of your own for Review Docket's spellcheck, one to a line. It reads them as the window opens.\n"
# How Hunspell is to use your words. It offers one for a misspelling only when a letter or so is all that is wrong, and
# not for a likeness (MAXNGRAMSUGS): they are few, and unlike one another. A curly apostrophe is a straight one. TRY is
# the order to try letters in, as the English dictionary has it.
RULES = ("TRY esianrtolcdugmphbyfvkwzESIANRTOLCDUGMPHBYFVKWZ'", "MAXNGRAMSUGS 0", "ICONV 1", "ICONV \u2019 '")


class OwnWords:
    """The words in the file at `path`. It is read afresh for each question and each change, since you may edit it."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def words(self) -> list[str]:
        return list(dict.fromkeys(word for line in self._lines() if not line.startswith("#") for word in line.split()))

    def add(self, word: str) -> None:
        word = word.strip()
        if a_word(word) and word not in self.words():
            lines = self._lines() or [HEADING]
            if not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            self._write([*lines, f"{word}\n"])

    def remove(self, word: str) -> None:
        kept = []
        for line in self._lines():
            words = line.split()
            if line.startswith("#") or word not in words:
                kept.append(line)
            elif len(words) > 1:
                kept.append(" ".join(each for each in words if each != word) + "\n")
        self._write(kept)

    def _lines(self) -> list[str]:
        try:
            return self.path.read_text(encoding="utf-8").splitlines(keepends=True)
        except (OSError, ValueError):
            return []

    def _write(self, lines: list[str]) -> None:
        try:
            _put(self.path, "".join(lines).encode("utf-8"))
        except OSError as problem:
            # Into the journal, for a window opened from the desktop.
            print(f"Your words could not be written to {self.path}: {problem}", file=sys.stderr, flush=True)


def a_word(text: str) -> bool:
    """Say whether this is one word, of a length that can be in a dictionary."""
    return text.split() == [text] and not text.startswith("#") and len(text.encode("utf-8", "replace")) <= WORD_LONGEST


def fill(folder: Path, words: list[str]) -> list[str]:
    """Put the dictionaries in the folder Qt is to look in, and say which are there, by name: English, and your words."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BUNDLED / f"{ENGLISH}.bdic", folder / f"{ENGLISH}.bdic")
        _put(folder / f"{OWN}.bdic", bdic(words))
        return [ENGLISH, OWN]
    except OSError as problem:
        print(f"The dictionaries for spellcheck could not be written to {folder}: {problem}", file=sys.stderr, flush=True)
        return [name for name in (ENGLISH, OWN) if (folder / f"{name}.bdic").is_file()]


def bdic(words: list[str]) -> bytes:
    """A dictionary of these words, in the form Chromium reads: see bdict.h in its third_party/hunspell/google.

    Each word is also right with 's after it. As with any dictionary's, one with no capitals is right with its first
    letter a capital, or all of them. The form is a header; then Hunspell's rules, which here are few; and then the
    words, as a tree that parts at each letter where they differ. Every number in it is little-endian, and every place
    it names is counted from the start of the file.
    """
    every = {word for each in words if a_word(each) for word in (each, f"{each}'s")}
    spelled = sorted(encoded for word in every if len(encoded := word.encode("utf-8", "replace")) <= WORD_LONGEST and b"\0" not in encoded)
    start = 32                                             # the length of the header: where the rules begin
    first = start + 16                                     # after the places of the four parts of the rules
    # No groups of endings, no endings, and no replacements: each is ended by what would end a longer one.
    parts = [b"\0\0\0\0", b"\0\0", b"\0\0", b"".join(rule.encode() + b"\0" for rule in RULES) + b"\0"]
    places = [first + sum(map(len, parts[:at])) for at in range(len(parts))]
    rules = struct.pack("<4I", *places) + b"".join(parts)
    tree = bytearray()
    base = start + len(rules)

    def leaf(rest: bytes) -> int:
        """The end of one word: the letters it has left, once no other word shares them."""
        at = base + len(tree)
        tree.extend(b"\x40\x00" + rest + b"\0")
        return at

    def branch(some: list[bytes], depth: int) -> int:
        """Where these words, alike for their first `depth` bytes, go from there. Returns its place in the file."""
        if len(some) == 1:
            return leaf(some[0][depth:])
        at = len(tree)
        ends = len(some[0]) == depth                       # one of them is over here: sorted, it is the first
        going_on = some[1:] if ends else some
        low, high = going_on[0][depth], going_on[-1][depth]
        # A table of places by the next byte, from the lowest there is to the highest, 0 for none; and before it, if a word
        # is over here, the place of its end.
        tree.extend(bytes([0xC3 if ends else 0xC2, low, high - low + 1]) + bytes(4 * (ends + high - low + 1)))
        if ends:
            struct.pack_into("<I", tree, at + 3, leaf(b""))
        for byte in range(low, high + 1):
            under = [word for word in going_on if word[depth] == byte]
            if under:
                struct.pack_into("<I", tree, at + 3 + 4 * (ends + byte - low), branch(under, depth + 1))
        return base + at

    if spelled:
        branch(spelled, 0)
    else:
        leaf(b"\x01")                                      # no words: one that nobody can type
    body = rules + bytes(tree)
    return struct.pack("<4sHHII", b"BDic", 2, 0, start, base) + hashlib.md5(body, usedforsecurity=False).digest() + body


def _put(path: Path, held: bytes) -> None:
    """Write a file whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(held)
    os.replace(temporary, path)
