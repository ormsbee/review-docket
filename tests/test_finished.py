"""Recently finished: pull requests that merged or closed while on your list, kept there a while to look back at.

What goes there and what never does, how long one stays and what keeps it, how it looks, what it refuses, and its
Claude terminals ending as it leaves."""

import json
import os
import time
from argparse import Namespace
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from review_docket import cli, db, finished
from review_docket.ai import ReadingPass
from review_docket.config import parse_config
from review_docket.sync import Syncer, SyncStats
from review_docket.views import Filters, build_board
from review_docket.web import SyncManager, create_app

from .fakes import FakeGitHub, issue_node, pr_node, stub_of
from .test_history import CORE, World, asked_of_me, at, comment, counts, merged, stamp, user
from .test_sessions import World as SessionsWorld

PLATFORM = "openedx/openedx-platform"
FETCH = {"X-Requested-With": "fetch"}
SESSION = "0e6f2a5c-1b2d-4c3e-8f40-5a6b7c8d9e0f"


@pytest.fixture(autouse=True)
def in_utc():
    """Clock times are said where you are. Here that is UTC, whatever the machine running the tests says."""
    before = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    yield
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


def closed(event_id, actor, when):
    return {"__typename": "ClosedEvent", "id": event_id, "actor": user(actor), "createdAt": stamp(when)}


def reopened(event_id, actor, when):
    return {"__typename": "ReopenedEvent", "id": event_id, "actor": user(actor), "createdAt": stamp(when)}


def merge(world, pr_id, when, actor="bob"):
    world.change(pr_id, when, merged(f"{pr_id}-merged-{when}", actor, when), prState="MERGED", mergedAt=stamp(when),
                 closedAt=stamp(when))


def close(world, pr_id, when, actor="me"):
    world.change(pr_id, when, closed(f"{pr_id}-closed-{when}", actor, when), prState="CLOSED", closedAt=stamp(when))


def asked(world, *numbers, when="01-01 09:00"):
    """Pull requests whose author asked for my review."""
    for number in numbers:
        world.add(asked_of_me(f"PR{number}", number, author="alice", asker="alice", when=when), "review-requested:@me")


def standing(world, when, config=None):
    conn = db.connect(world.config.cache_db_path)
    try:
        return finished.standing(conn, config or world.config, world.store, at(when))
    finally:
        conn.close()


def board(world, when, **filters):
    conn = db.connect(world.config.cache_db_path)
    try:
        return build_board(conn, world.config, world.store, Filters(**filters), now=at(when))
    finally:
        conn.close()


def lane_rows(page, key="finished"):
    (lane,) = [lane for lane in page.lanes if lane.key == key]
    return [row for group in lane.groups for row in group.rows]


def row_of(world, pr_id):
    conn = db.connect(world.config.cache_db_path)
    try:
        return conn.execute("SELECT * FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()
    finally:
        conn.close()


def sync_with(world, config, when):
    """Sync at `when` as World.sync does, with another configuration."""
    world.now = at(when)
    conn = db.connect(world.config.cache_db_path)
    try:
        syncer = Syncer(config, conn, world.github, store=world.store)
        syncer.now = stamp(when)
        syncer.run()
    finally:
        conn.close()


# ------------------------------------------------------------- what goes there


def test_a_pull_request_that_merges_or_closes_on_your_list_goes_to_recently_finished(tmp_path):
    world = World(tmp_path)
    asked(world, 1, 2, 3, 4)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    close(world, "PR2", "01-02 11:00")
    world.sync("01-02 13:00")

    assert row_of(world, "PR1")["finished_on_list_at"] == stamp("01-02 13:00")
    assert row_of(world, "PR3")["finished_on_list_at"] is None
    lane = standing(world, "01-02 13:00")
    assert lane["PR1"] == finished.Finish(
        ended="merged", at=stamp("01-02 12:00"), by="bob", active_at=stamp("01-02 12:00"), leaves_at=stamp("01-03 12:00"),
        kept=False,
    )
    assert (lane["PR2"].ended, lane["PR2"].by) == ("closed", "me")

    page = board(world, "01-02 13:00")
    # Last, after Stalled, and the most recent first.
    assert [each.key for each in page.lanes][-2:] == ["stalled", "finished"]
    last = page.lanes[-1]
    assert (last.title, last.hint, last.count) == (
        "Recently finished", "Merged or closed in the last day. Pin one to keep it here.", 2,
    )
    one, two = lane_rows(page)
    assert (one.id, one.finished, one.lane, one.status.reason) == ("PR1", "merged", "finished", "Merged by @bob 1 hour ago.")
    assert (two.id, two.finished, two.status.reason) == ("PR2", "closed", "You closed it 2 hours ago, without merging.")
    leaving = "It leaves the list in 23 hours, at 12:00 PM tomorrow, unless you pin it."
    assert one.times == ("1h", f"Last updated 1 hour ago. {leaving}") and one.leaves == ("leaves in 23h", leaving)
    assert one.ended_words == "Merged by @bob at 12:00 PM. A finished pull request stays here: it cannot be moved to a lane."
    assert not one.watching and not one.can_step_back and not one.can_review and one.waiting is None
    # The list counts what is still open; the lane counts the rest. The filters' own counts are of the open ones.
    assert (page.total, page.shown, page.finished_shown) == (2, 2, 2)
    assert {facet.value: facet.count for facet in page.facets["role"]} == {"reviewer": 2}
    assert [(facet.value, facet.count) for facet in page.facets["state"]] == [("draft", 0), ("ready", 2)]
    ready = board(world, "01-02 13:00", state="ready")
    assert (ready.shown, ready.finished_shown) == (2, 2)

    # History writes down the merge and the close as it always has, and nothing of the lane.
    assert [(move["pr_id"], move["kind"]) for move in world.moves()] == [("PR2", "closed"), ("PR1", "merged")]
    assert "finished" not in counts(world.page())


def test_one_that_left_your_list_some_other_way_never_goes_there_even_if_it_merges_after(tmp_path):
    world = World(tmp_path)
    asked(world, 1)
    # One that is only ever related to a pull request on the list, by being mentioned in another's timeline.
    stub = world.add(pr_node("PR9", CORE, 9))
    mention = {"__typename": "CrossReferencedEvent", "id": "X9", "actor": user("carol"), "createdAt": stamp("01-01 08:00"),
               "willCloseTarget": False, "source": stub_of(stub)}
    world.add(pr_node("PR4", CORE, 4, author=user("me"), viewerDidAuthor=True, updatedAt=stamp("01-01 08:00"),
                      crossReferences={"nodes": [mention]}), "author:@me")
    world.sync("01-01 10:00")
    assert (row_of(world, "PR9")["tracked"], row_of(world, "PR9")["state"]) == (0, "OPEN")

    # The request for my review is taken back: it leaves the list while it is still open.
    removed = {"__typename": "ReviewRequestRemovedEvent", "id": "PR1-removed", "actor": user("alice"),
               "createdAt": stamp("01-02 09:00"), "requestedReviewer": user("me")}
    world.change("PR1", "01-02 09:00", removed, reviewRequests={"nodes": []})
    world.github.searches["review-requested:@me"].remove("PR1")
    world.sync("01-02 10:00")
    assert row_of(world, "PR1")["tracked"] == 0

    merge(world, "PR1", "01-02 12:00")
    merge(world, "PR9", "01-02 12:00")
    world.change("PR4", "01-02 12:30", crossReferences={"nodes": [{**mention, "source": stub_of(world.github.prs["PR9"])}]})
    world.sync("01-02 13:00")
    assert row_of(world, "PR9")["state"] == "MERGED"          # its stub is up to date, and it is no more on the list
    assert row_of(world, "PR1")["finished_on_list_at"] is None and row_of(world, "PR9")["finished_on_list_at"] is None
    assert standing(world, "01-02 13:00") == {} and lane_rows(board(world, "01-02 13:00")) == []


def test_one_you_stopped_watching_or_whose_repository_you_excluded_does_not_go_there(tmp_path):
    world = World(tmp_path)
    world.add(pr_node("PR5", CORE, 5, updatedAt=stamp("01-01 09:00")))     # on the list only because I chose to watch it
    world.store.set_followed(CORE, 5, sensitive=False, followed=True)
    world.add(pr_node("PR6", PLATFORM, 6, updatedAt=stamp("01-01 09:00"), reviewRequests={"nodes": [{"requestedReviewer": user("me")}]}),
              "review-requested:@me")
    world.sync("01-01 10:00")
    assert row_of(world, "PR5")["tracked"] == 1 and row_of(world, "PR6")["tracked"] == 1

    # I stop watching one, and it merges before the next sync. Its repository excluded, the other merges as well.
    world.store.set_followed(CORE, 5, sensitive=False, followed=False)
    merge(world, "PR5", "01-02 12:00")
    merge(world, "PR6", "01-02 12:00")
    excluded = parse_config({"paths": {"data_dir": "var", "state_dir": "state"}, "track": {"exclude_repos": [PLATFORM]}},
                            base_dir=tmp_path)
    sync_with(world, excluded, "01-02 13:00")
    assert row_of(world, "PR5")["finished_on_list_at"] is None and row_of(world, "PR6")["finished_on_list_at"] is None
    assert standing(world, "01-02 13:00") == {}


def test_one_a_watched_epic_keeps_on_your_list_goes_there_too(tmp_path):
    world = World(tmp_path, track={"watch_epics": [f"{CORE}#100"]})
    world.github.add_issue(issue_node("EPIC", CORE, 100, total=1))
    story = world.github.add_issue(issue_node("STORY", CORE, 101, parent="EPIC"))
    under = {"closingIssuesReferences": {"nodes": [story]}, "updatedAt": stamp("01-01 09:00")}
    world.add(pr_node("PR1", PLATFORM, 1, **under))
    world.add(pr_node("PR2", PLATFORM, 2, **under))
    # Merged before the epic was ever looked at: never on the list open, so never finished on it.
    world.add(pr_node("PR3", PLATFORM, 3, **{**under, "prState": "MERGED", "mergedAt": stamp("01-01 08:00"),
                                             "closedAt": stamp("01-01 08:00")}))
    world.github.epics_list_closed = True          # the epic keeps them on the list once they finish
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    world.sync("01-02 13:00")

    first = row_of(world, "PR1")
    assert (first["tracked"], first["state"], first["finished_on_list_at"]) == (1, "MERGED", stamp("01-02 13:00"))
    assert sorted(standing(world, "01-02 13:00")) == ["PR1"] and row_of(world, "PR3")["finished_on_list_at"] is None

    # Fetched again on its own, as the desktop window has it after a close in its GitHub panel: the same.
    close(world, "PR2", "01-02 13:30")
    conn = db.connect(world.config.cache_db_path)
    try:
        syncer = Syncer(world.config, conn, world.github, store=world.store)
        syncer.now = stamp("01-02 13:31")
        assert syncer.refresh("PR2")
    finally:
        conn.close()
    second = row_of(world, "PR2")
    assert (second["tracked"], second["state"], second["finished_on_list_at"]) == (1, "CLOSED", stamp("01-02 13:31"))
    assert sorted(standing(world, "01-02 13:31")) == ["PR1", "PR2"]


# ------------------------------------------------------------- how long it stays


def test_its_time_runs_from_the_last_thing_a_person_did_on_it(tmp_path):
    world = World(tmp_path, status={"bots": ["openedx-webhooks"]})
    asked(world, 1)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    world.sync("01-02 13:00")
    assert standing(world, "01-02 13:00")["PR1"].leaves_at == stamp("01-03 12:00")

    # Bots carry on after the merge, one GitHub knows for a bot and one the settings name. Neither keeps it longer.
    bot = {**comment("C-bot", "github-actions", "01-03 09:00", "Deployed."), "author": {"__typename": "Bot", "login": "github-actions"}}
    world.change("PR1", "01-03 10:00", bot, comment("C-hooks", "openedx-webhooks", "01-03 10:00", "Thanks!"))
    world.github.calls.clear()
    world.sync("01-03 11:00")
    assert world.github.count("Lookup") == 1 and world.github.count("PrDetails") == 1      # it changed: fetched again
    assert standing(world, "01-03 11:00")["PR1"].leaves_at == stamp("01-03 12:00")

    # Nothing new since: asked after, and not fetched again.
    world.github.calls.clear()
    world.sync("01-03 11:30")
    assert world.github.count("Lookup") == 1 and world.github.count("PrDetails") == 0

    # A person comments: its time runs from then.
    world.change("PR1", "01-03 11:40", comment("C-carol", "carol", "01-03 11:40", "Should this be backported?"))
    world.sync("01-03 11:45")
    assert standing(world, "01-03 11:45")["PR1"].leaves_at == stamp("01-04 11:40")
    (row,) = lane_rows(board(world, "01-03 11:45"))
    assert row.times[0] == "5m" and row.leaves[0] == "leaves in 24h"
    assert row.status.reason == "Merged by @bob 23 hours ago."

    # Its time up, it is gone from the list, and no longer asked after.
    assert standing(world, "01-04 11:41") == {} and lane_rows(board(world, "01-04 11:41")) == []
    world.github.calls.clear()
    world.sync("01-04 11:45")
    assert world.github.count("Lookup") == 0 and world.github.count("PrDetails") == 0


def test_a_longer_time_can_be_set(tmp_path):
    world = World(tmp_path, status={"finished_days": 3})
    asked(world, 1)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    world.sync("01-02 13:00")
    page = board(world, "01-04 13:00")
    assert page.lanes[-1].hint == "Merged or closed in the last 3 days. Pin one to keep it here."
    (row,) = lane_rows(page)
    assert row.leaves == ("leaves in 23h", "It leaves the list in 23 hours, at 12:00 PM tomorrow, unless you pin it.")
    assert lane_rows(board(world, "01-05 12:00")) == []


def test_only_a_pin_set_once_it_has_finished_keeps_it_there(tmp_path):
    world = World(tmp_path)
    asked(world, 1, 2, 3)
    world.sync("01-01 10:00")
    # Two pinned while open: one with no time noted, as pins once were, and one noted.
    old = world.config.state_dir / "prs/openedx/openedx-core/1.json"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps({"lane": None, "lane_set_at": None, "pinned": True}))
    world.store.set_pinned(CORE, 2, sensitive=False, pinned=True, at=stamp("01-01 11:00"))
    merge(world, "PR1", "01-02 12:00")
    merge(world, "PR2", "01-02 11:00")
    merge(world, "PR3", "01-02 10:00")
    world.sync("01-02 13:00")

    # In the lane, a pin from before keeps nothing and puts nothing first: the most recent activity does.
    rows = lane_rows(board(world, "01-02 14:00"))
    assert [(row.id, row.pinned) for row in rows] == [("PR1", False), ("PR2", False), ("PR3", False)]
    # Pinned there, the last of them comes first, and stays once its time is up, for as long as it is pinned.
    world.store.set_pinned(CORE, 3, sensitive=False, pinned=True, at=stamp("01-02 14:00"))
    rows = lane_rows(board(world, "01-02 14:00"))
    assert [row.id for row in rows] == ["PR3", "PR1", "PR2"]
    assert (rows[0].leaves[0], rows[0].times[1]) == (
        "kept by your pin", "Last updated 4 hours ago. Your pin keeps it on the list until you unpin or clear it.",
    )
    assert [row.id for row in lane_rows(board(world, "01-20 12:00"))] == ["PR3"]
    page = board(world, "01-20 12:00", pinned=True)
    assert [row.id for row in lane_rows(page)] == ["PR3"] and page.pinned == 0     # the filter's count is of the open ones
    world.store.set_pinned(CORE, 3, sensitive=False, pinned=False)
    assert standing(world, "01-20 12:00") == {}


def test_clearing_one_is_final_until_it_is_reopened_and_finishes_again(tmp_path):
    world = World(tmp_path)
    asked(world, 1)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    world.sync("01-02 13:00")
    # Pinned there and then cleared: it goes, pin and all.
    world.store.set_pinned(CORE, 1, sensitive=False, pinned=True, at=stamp("01-02 13:05"))
    world.store.set_cleared(CORE, 1, sensitive=False, at=stamp("01-02 13:10"))
    assert standing(world, "01-02 13:10") == {}

    # People carry on talking. It stays gone, and is not asked after.
    world.change("PR1", "01-02 14:00", comment("C1", "carol", "01-02 14:00"))
    world.github.calls.clear()
    world.sync("01-02 14:30")
    assert standing(world, "01-02 14:30") == {} and world.github.count("Lookup") == 0

    # Reopened, it is back on the list where the rules put it. Merged again, that is a finish of its own.
    world.change("PR1", "01-03 09:00", reopened("R1", "alice", "01-03 09:00"), prState="OPEN", mergedAt=None, closedAt=None)
    world.sync("01-03 09:30")
    assert row_of(world, "PR1")["finished_on_list_at"] is None and lane_rows(board(world, "01-03 09:30")) == []
    assert [row.id for row in lane_rows(board(world, "01-03 09:30"), "not_started")] == ["PR1"]
    merge(world, "PR1", "01-03 12:00")
    world.sync("01-03 12:30")
    assert "PR1" in standing(world, "01-03 12:30")
    # History saw it merge, reopen and merge again, as ever.
    assert [move["kind"] for move in world.moves()] == ["merged", "reopened", "merged"]


def test_reopened_it_leaves_for_wherever_the_rules_put_it(tmp_path):
    world = World(tmp_path)
    asked(world, 1, 2)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    merge(world, "PR2", "01-02 12:00")
    world.sync("01-02 13:00")
    # One is reopened with my review still asked for, the other with it taken back, so that no search finds it.
    world.change("PR1", "01-02 15:00", reopened("R1", "alice", "01-02 15:00"), prState="OPEN", mergedAt=None, closedAt=None)
    world.change("PR2", "01-02 15:00", reopened("R2", "alice", "01-02 15:00"), prState="OPEN", mergedAt=None, closedAt=None,
                 reviewRequests={"nodes": []})
    world.github.searches["review-requested:@me"].remove("PR2")
    world.sync("01-02 16:00")

    page = board(world, "01-02 16:00")
    assert lane_rows(page) == [] and [row.id for row in lane_rows(page, "not_started")] == ["PR1"]
    assert row_of(world, "PR2")["tracked"] == 0 and row_of(world, "PR2")["finished_on_list_at"] is None


# ------------------------------------------------------------- nothing moves it


def test_claude_reads_nothing_that_has_finished(tmp_path):
    world = World(tmp_path, ai={"enabled": True})
    asked(world, 1, 2)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    world.sync("01-02 13:00")
    conn = db.connect(world.config.cache_db_path)
    try:
        reading = ReadingPass(world.config, conn, analyst=object(), clock=lambda: at("01-02 13:00"))
        cases, _ = reading.due(force=True)
        assert [case.pr_id for case in cases] == ["PR2"]
        assert reading.due(only="PR1", force=True)[0] == []
    finally:
        conn.close()
    client = TestClient(create_app(world.config, sync_manager=SyncManager(world.config, run=lambda full: SyncStats()),
                                   background_sync=False, allowed_hosts=("testserver",), clock=lambda: at("01-02 13:00")))
    answer = client.post("/pr/PR1/read", headers=FETCH)
    assert answer.status_code == 409 and answer.text == "It has finished, and Claude reads only open pull requests."


@pytest.fixture
def site(tmp_path):
    """The app over a list where @bob merged PR1 an hour ago, I closed PR2 two hours ago, and PR3 and PR4 are open."""
    world = World(tmp_path, sessions={"notes_dir": "notes"})
    asked(world, 1, 2, 3, 4)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    close(world, "PR2", "01-02 11:00")
    world.sync("01-02 13:00")
    clock = {"now": at("01-02 13:00")}
    manager = SyncManager(world.config, run=lambda full: SyncStats())
    app = create_app(world.config, sync_manager=manager, background_sync=False, watch_sessions=False,
                     allowed_hosts=("testserver",), clock=lambda: clock["now"])
    return TestClient(app), world, clock, manager


def test_the_lane_comes_last_set_apart_with_rows_that_offer_only_what_suits_them(site):
    client, _, _, _ = site
    html = client.get("/").text
    assert html.index('id="lane-stalled"') < html.index('id="lane-finished"')
    lane = html.split('<details class="lane lane-finished" open data-key="lane:finished">')[1].split("</main>")[0]
    heading = lane.split("</summary>")[0]
    assert '<span class="finished-icon" role="img" aria-label="Recently finished">' in heading
    assert 'Recently finished <span class="count">2</span>' in heading
    assert "Merged or closed in the last day. Pin one to keep it here." in heading

    row = lane.split('data-id="PR1"')[1].split("</article>")[0]
    # GitHub's merged picture where the lane marker would be, which opens nothing, and says who did it.
    assert ('<span class="finished-mark is-merged" role="img" aria-label="Merged" title="Merged by @bob at 12:00 PM. '
            'A finished pull request stays here: it cannot be moved to a lane.">') in row
    # The picture alone says how it ended: no tag after the title repeats it.
    assert "Merged by @bob 1 hour ago." in row and "tag-merged" not in row
    assert ('<span class="leaves" title="It leaves the list in 23 hours, at 12:00 PM tomorrow, unless you pin it.">'
            "leaves in 23h</span>") in row
    # Clear where the Zz would be, then the pin. No lane menu, no snooze, no review, and no checks.
    assert 'action="/pr/PR1/clear"' in row and 'title="Clear: take it off the list now, and end its Claude terminal"' in row
    assert row.index('class="clear"') < row.index('class="pin"')
    assert 'title="Pin: keep it on the list until you unpin or clear it"' in row
    for absent in ("move-menu", 'class="snooze"', "claude-start", "review-menu", 'class="ci '):
        assert absent not in row, absent
    other = lane.split('data-id="PR2"')[1].split("</article>")[0]
    assert "finished-mark is-closed" in other and "tag-closed" not in other
    assert "You closed it 2 hours ago, without merging." in other

    # The open rows still offer a review, and no row's list of lanes offers this one.
    assert html.split('id="lane-not_started"')[1].count('class="claude claude-start"') == 2
    assert 'value="finished"' not in html
    # The list counts what is open.
    assert "2 pull requests" in html.split('<p class="summary">')[1].split("</p>")[0]


def test_search_and_the_filters_go_through_the_lane_too(site):
    client, _, _, _ = site
    summary = client.get("/?q=without+merging").text.split('<p class="summary">')[1].split("</p>")[0]
    assert "0 of 2 pull requests, and 1 recently finished." in summary
    page = client.get("/?q=without+merging").text
    assert "No pull requests match" not in page and 'data-id="PR2"' in page and 'data-id="PR1"' not in page
    assert "2 of 2 pull requests, and 2 recently finished." in client.get("/?author=alice").text


def test_nothing_moves_a_finished_row_and_nothing_moves_one_there(site):
    client, world, _, _ = site
    for path, form in (
        ("/pr/PR1/lane", {"lane": "your_turn"}), ("/pr/PR1/lane", {"lane": ""}), ("/pr/PR1/lane", {"lane": "snoozed"}),
        ("/pr/PR1/snooze", {"snoozed": "1"}), ("/pr/PR1/snooze", {"snoozed": "0"}),
        ("/pr/PR1/session", {"profile": "review"}), ("/pr/PR1/blank", {}), ("/pr/PR1/connect", {"session": SESSION}),
    ):
        answer = client.post(path, data=form, headers=FETCH)
        assert answer.status_code == 409, path
    assert "cannot be moved to a lane" in client.post("/pr/PR1/lane", data={"lane": "blocked"}, headers=FETCH).text
    assert "no Claude session can be started" in client.post("/pr/PR1/session", headers=FETCH).text
    answer = client.post("/pr/PR3/lane", data={"lane": "finished"}, headers=FETCH)
    assert answer.status_code == 409 and "goes there when it merges or closes" in answer.text
    assert not list(world.config.state_dir.rglob("*.json"))            # none of it changed anything of yours
    assert "/pr/PR1" in client.get("/").text.split('id="lane-finished"')[1]


def test_its_panels_are_served_and_say_how_it_ended_until_it_leaves(site):
    client, _, clock, _ = site
    details = client.get("/pr/PR1").text
    standing = details.split('<section class="standing"')[1].split("</section>")[0]
    assert "</span>Recently finished</p>" in standing and "Merged by @bob 1 hour ago." in standing
    assert "It leaves the list in 23 hours, at 12:00 PM tomorrow, unless you pin it." in standing
    assert "court-" not in standing and "Claude's reading" not in standing

    # The strip over its panels says the same, and the window takes it for one on the list, to open again.
    status = client.get("/pr/PR1/status").json()
    assert status == {
        "tracked": True, "lane": "finished", "lane_title": "Recently finished", "reason": "Merged by @bob 1 hour ago.",
        "finished": "merged", "times": "1h",
        "said": "Last updated 1 hour ago. It leaves the list in 23 hours, at 12:00 PM tomorrow, unless you pin it.",
        "review": "", "github": f"https://github.com/{CORE}/pull/1", "watching": "", "claude": None,
        "editor": "VS Code", "checkout": None,
    }
    hop = client.get("/pr/PR1/github", follow_redirects=False)
    assert hop.status_code == 302 and hop.headers["location"] == f"https://github.com/{CORE}/pull/1"
    claude = client.get("/pr/PR1/claude").text
    assert "It has merged, so none can be started or connected here." in claude and "Start review" not in claude
    assert "Connect a session you have" not in client.get("/pr/PR1/claude/picker").text
    notes = client.get("/pr/PR1/notes", headers={"Accept": "application/json"}).json()
    saved = client.post("/pr/PR1/notes", data={"text": "Shipped; follow up on the email", "base": notes["version"]}, headers=FETCH)
    assert saved.status_code == 200

    # Its time up, everything about it is gone, as for any pull request that leaves the list.
    clock["now"] = at("01-03 12:01")
    for path in ("/pr/PR1", "/pr/PR1/status", "/pr/PR1/claude", "/pr/PR1/claude/picker", "/pr/PR1/notes", "/pr/PR1/github"):
        assert client.get(path, follow_redirects=False).status_code == 404, path
    assert 'data-id="PR1"' not in client.get("/").text


def test_clearing_takes_it_off_the_list_now_and_for_good(site):
    client, world, clock, _ = site
    assert client.post("/pr/PR3/clear", headers=FETCH).status_code == 404       # open: there is nothing to clear
    assert client.post("/pr/PR1/clear", headers=FETCH).status_code == 204
    assert world.store.get(CORE, 1, sensitive=False).cleared_at == stamp("01-02 13:00")
    assert 'data-id="PR1"' not in client.get("/").text and client.get("/pr/PR1").status_code == 404
    assert client.post("/pr/PR1/clear", headers=FETCH).status_code == 404


def test_a_pin_set_there_keeps_it_and_unpinned_after_its_time_it_goes_at_once(site):
    client, _, clock, _ = site
    assert client.post("/pr/PR1/pin", data={"pinned": "1"}, headers=FETCH).status_code == 204
    clock["now"] = at("01-05 09:00")
    row = client.get("/").text.split('data-id="PR1"')[1].split("</article>")[0]
    assert '<span class="kept" title="Your pin keeps it on the list until you unpin or clear it.">kept by your pin</span>' in row
    assert 'aria-pressed="true" title="Unpin: it leaves the list once its time here is up"' in row
    assert client.post("/pr/PR1/pin", data={"pinned": "0"}, headers=FETCH).status_code == 204
    assert 'data-id="PR1"' not in client.get("/").text


def test_history_shows_one_in_the_lane_in_the_list(site):
    client, _, clock, _ = site
    part = client.get("/history?partial=1").text
    entry = part.split(f"{CORE}#1</span>")[0].rsplit('<li class="history-pr"', 1)[1]
    assert 'href="/pr/PR1" data-show-in-list' in entry and "<strong>Merged</strong>" in part
    clock["now"] = at("01-03 12:01")
    entry = client.get("/history?partial=1&day=2030-01-02").text.split(f"{CORE}#1</span>")[0].rsplit('<li class="history-pr"', 1)[1]
    assert f'href="https://github.com/{CORE}/pull/1"' in entry and "data-out" in entry


def test_the_pages_redraw_once_a_rows_time_is_up_with_nothing_else_changing(site):
    _, _, clock, manager = site
    assert manager.after_job() is False                 # the first look: nothing to compare with
    assert manager.after_job() is False
    clock["now"] = at("01-03 12:01")
    assert manager.after_job() is True
    assert manager.after_job() is False


def test_a_sensitive_one_is_masked_there_as_everywhere(tmp_path):
    advisory = "openedx/openedx-core-ghsa-1234-abcd"
    world = World(tmp_path)
    world.add(asked_of_me("PR8", 1, author="alice", asker="alice", when="01-01 09:00", repo=advisory, private=True,
                          title="fix: the secret flaw"), "review-requested:@me")
    world.sync("01-01 10:00")
    merge(world, "PR8", "01-02 12:00")
    world.sync("01-02 13:00")
    client = TestClient(create_app(world.config, sync_manager=SyncManager(world.config, run=lambda full: SyncStats()),
                                   background_sync=False, allowed_hosts=("testserver",), clock=lambda: at("01-02 13:00")))
    for path in ("/", "/pr/PR8", "/?group=repo", "/?group=advisory"):
        html = client.get(path).text
        assert "ghsa" not in html.lower() and "secret flaw" not in html, path
    row = client.get("/").text.split('id="lane-finished"')[1].split('data-id="PR8"')[1].split("</article>")[0]
    assert "Sensitive pull request, masked" in row and "Merged by @bob 1 hour ago." in row
    assert 'data-url="/pr/PR8/github"' in client.get("/").text
    hop = client.get("/pr/PR8/github", follow_redirects=False)
    assert hop.status_code == 302 and hop.headers["location"] == f"https://github.com/{advisory}/pull/1"


def test_a_merge_in_the_github_panel_moves_its_row_into_the_lane_at_once(tmp_path):
    world = World(tmp_path)
    asked(world, 1, 2)
    world.sync("01-01 10:00")
    when = {"now": "01-02 12:01"}

    def refresh(pr_id):
        conn = db.connect(world.config.cache_db_path)
        try:
            syncer = Syncer(world.config, conn, world.github, store=world.store)
            syncer.now = stamp(when["now"])
            return syncer.refresh(pr_id)
        finally:
            conn.close()

    manager = SyncManager(world.config, run=lambda full: SyncStats(), refresh=refresh)
    client = TestClient(create_app(world.config, sync_manager=manager, background_sync=False, allowed_hosts=("testserver",),
                                   clock=lambda: at(when["now"])))
    merge(world, "PR1", "01-02 12:00", actor="me")
    answer = client.post("/refresh", data={"repo": CORE, "number": "1"})
    assert answer.json() == {"tracked": True, "id": "PR1", "changed": True}
    assert 'data-id="PR1"' in client.get("/").text.split('id="lane-finished"')[1]
    status = client.get("/pr/PR1/status").json()
    assert (status["tracked"], status["lane"], status["reason"]) == (True, "finished", "You merged it 1 minute ago.")

    # In the lane, it is fetched again the same way: a comment there keeps it longer.
    world.change("PR1", "01-02 12:30", comment("C1", "carol", "01-02 12:30"))
    when["now"] = "01-02 12:31"
    answer = client.post("/refresh", data={"repo": CORE, "number": "1"})
    assert answer.json() == {"tracked": True, "id": "PR1", "changed": True}
    assert standing(world, "01-02 12:31")["PR1"].leaves_at == stamp("01-03 12:30")
    # Once its time is up, it is not.
    when["now"] = "01-03 12:31"
    assert client.post("/refresh", data={"repo": CORE, "number": "1"}).status_code == 404


def test_the_list_command_shows_the_lane_last(tmp_path, capsys):
    world = World(tmp_path)
    asked(world, 1, 2)
    world.sync("01-01 10:00")
    merge(world, "PR1", "01-02 12:00")
    world.sync("01-02 13:00")
    conn = db.connect(world.config.cache_db_path)
    try:
        asked_for = Namespace(group_by="none", role=None, repo=None, label=None, author=None, lane=None, show_sensitive=False)
        assert cli.run_list(conn, world.config, world.store, asked_for, now=at("01-02 13:00")) == 0
        out = capsys.readouterr().out
        assert out.splitlines()[0] == "1 of 1 pull requests, and 1 recently finished, synced just now."
        assert out.endswith(
            "\nRecently finished (1)  Merged or closed in the last day. Pin one to keep it here.\n"
            f"  {CORE}#1  Pull request 1  @alice  1h ago  [merged, leaves in 23h]\n"
            "      Merged by @bob 1 hour ago.\n"
        )
        asked_for.lane = "finished"
        assert cli.run_list(conn, world.config, world.store, asked_for, now=at("01-02 13:00")) == 0
        assert "Not started" not in capsys.readouterr().out
    finally:
        conn.close()


# ------------------------------------------------------ its Claude terminals


class FakeTerminals:
    """Terminals that are only names: which sessions have one running, and which were ended."""

    def __init__(self) -> None:
        self.running: set[str] = set()
        self.ended: list[str] = []
        self.revision = 0

    def live(self) -> frozenset[str]:
        return frozenset(self.running)

    def close(self, session_id: str) -> bool:
        had = session_id in self.running
        self.running.discard(session_id)
        self.ended.append(session_id)
        self.revision += 1
        return had

    def has_keyboard(self, session_id: str) -> bool:
        return False

    def focus(self, session_id, page, focused) -> None:
        pass

    def adopt(self) -> frozenset[str]:
        return frozenset()

    def let_go(self) -> None:
        pass


def test_a_rows_claude_terminal_ends_as_it_leaves_unless_one_on_the_list_has_the_session_too(tmp_path):
    world = SessionsWorld(tmp_path)
    github = FakeGitHub()
    for number in (2, 5, 6, 7):
        github.add_pr(pr_node(f"PR{number}", CORE, number, reviewRequests={"nodes": [{"requestedReviewer": user("me")}]},
                              createdAt="2029-12-31T09:00:00Z", updatedAt="2029-12-31T09:00:00Z"), "review-requested:@me")

    def sync(when):
        conn = db.connect(world.config.cache_db_path)
        try:
            syncer = Syncer(world.config, conn, github)
            syncer.now = when
            syncer.run()
        finally:
            conn.close()

    sync("2030-01-01T11:00:00Z")
    terminals = FakeTerminals()
    clock = {"now": datetime(2030, 1, 1, 12, 5, tzinfo=timezone.utc)}
    manager = SyncManager(world.config, run=lambda full: SyncStats())
    client = TestClient(create_app(
        world.config, sync_manager=manager, session_manager=world.manager, terminal_manager=terminals,
        background_sync=False, watch_sessions=False, allowed_hosts=("testserver",), clock=lambda: clock["now"],
    ))
    sessions = {}
    for pr_id in ("PR2", "PR5", "PR7"):
        assert client.post(f"/pr/{pr_id}/session", headers=FETCH).status_code == 204
        (sessions[pr_id],) = [session.id for session in world.manager.store.for_pr(pr_id)]
    world.manager.store.link(sessions["PR5"], "PR6", "review")      # PR5's session is PR6's too, which stays open
    terminals.running = set(sessions.values())

    for number in (2, 5, 7):
        ended = {"__typename": "MergedEvent", "id": f"M{number}", "actor": user("bob"), "createdAt": "2030-01-01T12:00:00Z"}
        github.prs[f"PR{number}"].update(prState="MERGED", mergedAt="2030-01-01T12:00:00Z", closedAt="2030-01-01T12:00:00Z",
                                         updatedAt="2030-01-01T12:00:00Z", timelineItems={"totalCount": 1, "nodes": [ended]})
    sync("2030-01-01T12:01:00Z")
    manager.after_job()
    assert terminals.ended == []                        # in the lane, each is there to carry on in

    # Cleared, its terminal ends. The session is kept, to be resumed.
    assert client.post("/pr/PR2/clear", headers=FETCH).status_code == 204
    assert terminals.ended == [sessions["PR2"]] and world.manager.store.get(sessions["PR2"]) is not None
    # One that another pull request on the list has goes on.
    assert client.post("/pr/PR5/clear", headers=FETCH).status_code == 204
    assert terminals.ended == [sessions["PR2"]] and sessions["PR5"] in terminals.running

    # Its time up, the next job ends the last one's terminal, and has the pages redraw.
    clock["now"] = datetime(2030, 1, 2, 12, 1, tzinfo=timezone.utc)
    assert manager.after_job() is True
    assert terminals.ended == [sessions["PR2"], sessions["PR7"]] and terminals.running == {sessions["PR5"]}
    # Its sessions still show on the terminal's page, as a session of a pull request no longer on the list.
    assert client.get(f"/session/{sessions['PR7']}/terminal").status_code == 200


def test_its_sessions_are_there_to_look_back_at_and_no_more_join_them(tmp_path):
    world = SessionsWorld(tmp_path)
    github = FakeGitHub()
    github.add_pr(pr_node("PR2", CORE, 2, reviewRequests={"nodes": [{"requestedReviewer": user("me")}]},
                          createdAt="2029-12-31T09:00:00Z", updatedAt="2029-12-31T09:00:00Z"), "review-requested:@me")
    conn = db.connect(world.config.cache_db_path)
    try:
        Syncer(world.config, conn, github).run()
    finally:
        conn.close()
    client = TestClient(create_app(
        world.config, sync_manager=SyncManager(world.config, run=lambda full: SyncStats()), session_manager=world.manager,
        background_sync=False, watch_sessions=False, allowed_hosts=("testserver",),
        clock=lambda: datetime(2030, 1, 1, 13, 0, tzinfo=timezone.utc),
    ))
    assert client.post("/pr/PR2/session", headers=FETCH).status_code == 204
    (session,) = world.manager.store.all()
    ended = {"__typename": "ClosedEvent", "id": "C2", "actor": user("bob"), "createdAt": "2030-01-01T12:00:00Z"}
    github.prs["PR2"].update(prState="CLOSED", closedAt="2030-01-01T12:00:00Z", updatedAt="2030-01-01T12:00:00Z",
                             timelineItems={"totalCount": 1, "nodes": [ended]})
    conn = db.connect(world.config.cache_db_path)
    try:
        Syncer(world.config, conn, github).run()
    finally:
        conn.close()

    # Its row still shows the session, which opens as before, and the strip still knows which it is.
    row = client.get("/").text.split('id="lane-finished"')[1].split('data-id="PR2"')[1].split("</article>")[0]
    assert f'data-terminal="{session.id}"' in row and "review-menu" not in row
    assert client.get("/pr/PR2/status").json()["review"] == session.id
    # Its list of sessions offers no new one, and no way to connect another.
    bar = client.get("/pr/PR2/claude/picker", params={"session": session.id}).text
    assert f'data-pick="{session.id}"' in bar
    assert "New review" not in bar and "Blank session" not in bar and "Connect a session you have" not in bar
    terminal = client.get(f"/session/{session.id}/terminal", params={"pr": "PR2"}).text
    assert 'id="picker"' in terminal and f"{CORE}#2" in terminal
    assert 'id="connect-dialog"' not in terminal and 'id="review-dialog"' not in terminal
