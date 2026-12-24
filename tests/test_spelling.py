"""Words of your own for spellcheck: the file they are in, and the dictionary made of them. That Chromium reads it, and the
right-click menu that adds to it, is in test_desktop.py."""

import hashlib
import struct

from review_docket import spelling
from review_docket.spelling import OwnWords, a_word, bdic, fill


def test_words_are_kept_one_to_a_line_in_a_file_you_can_edit(tmp_path):
    own = OwnWords(tmp_path / "deep" / "words.txt")
    assert own.words() == []
    own.add(" XBlock ")
    own.add("openedx")
    own.add("XBlock")
    assert own.words() == ["XBlock", "openedx"]
    assert own.path.read_text().splitlines()[1:] == ["XBlock", "openedx"] and own.path.read_text().startswith("# ")
    # What you write there yourself is taken as it is, and left as it is around what the window changes.
    own.path.write_text("# mine\nOpen edX\n\nXBlock\ncapa")
    assert own.words() == ["Open", "edX", "XBlock", "capa"]
    own.add("LTI")
    own.remove("Open")
    own.remove("XBlock")
    own.remove("never there")
    assert own.path.read_text() == "# mine\nedX\n\ncapa\nLTI\n" and own.words() == ["edX", "capa", "LTI"]
    assert [path.name for path in own.path.parent.iterdir()] == ["words.txt"]


def test_only_a_word_is_added(tmp_path, capsys):
    own = OwnWords(tmp_path / "words.txt")
    for text in ("", "  ", "two words", "# note", "x" * 100):
        own.add(text)
        assert not a_word(text)
    assert not own.path.exists() and a_word("x" * 99) and a_word("naïveté")
    (tmp_path / "taken").write_text("a file, where the folder would go")
    OwnWords(tmp_path / "taken" / "words.txt").add("XBlock")
    assert "could not be written" in capsys.readouterr().err


def in_it(held: bytes, word: str) -> bool:
    """Look a word up in a dictionary as Chromium does, for the two kinds of place that bdic writes."""
    _name, _major, _minor, _rules, at = struct.unpack_from("<4sHHII", held)
    spelled, depth = word.encode(), 0
    while True:
        kind = held[at]
        if kind == 0x40:
            return held[at + 2 : held.index(b"\0", at + 2)] == spelled[depth:]
        assert kind in (0xC2, 0xC3)
        ends, low, many = kind & 1, held[at + 1], held[at + 2]
        if depth == len(spelled):
            if not ends:
                return False
            at = struct.unpack_from("<I", held, at + 3)[0]
            continue
        if not low <= spelled[depth] < low + many:
            return False
        at = struct.unpack_from("<I", held, at + 3 + 4 * (ends + spelled[depth] - low))[0]
        if at == 0:
            return False
        depth += 1


def test_the_dictionary_has_each_word_and_its_possessive_and_no_other():
    words = ["XBlock", "XBlocks", "X", "openedx", "naïveté", "Studio", "日本"]
    held = bdic(words)
    for word in words:
        assert in_it(held, word) and in_it(held, f"{word}'s"), word
    for word in ("XBloc", "XBlockss", "Y", "", "open", "openedxx", "xblock", "日", "\x01"):
        assert not in_it(held, word), word
    # The header says what it is, and has the MD5 of all that follows it, without which Chromium takes none of it.
    assert held[:8] == b"BDic\x02\0\0\0" and held[16:32] == hashlib.md5(held[32:]).digest()
    assert bdic(["b", "a", "a"]) == bdic(["a", "b"]) and in_it(bdic(["only"]), "only")
    assert not in_it(bdic([]), "") and len(bdic([])) < 300
    assert bdic(["two words", "x" * 100]) == bdic([])


def test_the_folder_has_both_dictionaries_and_says_if_it_cannot(tmp_path, capsys):
    assert fill(tmp_path / "a" / "b", ["XBlock"]) == ["en-US", "en-x-own"]
    assert (tmp_path / "a" / "b" / "en-US.bdic").read_bytes() == (spelling.BUNDLED / "en-US.bdic").read_bytes()
    assert in_it((tmp_path / "a" / "b" / "en-x-own.bdic").read_bytes(), "XBlock")
    fill(tmp_path / "a" / "b", [])
    assert not in_it((tmp_path / "a" / "b" / "en-x-own.bdic").read_bytes(), "XBlock")
    (tmp_path / "taken").write_text("a file, where the folder would go")
    assert fill(tmp_path / "taken", []) == [] and "could not be written" in capsys.readouterr().err
