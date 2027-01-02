"""How the board is laid out: collapsible lanes, Stalled, snoozed rows at the foot of their lane, search, and who is
blocking."""

import json
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from review_docket import db
from review_docket.ai import ReadingPass
from review_docket.config import parse_config
from review_docket.sessions import SessionStore
from review_docket.state import StateStore
from review_docket.sync import Syncer, SyncStats
from review_docket.views import Filters, build_board, title_type
from review_docket.web import SyncManager, create_app

from .fakes import FakeGitHub, pr_node, sized
from .test_ai import FakeAnalyst, a_cache, comment, review

# The snooze button says what it is and whether it is on in words that are not shown: the button is a picture.
SNOOZE = 'aria-label="Snooze" aria-pressed="false"'
WAKE = 'aria-label="Snooze" aria-pressed="true" title="Wake'
CORE = "openedx/openedx-core"
ADVISORY = "openedx/openedx-core-ghsa-1234-abcd"
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
FETCH = {"X-Requested-With": "fetch"}
ME = {"__typename": "User", "login": "me"}
ASKED = {"nodes": [{"requestedReviewer": ME}]}
APPROVED_BY_ME = {
    "viewerLatestReview": {"reviewState": "APPROVED", "submittedAt": "2026-12-09T00:00:00Z", "reviewCommit": {"oid": "sha-5"}},
    "latestOpinionatedReviews": {"nodes": [{"author": ME, "reviewState": "APPROVED", "submittedAt": "2026-12-09T00:00:00Z"}]},
}


def a_board(tmp_path, **settings):
    """Two fresh review requests, three that nobody has touched since October, and one blocked on other reviewers."""
    config = parse_config({"ai": {"enabled": True, "sensitive": True}, **settings}, base_dir=tmp_path)
    github = FakeGitHub()
    github.add_pr(pr_node("PR1", CORE, 1, title="Fresh parser fix", updatedAt="2026-12-09T00:00:00Z", reviewRequests=ASKED), "review-requested:@me")
    github.add_pr(pr_node("PR2", CORE, 2, title="Fresh cache layer", updatedAt="2026-11-20T00:00:00Z", reviewRequests=ASKED), "review-requested:@me")
    for number, title in ((3, "Old import rewrite"), (4, "Old docs cleanup"), (6, "Old pinned experiment")):
        github.add_pr(
            pr_node(f"PR{number}", CORE, number, title=title, createdAt="2026-09-01T00:00:00Z", updatedAt="2026-10-01T00:00:00Z", reviewRequests=ASKED),
            "review-requested:@me",
        )
    github.add_pr(
        pr_node(
            "PR5", CORE, 5, title="Approved but waiting", updatedAt="2026-12-09T00:00:00Z", headRefOid="sha-5",
            reviewRequests={"nodes": [
                {"requestedReviewer": {"__typename": "User", "login": "bob<script>"}},
                {"requestedReviewer": {"__typename": "Team", "slug": "core", "organization": {"login": "openedx"}}},
            ]},
            **APPROVED_BY_ME,
        ),
        "reviewed-by:@me",
    )
    github.add_pr(
        pr_node("PR7", ADVISORY, 1, title="Secret fix", private=True, updatedAt="2026-12-09T00:00:00Z", reviewRequests=ASKED),
        "review-requested:@me",
    )
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    manager = SyncManager(config, run=lambda full: SyncStats(), read=lambda only, force, progress: None)
    app = create_app(config, sync_manager=manager, background_sync=False, watch_sessions=False,
                     allowed_hosts=("testserver",), clock=lambda: NOW)
    return TestClient(app), config, conn


def lane(html, name, following=None):
    rest = html.split(f'id="lane-{name}"')[1]
    return rest.split(f'id="lane-{following}"')[0] if following else rest


def snoozed_of(lane_html):
    """A lane's rows that are awake, and those snoozed at the foot of it."""
    before, _, after = lane_html.partition('<details class="fold fold-snoozed"')
    return before, after


# ------------------------------------------------------------------ lanes


def test_every_lane_with_rows_can_be_collapsed_and_remembers_itself_by_name(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    for name in ("blocked", "not_started"):
        assert f'<details class="lane lane-{name}" open data-key="lane:{name}">' in html
    # Its heading is the handle, and still carries the count, so a closed lane says how much is in it.
    assert '<summary class="lane-head">' in html
    assert 'Not started <span class="count">3</span>' in html and 'Stalled <span class="count">3</span>' in html
    # A lane with nothing in it has nothing to collapse.
    assert '<section class="lane lane-your_turn lane-empty"' in html
    assert '<details class="lane lane-your_turn"' not in html


def test_hidden_labels_are_kept_but_leave_the_rows_and_the_labels_to_filter_and_group_by(tmp_path):
    """Labels a bot puts on every pull request, say: still fetched and kept, but the list does not show them."""
    client, _, conn = a_board(tmp_path, status={"hidden_labels": ["open-source-*", "Core Contributor", "blocked-*"]})
    conn.executemany(
        "INSERT INTO pr_labels (pr_id, name, color) VALUES (?, ?, '')",
        [("PR1", "open-source-contribution"), ("PR1", "core contributor"), ("PR1", "bug"), ("PR2", "core contributor"),
         ("PR2", "blocked-upstream")],
    )
    conn.commit()
    html = client.get("/").text
    # Not on the rows, and not among the labels to filter by: the one left on show is.
    assert '<a class="chip chip-label" href="/?label=bug">bug</a>' in row_of(html, "PR1")
    for hidden in ("open-source-contribution", "core contributor", "core+contributor"):
        assert hidden not in html
    assert html.count('href="/?label=bug"') == 2          # the row's chip and the filter's entry
    # A hidden label that says blocked is no chip or filter either, but the row still says it is why.
    blocked = row_of(html, "PR2")
    assert "label=blocked-upstream" not in html and 'class="chip chip-label"' not in blocked
    assert "Labeled “blocked-upstream”." in blocked and 'data-id="PR2"' in lane(html, "blocked", "not_started")
    # Nor a group of its own: a row with only hidden labels has none.
    grouped = client.get("/", params={"group": "label"}).text
    assert "core contributor" not in grouped and "No labels" in grouped
    # Still kept: the details give every label, and a hidden one still says blocked.
    details = client.get("/pr/PR1?partial=1").text
    assert all(name in details.split("<dt>Labels</dt>")[1].split("</dd>")[0]
               for name in ("bug", "core contributor", "open-source-contribution"))
    # And an address that names one, from before it was hidden, still lets its rows through.
    named = client.get("/", params={"label": "core contributor"}).text
    assert 'data-id="PR1"' in named and 'data-id="PR2"' in named and 'data-id="PR4"' not in named


def test_group_by_is_one_button_that_names_the_grouping_and_opens_the_choices(tmp_path):
    client, _, _ = a_board(tmp_path)
    view = client.get("/").text.split('<div class="view">')[1]
    menu = view.split('<details class="group-menu">')[1].split("</details>")[0]
    # Ungrouped, it says so, in the button's own colors. Its caret says it opens a list.
    summary = menu.split("<summary")[1].split("</summary>")[0]
    assert summary.startswith(' class="group-pick" title="Group each lane by epic, stack, advisory, label, or repository">')
    assert 'Group by <span class="group-value">Nothing</span><svg class="icon icon-caret"' in summary
    # The list names what it is for, and offers each way, the one in use marked with a check.
    choices = menu.split('<div class="group-choices" role="group" aria-label="Group each lane by">')[1]
    assert choices.lstrip().startswith('<p class="group-head" aria-hidden="true">Group each lane by</p>')
    assert re.findall(r'<a class="choice" href="([^"]*)"', choices) == [
        "/", "/?group=epic", "/?group=stack", "/?group=advisory", "/?group=label", "/?group=repo",
    ]
    assert choices.count('aria-current="true"') == 1 and choices.count("icon-check") == 1
    assert '<a class="choice" href="/" aria-current="true"><span class="group-tick"><svg class="icon icon-check"' in choices
    # The six words it replaces are gone.
    assert 'class="segmented"' not in view
    # Grouped, the button names the grouping, in the saturated color, and the check moves.
    grouped = client.get("/", params={"group": "repo", "author": "bob"}).text.split('<details class="group-menu">')[1]
    assert '<summary class="group-pick is-grouped"' in grouped
    assert 'Group by <span class="group-value">Repository</span>' in grouped
    assert '<a class="choice" href="/?group=repo&amp;author=bob" aria-current="true"><span class="group-tick"><svg' in grouped
    # Each way keeps the filters in use.
    assert '<a class="choice" href="/?author=bob"><span class="group-tick"></span>Nothing</a>' in grouped
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    assert ".group-menu > summary.is-grouped, .group-menu > summary.is-grouped .group-value { color: var(--iris);" in css
    # It and the three buttons keep to the right, on a line of their own too in a narrow list, so its list hangs from
    # its right edge at every width.
    assert ".view { display: flex; align-items: center; justify-content: flex-end; gap: 0.75rem; flex-wrap: wrap; margin-left: auto; }" in css
    narrow = css.split("@media (max-width: 640px)")[1].split("\n}\n")[0]
    assert ".group-choices" not in narrow


def test_expand_all_and_collapse_all_are_pictures_beside_group_by(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    view = html.split('<div class="view">')[1]
    assert view.index('aria-label="Group each lane by"') < view.index(
        '<div class="fold-all" role="group" aria-label="How the lanes are shown">'
    )
    # What each does is said to the pointer and to a screen reader, not on show.
    assert ('<button type="button" data-fold-all="open" aria-label="Expand all" title="Expand all: open every lane and group">'
            '<svg class="icon icon-expand-all"') in view
    assert ('<button type="button" data-fold-all="closed" aria-label="Collapse all" title="Collapse all: close every lane and group">'
            '<svg class="icon icon-collapse-all"') in view
    assert ">Expand all<" not in html and ">Collapse all<" not in html
    # With no rows on show, there is nothing to open or close.
    assert "data-fold-all" not in client.get("/", params={"q": "no such pull request"}).text


def test_the_switch_for_explanations_comes_before_expand_all_pressed_and_is_kept_by_the_browser(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    group = html.split('<div class="fold-all" role="group" aria-label="How the lanes are shown">')[1].split("</div>")[0]
    # A switch, drawn pressed, since explanations show to begin with: the page's script lets it go if this browser
    # hides them. Both of its pictures are there, for the stylesheet to show one.
    assert group.index('class="explain-switch" data-explain aria-pressed="true" aria-label="Explanations"') < (
        group.index('data-fold-all="open"')
    )
    assert '<svg class="icon icon-explained"' in group and '<svg class="icon icon-terse"' in group
    # Whether this browser hides them is said before the page is drawn: a script in its head, not deferred.
    head = html.split("<body")[0]
    assert '<script src="/static/list-view.js?v=' in head
    assert head.split('src="/static/list-view.js')[0].rsplit("<script", 1)[1].strip() == ""
    assert client.get("/static/list-view.js").status_code == 200
    # Its key is in the list of keys.
    assert "<dt><kbd>w</kbd></dt><dd>Hide why each pull request is in its lane" in html
    # With no rows on show, there is nothing to hide.
    assert "data-explain" not in client.get("/", params={"q": "no such pull request"}).text
    # The switch takes the highlight while they show, from the page's class, so it is right before the script runs.
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    assert ":root:not(.explanations-hidden) .fold-all .explain-switch { color: var(--iris);" in css
    # While they are hidden, the selected row still gives its own, with its binoculars back in the sentence.
    assert ".explanations-hidden .row .reason, .explanations-hidden .lane-head .hint { display: none; }" in css
    assert ".explanations-hidden .row.is-cursor .reason { display: block; }" in css
    assert ".explanations-hidden .row.is-cursor .watching-sub { display: none; }" in css
    # In a narrow list, a row's times and checks always show: no rule for hidden explanations is left there to take
    # their place. Above it, a row is laid out the same with explanations hidden, and needs no rules of its own.
    narrow = css.split("@media (max-width: 640px)")[1].split("\n}\n")[0]
    assert not [line for line in narrow.splitlines() if line.strip().startswith(".explanations-hidden")]
    assert "@media (min-width: 641px) and (max-width: 960px)" not in css


# ---------------------------------------------------------------- stalled


def test_rows_quiet_for_four_weeks_move_to_stalled_whatever_lane_they_were_in(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    unstarted = lane(html, "not_started", "stalled")
    assert "Fresh parser fix" in unstarted and "Fresh cache layer" in unstarted       # three weeks quiet is not four
    stalled = lane(html, "stalled")
    assert all(title in stalled for title in ("Old import rewrite", "Old docs cleanup", "Old pinned experiment"))
    assert "Quiet for 10 weeks. Before that: your review was requested" in stalled
    # No lane folds its quiet rows away any more: they are in Stalled.
    assert "with no activity in the last" not in html and "fold-snoozed" not in html
    assert "7 pull requests" in html


def test_a_pinned_row_never_stalls(tmp_path):
    client, _, _ = a_board(tmp_path)
    client.post("/pr/PR6/pin", content="pinned=1", headers=FETCH)
    html = client.get("/").text
    assert "Old pinned experiment" in lane(html, "not_started", "stalled") and "Old pinned experiment" not in lane(html, "stalled")
    assert 'Stalled <span class="count">2</span>' in html


def test_a_row_with_a_claude_session_you_touched_lately_stays_out_of_stalled(tmp_path):
    client, config, conn = a_board(tmp_path)
    sessions = SessionStore(config.sessions_db_path)
    sessions.add(id="11111111-1111-1111-1111-111111111111", pr_id="PR3", repo=CORE, number=3, is_sensitive=0, name="Review", profile="review",
                 profile_label="Review", model="opus", effort="high", permission_mode="auto", state="finished",
                 created_at="2026-12-10T00:00:00Z", started_at="2026-12-10T00:00:00Z", finished_at="2026-12-10T00:10:00Z", cwd="/notes")
    store = StateStore(config.state_dir, config.local_state_dir)
    board = build_board(conn, config, store, Filters(), now=NOW, sessions=sessions.by_pr())
    in_hand = next(found for found in board.lanes if found.key == "your_turn")   # a review in hand is your turn
    assert [row.title for group in in_hand.groups for row in group.rows] == ["Old import rewrite"]

    # A session nobody has touched for as long is no reason to keep the row out of Stalled.
    sessions.update("11111111-1111-1111-1111-111111111111", created_at="2026-10-02T00:00:00Z", started_at="2026-10-02T00:00:00Z", finished_at="2026-10-02T00:10:00Z")
    board = build_board(conn, config, store, Filters(), now=NOW, sessions=sessions.by_pr())
    stalled = next(found for found in board.lanes if found.key == "stalled")
    assert "Old import rewrite" in [row.title for group in stalled.groups for row in group.rows]


def test_a_stalled_row_claude_reads_as_waiting_on_you_comes_back_to_your_turn(tmp_path):
    config = parse_config({"ai": {"enabled": True}}, base_dir=tmp_path)
    github = FakeGitHub()
    github.add_pr(
        pr_node(
            "PR1", CORE, 1, title="Waiting on me since October", updatedAt="2026-10-02T00:00:00Z",
            viewerLatestReview={"reviewState": "CHANGES_REQUESTED", "submittedAt": "2026-10-01T00:00:00Z", "reviewCommit": {"oid": "sha-1"}},
            latestOpinionatedReviews={"nodes": [{"author": ME, "reviewState": "CHANGES_REQUESTED", "submittedAt": "2026-10-01T00:00:00Z"}]},
            timelineItems={"totalCount": 2, "nodes": [
                review("E1", "me", "2026-10-01T00:00:00Z", "CHANGES_REQUESTED", "Please fix the parser."),
                comment("E2", "alice", "2026-10-02T00:00:00Z", "Fixed, ready for another look."),
            ]},
        ),
        "reviewed-by:@me",
    )
    github.add_pr(
        pr_node("PR2", CORE, 2, title="Unstarted since October", createdAt="2026-09-01T00:00:00Z", updatedAt="2026-10-02T00:00:00Z", reviewRequests=ASKED),
        "review-requested:@me",
    )
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    store = StateStore(config.state_dir, config.local_state_dir)

    def lanes():
        board = build_board(conn, config, store, Filters(), now=NOW)
        return {found.key: found for found in board.lanes}

    # By the rules alone both have stalled.
    assert lanes()["stalled"].count == 2 and lanes()["your_turn"].count == 0

    ReadingPass(config, conn, FakeAnalyst(next_move="you", confidence="high", reason="Alice says it is ready.")).run(only="PR1")
    mine = lanes()["your_turn"]
    assert [row.title for group in mine.groups for row in group.rows] == ["Waiting on me since October"]
    assert mine.groups[0].rows[0].status.reason == "Quiet for 10 weeks. Alice says it is ready."
    assert lanes()["stalled"].count == 1


@pytest.mark.parametrize("days, stalled", [(7, ["Fresh cache layer"]), (28, []), (84, None)])
def test_how_long_it_takes_to_stall_follows_the_setting(tmp_path, days, stalled):
    client, _, _ = a_board(tmp_path, status={"stalled_after_days": days})
    html = client.get("/").text
    if stalled is None:
        # The oldest here went quiet ten weeks ago, not twelve.
        assert 'class="lane lane-stalled lane-empty"' in html
    else:
        assert all(title in lane(html, "stalled") for title in (*stalled, "Old import rewrite"))
        assert "Fresh parser fix" in lane(html, "not_started", "stalled")                  # two days quiet stalls under none


# --------------------------------------------------------------- order within a lane


def test_your_turn_puts_the_longest_wait_first_and_every_other_lane_the_latest_activity(tmp_path):
    config = parse_config({}, base_dir=tmp_path)
    github = FakeGitHub()

    def approved_by_me(number, title, approved, updated):
        """One you approved and nothing stands in the way of: Ready to merge, waiting since your approval."""
        mine = {"author": ME, "reviewState": "APPROVED", "submittedAt": approved}
        github.add_pr(
            pr_node(
                f"PR{number}", CORE, number, title=title, updatedAt=updated, reviewDecision="APPROVED",
                viewerLatestReview={**mine, "reviewCommit": {"oid": f"sha-{number}"}},
                latestOpinionatedReviews={"nodes": [mine]},
            ),
            "reviewed-by:@me",
        )

    def back_to_me(number, title, changes, reply):
        """One where the author answered your changes: Your turn, waiting since their reply."""
        github.add_pr(
            pr_node(
                f"PR{number}", CORE, number, title=title, updatedAt=reply,
                viewerLatestReview={"reviewState": "CHANGES_REQUESTED", "submittedAt": changes, "reviewCommit": {"oid": f"sha-{number}"}},
                latestOpinionatedReviews={"nodes": [{"author": ME, "reviewState": "CHANGES_REQUESTED", "submittedAt": changes}]},
                timelineItems={"totalCount": 2, "nodes": [
                    review(f"E{number}a", "me", changes, "CHANGES_REQUESTED", "Please fix the parser."),
                    comment(f"E{number}b", "alice", reply, "Fixed, ready for another look."),
                ]},
            ),
            "reviewed-by:@me",
        )

    # Ready to merge: the one approved longest ago has been quiet since, while the other saw activity yesterday.
    approved_by_me(1, "Approved long ago", "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z")
    approved_by_me(2, "Approved lately", "2026-12-05T00:00:00Z", "2026-12-10T00:00:00Z")
    # Not started: a request for your review, and a newer one of your own that nobody has been asked to review.
    github.add_pr(pr_node("PR3", CORE, 3, title="Asked of me", updatedAt="2026-12-03T00:00:00Z", reviewRequests=ASKED), "review-requested:@me")
    github.add_pr(
        pr_node("PR4", CORE, 4, title="My own, unasked", author={"login": "me"}, viewerDidAuthor=True, updatedAt="2026-12-09T00:00:00Z"),
        "author:@me",
    )
    # Your turn: the longer wait comes first, though the other was answered more recently.
    back_to_me(5, "Waiting on me longer", "2026-12-01T00:00:00Z", "2026-12-04T00:00:00Z")
    back_to_me(6, "Waiting on me lately", "2026-12-02T00:00:00Z", "2026-12-08T00:00:00Z")
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    store = StateStore(config.state_dir, config.local_state_dir)

    board = build_board(conn, config, store, Filters(), now=NOW)
    titles = {found.key: [row.title for group in found.groups for row in group.rows] for found in board.lanes}
    assert titles["your_turn"] == ["Waiting on me longer", "Waiting on me lately"]
    assert titles["ready"] == ["Approved lately", "Approved long ago"]
    assert titles["not_started"] == ["My own, unasked", "Asked of me"]

    # A pin still leads its lane, whatever the order of the rest.
    store.set_pinned(CORE, 1, sensitive=False, pinned=True)
    board = build_board(conn, config, store, Filters(), now=NOW)
    ready = next(found for found in board.lanes if found.key == "ready")
    assert [row.title for group in ready.groups for row in group.rows] == ["Approved long ago", "Approved lately"]


# --------------------------------------------------------------- blockers


def test_a_blocked_row_names_who_it_waits_on(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    blocked = lane(html, "blocked", "not_started")
    assert "/pr/PR5" in blocked
    assert '<span class="blockers-label">Waiting on</span>' in blocked
    assert '<strong class="blocker">@bob&lt;script&gt;</strong>' in blocked       # a name from GitHub, escaped like any other
    assert '<strong class="blocker">openedx/core</strong>' in blocked               # a team has no @
    assert "GitHub needs another approval. It is waiting on review from" in blocked  # the sentence is still there
    assert 'class="blockers"' not in lane(html, "not_started", "stalled")                      # only blocked rows carry it
    assert '<strong class="blocker">openedx/core</strong>' in client.get("/pr/PR5").text


def test_a_reading_that_blocks_a_row_names_the_people_in_it(tmp_path):
    client, config, conn = a_board(tmp_path)
    analyst = FakeAnalyst(next_move="outside", confidence="high", waiting_on="@carol and @dave's reviews, then a rebase", reason="Carol and Dave must reply first.")
    ReadingPass(config, conn, analyst).run(only="PR1")
    blocked = lane(client.get("/").text, "blocked", "not_started")
    assert "/pr/PR1" in blocked
    assert '<strong class="blocker">@carol</strong><strong class="blocker">@dave</strong>' in blocked
    assert "then a rebase" not in blocked.split("Carol and Dave must reply first.")[0].split("/pr/PR1")[1]

    # With nobody named, what it waits on is the thing to scan for.
    analyst.answer.update(waiting_on="the 4.2 release of django-waffle", reason="It needs the release.")
    ReadingPass(config, conn, analyst).run(only="PR2", force=True)
    assert '<strong class="blocker">the 4.2 release of django-waffle</strong>' in client.get("/").text


def test_a_masked_row_shows_people_but_not_what_claude_said_it_waits_on(tmp_path):
    client, config, conn = a_board(tmp_path)
    analyst = FakeAnalyst(next_move="outside", confidence="high", waiting_on="the embargo date for the SQL injection", reason="Bob says it waits on the embargo.")
    ReadingPass(config, conn, analyst).run(only="PR7")
    html = client.get("/").text
    assert "/pr/PR7" in lane(html, "blocked", "not_started")
    assert "embargo" not in html and "SQL" not in html
    analyst.answer.update(waiting_on="@erin on the security team, about the embargo")
    ReadingPass(config, conn, analyst).run(only="PR7", force=True)
    html = client.get("/").text
    assert '<strong class="blocker">@erin</strong>' in html and "embargo" not in html
    client.post("/sensitive", content="show=1", headers=FETCH)
    assert "Bob says it waits on the embargo." in client.get("/").text


# ------------------------------------------------------- masked rows and GitHub


def test_a_masked_row_still_opens_its_page_on_github_without_naming_it(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    masked = html.split('data-id="PR7"')[1].split("</article>")[0]
    assert 'data-url="/pr/PR7/github"' in html                          # so the g key works on it too
    assert '<a class="out" href="/pr/PR7/github" target="_blank" rel="noopener" data-beside>GitHub</a>' in masked
    assert "ghsa" not in html                                           # the address gives nothing away
    assert '<a href="/pr/PR7/github" target="_blank" rel="noopener" data-beside>Open on GitHub</a>' in client.get("/pr/PR7").text

    sent = client.get("/pr/PR7/github", follow_redirects=False)
    assert (sent.status_code, sent.headers["location"]) == (302, f"https://github.com/{ADVISORY}/pull/1")
    assert client.get("/pr/NOPE/github", follow_redirects=False).status_code == 404

    # A row that is not masked links straight to GitHub, as before.
    assert f'href="https://github.com/{CORE}/pull/1"' in html
    client.post("/sensitive", content="show=1", headers=FETCH)
    assert f'href="https://github.com/{ADVISORY}/pull/1"' in client.get("/").text


def test_a_rows_repository_shows_only_the_pull_requests_in_it(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    link = '<a class="ref-repo" href="/?repo=openedx%2Fopenedx-core" title="Show only pull requests in openedx/openedx-core">'
    assert f'<span class="ref">{link}openedx/openedx-core</a>#1<span class="ci ci-pass"' in row_of(html, "PR1")
    # Another filter stays as it was.
    assert 'href="/?role=reviewer&amp;repo=openedx%2Fopenedx-core"' in row_of(client.get("/?role=reviewer").text, "PR1")
    # A masked row's repository is a secret, so its reference stays words.
    assert '<span class="ref">(sensitive)<' in row_of(html, "PR7") and "ref-repo" not in row_of(html, "PR7")

    shown = client.get("/?repo=openedx%2Fopenedx-core").text
    assert 'data-id="PR1"' in shown and 'data-id="PR7"' not in shown


def test_the_way_to_github_only_ever_leads_to_github(tmp_path):
    client, _, conn = a_board(tmp_path)
    conn.execute("UPDATE pull_requests SET url = 'https://evil.example/phish' WHERE id = 'PR7'")
    conn.commit()
    assert client.get("/pr/PR7/github", follow_redirects=False).status_code == 404
    assert "/pr/PR7/github" not in client.get("/").text


# ------------------------------------------------------------------ move


def move_menu(html, pr_id):
    """A row's list of lanes to move it to, hung from its lane marker."""
    return row_of(html, pr_id).split('<details class="move-menu">')[1].split("</details>")[0]


def test_a_rows_lane_marker_opens_the_lanes_it_can_be_moved_to(tmp_path):
    client, _, _, _ = a_turn_of_mine(tmp_path)
    html = client.get("/").text
    menu = move_menu(html, "PR1")
    # The marker is the button, and says what it is and what it does, with its key.
    summary = menu.split("</summary>")[0]
    assert 'aria-label="Your turn. Move to another lane"' in summary and "(m)" in summary
    assert '<span class="court court-your_turn"' in summary
    # Every other lane, each with its marker, in the order of the page. Not Snoozed: the snooze button is that.
    offered = re.findall(r'name="lane" value="([a-z_]*)"', menu)
    assert offered == ["ready", "their_turn", "blocked", "not_started", "stalled"]
    assert menu.count('action="/pr/PR1/lane" data-async') == 5 and '<span class="court court-ready"' in menu
    # Where it is now is marked, and not offered. Nothing to hand back to the rules: they put it there.
    assert '<p class="choice is-current" aria-current="true"><span class="court court-your_turn"' in menu
    assert "Your turn</span><span class=\"choice-how\">where it is" in menu
    assert 'name="lane" value="">' not in menu and "Back to" not in menu and "tag-moved" not in row_of(html, "PR1")
    assert "A lane you choose holds until someone next acts on the pull request." in menu


def test_a_row_moved_from_its_marker_goes_to_that_lane_and_can_go_back_to_the_rules(tmp_path):
    client, _, _, _ = a_turn_of_mine(tmp_path)
    assert client.post("/pr/PR1/lane", content="lane=blocked", headers=FETCH).status_code == 204
    html = client.get("/").text
    assert "/pr/PR1" in lane(html, "blocked", "not_started") and "/pr/PR1" not in lane(html, "your_turn", "ready")
    # The row says you chose its lane, and where the rules would put it.
    row = row_of(html, "PR1")
    assert '<span class="tag tag-moved" title="You chose this lane. The rules would put it in Your turn.">moved by you</span>' in row
    assert "You moved this here from Your turn" in row
    menu = move_menu(html, "PR1")
    assert 'aria-label="Blocked. Move to another lane"' in menu
    assert "Blocked</span><span class=\"choice-how\">you put it here" in menu
    # Neither where it is nor where the rules put it is offered as a lane to choose. The rules' lane is the way back.
    assert re.findall(r'name="lane" value="([a-z_]*)"', menu) == ["ready", "their_turn", "not_started", "stalled", ""]
    back = menu.split('name="lane" value="">')[1].split("</form>")[0]
    assert 'aria-label="Back to Your turn, the rules\' lane"' in back and "icon-back" in back
    assert '<span class="court court-your_turn" aria-hidden="true"></span><span class="choice-name">Your turn</span>' in back

    assert client.post("/pr/PR1/lane", content="lane=", headers=FETCH).status_code == 204
    html = client.get("/").text
    assert "/pr/PR1" in lane(html, "your_turn", "ready") and "Back to" not in move_menu(html, "PR1")
    assert "tag-moved" not in row_of(html, "PR1")
    # A snoozed row stays in its lane, and its marker offers the others as any row's does.
    client.post("/pr/PR2/snooze", content="snoozed=1", headers=FETCH)
    menu = move_menu(client.get("/").text, "PR2")
    assert "is-current" in menu and len(re.findall(r'name="lane" value="[a-z_]+"', menu)) == 5
    assert "Back to" not in menu


def test_a_row_you_put_where_the_rules_put_it_has_nothing_to_go_back_to(tmp_path):
    client, _, _, _ = a_turn_of_mine(tmp_path)
    assert client.post("/pr/PR1/lane", content="lane=your_turn", headers=FETCH).status_code == 204
    html = client.get("/").text
    row = row_of(html, "PR1")
    assert 'title="You chose this lane. The rules put it here too.">moved by you</span>' in row
    assert "You moved this here " in row and "You moved this here from" not in row
    menu = move_menu(html, "PR1")
    assert "Your turn</span><span class=\"choice-how\">you and the rules" in menu
    assert re.findall(r'name="lane" value="([a-z_]*)"', menu) == ["ready", "their_turn", "blocked", "not_started", "stalled"]
    assert "Back to" not in menu


# ----------------------------------------------------------------- snooze


def a_turn_of_mine(tmp_path, clock=lambda: NOW, **status):
    """The cache from the reading tests: PR1 is my turn (Alice replied to my review), PR2 is unstarted."""
    config, conn, github = a_cache(tmp_path)
    config = replace(config, status=replace(config.status, **status))
    manager = SyncManager(config, run=lambda full: SyncStats(), read=lambda only, force, progress: None)
    app = create_app(config, sync_manager=manager, background_sync=False, watch_sessions=False,
                     allowed_hosts=("testserver",), clock=clock)
    return TestClient(app), config, conn, github


def row_of(html, pr_id):
    return html.split(f'data-id="{pr_id}"')[1].split("</article>")[0]


def test_snooze_sets_a_row_aside_at_the_foot_of_its_own_lane(tmp_path):
    client, config, _, _ = a_turn_of_mine(tmp_path)
    html = client.get("/").text
    assert "/pr/PR1" in lane(html, "your_turn", "ready")
    assert SNOOZE in row_of(html, "PR1") and '<svg class="icon icon-snooze"' in row_of(html, "PR1")
    assert "at the foot of its lane, for a week or until someone next acts on it" in row_of(html, "PR1")
    assert SNOOZE in row_of(html, "PR2")                            # and so does a row in any other lane
    assert 'id="lane-snoozed"' not in html                         # Snoozed is not a lane of its own

    assert client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH).status_code == 204
    html = client.get("/").text
    awake, snoozed = snoozed_of(lane(html, "your_turn", "ready"))
    assert "/pr/PR1" not in awake and "/pr/PR1" in snoozed
    assert '<details class="fold fold-snoozed" data-key="snoozed:your_turn">' in html       # folded until asked for
    assert '<span class="count">1</span> snoozed' in snoozed
    assert 'Your turn <span class="count">1</span>' in html        # the lane still counts it
    assert "Snoozed a moment ago. It wakes in 7 days, or sooner if someone acts on it. Before that: @alice pushed 2 commits" in snoozed
    assert WAKE in row_of(html, "PR1") and SNOOZE not in row_of(html, "PR1")     # the same picture, now switched on
    # It is remembered with your other choices, in the store that is shared between machines.
    kept = json.loads((config.state_dir / "prs/openedx/openedx-core/1.json").read_text())
    assert (kept["snoozed_at"], kept["lane"]) == ("2026-12-11T12:00:00Z", None)

    # The details say so. Waking it is the row's to do: the details have no buttons for it.
    detail = client.get("/pr/PR1").text
    assert "snoozed by you" in detail and WAKE not in detail


def test_a_row_in_any_lane_can_be_snoozed_and_keeps_a_lane_you_chose(tmp_path):
    client, _, _, _ = a_turn_of_mine(tmp_path)
    assert client.post("/pr/PR2/snooze", content="snoozed=1", headers=FETCH).status_code == 204
    html = client.get("/").text
    _, snoozed = snoozed_of(lane(html, "not_started", "stalled"))
    # The row still says what it was waiting for, after how long it is set aside.
    assert "/pr/PR2" in snoozed and "Snoozed a moment ago. It wakes in 7 days" in row_of(html, "PR2")
    assert "Before that: your review was requested" in row_of(html, "PR2")
    assert WAKE in row_of(html, "PR2")
    client.post("/pr/PR2/snooze", content="snoozed=0", headers=FETCH)
    html = client.get("/").text
    assert "/pr/PR2" in lane(html, "not_started", "stalled") and "fold-snoozed" not in html and SNOOZE in row_of(html, "PR2")

    # A lane you chose by hand holds through a snooze, and through waking from it.
    client.post("/pr/PR1/lane", content="lane=blocked", headers=FETCH)
    client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH)
    _, snoozed = snoozed_of(lane(client.get("/").text, "blocked", "not_started"))
    assert "/pr/PR1" in snoozed
    client.post("/pr/PR1/snooze", content="snoozed=0", headers=FETCH)
    assert "/pr/PR1" in lane(client.get("/").text, "blocked", "not_started")


def test_a_snooze_from_before_snoozed_was_part_of_a_lane_still_counts(tmp_path):
    client, config, _, _ = a_turn_of_mine(tmp_path)
    # A page drawn when Snoozed was a lane snoozes a row as it did, and a file written then reads as a snooze.
    assert client.post("/pr/PR1/lane", content="lane=snoozed", headers=FETCH).status_code == 204
    assert "/pr/PR1" in snoozed_of(lane(client.get("/").text, "your_turn", "ready"))[1]
    path = config.state_dir / "prs/openedx/openedx-core/2.json"
    path.write_text(json.dumps({"pinned": False, "lane": "snoozed", "lane_set_at": "2026-12-11T11:00:00Z"}))
    html = client.get("/").text
    assert "/pr/PR2" in snoozed_of(lane(html, "not_started", "stalled"))[1] and "Snoozed 1 hour ago" in row_of(html, "PR2")


def test_every_row_has_the_one_snooze_button_whatever_its_lane(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    lanes_with_rows = [name for name in ("your_turn", "ready", "their_turn", "blocked", "not_started", "stalled")
                       if f'class="lane lane-{name}"' in html]
    assert len(lanes_with_rows) >= 2 and "your_turn" not in lanes_with_rows      # none of these waits on me
    rows = html.split("<article ")[1:]
    assert rows and all(row.split("</article>")[0].count('class="snooze"') == 1 for row in rows)
    assert all(SNOOZE in row.split("</article>")[0] for row in rows)             # none is snoozed yet


def test_wake_puts_a_snoozed_row_back(tmp_path):
    client, config, _, _ = a_turn_of_mine(tmp_path)
    client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH)
    client.post("/pr/PR1/snooze", content="snoozed=0", headers=FETCH)
    html = client.get("/").text
    assert "/pr/PR1" in lane(html, "your_turn", "ready") and "fold-snoozed" not in html
    assert not list(config.state_dir.rglob("*.json"))


def test_a_snoozed_row_wakes_by_itself_when_someone_acts(tmp_path):
    client, config, conn, github = a_turn_of_mine(tmp_path)
    client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH)
    assert "/pr/PR1" in snoozed_of(lane(client.get("/").text, "your_turn", "ready"))[1]

    github.prs["PR1"]["timelineItems"]["nodes"].append(comment("E9", "alice", "2026-12-11T13:00:00Z", "Any chance of a look today?"))
    github.prs["PR1"]["updatedAt"] = "2026-12-11T13:00:00Z"
    Syncer(config, conn, github).run()
    html = client.get("/").text
    assert "/pr/PR1" in lane(html, "your_turn", "ready") and "fold-snoozed" not in html


def test_a_snooze_ends_by_itself_and_the_row_says_so(tmp_path):
    time = {"now": NOW}
    client, _, _, _ = a_turn_of_mine(tmp_path, clock=lambda: time["now"], snooze_days=2)
    assert "for 2 days or until someone next acts on it" in client.get("/").text
    client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH)

    time["now"] = NOW + timedelta(days=1, hours=1)
    _, snoozed = snoozed_of(lane(client.get("/").text, "your_turn", "ready"))
    assert "/pr/PR1" in snoozed and "Snoozed 1 day ago. It wakes in 23 hours" in snoozed

    time["now"] = NOW + timedelta(days=2, minutes=1)
    html = client.get("/").text
    assert "/pr/PR1" in lane(html, "your_turn", "ready") and "fold-snoozed" not in html
    assert '<span class="tag">snooze ended</span>' in row_of(html, "PR1")
    assert SNOOZE in row_of(html, "PR1")                             # and it can be snoozed again


def test_a_snooze_with_no_time_limit_says_so(tmp_path):
    time = {"now": NOW}
    client, _, _, _ = a_turn_of_mine(tmp_path, clock=lambda: time["now"], snooze_days=0)
    html = client.get("/").text
    assert "at the foot of its lane, until someone next acts on it" in row_of(html, "PR1")
    client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH)
    time["now"] = NOW + timedelta(days=2)
    assert "Snoozed 2 days ago, until someone next acts on it." in lane(client.get("/").text, "your_turn", "ready")


def test_a_snoozed_row_stays_in_its_lane_whatever_it_is_and_a_sensitive_one_stays_local(tmp_path):
    client, config, _ = a_board(tmp_path)
    client.post("/pr/PR3/snooze", content="snoozed=1", headers=FETCH)      # stalled: quiet since October
    client.post("/pr/PR7/snooze", content="snoozed=1", headers=FETCH)      # sensitive
    html = client.get("/").text
    assert "Old import rewrite" in snoozed_of(lane(html, "stalled"))[1]
    _, snoozed = snoozed_of(lane(html, "not_started", "stalled"))
    assert "/pr/PR7" in snoozed and "ghsa" not in snoozed
    shared = sorted(str(path.relative_to(config.state_dir)) for path in config.state_dir.rglob("*.json"))
    local = sorted(str(path.relative_to(config.local_state_dir)) for path in config.local_state_dir.rglob("*.json"))
    assert shared == ["prs/openedx/openedx-core/3.json"]
    assert local == ["prs/openedx/openedx-core-ghsa-1234-abcd/1.json"]


def test_a_search_shows_snoozed_rows_too(tmp_path):
    client, _, _ = a_board(tmp_path)
    client.post("/pr/PR3/snooze", content="snoozed=1", headers=FETCH)
    html = client.get("/?q=old").text
    assert "3 of 7 pull requests" in html
    assert '<details class="fold fold-snoozed" open>' in html and "Old import rewrite" in html
    # Other filters narrow the list but still fold what is snoozed.
    assert '<details class="fold fold-snoozed" data-key="snoozed:stalled">' in client.get("/?role=reviewer").text


def test_grouping_applies_among_snoozed_rows_as_well(tmp_path):
    client, _, _ = a_board(tmp_path)
    client.post("/pr/PR1/snooze", content="snoozed=1", headers=FETCH)
    html = client.get("/?group=repo").text
    _, snoozed = snoozed_of(lane(html, "not_started", "stalled"))
    assert 'data-key="snoozed:not_started:repo:openedx/openedx-core"' in snoozed   # its own key, so it folds on its own
    assert 'data-key="not_started:repo:openedx/openedx-core"' in html


# ------------------------------------------------------ GitHub beside the list


def test_every_link_to_github_is_marked_for_the_window_beside_the_list(tmp_path):
    """The page script sends marked links to one reused window. Unmarked, a link would open a tab of its own."""
    client, _, _, _ = a_turn_of_mine(tmp_path)
    for path in ("/", "/pr/PR1"):
        html = client.get(path).text
        # Straight to GitHub, or by way of this app for a masked row.
        links = re.findall(r'<a[^>]*href="(?:https://github\.com/|/pr/[^"]+/github")[^>]*>', html)
        assert links, path
        for link in links:
            assert 'target="_blank" rel="noopener" data-beside' in link, link
    # The row's link and the details' heading name the pull request: its GitHub tab comes forward as it was left.
    # Links to one comment are marked "exact": the tab is sent to that comment.
    detail = client.get("/pr/PR1").text
    assert 'data-beside>Open on GitHub</a>' in detail
    assert detail.count('data-beside="exact"') == detail.count("data-beside") - 1 >= 1
    assert 'data-beside="exact"' not in client.get("/").text
    # Without the script, each still opens safely in a tab of its own. The row keeps its link for a browser,
    # which has no tabs beside the list to put GitHub in; the desktop window's stylesheet puts the link away.
    assert 'href="https://github.com/openedx/openedx-core/pull/1" target="_blank" rel="noopener" data-beside>GitHub</a>' in client.get("/").text
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    assert ".in-desktop .row .out { display: none; }" in css
    assert ".in-desktop .solo .bar, .in-desktop .detail-head a[data-beside] { display: none; }" in css


def test_a_row_does_not_say_twice_what_its_checks_are_doing(tmp_path):
    client, _, conn = a_board(tmp_path)
    conn.execute("UPDATE pull_requests SET ci_state = 'FAILURE', mergeable = 'CONFLICTING', is_draft = 1 WHERE id = 'PR1'")
    conn.execute("UPDATE pull_requests SET ci_state = 'PENDING' WHERE id = 'PR2'")
    conn.commit()
    html = client.get("/").text
    failing, running = row_of(html, "PR1"), row_of(html, "PR2")
    # The checks have a column of their own on every row. That is where they are reported, and only there: as a mark
    # before the times, whose words are for the pointer and a screen reader.
    assert ('<span class="ci ci-fail" role="img" aria-label="Checks fail" title="Checks fail">'
            '<svg class="icon icon-checks-fail"') in failing and "checks failing" not in failing
    assert ('<span class="ci ci-running" role="img" aria-label="Checks running" title="Checks running">'
            '<svg class="icon icon-checks-running"') in running
    assert running.lower().count("checks running") == 2 and 'class="tag">checks' not in running
    # What has no column is still a label beside the title.
    assert 'title="Show only drafts">draft</a>' in failing and '<span class="tag tag-bad">merge conflicts</span>' in failing
    # A pull request's details keep the full account of where it stands.
    assert '<span class="tag tag-bad">checks failing</span>' in client.get("/pr/PR1").text


def some_waits(tmp_path):
    """PR1 has waited on me since Alice first answered my review; PR2 has waited on Bob since mine; PR3 has no start."""
    config = parse_config({}, base_dir=tmp_path)
    github = FakeGitHub()
    github.add_pr(
        pr_node(
            "PR1", CORE, 1, title="Answered twice", updatedAt="2026-12-10T00:00:00Z",
            viewerLatestReview={"reviewState": "CHANGES_REQUESTED", "submittedAt": "2026-12-01T00:00:00Z", "reviewCommit": {"oid": "sha-1"}},
            latestOpinionatedReviews={"nodes": [{"author": ME, "reviewState": "CHANGES_REQUESTED", "submittedAt": "2026-12-01T00:00:00Z"}]},
            timelineItems={"totalCount": 3, "nodes": [
                review("E1", "me", "2026-12-01T00:00:00Z", "CHANGES_REQUESTED", "Please fix the parser."),
                comment("E2", "alice", "2026-12-04T00:00:00Z", "Fixed most of it."),
                comment("E3", "alice", "2026-12-10T00:00:00Z", "And the rest. Ready for another look."),
            ]},
        ),
        "reviewed-by:@me",
    )
    github.add_pr(
        pr_node(
            "PR2", CORE, 2, title="Over to Bob", author={"login": "bob"}, updatedAt="2026-12-08T00:00:00Z",
            viewerLatestReview={"reviewState": "COMMENTED", "submittedAt": "2026-12-08T00:00:00Z", "reviewCommit": {"oid": "sha-2"}},
            timelineItems={"totalCount": 1, "nodes": [review("E4", "me", "2026-12-08T00:00:00Z", "COMMENTED", "One question.")]},
        ),
        "reviewed-by:@me",
    )
    github.add_pr(pr_node("PR3", CORE, 3, title="Asked, but not when", updatedAt="2026-12-09T00:00:00Z", reviewRequests=ASKED), "review-requested:@me")
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    manager = SyncManager(config, run=lambda full: SyncStats(), read=lambda only, force, progress: None)
    app = create_app(config, sync_manager=manager, background_sync=False, watch_sessions=False,
                     allowed_hosts=("testserver",), clock=lambda: NOW)
    return TestClient(app), config, conn


def test_a_row_says_how_long_it_has_waited_as_well_as_when_it_was_last_touched(tmp_path):
    client, _, _ = some_waits(tmp_path)
    html = client.get("/").text

    def times(pr_id):
        """The row's times as shown, and in words for the pointer and for a screen reader."""
        found = re.search(
            r'<span class="age" title="([^"]+)"><span aria-hidden="true">([^<]+)</span>'
            r'<span class="visually-hidden">([^<]+)</span></span>',
            row_of(html, pr_id),
        )
        assert found and found[1] == found[3]
        return found[2], found[1]

    # Alice answered a week ago and again yesterday. It has waited on me since her first answer.
    assert "/pr/PR1" in lane(html, "your_turn", "ready")
    assert times("PR1") == ("7d | 1d", "Waiting on you for 7 days, last updated 1 day ago")
    # Where the next move is someone else's, it says so. Where both times are the same, it gives the one.
    assert "/pr/PR2" in lane(html, "their_turn", "blocked")
    assert times("PR2") == ("3d", "Waiting on someone else for 3 days, last updated 3 days ago")
    # A row that cannot tell when its wait began says so.
    assert times("PR3") == ("? | 2d", "Waiting for an unknown time, last updated 2 days ago")
    assert "waiting" not in row_of(html, "PR1").lower().replace("waiting on you for", "")


@pytest.mark.parametrize(
    ("since", "updated", "short", "said"),
    [
        # Two times that round to the same are given once, though they are not the same moment.
        ("2026-12-09T01:00:00Z", "2026-12-09T11:00:00Z", "2d", "Waiting on you for 2 days, last updated 2 days ago"),
        # Weeks begin at two of them, in both forms.
        ("2026-11-28T00:00:00Z", "2026-11-27T00:00:00Z", "13d | 2w", "Waiting on you for 13 days, last updated 2 weeks ago"),
        ("2026-12-11T11:00:00Z", "2026-12-11T11:59:30Z", "1h | 0m", "Waiting on you for 1 hour, last updated a moment ago"),
    ],
)
def test_the_times_in_short_and_in_words_always_agree(since, updated, short, said):
    from review_docket.status import Status
    from review_docket.views import _times

    assert _times(Status("your_turn", "", "", waiting_on=("you",), since=since), updated, NOW) == (short, said)


def test_the_list_command_says_how_long_a_row_has_waited_too(tmp_path, capsys):
    from argparse import Namespace

    from review_docket import cli

    _, config, conn = some_waits(tmp_path)
    store = StateStore(config.state_dir, config.local_state_dir)
    asked = Namespace(group_by="none", role=None, repo=None, label=None, author=None, lane=None, show_sensitive=False)
    assert cli.run_list(conn, config, store, asked) == 0
    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines() if line.startswith("  openedx/")}
    # The command reads the real clock, so the ages themselves are whatever today makes them.
    assert re.search(r"@alice  \d+[mhdw] ago, waiting \d+[mhdw]$", lines[f"{CORE}#1"])
    assert re.search(r"@bob  \d+[mhdw] ago, waiting \d+[mhdw]$", lines[f"{CORE}#2"])
    assert re.search(r"@alice  \d+[mhdw] ago$", lines[f"{CORE}#3"])


# ------------------------------------------------- by security advisory

FORK_A = "openedx/openedx-core-ghsa-2c4f-9xq7-w3hp"
FORK_B = "openedx/openedx-platform-ghsa-7mvr-c777-76hp"


def some_advisories(tmp_path):
    """Two public pull requests, and three in the private forks of two security advisories."""
    config = parse_config({}, base_dir=tmp_path)
    github = FakeGitHub()

    def add(pr_id, repo, number, title, **more):
        github.add_pr(
            pr_node(pr_id, repo, number, title=title, updatedAt="2026-12-09T00:00:00Z", reviewRequests=ASKED, **more),
            "review-requested:@me",
        )

    add("PR1", CORE, 1, "Fresh parser fix")
    # It names an advisory, in its title and in its description, but it does not live in the advisory's fork.
    add("PR2", CORE, 2, "Follow-up to GHSA-2c4f-9xq7-w3hp", body="Hardens what GHSA-2c4f-9xq7-w3hp fixed.")
    add("PR10", FORK_A, 1, "Escape the widget name", private=True)
    add("PR11", FORK_A, 2, "Backport: escape the widget name", private=True, baseRefName="release/2026")
    add("PR12", FORK_B, 1, "Check the caller's role", private=True, author={"login": "bob"})
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    manager = SyncManager(config, run=lambda full: SyncStats(), read=lambda only, force, progress: None)
    app = create_app(config, sync_manager=manager, background_sync=False, watch_sessions=False,
                     allowed_hosts=("testserver",), clock=lambda: NOW)
    return TestClient(app), config, conn


def groups_in(html):
    """Each group on the page: its key, its heading, how many rows it says it has, and the rows in it."""
    found = []
    for chunk in html.split('<details class="group"')[1:]:
        key = chunk.split('data-key="')[1].split('"')[0]
        heading, count = re.search(r"<summary>(.*?) <span class=\"count\">(\d+)</span></summary>", chunk).groups()
        # Up to the next group: each row has a list of lanes of its own, which closes a <details> of its own.
        rows = re.findall(r'<article class="row[^"]*" data-id="([^"]+)"', chunk)
        found.append((key, heading, int(count), rows))
    return found


def test_advisory_forks_are_told_from_other_repositories():
    from review_docket.grouping import Advisory, advisory_of

    assert advisory_of(FORK_A) == Advisory(id="GHSA-2c4f-9xq7-w3hp", repo="openedx/openedx-core")
    assert advisory_of("openedx/Open-edX-GHSA-7MVR-C777-76HP") == Advisory(id="GHSA-7mvr-c777-76hp", repo="openedx/Open-edX")
    for other in (CORE, "openedx/ghsa-tools", "openedx/core-ghsa-1234-abcd", "openedx/core-ghsa-2c4f-9xq7-w3hp-notes",
                  "openedx/core-ghsa-2c4f-9xq7-w3h", "ghsa-2c4f-9xq7-w3hp"):
        assert advisory_of(other) is None, other
    # What a page carries for the group gives nothing of the advisory away, and is the same every time.
    key = advisory_of(FORK_A).key
    assert re.fullmatch(r"advisory-[0-9a-f]{10}", key) and key == advisory_of(FORK_A.upper()).key
    assert key != advisory_of(FORK_B).key
    assert not any(part in key for part in ("2c4f", "9xq7", "w3hp"))


def test_grouping_by_advisory_puts_a_forks_pull_requests_together(tmp_path):
    client, _, _ = some_advisories(tmp_path)
    client.post("/sensitive", content="show=1", headers=FETCH)
    html = client.get("/?group=advisory").text
    assert '<a class="choice" href="/?group=advisory" aria-current="true">' in html
    groups = groups_in(lane(html, "not_started", "stalled"))
    assert [(heading, count, sorted(rows)) for _, heading, count, rows in groups] == [
        ("GHSA-2c4f-9xq7-w3hp in openedx/openedx-core", 2, ["PR10", "PR11"]),          # the fix and its backport
        ("GHSA-7mvr-c777-76hp in openedx/openedx-platform", 1, ["PR12"]),
        # Everything else comes last. Naming an advisory is not being part of one.
        ("Not a security advisory", 2, ["PR1", "PR2"]),
    ]
    # A lane with nothing in it has no groups, and the other groupings are as they were.
    assert groups_in(lane(html, "your_turn", "ready")) == []
    assert "GHSA-2c4f-9xq7-w3hp in" not in client.get("/?group=repo").text


def test_while_masked_an_advisorys_group_is_numbered_and_gives_nothing_away(tmp_path):
    client, _, _ = some_advisories(tmp_path)
    html = client.get("/?group=advisory").text
    groups = groups_in(lane(html, "not_started", "stalled"))
    assert [(heading, count, sorted(rows)) for _, heading, count, rows in groups] == [
        ("Security advisory 1", 2, ["PR10", "PR11"]),
        ("Security advisory 2", 1, ["PR12"]),
        ("Not a security advisory", 2, ["PR1", "PR2"]),
    ]
    # Nothing of either advisory is anywhere in the page: not in a heading, a key, a link or a title.
    # (The public pull request that names one is the only place its name appears.)
    hidden = html.replace("Follow-up to GHSA-2c4f-9xq7-w3hp", "").lower()
    for secret in ("ghsa", "2c4f", "9xq7", "w3hp", "7mvr", "c777", "76hp", "openedx-platform", "escape the widget", "caller"):
        assert secret not in hidden, secret
    masked_keys = [key for key, _, _, _ in groups]
    assert all(re.fullmatch(r"not_started:advisory:(advisory-[0-9a-f]{10}|none)", key) for key in masked_keys)

    # A group folded while masked is the same group with names on show: its key does not change.
    client.post("/sensitive", content="show=1", headers=FETCH)
    shown = groups_in(lane(client.get("/?group=advisory").text, "not_started", "stalled"))
    assert [key for key, _, _, _ in shown] == masked_keys


def test_an_advisory_keeps_its_number_whatever_else_is_filtered_out(tmp_path):
    client, _, _ = some_advisories(tmp_path)
    html = client.get("/?group=advisory&author=bob").text
    assert "1 of 5 pull requests" in html
    assert [(heading, rows) for _, heading, _, rows in groups_in(html)] == [("Security advisory 2", ["PR12"])]
    # And among snoozed rows too: one of the first advisory's is snoozed.
    client.post("/pr/PR11/snooze", content="snoozed=1", headers=FETCH)
    html = client.get("/?group=advisory").text
    awake, snoozed = snoozed_of(lane(html, "not_started", "stalled"))
    assert [(heading, rows) for _, heading, _, rows in groups_in(snoozed)] == [("Security advisory 1", ["PR11"])]
    first, second, _ = groups_in(awake)
    assert (first[1], first[3]) == ("Security advisory 1", ["PR10"]) and second[1] == "Security advisory 2"


def test_the_list_command_groups_by_advisory_too(tmp_path, capsys):
    from argparse import Namespace

    from review_docket import cli
    from review_docket.state import StateStore

    _, config, conn = some_advisories(tmp_path)
    store = StateStore(config.state_dir, config.local_state_dir)
    asked = Namespace(group_by="advisory", role=None, repo=None, label=None, author=None, lane=None, show_sensitive=False)
    assert cli.run_list(conn, config, store, asked) == 0
    out = capsys.readouterr().out
    assert "Security advisory 1 (2)" in out and "Security advisory 2 (1)" in out and "Not a security advisory (2)" in out
    assert "ghsa" not in out.lower().replace("follow-up to ghsa-2c4f-9xq7-w3hp", "")

    asked.show_sensitive = True
    assert cli.run_list(conn, config, store, asked) == 0
    assert "GHSA-2c4f-9xq7-w3hp in openedx/openedx-core (2)" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("found_in", "lane"),
    [(None, "your_turn"), ("review", "your_turn"), ("description", "your_turn"), ("connected", "your_turn")],
)
def test_any_session_of_yours_tied_to_a_pull_request_is_one_in_hand(tmp_path, found_in, lane):
    """Started here, named in a review of yours or in your own pull request's description, or connected by you: a session counts."""
    from review_docket.sessions import SessionStore

    _, config, conn = some_waits(tmp_path)
    sessions = SessionStore(config.sessions_db_path)
    sessions.add(
        id="s1", pr_id="PR3", repo=CORE, number=3, name="", profile="", profile_label="", model="opus", effort="",
        permission_mode="", state="finished", cwd=str(tmp_path), created_at="2026-12-11T10:00:00Z",
        started_at="2026-12-11T10:00:00Z", finished_at="2026-12-11T11:00:00Z", found_in=found_in,
    )
    store = StateStore(config.state_dir, config.local_state_dir)
    board = build_board(conn, config, store, Filters(), now=NOW, sessions=sessions.by_pr())
    assert next(found.key for found in board.lanes for group in found.groups for row in group.rows if row.id == "PR3") == lane


@pytest.mark.parametrize(
    ("found_in", "says"),
    [("review", "Named in a review of yours. Claude last worked in it"), ("description", None)],
)
def test_a_session_your_description_names_leaves_the_rules_words_on_the_row(tmp_path, found_in, says):
    """Where GitHub named a session says nothing about where the pull request stands, so the row keeps the rules' words."""
    from review_docket.sessions import SessionStore

    _, config, conn = some_waits(tmp_path)
    store = StateStore(config.state_dir, config.local_state_dir)

    def pr3(sessions):
        board = build_board(conn, config, store, Filters(), now=NOW, sessions=sessions)
        return next(
            (found.key, row.status.reason)
            for found in board.lanes for group in found.groups for row in group.rows if row.id == "PR3"
        )

    lane, rules_words = pr3({})
    assert lane == "not_started"
    sessions = SessionStore(config.sessions_db_path)
    sessions.add(
        id="s1", pr_id="PR3", repo=CORE, number=3, name="", profile="", profile_label="", model="opus", effort="",
        permission_mode="", state="finished", cwd=str(tmp_path), created_at="2026-12-11T10:00:00Z",
        started_at="2026-12-11T10:00:00Z", finished_at="2026-12-11T11:00:00Z", found_in=found_in,
    )
    lane, words = pr3(sessions.by_pr())
    assert lane == "your_turn"
    if says:
        assert words.startswith(says)
    else:
        assert words == rules_words


def test_sync_now_is_a_picture_with_its_name_for_the_pointer_and_screen_readers(tmp_path):
    client, _, _ = a_board(tmp_path)
    bar = client.get("/").text.split('<header class="bar">')[1].split("</header>")[0]
    button = bar.split('<form method="post" action="/sync" data-sync>')[1].split("</form>")[0]
    assert '<button type="submit" class="sync-now" aria-label="Sync now" title="Sync now: fetch your pull requests from GitHub">' in button
    assert '<svg class="icon icon-sync"' in button and ">Sync now<" not in button     # a picture, not words
    assert '<span class="turns"><svg class="icon icon-sync"' in button                # what turns while a sync runs


def test_what_turns_is_never_a_picture_itself():
    """At the desktop window's zoom of 110%, Chromium turned Sync now's <svg> on the page's own thread, restyling it
    at every frame, and the list's page filled with garbage until it ran out of memory. A span around it turns on the
    compositor, as an HTML box does at any zoom."""
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    animated = [selector.strip() for selector, body in re.findall(r"([^{};]+)\{([^{}]*)\}", css)
                if re.search(r"\banimation(-name)?\s*:\s*(?!none\b)", body)]
    assert '.sync[data-running="true"] .sync-now .turns' in animated
    assert [s for s in animated if re.search(r"(\.icon|\bsvg|\.icon-[\w-]+)\s*$", s.split(",")[-1])] == []
    assert ".sync-now .turns { display: inline-flex; }" in css


# ------------------------------------------------- masking sensitive pull requests


def mask_switch(html):
    """The switch on the top bar that masks sensitive pull requests, or None while there is none."""
    bar = html.split('<header class="bar">')[1].split("</header>")[0]
    return bar.split('<div class="mask" id="mask">')[1].split("</div>")[0] or None


def fresh_switch(redrawn):
    """The switch a redraw of the list brings for the bar, or None when it brings none."""
    return redrawn.split('<template id="mask-fresh">')[1].split("</template>")[0] or None


def test_the_switch_that_masks_sensitive_pull_requests_is_a_picture_at_the_end_of_the_bar(tmp_path):
    client, _, _ = a_board(tmp_path)
    html = client.get("/").text
    bar = html.split('<header class="bar">')[1].split("</header>")[0]
    # Last of all: a setting for the whole window, after Sync now and the @, not part of syncing.
    assert bar.index('class="sync-now"') < bar.index('id="mentions-place"') < bar.index('<div class="mask" id="mask">')
    # The rail at the side no longer has a way to do it.
    assert 'class="sensitive"' not in html and "Mask them" not in html and ">Show names<" not in html
    switch = mask_switch(html)
    assert '<form method="post" action="/sensitive" data-async>' in switch
    assert '<input type="hidden" name="show" value="1">' in switch           # a click shows the names
    # What it is, whether it is on, and what a click will do, with how many are masked, said without words on show.
    assert ('<button type="submit" class="mask-names" aria-label="Show names of sensitive pull requests" aria-pressed="false" '
            'title="Show names: 1 sensitive pull request is masked">') in switch
    assert '<svg class="icon icon-eye-off"' in switch and 'aria-hidden="true"' in switch
    # It looks and answers the pointer as Sync now does. A sync under way dims Sync now alone.
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    assert ".sync-now, .mask-names {" in css and ".sync-now .icon, .mask-names .icon {" in css
    assert ".sync-now:hover, .sync-now:focus-visible, .mask-names:hover, .mask-names:focus-visible {" in css
    assert '.sync[data-running="true"] .sync-now { opacity: 0.5; pointer-events: none; }' in css


def test_the_masking_switch_says_what_a_click_will_do_each_way_and_does_it(tmp_path):
    client, _, _ = a_board(tmp_path)
    assert client.post("/sensitive", content="show=1", headers=FETCH).status_code == 204
    html = client.get("/").text
    assert "Secret fix" in html
    switch = mask_switch(html)
    assert '<input type="hidden" name="show" value="0">' in switch           # now a click masks them again
    assert 'aria-pressed="true" title="Mask names: sensitive pull requests are named on this screen"' in switch
    # On and off are two pictures, not one in two colors: an open eye, and one struck through.
    assert '<svg class="icon icon-eye"' in switch and "icon-eye-off" not in switch

    client.post("/sensitive", content="show=0", headers=FETCH)
    html = client.get("/").text
    assert "Secret fix" not in html and 'aria-pressed="false"' in mask_switch(html)
    # Without the page's script it is a plain form, which comes back to the list as it was.
    sent = client.post("/sensitive", content="show=1", headers={"Referer": "http://testserver/?group=repo"}, follow_redirects=False)
    assert (sent.status_code, sent.headers["location"]) == (303, "/?group=repo")
    assert 'aria-pressed="true"' in mask_switch(client.get("/?group=repo").text)


def test_the_masking_switch_is_there_only_while_something_is_masked_or_named(tmp_path):
    client, _, conn = some_waits(tmp_path)                   # nothing sensitive here
    html = client.get("/").text
    assert mask_switch(html) is None and 'action="/sensitive"' not in html
    assert '<div class="mask" id="mask"></div>' in html       # its place is kept, for a redraw to fill
    assert fresh_switch(client.get("/?partial=1").text) is None
    # The first sensitive pull request comes with a sync: the next redraw of the list brings the switch.
    conn.execute("UPDATE pull_requests SET is_sensitive = 1 WHERE id = 'PR3'")
    conn.commit()
    assert 'title="Show names: 1 sensitive pull request is masked"' in fresh_switch(client.get("/?partial=1").text)
    # With names asked for, it is there to mask them again, even with nothing to name.
    conn.execute("UPDATE pull_requests SET is_sensitive = 0")
    conn.commit()
    client.post("/sensitive", content="show=1", headers=FETCH)
    assert 'aria-pressed="true"' in mask_switch(client.get("/").text)


def test_each_redraw_of_the_list_brings_the_masking_switch_as_it_now_is(tmp_path):
    """The bar is drawn once. The page's script puts the switch that each redraw of the list brings on it."""
    client, _, _ = some_advisories(tmp_path)
    html = client.get("/").text
    on_bar = mask_switch(html)
    assert 'title="Show names: 3 sensitive pull requests are masked"' in on_bar
    assert 'id="mask-fresh"' not in html                     # a whole page has the one switch, on its bar
    redrawn = client.get("/?partial=1").text
    assert redrawn.count('<template id="mask-fresh">') == 1 and '<header class="bar">' not in redrawn
    assert fresh_switch(redrawn) == on_bar                     # drawn the same way, so an unchanged switch is left be
    # It counts every one masked, not only those the filters leave in view.
    assert "3 sensitive pull requests are masked" in fresh_switch(client.get("/?partial=1&author=bob").text)
    # Names shown from this page or from another: the next redraw brings a switch that says so.
    client.post("/sensitive", content="show=1", headers=FETCH)
    fresh = fresh_switch(client.get("/?partial=1&group=advisory").text)
    assert 'value="0"' in fresh and 'aria-pressed="true"' in fresh and '<svg class="icon icon-eye"' in fresh


def test_your_part_names_what_you_are_doing_on_each(tmp_path):
    """Reviewing someone else's pull request, developing your own, or watching one you have a hand in."""
    config = parse_config({}, base_dir=tmp_path)
    github = FakeGitHub()
    github.add_pr(pr_node("PR1", CORE, 1, title="Theirs, for me to review", reviewRequests=ASKED), "review-requested:@me")
    github.add_pr(pr_node("PR2", CORE, 2, title="Mine", viewerDidAuthor=True, author={"login": "me"}), "author:@me")
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    app = create_app(config, sync_manager=SyncManager(config, run=lambda full: SyncStats(), read=lambda only, force, progress: None),
                     background_sync=False, watch_sessions=False, allowed_hosts=("testserver",), clock=lambda: NOW)
    part = TestClient(app).get("/").text.split("<h2>Your part</h2>")[1].split("</ul>")[0]
    assert sorted(re.findall(r'>([A-Z][a-z]+) <span class="count">1</span>', part)) == ["Developing", "Reviewing"]
    assert "Yours" not in part


def test_a_narrow_row_keeps_its_buttons_at_the_top_right_and_its_times_and_claude_on_a_last_line(tmp_path):
    client, store, _ = a_board(tmp_path)
    row = row_of(client.get("/").text, "PR1")
    # The times and Claude's cell share a wrapper, after the row's words and before its buttons.
    foot = row.split('<div class="foot">', 1)[1]
    assert foot.lstrip().startswith('<div class="meta">')
    assert foot.index('<div class="meta">') < foot.index('<div class="claude-cell">') < foot.index('<div class="acts">')
    assert row.index('<div class="what">') < row.index('<div class="foot">')
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    # Wide, the wrapper takes no part: the times and Claude's cell are columns of their own. The rule is the page's
    # own, at no width in particular, so it is not indented into a block.
    assert "\n.foot { display: contents; }\n" in css
    narrow = css.split("@media (max-width: 640px)")[1].split("\n}\n")[0]
    # Narrow, the title runs across the row, round the buttons, which keep the top right corner: a float as wide as
    # the buttons keeps it, wider in a browser, where a GitHub link stands beside them.
    assert ".row .what { display: block; grid-column: 2 / -1; grid-row: 1; }" in narrow
    assert ".row .headline { display: block; }" in narrow
    assert '.row .headline::before { content: ""; float: right; width: 7.8rem; height: 1.45rem; }' in narrow
    assert ".in-desktop .row .headline::before { width: 4.1rem; }" in narrow
    assert "grid-column: 3; grid-row: 1; position: relative; z-index: 1;" in narrow
    # Last, one line: the times at the left, and at the right edge the Claude button, with what its session is doing
    # and what it has cost before it, beside it rather than under it.
    assert "grid-column: 2 / -1; display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;" in narrow
    assert (".row .claude-cell { display: flex; flex-direction: row-reverse; align-items: baseline; gap: 0.6rem; "
            "position: static; align-self: auto; }") in narrow
    assert ".row .claude-caption, .row .claude-cell > .cost { position: static; font-size: inherit; }" in narrow
    assert ".row .meta { display: flex; gap: 0.6rem; align-self: auto; }" in narrow
    # The Review button's list hangs from its right edge there, as it does elsewhere.
    assert ".review-choices { right: auto; left: 0; }" not in narrow


def test_a_wide_row_has_its_times_and_claude_button_beside_snooze_and_pin_and_what_claude_is_doing_under_it():
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    wide = css.split("@media (max-width: 960px)")[0]
    # The words take the row's width but for its right end: the times, as wide as they are, then the Claude button's
    # column, as wide as its widest button, so the times line up down the list, then Snooze and Pin.
    assert "grid-template-columns: 1.4rem minmax(0, 1fr) auto 5.1rem auto;" in wide and "9.5rem auto" not in css
    # Each line of the words is a part of the row's grid: the times and the button share the title's baseline.
    assert ".row .what { display: contents; }" in wide
    assert ".row .headline { grid-column: 2; grid-row: 1; align-self: baseline; }" in wide
    assert ".row .sub { grid-column: 2; grid-row: 4; align-self: last baseline; }" in wide
    # A finished row's second line of times runs beside the lines under the title.
    assert ".row .meta { grid-column: 3; grid-row: 1 / span 4; align-self: baseline; }" in wide
    assert ":has(.claude-cell .claude)" not in css
    # The button's cell spans Snooze and Pin's column, which stand over it, so the caption may use the room under them.
    assert ".row .claude-cell { grid-column: 4 / -1; grid-row: 1; align-self: baseline; justify-self: stretch; position: relative; }" in wide
    assert ".row .acts { grid-column: 5; grid-row: 1; position: relative; z-index: 1; }" in wide
    # The button has no dot: it is in the caption, which hangs under the button and takes no room, starting where the
    # button's word does, inside its padding and border, whether the button is outlined or not.
    assert ".row .claude-cell > .claude::before { display: none; }" in wide
    assert ".row .claude-cell { --claude-pad: 0.35rem; }" in wide
    assert ".row .claude-cell .claude { padding: 0 var(--claude-pad); line-height: 1.25; }" in wide
    assert "position: absolute; top: calc(100% + 0.3rem); left: calc(var(--claude-pad) + 1px);" in wide
    # Neither the lane marker nor Snooze and Pin make the title's line taller than the title.
    assert ".row > .move-menu, .row > .finished-mark { grid-column: 1; grid-row: 1 / span 4; }" in wide
    assert ".acts form { display: flex; }" in wide
    assert "background: none; padding: 0.15rem 0.32rem;" in wide
    # Between 641 and 960 pixels a row is the same: that block places none of a row's parts.
    middle = css.split("@media (max-width: 960px)")[1].split("\n}\n")[0]
    assert not [line for line in middle.splitlines() if line.strip().startswith(".row")]


def test_a_sessions_status_takes_its_baseline_from_its_words_not_its_dot():
    # Beside a row's cost, a status with a dot first sat on the dot's foot, its words a pixel or two low. Its words give
    # it its baseline now, and the dot is centered on them.
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    assert ".claude, .claude-mark {\n  display: inline-flex; align-items: baseline; gap: 0.4rem;" in css
    assert ".claude::before, .claude-mark::before { align-self: center; }" in css


def test_checks_that_pass_are_a_green_check_right_after_the_pull_requests_number(tmp_path):
    client, _, _ = a_board(tmp_path)
    row = row_of(client.get("/").text, "PR1")
    ref = row.split('<span class="ref">', 1)[1].split("</span>", 1)[0]
    # The mark follows the number, with the words for the pointer and a screen reader only.
    assert ref.endswith('>openedx/openedx-core</a>#1<span class="ci ci-pass" role="img" aria-label="Checks pass" '
                        'title="Checks pass"><svg class="icon icon-check" viewBox="0 0 16 16" width="16" height="16" '
                        'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" '
                        'aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5"/></svg>')
    assert ">checks pass<" not in row
    # The times are on their own again.
    meta = row.split('<div class="meta">', 1)[1].split("</div>", 1)[0]
    assert 'class="ci' not in meta and '<span class="age"' in meta
    css = (Path(__file__).parent.parent / "src" / "review_docket" / "static" / "app.css").read_text()
    assert ".ci { display: inline-flex; vertical-align: -0.15em; margin-left: 0.3rem;" in css
    assert ".ci-pass { color: var(--green); }" in css and ".ci-fail { color: var(--red); }" in css


def some_sizes(tmp_path, **settings):
    """A quick review, one that is neither, a large one, a large sensitive one, and a large one of your own."""
    config = parse_config({"ai": {"enabled": False}, **settings}, base_dir=tmp_path)
    github = FakeGitHub()
    large = sized(("grades/signals.py", 700, 300), ("grades/tests/test_signals.py", 665, 181))
    for number, title, size in (
        (1, "Quick fix", sized(("api.py", 18, 6))), (2, "Middling change", sized(("api.py", 212, 38))), (3, "Large refactor", large),
    ):
        github.add_pr(pr_node(f"PR{number}", CORE, number, title=title, reviewRequests=ASKED, **size), "review-requested:@me")
    github.add_pr(pr_node("PR4", ADVISORY, 4, title="Large secret", private=True, reviewRequests=ASKED, **large), "review-requested:@me")
    github.add_pr(pr_node("PR5", CORE, 5, title="Mine", viewerDidAuthor=True, author=ME, **large), "author:@me")
    conn = db.connect(config.cache_db_path)
    Syncer(config, conn, github).run()
    app = create_app(config, background_sync=False, watch_sessions=False, allowed_hosts=("testserver",), clock=lambda: NOW)
    return TestClient(app), conn


def test_a_row_marks_a_quick_review_with_a_bolt_and_a_large_one_with_a_mountain(tmp_path):
    client, conn = some_sizes(tmp_path)
    html = client.get("/").text
    quick, middle, large, mine = (row_of(html, f"PR{number}") for number in (1, 2, 3, 5))
    # Right after what the checks say, with the words for the pointer: a rough figure first, then GitHub's own.
    assert ('</span><span class="size" role="img" aria-label="Quick: about 20 lines to read" '
            'title="Quick: about 20 lines to read. +18 −6 in 1 file."><svg class="icon icon-size-quick"') in quick
    assert 'title="Large: about 1,100 lines to read. +1,365 −481 in 2 files."><svg class="icon icon-size-large"' in large
    # Nothing is said of one between the two, or of your own, which you have no need to choose among.
    assert 'class="size"' not in middle and 'class="size"' not in mine
    # The mark goes once there is nothing to review.
    conn.execute("UPDATE pull_requests SET state = 'MERGED', merged_at = ?, finished_on_list_at = ? WHERE id = 'PR3'", ("2026-12-11T11:00:00Z",) * 2)
    conn.commit()
    ended = row_of(client.get("/").text, "PR3")
    assert "finished-mark is-merged" in ended and 'class="size"' not in ended


def test_what_is_quick_and_what_is_large_go_by_your_configuration(tmp_path):
    client, _ = some_sizes(tmp_path, status={"quick_under": 10, "large_from": 200}, sessions={"notes_dir": "notes"})
    html = client.get("/").text
    # The quick one is neither now, and the middling one is large, and so offers a guide.
    assert 'class="size"' not in row_of(html, "PR1")
    assert 'aria-label="Large: about 220 lines to read"' in row_of(html, "PR2") and "make-guide" in row_of(html, "PR2")


def test_a_large_pull_request_offers_a_guide_under_its_review_button(tmp_path):
    client, _ = some_sizes(tmp_path, sessions={"notes_dir": "notes"})
    html = client.get("/").text
    cell = row_of(html, "PR3").split('<div class="claude-cell">', 1)[1].split('<div class="acts">', 1)[0]
    # A link to the Guide tab, where you choose how, and not a button that starts one.
    assert cell.index("Review</summary>") < cell.index('<a class="claude-caption make-guide" href="/pr/PR3/guide"')
    assert " data-guide " in cell.split("make-guide", 1)[1] and ">Make a guide</a>" in cell
    # Only on a large one whose guide can be made: none is of a sensitive pull request, though its size shows.
    assert [f"PR{number}" for number in range(1, 6) if "make-guide" in row_of(html, f"PR{number}")] == ["PR3"]
    assert 'aria-label="Large: about 1,100 lines to read"' in row_of(html, "PR4") and "Large secret" not in html


def test_no_guide_is_offered_where_claude_is_off(tmp_path):
    client, _ = some_sizes(tmp_path)
    assert "make-guide" not in client.get("/").text


def test_a_pull_request_in_an_advisorys_private_fork_says_its_checks_are_disabled(tmp_path):
    """GitHub runs no status checks there. A blank would look like the app had lost them."""
    client, _, conn = a_board(tmp_path)
    conn.execute("UPDATE pull_requests SET ci_state = NULL WHERE id IN ('PR1', 'PR7')")
    conn.execute("UPDATE pull_requests SET repo = ? WHERE id = 'PR7'", (FORK_A,))     # an advisory's own fork's name
    conn.commit()
    html = client.get("/").text
    advisory = html.split('data-id="PR7"', 1)[1].split("</article>", 1)[0]
    assert ('<span class="ci ci-disabled" role="img" aria-label="Checks disabled" title="Checks disabled. GitHub does not '
            'run status checks in a security advisory&#39;s private fork. Run the tests yourself.">'
            '<svg class="icon icon-checks-disabled"') in advisory
    # Anywhere else, no checks reported is not the same: there may simply be none yet.
    assert 'class="ci' not in html.split('data-id="PR1"', 1)[1].split("</article>", 1)[0]
    assert "<dd>disabled. GitHub does not run status checks" in client.get("/pr/PR7?partial=1").text
    assert "<dd>none reported" in client.get("/pr/PR1?partial=1").text


def test_a_titles_type_is_the_conventional_commit_type_it_starts_with():
    for title, kind in (
        ("feat: Add a cache", "feat"), ("Fix(api): Stop the crash", "fix"), ("refactor!: Split the module", "refactor"),
        ("chore(deps)!: Bump Django", "chore"), ("  docs: Say how", "docs"), ("build:no space", "build"),
        ('Revert "feat: Add a cache"', "revert"), ("revert: feat: Add a cache", "revert"),
    ):
        assert title_type(title) == kind, title
    # Any other word before a colon is no type, and neither is a type with no colon after it.
    for title in ("WIP: Add a cache", "Studio: fix the editor", "Fix the parser", "feat!", "featured: x", "Reverted the cache", ""):
        assert title_type(title) is None, title
