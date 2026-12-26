"""The Tour tab: making a tour, reading it as it is written, and what you do with it."""

import html as html_text
import json
import re
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from review_docket import db, tour
from review_docket.config import parse_config
from review_docket.history import Recorder
from review_docket.state import StateStore
from review_docket.web import create_app

from .test_tour_sessions import TourWorld
from .test_web_sessions import FETCH, _site, lane, only_session
from .tour_case import as_written, git, write_tour

JSON = {"Accept": "application/json"}


@pytest.fixture
def site(tmp_path):
    return _site(tmp_path, TourWorld(tmp_path))


def make(client, pr_id="PR2", **chosen):
    response = client.post(f"/pr/{pr_id}/tour", data=chosen, headers=FETCH)
    assert response.status_code == 204, response.text


def finished(client, world, pr_id="PR2", change=None, **chosen):
    """Make a tour and see it through. `change` can do something to what Claude wrote first."""
    make(client, pr_id, **chosen)
    session = next(each for each in world.manager.store.all() if each.is_active)
    outline, steps = as_written(world.tree)
    if change:
        change(outline, steps)
    world.tour_written(session.id, outline, steps)
    world.finish(session.id, cost=2.87)
    return session.id


def page(client, pr_id="PR2"):
    return client.get(f"/pr/{pr_id}/tour").text


def section(page, name):
    return page.split(f'id="{name}"')[1].split('<section class="tour-page"')[0]


def words(markup):
    return " ".join(html_text.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def test_a_pull_request_with_no_tour_offers_to_make_one(site):
    client, _ = site
    shown = page(client)
    assert "No tour of this pull request yet. It changes 12 lines in 3 files." in shown
    assert 'action="/pr/PR2/tour"' in shown and '<option value="opus" selected>' in shown and '<option value="xhigh" selected>' in shown
    assert "Making one counts as starting a review." in shown and "data-session" not in shown
    assert client.get("/pr/PR2/tour/status").json() == {"version": "none", "making": False, "cost": None}
    assert client.get("/pr/NONE/tour").status_code == client.get("/pr/NONE/tour/status").status_code == 404
    assert client.post("/pr/NONE/tour", headers=FETCH).status_code == 404


def test_making_a_tour_counts_as_starting_a_review(site):
    client, world = site
    assert "/pr/PR2" in client.get("/").text.split('id="lane-not_started"')[1]
    make(client, model="sonnet", effort="medium")
    session = only_session(world)
    assert (session.model, session.effort) == ("sonnet", "medium")
    mine = lane(client.get("/").text, "your_turn", "ready")
    assert "/pr/PR2" in mine and "Claude started on a tour" in mine and "Making a tour" in mine
    # Its row's button goes to the tour, not to a terminal.
    assert re.search(r'<a class="claude claude-running" href="/pr/PR2/tour"[^>]*data-tour[^>]*>Tour</a>', mine)
    again = client.post("/pr/PR2/tour", headers=FETCH)
    assert (again.status_code, again.text) == (409, "A tour of this pull request is already being made.")
    # And it can be stopped, which puts the row back.
    client.post(f"/session/{session.id}/stop", headers=FETCH)
    world.runs[session.id].code = -15
    world.manager.tick()
    assert "/pr/PR2" in client.get("/").text.split('id="lane-not_started"')[1]
    assert "You stopped the tour before it was finished." in page(client)


def test_history_says_you_made_a_tour(site):
    client, world = site
    at = datetime(2030, 1, 1, 12, 5, tzinfo=timezone.utc)
    store = StateStore(world.config.state_dir, world.config.local_state_dir)
    Recorder(world.config, store, clock=lambda: at).record()          # where everything stood before
    make(client)
    said = client.get("/history").text
    assert "you made a tour" in said and "began a review" not in said


def test_a_tour_can_be_read_as_it_is_written(site):
    client, world = site
    make(client)
    session = only_session(world)
    shown = page(client)
    assert "Claude is reading the pull request." in shown and f'action="/session/{session.id}/stop"' in shown and "data-making" in shown
    before = client.get("/pr/PR2/tour/status").json()
    assert before["making"] is True

    outline, steps = as_written(world.tree)
    write_tour(world.config.tours_dir / session.id / "tour", outline, {1: steps[1]})
    after = client.get("/pr/PR2/tour/status").json()
    assert after["version"] != before["version"]
    shown = client.get("/pr/PR2/tour", params={"partial": "1"}).text
    assert "<html" not in shown and f'data-version="{after["version"]}"' in shown and f'data-session="{session.id}"' in shown
    assert "is wrapped by" in section(shown, "step-1") and "Claude has not written this step yet." in section(shown, "step-2")
    assert "Claude is writing the tour. You can start reading now." in shown and "Not written yet" in section(shown, "start")

    world.tour_written(session.id)
    world.finish(session.id)
    done = client.get("/pr/PR2/tour/status").json()
    assert done["making"] is False and done["version"] != after["version"]
    assert "data-making" not in page(client) and "Tour ready" in client.get("/").text


def test_a_step_shows_its_code_and_says_where_each_why_comes_from(site):
    client, world = site
    finished(client, world)
    step = section(page(client), "step-2")
    assert '<span class="tour-path">libraries/cache.py</span>' in step
    assert re.search(r'<tr class="is-new"><td>9</td><td>\+</td><td>def remembered\(find\):</td></tr>', step)
    assert re.search(r"<tr><td>1</td><td></td><td>class LibraryNotFound\(Exception\):</td></tr>", step)       # outside the diff
    second = git(world.tree, "rev-parse", "--short=10", "HEAD")
    assert f'<a href="https://github.com/openedx/openedx-core/pull/2/commits/{second}"' in step and "commit " + second[:7] in step
    assert re.search(r'href="https://github.com/openedx/openedx-core/pull/2/files#diff-[0-9a-f]{64}R9-R17"[^>]*data-beside="exact"', step)
    # A line of the code as it was is not on the pull request's own pages, so it opens apart from them.
    assert re.search(r'<a href="https://github.com/openedx/openedx-core/blob/[0-9a-f]{40}/tests/test_cache.py#L10"[^>]*rel="noopener">test_cache.py 10</a>', step)
    assert '<span class="is-ours"' in section(page(client), "step-1")          # Claude's own reasoning
    assert '<li class="is-bad"><span>Memory grows without end</span></li>' in step


def test_the_start_has_the_map_the_order_and_what_is_covered(site):
    client, world = site
    finished(client, world)
    start = section(page(client), "start")
    drawn = json.loads(html_text.unescape(re.search(r'data-map="([^"]*)"', start)[1]))
    assert [node["id"] for node in drawn["nodes"]] == ["page", "find", "cache"] and len(drawn["edges"]) == 2
    said = words(start)
    assert "A page → find : a library's key" in said.replace("find:", "find :")
    assert "Hardest part" in said and "0 of 2 read" in said
    assert "33 of the 35 changed lines are in a step. 2 left out on purpose: a comment. Files that tools write are not counted: uv.lock." in said
    assert "with opus at xhigh effort, for $2.87. It covers" in said and "Make it again" in said


def test_nothing_claude_writes_becomes_part_of_the_page(site):
    client, world = site
    evil = "<script>alert(1)</script><img src=x onerror=alert(1)>"

    def change(outline, steps):
        outline.update(summary=evil, order_why=evil)
        outline["steps"][0].update(title=evil, why_here=evil)
        outline["map"]["nodes"][0].update(label=evil[:50], note='" onclick="alert(1)')
        steps[1].update(explain=f"{evil}\n\n`{evil}`")
        steps[1]["places"][0]["note"] = evil
        steps[2]["ask_author"][0]["text"] = evil
        steps[2]["diagram"]["rows"][0]["boxes"][0] = evil

    finished(client, world, change=change)
    response = client.get("/pr/PR2/tour")
    assert "<script>alert" not in response.text and "<img" not in response.text and 'onclick="alert' not in response.text
    assert "&lt;script&gt;alert(1)" in response.text
    # The page's own rules would stop a script or a style in it from counting, too, and it has none.
    assert re.findall(r"<script(?![^>]*\bsrc=)", response.text) == [] and " style=" not in response.text
    assert "script-src 'self'" in response.headers["content-security-policy"]


def test_questions_for_the_author_are_put_away_until_asked_for(site):
    client, world = site
    session = finished(client, world)
    shown = page(client)
    step = section(shown, "step-2")
    assert "the whole catalog is read for it every time" in step.split("data-ask>")[1]
    assert 'data-asks="1"' in shown and 'aria-pressed="false"' in shown and "data-questions>" not in shown
    client.post("/pr/PR2/tour/marks", data={"session": session, "questions": "1"}, headers=FETCH)
    assert 'aria-pressed="true"' in page(client) and "data-questions>" in page(client)
    finished(client, world)                                              # a new tour starts with them put away
    assert 'aria-pressed="false"' in page(client)


def test_people_are_named_and_a_source_goes_to_what_they_said(site):
    client, world = site

    def change(outline, steps):
        steps[2]["whys"][0]["sources"].append({"kind": "conversation", "ref": "1"})

    finished(client, world, change=change)
    step = section(page(client), "step-2")
    assert "@me pointed out that it grew forever, and @alice chose 500." in step
    assert ">review thread by @me</a>" in step and ">comment by @alice</a>" in step


def test_an_item_closes_to_the_line_that_says_what_it_is(site):
    client, world = site
    session = finished(client, world)

    def items():
        return re.findall(r'<section class="tour-item" data-item="([0-9a-f]{20})"([^>]*?) aria-label', section(page(client), "step-2"))

    def send(**fields):
        return client.post("/pr/PR2/tour/marks", data={"session": session, **fields}, headers=FETCH).status_code

    (first, _), (second, has) = items()
    assert "data-closed" not in has and "data-has-ask" in has          # the second has the question
    assert send(item=first, closed="1") == send(item=second, closed="1") == 204
    assert all("data-closed" in state for _, state in items())
    # Its heading and what to see in it are outside the part that closes, and its code and whys are in it.
    shown = section(page(client), "step-2").split('class="tour-inside"')
    assert 'class="tour-closer"' in shown[0] and "A hit, a miss, and the limit." in shown[0] and "<table>" not in shown[0]
    assert "<table>" in shown[1] and "Why is there a limit?" in shown[1]
    # The questions open the one that has a question, and leave the other.
    assert send(questions="1") == 204
    assert ["data-closed" in state for _, state in items()] == [True, False] and "data-reopened" in items()[1][1]
    assert send(questions="0") == 204 and all("data-closed" in state for _, state in items())
    assert send(item=first, closed="0") == 204 and "data-closed" not in items()[0][1]
    assert send(item="../x") == 404


def test_a_step_is_marked_as_read_and_can_be_unmarked(site):
    client, world = site
    session = finished(client, world)
    mark = re.search(r'id="step-1"[^>]*data-mark="([0-9a-f]{20})"', page(client))[1]

    def send(**fields):
        return client.post("/pr/PR2/tour/marks", data={"session": session, "step": mark, **fields}, headers=FETCH).status_code

    assert send(read="1") == 204
    assert "1 of 2 read" in page(client) and re.search(r'id="step-1"[^>]* data-read hidden', page(client))
    assert send(read="0") == 204 and "0 of 2 read" in page(client)
    assert send(step="../../x") == 404 and send(session="nope") == 404
    assert client.post("/pr/NONE/tour/marks", data={"session": session, "step": mark}, headers=FETCH).status_code == 404


def test_the_tour_you_have_stays_until_a_new_one_has_an_order_to_read_in(site):
    client, world = site
    first = finished(client, world)
    make(client)
    second = next(each for each in world.manager.store.all() if each.is_active)
    shown = page(client)
    assert f'data-session="{first}"' in shown and "Claude is making a new tour. This is the one you have." in shown
    assert "Make it again" not in shown and "for $2.87" in shown
    outline, steps = as_written(world.tree)
    write_tour(world.config.tours_dir / second.id / "tour", outline, {1: steps[1]})
    assert f'data-session="{second.id}"' in page(client) and "You can start reading now." in page(client)
    # A page that still has the old one cannot mark the new one with what was read of it.
    write_tour(world.config.tours_dir / second.id / "tour", outline, steps)
    world.finish(second.id)
    stale = client.post("/pr/PR2/tour/marks", data={"session": first, "questions": "1"}, headers=FETCH)
    assert stale.status_code == 409 and "newer tour" in stale.text


def test_a_new_tour_that_fails_leaves_the_one_before_it_and_says_so(site):
    client, world = site
    first = finished(client, world)
    make(client)
    second = next(each for each in world.manager.store.all() if each.is_active)
    world.finish(second.id, is_error=True, subtype="error_during_execution", result="Usage limit reached")
    shown = page(client)
    assert f'data-session="{first}"' in shown and "Make it again" in shown
    assert "A newer tour was not finished. This is the one made before it. Usage limit reached" in shown


def test_looking_at_a_tour_is_what_makes_it_old_news(site):
    client, world = site
    session = finished(client, world)
    assert "Tour ready" in client.get("/").text
    assert client.post(f"/session/{session}/seen", headers=FETCH).status_code == 204
    assert "Tour ready" not in client.get("/").text
    # A review is looked at in its terminal, and this does not count as that.
    review = world.manager.start(world.manager._pull_request(only_session(world)))
    world.finish(review.id)
    client.post(f"/session/{review.id}/seen", headers=FETCH)
    assert world.get(review.id).seen_at is None


def test_a_sensitive_pull_requests_tour_is_masked(site):
    client, world = site
    finished(client, world, "PR4")
    shown = page(client, "PR4")
    assert "hidden while sensitive pull requests are masked" in shown and "libraries" not in shown and "ghsa" not in shown
    client.cookies.set("show_sensitive", "1")
    assert "libraries/cache.py" in page(client, "PR4")


def test_what_earlier_tours_cost_is_said_before_you_make_another(site):
    client, world = site
    finished(client, world)
    costs = json.loads(html_text.unescape(re.search(r'data-costs="([^"]*)"', page(client))[1]))
    assert costs == {"opus xhigh": "Your last tour with these cost $2.87."}
    finished(client, world, effort="low")
    finished(client, world)
    costs = json.loads(html_text.unescape(re.search(r'data-costs="([^"]*)"', page(client))[1]))
    assert costs["opus xhigh"] == "Your last 2 tours with these cost $2.87 each." and "opus low" in costs


def test_a_tour_of_an_older_commit_says_so(site):
    client, world = site
    finished(client, world)
    assert "The pull request has newer commits than this tour, which covers " in page(client)
    conn = db.connect(world.config.cache_db_path)
    conn.execute("UPDATE pull_requests SET head_sha = ? WHERE id = 'PR2'", (git(world.tree, "rev-parse", "HEAD"),))
    conn.commit()
    conn.close()
    assert "newer commits" not in page(client)


def test_a_tour_that_failed_says_why_and_offers_to_make_another(site):
    client, world = site
    make(client)
    world.finish(only_session(world).id, is_error=True, subtype="error_during_execution", result="Usage limit reached")
    shown = page(client)
    assert "The tour was not finished. Usage limit reached" in shown and "data-tour-make" in shown


def test_a_kept_tour_this_app_did_not_write_is_as_good_as_none(site):
    client, world = site
    finished(client, world)
    path = tour.tour_folder(world.config, "openedx/openedx-core", 2, sensitive=False) / "tour.json"
    kept = json.loads(path.read_text())
    kept["outline"]["steps"][0]["added"] = "many"
    path.write_text(json.dumps(kept))
    assert "No tour of this pull request yet." in page(client)


def test_tours_need_a_notes_folder_as_reviews_do(tmp_path):
    world = TourWorld(tmp_path)
    world.manager.config = world.config = parse_config({}, base_dir=tmp_path)
    client, _ = _site(tmp_path, world)
    assert "To make tours, set <code>notes_dir</code>" in page(client) and "data-tour-make" not in page(client)
    assert client.post("/pr/PR2/tour", headers=FETCH).status_code == 409


def test_the_switch_says_what_it_shows(site):
    client, world = site
    finished(client, world)
    assert "Questions to ask <span" in page(client) and "Author questions" not in page(client)


def test_the_map_library_is_served_with_its_license(tmp_path):
    client = TestClient(create_app(parse_config({}, base_dir=tmp_path), background_sync=False, watch_sessions=False, allowed_hosts=("testserver",)))
    for name in ("dagre.min.js", "LICENSE", "README.md"):
        assert client.get(f"/static/vendor/dagre/{name}").status_code == 200
