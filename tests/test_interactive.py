"""An interactive: a page that Claude wrote, which this app shows in a frame and otherwise has nothing to do with."""

import os
import time
from pathlib import Path

import pytest

from review_docket import interactive
from review_docket.interactive import Unusable

ABOUT = {"n": 2, "title": "What the cache keeps", "path": "libraries/cache.py", "words": "lines 11 to 12", "rows": [["+", None, 11, "if key in _seen:"]]}
NAME = "0123456789ab"


def test_claude_is_told_what_it_is_to_show_and_what_it_can_use():
    said = interactive.ask_prompt(ABOUT, "Show {what} goes", file=f"interactive/{NAME}.html")
    assert 'step 2, "What the cache keeps"' in said and "libraries/cache.py, lines 11 to 12" in said and "   11 + if key in _seen:" in said
    assert "Show {what} goes" in said and f"Write it to interactive/{NAME}.html, and write nothing else." in said
    assert "It can load nothing and reach nothing" in said and "You have run nothing" in said and '"Interactive: "' in said
    assert "the step as a whole" in interactive.ask_prompt({**ABOUT, "path": "", "words": "", "rows": []}, "Show it", file="x")


def test_every_color_claude_is_told_of_is_there():
    style = (interactive.HERE / "static" / "interactive.css").read_text()
    for name in ("ink", "ink-2", "ink-3", "surface", "rule", "iris", "green", "amber", "red", "iris-wash", "green-wash", "amber-wash", "red-wash", "mono"):
        assert f"--{name}" in interactive.RULES and f"--{name}:" in style


def test_a_change_says_if_the_code_has_changed_as_well():
    plain = interactive.change_prompt("A title", "Start with two", file="x.html")
    assert '"A title"' in plain and "\nStart with two\n" in plain and "has changed since you wrote it" not in plain
    assert "has changed since you wrote it" in interactive.change_prompt("A title", "Start with two", file="x.html", behind=True)
    assert "has changed since you wrote it" not in interactive.change_prompt("A title", interactive.AS_IT_IS_NOW, file="x.html", behind=True)


def test_real_numbers_are_asked_for_by_what_to_run_and_where_to_write(tmp_path):
    said = interactive.measure_prompt("A title", "Show it", ref="acme/widgets#7", folder=tmp_path, name=NAME, checkout=Path("/tree"), using="Use docker.\n")
    assert f"Write the new one to {tmp_path}/interactive/{NAME}.measured.html" in said and f"is in {tmp_path}/interactive/{NAME}.html" in said
    assert "is in /tree. Change nothing in it." in said and "\nUse docker.\n" in said and "say what you ran, on what example" in said


def test_what_claude_wrote_has_to_be_a_page(tmp_path):
    path = interactive.written(tmp_path, NAME)
    for write, why in (
        (lambda: None, "wrote no interactive"), (lambda: path.write_text("Nothing to see"), "is not a page"),
        (lambda: path.write_bytes(b"<p>\xff\xfe"), "could not be read"), (lambda: path.write_text("<p>" + "x" * interactive.MOST_BYTES), "too large"),
    ):
        path.parent.mkdir(exist_ok=True)
        write()
        with pytest.raises(Unusable, match=why):
            interactive.read(path)
    (tmp_path / "secret.html").write_text("<p>yours</p>")
    path.unlink()
    path.symlink_to(tmp_path / "secret.html")
    with pytest.raises(Unusable, match="wrote no interactive"):
        interactive.read(path)


def test_it_is_kept_by_the_question_that_asked_for_it(tmp_path):
    path = interactive.kept_at(tmp_path, NAME)
    interactive.put(path, "<p>One</p>")
    assert interactive.read(path) == "<p>One</p>" and [each.name for each in path.parent.iterdir()] == [f"{NAME}.html"]
    for name in ("../../secret", "0123456789AB", "", "x"):
        with pytest.raises(Unusable):
            interactive.kept_at(tmp_path, name)
        interactive.drop(tmp_path, name)
    interactive.drop(tmp_path, NAME)
    interactive.drop(tmp_path, NAME)
    assert not path.exists()


def test_one_with_real_numbers_is_taken_once_it_has_been_left_alone(tmp_path):
    path = interactive.written(tmp_path, NAME, measured=True)
    assert list(interactive.newly_measured(tmp_path)) == []
    interactive.put(path, "<p>Real</p>")
    interactive.put(path.with_name("other.measured.html"), "<p>Not one of ours</p>")
    assert list(interactive.newly_measured(tmp_path)) == []           # it may still be being written
    for each in path.parent.iterdir():
        os.utime(each, (time.time() - 5,) * 2)
    assert list(interactive.newly_measured(tmp_path)) == [(NAME, path)]


def test_its_page_can_run_script_and_do_nothing_else():
    said = dict(part.strip().split(" ", 1) for part in interactive.HEADERS["Content-Security-Policy"].split(";"))
    assert said["sandbox"] == "allow-scripts" and said["default-src"] == said["base-uri"] == said["form-action"] == "'none'"
    assert said["script-src"] == said["style-src"] == "'unsafe-inline'" and said["img-src"] == "data:" and "connect-src" not in said
    page = interactive.page("<b>Title</b>", "<p>What Claude wrote</p>")
    assert "<title>&lt;b&gt;Title&lt;/b&gt;</title>" in page and "<body>\n<p>What Claude wrote</p>\n</body>" in page
    linked = interactive.page("x", '<LINK rel="preconnect" href="https://a.example"><p>Said</p><meta http-equiv="refresh" content="0"><div>&lt;link&gt;</div>')
    assert linked.count("a.example") == 0 and "refresh" not in linked and "<p>Said</p><div>&lt;link&gt;</div>" in linked
    assert page.index("--iris-wash") < page.index('addEventListener("error"') < page.index("What Claude wrote")      # it hears what goes wrong
