"""A pull request that the search box names: finding its row, or asking GitHub about it and watching it.

What the page's script does with the offer is tested in test_board_page.py.
"""

import html
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from review_docket import db
from review_docket.config import parse_config
from review_docket.github import GitHubError, QueryResult
from review_docket.lookup import Answer, Lookups
from review_docket.refs import Named, named
from review_docket.state import StateStore
from review_docket.sync import Syncer, SyncStats
from review_docket.web import SyncManager, create_app

from .fakes import FakeGitHub, issue_node, pr_node

CORE = "openedx/openedx-core"
ADVISORY = "openedx/openedx-core-ghsa-1234-abcd"
LINK = f"https://github.com/{CORE}/pull/"
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
FETCH = {"X-Requested-With": "fetch"}


# ------------------------------------------------------------- what is named


@pytest.mark.parametrize(("text", "ref", "kind"), [
    (f"{LINK}412", f"{CORE}#412", "pull"),
    (f"  {LINK}412  ", f"{CORE}#412", "pull"),
    (f"{LINK}412/files#diff-1", f"{CORE}#412", "pull"),
    (f"{LINK}412?w=1", f"{CORE}#412", "pull"),
    ("github.com/Owner/a.repo_1/pull/3", "Owner/a.repo_1#3", "pull"),
    ("HTTPS://www.GitHub.com/a/b/PULL/3", "a/b#3", "pull"),
    (f"https://github.com/{CORE}/issues/405", f"{CORE}#405", "issue"),
    (f"{CORE}#412", f"{CORE}#412", "short"),
    ("openedx-core#412", f"{CORE}#412", "short"),
    ("OpenedX-Core#412", f"{CORE}#412", "short"),
])
def test_a_link_or_a_short_name_names_one(text, ref, kind):
    found = named(text, {CORE, "openedx/openedx-platform"})
    assert (found.ref, found.kind) == (ref, kind)


@pytest.mark.parametrize("text", [
    None, "", "importer", "#412", "412", "elsewhere#412", f"{CORE}#", f"{CORE}#0", f"{CORE}#1234567890", f"{LINK}", f"{LINK}412 please",
    f"see {LINK}412", "https://github.com/openedx/openedx-core", "https://github.com/a/b/commit/3", "https://example.com/a/b/pull/3",
    "https://github.com.example.com/a/b/pull/3", "https://example.com/?github.com/a/b/pull/3",
])
def test_anything_else_is_words_to_search_for(text):
    assert named(text, {CORE}) is None


def test_a_repository_goes_by_its_name_alone_only_if_one_on_the_list_has_it():
    assert named("docs#1", {"a/docs", "b/docs"}) is None
    assert named("docs#1", {"a/docs", "b/other"}) == Named("a/docs", 1, "short")


def test_an_answer_is_kept_for_a_few_minutes_and_only_so_many_are():
    lookups, asked = Lookups(), Named("a/b", 1, "pull")
    lookups.keep(asked, Answer("nothing", NOW))
    assert lookups.get(Named("A/B", 1, "short"), NOW + timedelta(minutes=4)).kind == "nothing"
    assert lookups.get(asked, NOW + timedelta(minutes=5)) is None
    for number in range(2, 60):
        lookups.keep(Named("a/b", number, "pull"), Answer("nothing", NOW))
    assert lookups.get(asked, NOW) is None and lookups.get(Named("a/b", 59, "pull"), NOW) is not None


# ------------------------------------------------------------- on the page


class App:
    """The app over a list of three: two in openedx-core, and one in a sensitive repository."""

    def __init__(self, tmp_path, **settings):
        self.config = parse_config({"sensitive": {"repos": ["*-ghsa-*"]}, **settings}, base_dir=tmp_path)
        self.github = github = FakeGitHub()
        github.add_pr(pr_node("PR103", CORE, 103, title="On the list"), "review-requested:@me")
        github.add_pr(pr_node("PR104", CORE, 104, title="On it too"), "review-requested:@me")
        github.add_pr(pr_node("PR7", ADVISORY, 7, title="The flaw"), "review-requested:@me")
        github.add_pr(pr_node("PR412", CORE, 412, title="Index <libraries>", author={"login": "gina"}))
        github.add_pr(pr_node("PR9", ADVISORY, 9, title="Another flaw", author={"login": "gina"}))
        github.add_pr(pr_node("PR398", CORE, 398, title="Done", prState="MERGED", mergedAt="2026-11-20T12:00:00Z", closedAt="2026-11-20T12:00:00Z"))
        github.add_pr(pr_node("PR397", CORE, 397, title="Dropped", prState="CLOSED", closedAt="2026-12-10T12:00:00Z"))
        github.add_issue(issue_node("I405", CORE, 405, title="Search misses some"))
        self.store = StateStore(self.config.state_dir, self.config.local_state_dir)
        self.sync()
        self.started = []
        self.manager = SyncManager(self.config, run=lambda full: SyncStats(), read=lambda only, force, progress: None)
        self.manager.start = lambda full=False, again=False: self.started.append(again) or True
        self.time = NOW
        self.client = TestClient(create_app(
            self.config, sync_manager=self.manager, background_sync=False, watch_sessions=False, allowed_hosts=("testserver",),
            clock=lambda: self.time, github=lambda: self.github,
        ))

    def sync(self):
        conn = db.connect(self.config.cache_db_path)
        try:
            Syncer(self.config, conn, self.github, store=self.store).run()
        finally:
            conn.close()

    def page(self, words, **filters) -> str:
        return self.client.get("/", params={"q": words, "partial": "1", **filters}).text

    def rows(self, words, **filters) -> list[str]:
        return re.findall(r'<article class="row[^"]*" data-id="([^"]+)"', self.page(words, **filters))

    def offer(self, words, **filters) -> "Offered | None":
        found = re.search(r'<section class="mention offer".*?</section>', self.page(words, **filters), re.S)
        return Offered(found[0]) if found else None

    def post(self, path, repo, number, **more):
        return self.client.post(path, data={"repo": repo, "number": number, **more}, headers=FETCH)

    def look_up(self, words) -> "Offered":
        """Send the form that the offer for `words` has for it, as the page's script or its button does."""
        form = self.offer(words).form("/look-up")
        assert self.client.post("/look-up", data=form, headers=FETCH).status_code == 204
        return self.offer(words)


class Offered:
    def __init__(self, source: str) -> None:
        self.source = source
        self.stage = re.search(r'data-stage="([^"]*)"', source)[1]
        self.says = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<noscript>.*?</noscript>", "", source))).split())
        self.actions = re.findall(r'action="([^"]+)"', source)
        self.link = re.search(r'<a class="button" href="([^"]+)"', source)[1]

    def form(self, action: str) -> dict[str, str]:
        inside = next(part for part in self.source.split("<form ")[1:] if f'action="{action}"' in part).split("</form>")[0]
        return dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', inside))


@pytest.fixture
def app(tmp_path):
    return App(tmp_path)


def test_a_link_finds_the_row_it_names_and_that_one_alone(app):
    for words in (f"{LINK}103", f"{LINK}103/files", f"https://github.com/{CORE}/issues/103", LINK.upper().replace("HTTPS", "https") + "103"):
        assert app.rows(words) == ["PR103"] and app.offer(words) is None
    assert app.github.named == []                      # what is on the list is found without GitHub


def test_a_short_name_still_narrows_the_list_as_it_is_typed(app):
    assert app.rows("openedx-core#10") == ["PR103", "PR104"] and app.offer("openedx-core#10") is None
    assert app.rows("openedx-core#103") == ["PR103"]
    assert app.rows("list") == ["PR103"]


def test_a_link_to_one_that_is_not_on_the_list_is_to_be_looked_up(app):
    offer = app.offer(f"{LINK}412")
    assert offer.stage == "finding" and offer.says == f"{CORE}#412 Looking it up on GitHub… GitHub"
    assert offer.link == f"{LINK}412" and offer.form("/look-up") == {"repo": CORE, "number": "412"}
    assert "<noscript><button" in offer.source         # without the page's script, a button does it
    # Drawing the page never asks GitHub. And the offer has the page to itself: no message, and no empty lanes.
    page = app.page(f"{LINK}412")
    assert app.github.named == [] and "No pull requests match" not in page and "lane-empty" not in page
    assert "lane-empty" in app.page("nothing has these words")


def test_what_github_says_is_shown_and_it_can_be_watched(app):
    offer = app.look_up(f"{LINK}412")
    assert offer.stage == "found" and "Index <libraries>" in offer.says and f"{CORE}#412 @gina" in offer.says
    assert "Index &lt;libraries&gt;" in offer.source and 'aria-label="Open pull request"' in offer.source
    assert offer.form("/watch") == {"repo": CORE, "number": "412", "followed": "1"}
    assert app.store.followed() == [] and app.started == []       # looking it up watches nothing

    assert app.post("/watch", CORE, "412", followed="1").status_code == 204
    assert app.store.followed() == [(CORE, 412)] and app.started == [True]
    assert app.github.named == [f"{CORE}#412"]                     # asked once, for all of that
    offer = app.offer(f"{LINK}412")
    assert offer.stage == "watching" and "It joins your list with the next sync." in offer.says
    assert offer.form("/watch")["followed"] == "0"

    app.sync()
    assert app.rows(f"{LINK}412") == ["PR412"] and app.offer(f"{LINK}412") is None
    assert 'title="Watching. You chose to watch it."' in app.page(f"{LINK}412")


def test_it_says_a_sync_is_bringing_it_while_one_runs(app):
    app.look_up(f"{LINK}412")
    app.post("/watch", CORE, "412", followed="1")
    app.manager.snapshot = lambda last_sync: {**SyncManager.snapshot(app.manager, last_sync), "running": True}
    assert "It joins your list once the sync under way is done." in app.offer(f"{LINK}412").says


def test_watching_can_be_stopped_before_it_joins(app):
    app.look_up(f"{LINK}412")
    app.post("/watch", CORE, "412", followed="1")
    assert app.post("/watch", CORE, "412", followed="0").status_code == 204
    assert app.store.followed() == [] and app.offer(f"{LINK}412").stage == "found"


def test_a_link_to_an_issue_has_its_github_link_and_nothing_else(app):
    offer = app.offer(f"https://github.com/{CORE}/issues/405")
    assert offer.says == f"{CORE}#405 is an issue Only pull requests can be watched. GitHub"
    assert offer.actions == [] and offer.link == f"https://github.com/{CORE}/issues/405" and app.github.named == []


def test_a_short_name_waits_to_be_asked_for_and_an_issue_is_not_offered_then_either(app):
    offer = app.offer("openedx-core#405")
    assert offer.stage == "short" and "Look it up" in offer.says and offer.actions == ["/look-up"]
    offer = app.look_up("openedx-core#405")
    assert offer.stage == "refused" and offer.actions == [] and "Search misses some" in offer.says and "It is an issue." in offer.says
    assert app.post("/watch", CORE, "405", followed="1").status_code == 409 and app.store.followed() == []
    assert app.look_up("openedx-core#412").stage == "found"


@pytest.mark.parametrize(("number", "why", "icon"), [
    ("398", "It was merged 3 weeks ago. Only an open pull request can be watched.", "Merged pull request"),
    ("397", "It was closed without being merged 1 day ago. Only an open pull request can be watched.", "Closed pull request"),
])
def test_one_that_has_ended_cannot_be_watched(app, number, why, icon):
    offer = app.look_up(LINK + number)
    assert offer.stage == "refused" and why in offer.says and f'aria-label="{icon}"' in offer.source and offer.actions == []
    refused = app.post("/watch", CORE, number, followed="1")
    assert (refused.status_code, refused.text) == (409, why) and app.store.followed() == [] and app.started == []


def test_one_that_github_does_not_show_you(app):
    offer = app.look_up("https://github.com/a/private/pull/1")
    assert offer.stage == "nothing" and "Nothing to watch at a/private#1" in offer.says and offer.actions == []
    assert app.post("/watch", "a/private", "1", followed="1").status_code == 404


def test_github_not_answering_is_said_and_can_be_tried_again(app):
    answering = app.github.query
    app.github.query = lambda *asked: (_ for _ in ()).throw(GitHubError("Could not reach GitHub: <timeout>"))
    offer = app.look_up(f"{LINK}412")
    assert offer.stage == "failed" and "GitHub could not be asked about it. Could not reach GitHub: <timeout>" in offer.says
    assert app.post("/watch", CORE, "412", followed="1").status_code == 502
    # What GitHub gives as its reason, other than that there is nothing there, is passed on.
    app.github.query = lambda *asked: QueryResult({"repository": None}, [{"type": "FORBIDDEN", "message": "SAML enforcement"}])
    assert "SAML enforcement" in app.look_up(f"{LINK}412").says
    app.github.query = lambda *asked: QueryResult({"repository": None}, [{"type": "NOT_FOUND", "message": "Could not resolve"}])
    assert app.client.post("/look-up", data={"repo": CORE, "number": "412"}, headers=FETCH).status_code == 204
    assert app.offer(f"{LINK}412").stage == "nothing"
    app.github.query = answering
    app.client.post("/look-up", data={"repo": CORE, "number": "412"}, headers=FETCH)
    assert app.offer(f"{LINK}412").stage == "found"


def test_an_answer_goes_stale(app):
    app.look_up(f"{LINK}412")
    app.time = NOW + timedelta(minutes=6)
    assert app.offer(f"{LINK}412").stage == "finding"
    app.github.prs["PR412"].update(prState="MERGED", mergedAt="2026-12-11T12:05:00Z")
    assert app.post("/watch", CORE, "412", followed="1").status_code == 409      # asked again, and it has merged since


def test_a_repository_that_was_renamed_goes_by_the_name_it_has_now(app):
    app.github.renamed["openedx/old-core"] = CORE
    offer = app.look_up("https://github.com/openedx/old-core/pull/412")
    assert offer.stage == "found" and f"{CORE}#412" in offer.says and offer.link == f"{LINK}412"
    app.post("/watch", "openedx/old-core", "412", followed="1")
    assert app.store.followed() == [(CORE, 412)]
    # One on the list is found by its old name once GitHub has said what that is now.
    app.client.post("/look-up", data={"repo": "openedx/old-core", "number": "103"}, headers=FETCH)
    assert app.rows("https://github.com/openedx/old-core/pull/103") == ["PR103"]


def test_a_sensitive_one_is_masked_and_your_choice_stays_on_this_machine(app):
    link = f"https://github.com/{ADVISORY}/pull/9"
    offer = app.look_up(link)
    assert offer.stage == "found" and "Another flaw" not in offer.source and "Sensitive pull request, masked" in offer.says
    assert app.post("/watch", ADVISORY, "9", followed="1").status_code == 204
    assert list(app.config.local_state_dir.glob("prs/*/*/9.json")) and not list(app.config.state_dir.glob("prs/*/*/9.json"))
    app.client.cookies.set("show_sensitive", "1")
    assert "Another flaw" in app.offer(link).source


def test_a_masked_row_is_found_by_its_link_and_stays_masked(app):
    link = f"https://github.com/{ADVISORY}/pull/7"
    assert app.rows(link) == ["PR7"] and "The flaw" not in app.page(link)
    assert app.github.named == []


@pytest.mark.parametrize(("settings", "link", "why"), [
    ({"track": {"exclude_repos": [CORE]}}, f"{LINK}412", "exclude_repos"),
    ({"sensitive": {"repos": ["*-ghsa-*"], "track": False}}, f"https://github.com/{ADVISORY}/pull/9", "under [sensitive]"),
])
def test_what_your_configuration_keeps_off_the_list_is_not_offered(tmp_path, settings, link, why):
    app = App(tmp_path, **settings)
    offer = app.look_up(link)
    assert offer.stage == "refused" and why in offer.says and offer.actions == []
    asked = named(link)
    assert app.post("/watch", asked.repo, str(asked.number), followed="1").status_code == 409 and app.store.followed() == []


def test_one_on_the_list_that_another_filter_hides_is_not_called_missing(app):
    page = app.page(f"{LINK}103", repo="openedx/openedx-platform")
    assert app.offer(f"{LINK}103", repo="openedx/openedx-platform") is None
    assert "on your list, but the other filters leave it out" in page
    way_out = html.unescape(re.search(r'leave it out\. <a href="([^"]+)"', page)[1])
    assert 'data-id="PR103"' in app.client.get(way_out).text


def test_the_forms_work_without_the_script_and_refuse_what_names_nothing(app):
    back = app.client.post("/look-up", data={"repo": CORE, "number": "412"}, headers={"referer": f"http://testserver/?q={LINK}412"}, follow_redirects=False)
    assert back.status_code == 303 and back.headers["location"].startswith("/?q=")
    for path in ("/look-up", "/watch"):
        for repo, number in (("", "1"), (CORE, "x"), (CORE, "0"), ("no-owner", "1")):
            assert app.post(path, repo, number).status_code == 400
        elsewhere = {**FETCH, "origin": "https://example.com", "sec-fetch-site": "cross-site"}
        assert app.client.post(path, data={"repo": CORE, "number": "412"}, headers=elsewhere).status_code == 403


def test_the_box_says_it_takes_a_pull_request(app):
    assert 'placeholder="Find, or paste a pull request to watch"' in app.client.get("/").text
