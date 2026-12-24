"""Bookmarks: the list itself, and the file it is kept in. How the window shows them is in test_desktop.py."""

import json

import pytest

from review_docket.bookmarks import Bookmark, Bookmarks, is_web_page

LMS, STUDIO = "http://local.openedx.io:8000/dashboard", "http://studio.local.openedx.io:8001/home/"


def some(tmp_path, *named: tuple[str, str], changed=None) -> Bookmarks:
    kept = Bookmarks(tmp_path / "bookmarks.json", changed)
    for name, address in named:
        kept.put(address, name)
    return kept


def names(found) -> list[str]:
    return [each.name for each in found]


def test_bookmarks_are_in_alphabetical_order_whatever_the_case(tmp_path):
    named = [("wiki", "https://w.example/"), ("Studio", STUDIO), ("docs", "https://d.example/"), ("LMS", LMS), ("Docs", "https://a.example/")]
    kept = some(tmp_path, *named)
    assert names(kept) == names(Bookmarks(tmp_path / "bookmarks.json")) == ["Docs", "docs", "LMS", "Studio", "wiki"]
    kept.put(STUDIO, "Authoring")                      # a new name puts it where that name goes
    assert names(kept) == ["Authoring", "Docs", "docs", "LMS", "wiki"]


def test_bookmarks_are_written_down_at_once(tmp_path):
    changes = []
    kept = some(tmp_path, ("LMS", LMS), ("  My   Studio ", STUDIO), changed=lambda: changes.append(True))
    assert list(kept) == [Bookmark("LMS", LMS), Bookmark("My Studio", STUDIO)] and len(kept) == 2 and len(changes) == 2
    assert list(Bookmarks(tmp_path / "bookmarks.json")) == list(kept)
    # The name one has already is no change, and nor is an empty one.
    kept.put(LMS, "Learning")
    kept.put(LMS, "Learning")
    kept.put(LMS, "   ")
    assert names(kept) == ["Learning", "My Studio"] and len(changes) == 3 and kept.at(LMS) == Bookmark("Learning", LMS)
    kept.remove(LMS)
    kept.remove(LMS)
    assert names(Bookmarks(tmp_path / "bookmarks.json")) == ["My Studio"] and len(changes) == 4 and kept.at(LMS) is None
    assert [path.name for path in tmp_path.iterdir()] == ["bookmarks.json"]       # nothing half written is left behind


def test_only_web_pages_are_bookmarked(tmp_path):
    for address in ("", "about:blank", "file:///etc/hosts", "javascript:alert(1)", "https://me:secret@example.com/", "http://[::1", "https:///x"):
        assert not is_web_page(address), address
        assert len(some(tmp_path, ("Name", address))) == 0, address
    assert is_web_page(LMS) and not is_web_page("https://example.com/" + "x" * 8000)


@pytest.mark.parametrize("held", ["", "{", "null", '{"name": "LMS"}', "[1, null, {}]", '[{"name": 3, "address": "https://a.example/"}]'])
def test_a_damaged_file_is_no_bookmarks_and_what_is_whole_in_one_is_kept(tmp_path, held):
    path = tmp_path / "bookmarks.json"
    path.write_text(held)
    assert list(Bookmarks(path)) == []
    path.write_text(json.dumps([{"name": "Bad", "address": "file:///x"}, {"name": "LMS", "address": LMS}, {"name": "Again", "address": LMS}]))
    assert list(Bookmarks(path)) == [Bookmark("LMS", LMS)]


def test_bookmarks_that_cannot_be_written_still_work_and_say_so(tmp_path, capsys):
    (tmp_path / "taken").write_text("a file, where the folder would go")
    kept = Bookmarks(tmp_path / "taken" / "bookmarks.json")
    kept.put(LMS, "LMS")
    assert names(kept) == ["LMS"] and "could not be written" in capsys.readouterr().err


def test_what_is_typed_finds_bookmarks_by_the_start_of_a_word_of_their_name(tmp_path):
    kept = some(tmp_path, ("Test site", "https://a.example/"), ("LMS", LMS), ("Local Studio", "https://b.example/"), ("Studio", STUDIO))
    assert names(kept.matching("st")) == ["Studio", "Local Studio"]           # one that starts with it before one that has it later
    assert names(kept.matching(" LOCAL  s ")) == ["Local Studio"]
    assert names(kept.matching("l")) == ["LMS", "Local Studio"]
    assert kept.matching("") == kept.matching("  ") == kept.matching("udio") == []


def test_a_tab_goes_by_the_bookmark_of_its_page_or_of_its_site(tmp_path):
    wiki = "https://openedx.atlassian.net/wiki"
    kept = some(
        tmp_path, ("LMS", LMS), ("Studio", STUDIO), ("Wiki", wiki), ("Core", f"{wiki}/spaces/COMM"),
        ("Docket", "https://github.com/ormsbee/review-docket"),
    )
    # The only bookmark of a site names all of it: the LMS is the LMS wherever you are in it.
    assert kept.name_for(LMS) == kept.name_for("http://local.openedx.io:8000/courses/a/about?x=1") == "LMS"
    assert kept.name_for("http://studio.local.openedx.io:8001/course/a") == "Studio"
    assert kept.name_for("http://local.openedx.io:18000/") == kept.name_for("https://local.openedx.io:8000/") == ""     # other sites
    # Of several on one site, the nearest that the page is under.
    assert kept.name_for(f"{wiki}/spaces/COMM/pages/1") == "Core" and kept.name_for(f"{wiki}/spaces/COMMON") == "Wiki"
    assert kept.name_for("https://openedx.atlassian.net/jira") == ""
    # GitHub's pages have names that tell one from another: only the page itself goes by its bookmark there.
    assert kept.name_for("https://github.com/ormsbee/review-docket") == "Docket"
    assert kept.name_for("https://github.com/ormsbee/review-docket/issues/1") == ""
    assert kept.name_for("") == kept.name_for("http://[::1") == ""
