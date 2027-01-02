"""The list's own page, in a browser: a pull request pasted or typed in the search box, looked up, and watched.

What the server sends is tested in test_lookup.py. This is what app.js does with it, over a stand-in for GitHub and real syncs.
"""

import json
import threading
import time

import pytest

from review_docket import cli, db, web
from review_docket.config import parse_config
from review_docket.state import StateStore
from review_docket.sync import Syncer
from review_docket.web import SyncManager

from .fakes import FakeGitHub, issue_node, pr_node
from .test_desktop import free_port, needs_qt, qt  # noqa: F401

pytestmark = needs_qt

CORE = "openedx/openedx-core"
LINK = f"https://github.com/{CORE}/pull/"

SAYS = """(() => {
  const offer = document.querySelector(".offer"), box = document.getElementById("q");
  return JSON.stringify({
    box: box.value, inBox: document.activeElement === box, stage: offer?.dataset.stage ?? null,
    title: offer?.querySelector(".mention-title").textContent ?? null, note: offer?.querySelector("[data-note]").textContent ?? null,
    rows: [...document.querySelectorAll(".row")].map((row) => row.dataset.id).sort(),
    selected: document.querySelector(".row.is-cursor")?.dataset.id ?? null,
  });
})()"""


def wait_for(condition, most_ms: int = 5000) -> bool:
    """Let Qt run until `condition` holds, for up to `most_ms`. Says whether it came to hold.

    The server is on a thread of this process. Qt's own wait keeps Python to itself, and has it take two seconds over a
    page that it draws in a hundredth of one. Sleeping lets it run.
    """
    from PySide6.QtCore import QCoreApplication

    until = time.monotonic() + most_ms / 1000
    while not (held := condition()) and time.monotonic() < until:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    return held


def wait(ms: int) -> None:
    wait_for(lambda: False, ms)


class BoardPage:
    """The list as you have it in front of you: what you paste, type and press goes in, and `says` is what it shows."""

    def __init__(self, view, address, github, store) -> None:
        self.view, self.address, self.github, self.store = view, address, github, store

    def js(self, script: str):
        got = []
        self.view.page().runJavaScript(script, got.append)
        assert wait_for(lambda: got), script
        return got[0]

    def open(self, query: str = "") -> None:
        from PySide6.QtCore import QUrl

        self.js("window.before = true")           # the page that is there now is not to be taken for the one to come
        self.view.load(QUrl(self.address + query))
        assert wait_for(lambda: self.js("!window.before && document.readyState === 'complete' && !!document.getElementById('q')"), 20_000)
        self.view.setFocus()
        self.js("document.getElementById('q').focus()")

    def open_nothing(self) -> None:
        """Leave the page, so that it asks its server for nothing once that has gone."""
        from PySide6.QtCore import QUrl

        self.view.load(QUrl("about:blank"))
        assert wait_for(lambda: self.js("location.href") == "about:blank")

    @property
    def says(self) -> dict:
        return json.loads(self.js(SAYS))

    def comes_to(self, most_ms: int = 5000, **expected) -> bool:
        return wait_for(lambda: self.says.items() >= expected.items(), most_ms)

    def paste(self, words: str) -> None:
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWebEngineCore import QWebEnginePage

        self.js("document.getElementById('q').select()")
        QGuiApplication.clipboard().setText(words)
        self.view.page().triggerAction(QWebEnginePage.WebAction.Paste)
        assert wait_for(lambda: self.says["box"] == words), "nothing was pasted"

    def type(self, words: str) -> None:
        from PySide6.QtTest import QTest

        QTest.keyClicks(self.view.focusProxy(), words)

    def enter(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(self.view.focusProxy(), Qt.Key.Key_Return)

    def click(self, selector: str) -> None:
        self.js(f"document.querySelector({json.dumps(selector)}).click()")


class SlowGitHub(FakeGitHub):
    """Answers about a pull request by name only once it is let, to see the page while it waits."""

    def __init__(self) -> None:
        super().__init__()
        self.let = threading.Event()
        self.let.set()

    def _Named(self, document, variables):
        answer = super()._Named(document, variables)
        assert self.let.wait(10)
        return answer


@pytest.fixture(scope="module")
def view(qt):  # noqa: F811
    from PySide6.QtWebEngineWidgets import QWebEngineView

    view = QWebEngineView()
    view.resize(760, 700)
    view.show()
    view.activateWindow()
    yield view
    view.close()
    view.deleteLater()
    wait(50)


@pytest.fixture
def page(view, tmp_path, monkeypatch):
    config = parse_config({"server": {"sync_minutes": 0}}, base_dir=tmp_path)
    github = SlowGitHub()
    github.add_pr(pr_node("PR103", CORE, 103, title="On the list"), "review-requested:@me")
    github.add_pr(pr_node("PR104", CORE, 104, title="On it too"), "review-requested:@me")
    github.add_pr(pr_node("PR412", CORE, 412, title="Index libraries"))
    github.add_pr(pr_node("PR398", CORE, 398, title="Done", prState="MERGED", mergedAt="2026-11-20T12:00:00Z"))
    github.add_issue(issue_node("I405", CORE, 405, title="Search misses some"))
    store = StateStore(config.state_dir, config.local_state_dir)

    syncs = threading.Event()               # cleared to hold a sync up
    syncs.set()

    def sync(full=False):
        assert syncs.wait(10)
        conn = db.connect(config.cache_db_path)
        try:
            return Syncer(config, conn, github, store=store).run(full=full)
        finally:
            conn.close()

    sync()
    made = web.create_app
    monkeypatch.setattr(web, "create_app", lambda config, background_sync: made(
        config, sync_manager=SyncManager(config, run=sync), background_sync=background_sync, watch_sessions=False, github=lambda: github,
    ))
    port = free_port()
    server = cli.serve_in_background(config, port, background_sync=False)
    shown = BoardPage(view, f"http://127.0.0.1:{port}/", github, store)
    shown.syncs = syncs
    shown.open()
    yield shown
    github.let.set()
    syncs.set()
    shown.open_nothing()
    server.stop()


def test_a_pasted_link_is_looked_up_at_once_and_enter_watches_it(page):
    page.github.let.clear()
    page.paste(f"{LINK}412")
    assert page.comes_to(stage="finding", note="Looking it up on GitHub…") and wait_for(lambda: page.github.named == [f"{CORE}#412"], 400)
    page.github.let.set()
    assert page.comes_to(stage="found", title="Index libraries", inBox=True)
    wait(300)
    assert page.says["stage"] == "found" and page.store.followed() == []          # watched only once you say so

    page.enter()
    # The sync brings it: the box is cleared, its row is selected among the others, and the keys are the list's.
    assert page.comes_to(15_000, box="", stage=None, selected="PR412", rows=["PR103", "PR104", "PR412"], inBox=False)
    assert page.store.followed() == [(CORE, 412)] and page.github.named == [f"{CORE}#412"]
    assert page.js("location.search") == ""


def test_enter_pressed_before_github_answers_counts_once_it_has(page):
    page.github.let.clear()
    page.paste(f"{LINK}412")
    page.enter()
    assert page.comes_to(stage="finding", note="Looking it up on GitHub, to watch it…")
    page.github.let.set()
    assert page.comes_to(15_000, selected="PR412", box="")
    assert page.github.named == [f"{CORE}#412"]


def test_enter_is_forgotten_when_what_is_in_the_box_changes(page):
    page.github.let.clear()
    page.paste(f"{LINK}412")
    page.enter()
    assert page.comes_to(note="Looking it up on GitHub, to watch it…")
    page.paste("on it")
    page.github.let.set()
    assert page.comes_to(stage=None, rows=["PR104"])
    page.paste(f"{LINK}412")
    assert page.comes_to(stage="found")
    wait(300)
    assert page.says["stage"] == "found" and page.store.followed() == []


def test_a_link_typed_by_hand_is_looked_up_after_a_pause_and_not_at_each_digit(page):
    page.paste("github.com/openedx/openedx-core/pull")
    for key in "/412":
        page.type(key)
        wait(180)        # long enough for the list to start to follow, and shorter than the pause
    assert page.github.named == []
    assert page.comes_to(stage="found") and page.github.named == [f"{CORE}#412"]


def test_watching_can_be_stopped_before_a_sync_brings_it(page):
    page.paste(f"{LINK}412")
    assert page.comes_to(stage="found")
    page.syncs.clear()
    page.enter()
    assert page.comes_to(stage="watching", note="Watching it. It joins your list once the sync under way is done.")
    page.click("[data-stop] button")
    assert page.comes_to(stage="found") and page.store.followed() == []
    page.syncs.set()
    wait(2500)                       # longer than the page takes to hear that a sync has ended
    assert page.says == {**page.says, "stage": "found", "box": f"{LINK}412"}


def test_a_short_name_waits_for_enter_and_a_second_one_watches_it(page):
    page.paste("openedx-core#412")
    assert page.comes_to(stage="short")
    wait(800)
    assert page.github.named == [] and page.says["stage"] == "short"
    page.enter()
    assert page.comes_to(stage="found") and page.store.followed() == []
    page.enter()
    assert page.comes_to(15_000, selected="PR412", box="")


def test_enter_does_nothing_where_there_is_nothing_to_watch(page):
    page.paste(f"https://github.com/{CORE}/issues/405")
    assert page.comes_to(stage="refused", title=f"{CORE}#405 is an issue")
    page.enter()
    page.enter()
    wait(300)
    assert page.github.named == []
    page.paste(f"{LINK}398")
    page.enter()
    assert page.comes_to(stage="refused", title="Done")
    page.enter()
    wait(300)
    assert page.says["stage"] == "refused" and page.store.followed() == []


def test_a_link_to_one_on_the_list_finds_its_row_and_asks_nothing(page):
    page.paste(f"{LINK}103")
    assert page.comes_to(rows=["PR103"], stage=None)
    page.paste("openedx-core#10")
    assert page.comes_to(rows=["PR103", "PR104"], stage=None)
    wait(700)
    assert page.github.named == []


def test_github_not_answering_is_not_asked_again_by_itself(page):
    from review_docket.github import GitHubError

    answering, asked = page.github.query, []

    def refuses(*query):
        asked.append(query)
        raise GitHubError("Could not reach GitHub")

    page.github.query = refuses
    page.paste(f"{LINK}412")
    page.enter()
    assert page.comes_to(stage="failed")
    wait(900)
    assert len(asked) == 1
    page.github.query = answering
    page.click("[data-look-up] button")
    assert page.comes_to(stage="found") and page.store.followed() == []


def test_the_app_failing_to_look_it_up_is_not_asked_again_by_itself(page, monkeypatch):
    asked = []

    def breaks(*_asked):
        asked.append(1)
        raise RuntimeError("a fault of the app's own")

    monkeypatch.setattr(web, "ask", breaks)
    page.paste(f"{LINK}412")
    assert page.comes_to(note="It could not be looked up.")
    wait(900)
    assert asked == [1]
    page.paste("openedx-core#412")                   # one with a button can be tried again with it
    assert page.comes_to(stage="short")
    page.click("[data-look-up] button")
    assert page.comes_to(note="It could not be looked up.") and asked == [1, 1]
    page.click("[data-look-up] button")
    assert wait_for(lambda: asked == [1, 1, 1])


def test_a_page_opened_at_a_link_looks_it_up_and_its_buttons_work(page):
    page.open(f"?q={LINK}412")
    assert page.comes_to(stage="found")
    went = []
    page.js("window.open = (address) => { window.went = address; return { focus() {}, closed: false }; }")
    page.click(".offer a[data-out]")
    went.append(page.js("window.went"))
    assert went == [f"{LINK}412"]
    page.click("[data-watch] button")
    assert page.comes_to(15_000, selected="PR412", box="")
