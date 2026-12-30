"""The guide's own page, in a browser: finding in it, and going to a file or a function from the list of its steps.

What the server sends is tested in test_web_guide.py. This is what guide.js does with it, over the demo's guide.
"""

import json
import sys

import pytest

from review_docket import cli, guide
from review_docket.config import parse_config

from . import demo_server
from .test_desktop import a_window, free_port, has_keyboard, needs_qt, on_a_mac, qt, wait_for  # noqa: F401

pytestmark = needs_qt

SAYS = """(() => {
  const box = document.getElementById("guide-find"), marked = (name) => [...(CSS.highlights.get(name) ?? [])];
  const now = marked("guide-found-now")[0], place = now?.getBoundingClientRect(), over = box.getBoundingClientRect();
  return JSON.stringify({
    step: Number(location.hash.slice(4)),
    count: box.hidden ? null : box.querySelector("output").textContent,
    now: now ? now.startContainer.parentElement.closest("p, h1, h2, h3, td, li, b, a, .guide-path, .guide-why-here, .guide-sources > span, [data-said]")?.textContent.trim() : null,
    inSight: place ? place.height > 0 && place.top >= document.querySelector(".guide-bar").getBoundingClientRect().bottom && place.bottom <= innerHeight
      && !(place.bottom > over.top && place.top < over.bottom && place.right > over.left) : null,
    marked: marked("guide-found").length,
    ticks: [...document.querySelectorAll("[data-strip]")].map((each) => each.querySelectorAll("i").length),
    open: [...document.querySelectorAll(".guide-item, .guide-fold")].filter((each) => !("closed" in each.dataset)).map((each) => each.querySelector(".guide-name").textContent.trim()),
    done: document.querySelectorAll(".guide-item[data-done]").length,
    landed: marked("guide-landed").map(String).join(),
    list: document.querySelector(".step-menu").open ? [...document.querySelectorAll(".step-choice:not([hidden]) .step-what, .step-name")].map((each) => (
      (each.closest("button").matches(".is-picked") ? "> " : "") + (each.matches(".step-name") ? [...each.children].map((part) => part.textContent).join(", ") : each.firstChild.textContent))) : null,
  });
})()"""


class GuidePage:
    """The page as you have it in front of you: keys and clicks go in, and `says` is what it shows."""

    def __init__(self, view, address: str) -> None:
        self.view, self.address, self.loads = view, address, 0

    def js(self, script: str):
        got = []
        self.view.page().runJavaScript(script, got.append)
        assert wait_for(lambda: got), script
        return got[0]

    def open(self, step: int) -> None:
        from PySide6.QtCore import QUrl

        self.loads += 1                      # an address that differs only after its # is no other page
        loaded = []
        self.view.loadFinished.connect(loaded.append)
        self.view.load(QUrl(f"{self.address}?n={self.loads}#at-{step}"))
        assert wait_for(lambda: loaded and loaded[-1], 20_000) and wait_for(lambda: self.js("document.readyState === 'complete' && !!window.reviewDocketFind"))
        self.view.setFocus()

    @property
    def says(self) -> dict:
        return json.loads(self.js(SAYS))

    def key(self, key: str, *, shift: bool = False, command: bool = False) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        held = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
        if command:          # Ctrl, and ⌘ on a Mac, which Qt calls Meta where nothing is drawn on a screen
            held |= Qt.KeyboardModifier.MetaModifier if sys.platform == "darwin" else Qt.KeyboardModifier.ControlModifier
        QTest.keyClick(self.view.focusProxy(), getattr(Qt.Key, f"Key_{key}"), held)
        QTest.qWait(40)

    def type(self, words: str) -> None:
        from PySide6.QtTest import QTest

        QTest.keyClicks(self.view.focusProxy(), words)
        QTest.qWait(40)

    def find(self, words: str) -> dict:
        self.js("window.reviewDocketFind('open')")
        self.type(words)
        return self.says

    def click(self, selector: str) -> None:
        self.js(f"document.querySelector({json.dumps(selector)}).click()")
        wait_for(lambda: False, 60)          # an address that changes is heard of a moment later


@pytest.fixture(scope="module")
def served(qt, tmp_path_factory):  # noqa: F811
    from PySide6.QtWebEngineWidgets import QWebEngineView

    home = tmp_path_factory.mktemp("guide-page")
    config = parse_config({"paths": {"data_dir": "data", "state_dir": "state"}, "server": {"sync_minutes": 0}, "ai": {"enabled": False}}, base_dir=home)
    demo_server.seed(config, head=demo_server.seed_guide(config, home / "guide"))
    port = free_port()
    server = cli.serve_in_background(config, port, background_sync=False)
    view = QWebEngineView()
    view.resize(960, 760)
    view.show()
    view.activateWindow()
    folder = guide.guide_folder(config, demo_server.CORE, 101, sensitive=False)
    yield GuidePage(view, f"http://127.0.0.1:{port}/pr/D1/guide"), folder, (folder / "marks.json").read_text()
    view.close()
    view.deleteLater()
    wait_for(lambda: False, 50)
    server.stop()


@pytest.fixture
def page(served):
    shown, folder, marks = served
    (folder / "marks.json").write_text(marks)
    shown.view.resize(960, 760)
    shown.marks = lambda: guide.marks(folder, demo_server.GUIDE_SESSION)
    return shown


def test_it_finds_in_all_of_the_guide_and_goes_from_step_to_step(page):
    page.open(1)
    assert page.says["count"] is None
    page.key("F", command=True)
    page.type("limit")
    # Typing never takes you to another step: it says where there is something, and Enter goes.
    assert page.says == {**page.says, "step": 1, "count": "3 in other steps", "now": None, "ticks": [0, 3]}
    page.key("Return")
    assert page.says == {**page.says, "step": 2, "count": "1/3", "now": "A hit, a miss, and the limit.", "marked": 2, "inSight": True}
    page.key("Return")
    page.key("Return")
    assert page.says == {**page.says, "count": "3/3", "now": "Why is there a limit?", "inSight": True}
    page.key("Return")
    assert page.says["count"] == "1/3"
    page.key("Return", shift=True)
    assert page.says["count"] == "3/3"
    assert page.find("LIMIT.")["count"] == "1/2"                       # without its case
    assert page.find("no such words")["count"] == "0/0"
    page.key("Escape")
    assert page.says == {**page.says, "count": None, "marked": 0, "now": None, "ticks": [0, 0]}


def test_a_match_in_something_closed_opens_it_and_it_closes_again_as_you_go_on(page):
    page.open(2)
    before = page.says["open"]
    assert "Why is there a limit?" not in before
    found = page.find("pointed")
    assert found == {**found, "count": "1/1", "now": "The first version had none. You pointed out that it grew forever, and @alice chose 500.", "inSight": True}
    assert found["open"] == [*before[:2], "Why is there a limit?", *before[2:]] or set(found["open"]) == {*before, "Why is there a limit?"}
    assert page.find("limit")["open"] == before
    assert not page.marks().opened                                     # none of that was you
    # What you are at as you close the box stays open, now and the next time.
    page.find("pointed")
    page.key("Escape")
    assert set(page.says["open"]) == {*before, "Why is there a limit?"}
    assert wait_for(lambda: page.marks().opened)
    page.open(2)
    assert "Why is there a limit?" in page.says["open"]


def test_something_opened_for_a_match_stays_open_once_you_do_anything_in_it(page):
    page.open(2)
    page.find("pointed")
    page.js("document.querySelector('.guide-fold[data-found] .guide-folded > p').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
    assert "Why is there a limit?" in page.find("limit")["open"]


def test_an_item_you_are_done_with_is_opened_for_a_match_and_is_still_done(page):
    page.open(1)
    assert page.says["open"].count("libraries/lookup.py") == 0 and page.says["done"] == 1
    found = page.find("import")
    assert found == {**found, "step": 1, "count": "1/2", "now": "from .cache import remembered", "inSight": True, "done": 1}
    assert "libraries/lookup.py" in found["open"]
    after = page.find("decorator")                                     # which is in the line under its heading
    assert after == {**after, "count": "1/1", "done": 1} and "libraries/lookup.py" not in after["open"]
    assert page.marks().closed == page.marks().done


def test_a_match_that_is_closed_twice_over_is_found_where_its_item_is(page):
    page.open(2)
    page.click(".guide-page:not([hidden]) .guide-item [data-close-item]")                  # its answers are closed as well
    page.js("[...document.querySelectorAll('.guide-page:not([hidden]) .guide-see')].at(-1).append(' You pointed it out.')")
    assert "libraries/cache.py" not in page.says["open"]
    # The box opens with the words you looked for last, and goes to the first match from the top of what you can see: this one,
    # and not the one in sight further down.
    page.js("document.querySelector('#guide-find input').value = 'pointed'; window.reviewDocketFind('open')")
    found = page.says
    assert found == {**found, "count": "1/2", "now": "The first version had none. You pointed out that it grew forever, and @alice chose 500.", "inSight": True}
    assert {"libraries/cache.py", "Why is there a limit?"} <= set(found["open"])
    page.key("Return")
    assert page.says["count"] == "2/2" and "libraries/cache.py" not in page.says["open"]


def test_the_questions_for_the_author_are_found_only_while_they_show(page):
    page.open(2)
    assert page.find("catalog")["count"] == "2/2"
    page.click(".guide-questions")
    assert page.says["count"] == "2/3"                                 # and you are where you were
    page.click(".guide-questions")
    assert page.says["count"] == "2/2"


def test_going_to_a_step_yourself_closes_what_was_opened_and_the_next_match_is_from_there(page):
    page.open(1)
    page.find("find")
    page.js("document.activeElement.blur()")
    page.key("Right")
    wait_for(lambda: page.says["step"] == 2)
    assert page.says == {**page.says, "count": "4 of 8 here", "now": None}
    page.key("F", command=True)
    page.key("Return")
    assert page.says == {**page.says, "step": 2, "count": "5/8"}


def test_a_step_drawn_anew_is_found_in_again_at_the_same_match(page):
    page.open(2)
    page.find("_seen")
    page.key("Return")
    before = page.says
    assert before["count"] == "2/6"
    # As when Claude has written more of a guide, or you change something in another window: the server's page differs.
    page.js("for (const part of document.querySelectorAll('.guide-page')) part.replaceWith(part.cloneNode(true)); window.reviewDocketChanged()")
    page.click(".guide-questions")
    assert page.says == {**before, "open": page.says["open"]}


def test_a_match_is_never_behind_the_box(page):
    page.view.resize(560, 700)
    page.open(0)
    found = page.find("libraries")                                     # at the end of the title, with nowhere to scroll to
    assert found == {**found, "step": 0, "count": "1/6", "now": "feat: add a cache for content libraries", "inSight": True}
    for _ in range(6):
        page.key("Return")
        assert page.says["inSight"], page.says


def test_the_list_of_steps_is_as_it_was_until_you_type_in_its_box(page):
    steps = ["Overview", "Every lookup goes through a cache", "What the cache keeps, and for how long"]
    page.open(2)
    page.click(".step-menu > summary")
    assert page.says["list"] == steps and page.js("document.activeElement.id") == "step-find"
    page.type("remem")
    assert page.says["list"] == [steps[2], "> remembered, cache.py"]
    page.key("Escape")                                                 # first what you typed, and then the list
    assert page.says["list"] == steps
    page.type("nothing by this name")
    assert page.says["list"] == [] and page.js("!document.querySelector('.step-none').hidden")
    page.key("Escape")
    page.key("Escape")
    assert page.says["list"] is None
    page.click(".step-menu > summary")
    page.click('.step-choice[data-go="1"]')                            # most of the time, all it is for
    assert page.says == {**page.says, "step": 1, "list": None, "landed": ""}


def test_the_list_of_steps_goes_to_a_function_or_a_file(page):
    page.open(1)
    page.click(".step-menu > summary")
    page.type("find_o")
    assert page.says["list"] == ["What the cache keeps, and for how long", "> find_once, cache.py"]
    page.key("Return")
    assert wait_for(lambda: page.says["landed"]) and page.says == {**page.says, "step": 2, "landed": "find_once", "list": None}
    # A file, in an item you are done with: it opens, and says in the list that you are.
    page.click(".step-menu > summary")
    page.type("lookup")
    assert page.says["list"] == ["> Every lookup goes through a cache", "libraries/lookup.py, Done, file"]
    page.key("Down")
    page.key("Return")
    assert wait_for(lambda: page.says["step"] == 1 and "libraries/lookup.py" in page.says["open"])
    assert page.says["landed"] == "" and page.says["done"] == 1


@pytest.mark.parametrize("mac", [False, True])
def test_the_windows_keys_for_finding_are_the_guides_while_it_has_the_keyboard(qt, tmp_path, monkeypatch, mac):  # noqa: F811
    """Its GitHub panel's box is Qt's, and a guide's is on its page, so the window tells the page."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from review_docket import desktop

    monkeypatch.setattr(desktop, "MAC", mac)
    window = a_window(tmp_path)
    try:
        window.show()
        window.activateWindow()
        window.show_row("PR1", "guide")
        pane = window.panes["guide:PR1"]
        loaded, asked = [], []
        pane.loadFinished.connect(loaded.append)
        pane.setHtml("<p>A guide</p><script>window.asked = []; window.reviewDocketFind = (what) => asked.push(what);</script>")
        assert wait_for(lambda: loaded and loaded[-1] and pane.focusProxy() is not None)
        pane.setFocus()
        qt.processEvents()
        assert has_keyboard(window, pane) and window.find_action.isEnabled()
        assert [key.toString() for key in window.find_action.shortcuts()] == ["Ctrl+F"] and window.address_action.shortcuts() == []
        QTest.keyClick(pane.focusProxy(), Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        for action in window._finding_again:                           # a Mac's Find Next, Find Previous, and Use Selection for Find
            assert action.isEnabled() and action.shortcuts()
            action.trigger()
        pane.page().runJavaScript("asked.join()", asked.append)
        assert wait_for(lambda: asked) and asked == ["open,next,previous,selection" if mac else "open"]
        assert window.finder.isHidden()
        window.list.setFocus()
        qt.processEvents()
        assert window.find_action.shortcuts() == []
    finally:
        window.close()
        window.release()
