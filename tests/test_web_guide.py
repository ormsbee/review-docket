"""The Guide tab: making a guide, reading it as it is written, and what you do with it."""

import html as html_text
import json
import os
import re
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from review_docket import db, guide, interactive, outside
from review_docket.config import parse_config
from review_docket.github import GitHubError
from review_docket.history import Recorder
from review_docket.notes import read_notes
from review_docket.pending import ADD_COMMENT, FIND_PENDING, START_REVIEW
from review_docket.state import StateStore
from review_docket.web import create_app

from .guide_case import BIGGER, INTERACTIVE, INTERACTIVE_ANSWER, LOOKUP, as_written, git, rebase, write_guide
from .outside_case import Elsewhere
from .test_guide_sessions import GuideWorld, said
from .test_pending import FakeGitHub
from .test_web_sessions import FETCH, _site, lane, only_session

JSON = {"Accept": "application/json"}


@pytest.fixture
def site(tmp_path):
    return _site(tmp_path, GuideWorld(tmp_path))


def make(client, pr_id="PR2", **chosen):
    response = client.post(f"/pr/{pr_id}/guide", data=chosen, headers=FETCH)
    assert response.status_code == 204, response.text


def finished(client, world, pr_id="PR2", change=None, **chosen):
    """Make a guide and see it through. `change` can do something to what Claude wrote first."""
    make(client, pr_id, **chosen)
    session = next(each for each in world.manager.store.all() if each.is_active)
    outline, steps = as_written(world.tree)
    if change:
        change(outline, steps)
    world.guide_written(session.id, outline, steps)
    world.finish(session.id, cost=2.87)
    return session.id


def synced(world, pr_id="PR2"):
    """The next sync finds the pull request where its author has it."""
    conn = db.connect(world.config.cache_db_path)
    conn.execute("UPDATE pull_requests SET head_sha = ? WHERE id = ?", (git(world.tree, "rev-parse", "HEAD"), pr_id))
    conn.commit()
    conn.close()


def page(client, pr_id="PR2"):
    return client.get(f"/pr/{pr_id}/guide").text


def choices(page):
    """The list the bar opens: for each step, and the overview before them, its classes and its words."""
    menu = page.split('<details class="step-menu">')[1].split("</details>")[0]
    return [(found[0].split(), words(found[1])) for found in re.findall(r'<button type="button" class="step-choice([^"]*)"[^>]*>(.*?)</button>', menu, re.S)]


def strip(page):
    """The stretches along the foot of the bar, one for each step: their classes."""
    return [found.split() for found in re.findall(r'<span class="([^"]*)" data-strip="\d+"></span>', page)]


def section(page, name):
    return page.split(f'id="{name}"')[1].split('<section class="guide-page"')[0]


def marks(shown, number=2):
    """The marks of a step and of its first item, as the page's script sends them."""
    step = section(shown, f"step-{number}")
    return re.search(r'data-mark="(\w+)"', step)[1], re.search(r'data-item="(\w+)"[^>]*aria-label', step)[1]


def guided(client, world):
    """A finished guide whose session Claude Code can go on with."""
    session = finished(client, world)
    world.note_transcript(session, world.tree.with_name(f"{session}.jsonl"), said(world.now, "Written."))
    step, item = marks(page(client))
    return session, {"session": session, "step": step, "item": item, "first": 2, "last": 3, "question": "Why move it to the end?"}


def words(markup):
    return " ".join(html_text.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def test_a_pull_request_with_no_guide_offers_to_make_one(site):
    client, _ = site
    shown = page(client)
    assert "No guide to this pull request yet. It changes 12 lines in 3 files." in shown
    assert 'action="/pr/PR2/guide"' in shown and '<option value="opus" selected>' in shown and '<option value="xhigh" selected>' in shown
    assert "Making one counts as starting a review." in shown and "data-session" not in shown
    assert client.get("/pr/PR2/guide/status").json() == {"version": "none", "making": False, "cost": None}
    assert client.get("/pr/NONE/guide").status_code == client.get("/pr/NONE/guide/status").status_code == 404
    assert client.post("/pr/NONE/guide", headers=FETCH).status_code == 404


def test_making_a_guide_counts_as_starting_a_review(site):
    client, world = site
    assert "/pr/PR2" in client.get("/").text.split('id="lane-not_started"')[1]
    make(client, model="sonnet", effort="medium")
    session = only_session(world)
    assert (session.model, session.effort) == ("sonnet", "medium")
    mine = lane(client.get("/").text, "your_turn", "ready")
    assert "/pr/PR2" in mine and "Claude started on a guide" in mine and "Making a guide" in mine
    # Its row's button goes to the guide, not to a terminal.
    assert re.search(r'<a class="claude claude-running" href="/pr/PR2/guide"[^>]*data-guide[^>]*>Guide</a>', mine)
    # Under a button that says Guide, one word is enough, and leaves room for the cost. The button's title has them all.
    assert '<span class="claude-caption"><span class="claude-mark claude-running">Making</span>' in mine
    assert 'title="Making a guide. Claude started on a guide' in mine
    again = client.post("/pr/PR2/guide", headers=FETCH)
    assert (again.status_code, again.text) == (409, "A guide to this pull request is already being made.")
    # And it can be stopped, which puts the row back.
    client.post(f"/session/{session.id}/stop", headers=FETCH)
    world.runs[session.id].code = -15
    world.manager.tick()
    assert "/pr/PR2" in client.get("/").text.split('id="lane-not_started"')[1]
    assert "You stopped the guide before it was finished." in page(client)


def test_history_says_you_made_a_guide(site):
    client, world = site
    at = datetime(2030, 1, 1, 12, 5, tzinfo=timezone.utc)
    store = StateStore(world.config.state_dir, world.config.local_state_dir)
    Recorder(world.config, store, clock=lambda: at).record()          # where everything stood before
    make(client)
    said = client.get("/history").text
    assert "you made a guide" in said and "began a review" not in said


def test_a_guide_can_be_read_as_it_is_written(site):
    client, world = site
    make(client)
    session = only_session(world)
    shown = page(client)
    assert "Claude is reading the pull request." in shown and f'action="/session/{session.id}/stop"' in shown and "data-making" in shown
    before = client.get("/pr/PR2/guide/status").json()
    assert before["making"] is True

    outline, steps = as_written(world.tree)
    write_guide(world.config.guides_dir / session.id / "guide", outline, {1: steps[1]})
    after = client.get("/pr/PR2/guide/status").json()
    assert after["version"] != before["version"]
    shown = client.get("/pr/PR2/guide", params={"partial": "1"}).text
    assert "<html" not in shown and f'data-version="{after["version"]}"' in shown and f'data-session="{session.id}"' in shown
    assert "is wrapped by" in section(shown, "step-1") and "Claude has not written this step yet." in section(shown, "step-2")
    assert "Claude is writing the guide. You can start reading now." in shown and "Not written yet" in section(shown, "overview")
    assert "Not written yet" not in choices(shown)[1][1] and "Not written yet" in choices(shown)[2][1] and strip(shown) == [[], ["is-coming"]]

    world.guide_written(session.id)
    world.finish(session.id)
    done = client.get("/pr/PR2/guide/status").json()
    assert done["making"] is False and done["version"] != after["version"]
    assert "data-making" not in page(client) and "Guide ready" in client.get("/").text


def test_a_step_shows_its_code_and_says_where_each_why_comes_from(site):
    client, world = site
    finished(client, world)
    step = section(page(client), "step-2")
    assert '<span class="guide-path">libraries/cache.py</span>' in step
    assert re.search(r'<tr data-row class="is-new"><td>9</td><td>\+</td><td><span class="hl-k">def</span> <span class="hl-f">remembered</span>\(find\):</td></tr>', step)
    assert re.search(r'<tr data-row><td>1</td><td></td><td><span class="hl-k">class</span> <span class="hl-t">LibraryNotFound</span>', step)       # outside the diff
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
    start = section(page(client), "overview")
    drawn = json.loads(html_text.unescape(re.search(r'data-map="([^"]*)"', start)[1]))
    assert [node["id"] for node in drawn["nodes"]] == ["page", "find", "cache"] and len(drawn["edges"]) == 2
    said = words(start)
    assert "A page → find : a library's key" in said.replace("find:", "find :")
    assert "Hardest part" in said and "0 of 2 done" in said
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
    response = client.get("/pr/PR2/guide")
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
    assert "the whole catalog is read for it every time" in step.split(" data-ask data-fold=")[1]
    assert 'data-asks="1"' in shown and 'data-questions-switch aria-pressed="false"' in shown and "data-questions>" not in shown
    client.post("/pr/PR2/guide/marks", data={"session": session, "questions": "1"}, headers=FETCH)
    assert 'data-questions-switch aria-pressed="true"' in page(client) and "data-questions>" in page(client)
    finished(client, world)                                              # a new guide starts with them put away
    assert 'data-questions-switch aria-pressed="false"' in page(client)


def test_people_are_named_and_a_source_goes_to_what_they_said(site):
    client, world = site

    def change(outline, steps):
        steps[2]["whys"][0]["sources"].append({"kind": "conversation", "ref": "1"})

    finished(client, world, change=change)
    step = section(page(client), "step-2")
    assert "You pointed out that it grew forever, and @alice chose 500." in step
    assert ">review thread by you, cache.py 6</a>" in step and ">comment by @alice</a>" in step and "@me" not in step


def test_code_from_outside_the_repository_is_named_and_linked_where_it_is_from(site, tmp_path):
    client, world = site
    elsewhere = Elsewhere(tmp_path / "served")
    commit = elsewhere.repository("openedx/openedx-events", {"src/signals.py": "one\ntwo\n"})
    world.manager._fetcher = outside.Fetcher(world.config, look_up=elsewhere.look_up, transport=elsewhere.transport)
    world.manager._fetcher.config = parse_config({"sessions": {"clone_url": elsewhere.clone_url}}, base_dir=tmp_path)
    make(client)
    session = only_session(world)
    later, world.manager._spawn = [], lambda work, *args: later.append(lambda: work(*args))
    world.finish(session.id, result="Need: openedx/openedx-events")
    assert "Getting openedx/openedx-events, which Claude asked to read." in page(client)
    later[0]()
    assert "Claude is reading the pull request." in page(client)
    outline, steps = as_written(world.tree)
    steps[2]["whys"][0]["sources"].append({"kind": "code", "ref": "openedx-events:src/signals.py:2"})
    world.guide_written(session.id, outline, steps)
    world.finish(session.id)
    shown, at = page(client), "https://github.com/openedx/openedx-events"
    assert f'<a href="{at}/blob/{commit}/src/signals.py#L2" target="_blank" rel="noopener">openedx-events (main), signals.py 2</a>' in section(shown, "step-2")
    assert f'Outside this repository, Claude had this to read: <a href="{at}/tree/{commit}" target="_blank" rel="noopener">openedx-events (main)</a>.' in shown


def test_an_item_closes_to_the_line_that_says_what_it_is(site):
    client, world = site
    session = finished(client, world)

    def items():
        return re.findall(r'<section class="guide-item" data-item="([0-9a-f]{20})"([^>]*?) aria-label', section(page(client), "step-2"))

    def send(**fields):
        return client.post("/pr/PR2/guide/marks", data={"session": session, **fields}, headers=FETCH).status_code

    (first, _), (second, has) = items()
    assert "data-closed" not in has and "data-has-ask" in has          # the second has the question
    assert send(item=first, closed="1") == send(item=second, closed="1") == 204
    assert all("data-closed" in state for _, state in items())
    # Its heading and what to see in it are outside the part that closes, and its code and whys are in it.
    shown = section(page(client), "step-2").split('class="guide-inside"')
    assert 'class="guide-closer"' in shown[0] and "A hit, a miss, and the limit." in shown[0] and "<table>" not in shown[0]
    assert "<table>" in shown[1] and "Why is there a limit?" in shown[1]
    # The questions open the one that has a question, and leave the other.
    assert send(questions="1") == 204
    assert ["data-closed" in state for _, state in items()] == [True, False] and "data-reopened" in items()[1][1]
    assert send(questions="0") == 204 and all("data-closed" in state for _, state in items())
    assert send(item=first, closed="0") == 204 and "data-closed" not in items()[0][1]
    assert send(item="../x") == 404


def test_you_are_done_with_an_item_or_a_step_and_can_take_it_back(site):
    client, world = site
    session = finished(client, world)
    step, item = marks(page(client))

    def send(**fields):
        return client.post("/pr/PR2/guide/marks", data={"session": session, "step": step, **fields}, headers=FETCH).status_code

    def items():
        return re.findall(r'<section class="guide-item" data-item="\w+"([^>]*)>', section(page(client), "step-2"))

    assert send(item=item, done="1") == 204
    first, second = items()
    assert "data-closed" in first and "data-done" in first and "data-done" not in second
    assert "0 of 2 done" in page(client) and 'aria-pressed="true" title="You are done with this' in section(page(client), "step-2")
    assert send(done="1") == 204
    assert "1 of 2 done" in page(client) and re.search(r'id="step-2"[^>]* data-done hidden', page(client))
    assert send(item=item, done="0") == 204 and "0 of 2 done" in page(client) and "data-closed" not in items()[0]
    # Only what is in the step can be done, and only in a guide there is.
    assert send(item="f" * 20, done="1") == 404 and send(item="../x", done="1") == 404
    assert send(step="../../x", done="1") == 404 and send(session="nope", done="1") == 404
    assert client.post("/pr/NONE/guide/marks", data={"session": session, "step": step, "done": "1"}, headers=FETCH).status_code == 404


def test_a_guide_opens_at_the_step_you_left_it_at(site):
    client, world = site
    session = finished(client, world)
    second = marks(page(client))[0]

    def go(at, session=session):
        return client.post("/pr/PR2/guide/marks", data={"session": session, "at": at}, headers=FETCH).status_code

    assert ' data-at=""' in page(client)
    assert go(second) == 204 and f' data-at="{second}"' in page(client)
    assert go("overview") == 204 and ' data-at=""' in page(client)
    # Only a step there is, in the guide there is.
    assert go("f" * 20) == go("../x") == go(second, session="nope") == 404
    assert go(second) == 204
    finished(client, world)                                              # a new guide starts at its start
    assert ' data-at=""' in page(client) and go(second) == 409


def test_what_there_is_to_ask_about_a_whole_step_comes_before_its_code(site):
    client, world = site
    guided(client, world)
    step = section(page(client), "step-2")
    places = [step.index(what) for what in ("so the first is the", "What a second call finds", "data-whole>", "Ask about this step, or", 'class="guide-item"', "guide-related")]
    assert places == sorted(places)


def test_a_question_closes_to_its_first_line(site):
    client, world = site
    session, question = guided(client, world)
    step = section(page(client), "step-2")
    why = re.search(r'<div class="guide-why guide-fold" data-fold="(\w+)" data-begins-closed data-closed>', step)[1]       # Claude's own begin closed
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    world.answered(session)
    talk = re.search(r'<section class="guide-talk guide-fold" data-fold="(\w+)" data-talk', page(client))[1]               # and yours open
    for mark, how in ((why, {"opened": "1"}), (talk, {"closed": "1"})):
        assert client.post("/pr/PR2/guide/marks", data={"session": session, "item": mark, **how}, headers=FETCH).status_code == 204
    shown = page(client)
    assert f'data-fold="{why}" data-begins-closed>' in shown and f'data-fold="{talk}" data-closed data-talk' in shown


def test_the_foot_of_a_step_has_the_steps_that_are_related_to_it(site):
    client, world = site
    finished(client, world)
    foot = section(page(client), "step-1").split('class="guide-related"')[1]
    assert 'data-go="2"' in foot and "find → remembered: every call goes through it" in words(foot)
    assert "Read again" not in page(client) and "Mark as read" not in page(client)


def test_an_answer_whose_sources_could_not_be_read_when_it_came_shows_them_once_they_can(site):
    client, world = site
    session, question = guided(client, world)
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    world.manager._take_apart = lambda session, text: {"answer": text, "sources": [], "diagram": None}
    world.answered(session, "It holds.\n\nFrom: thread 1; code libraries/cache.py:12")
    assert "From: thread 1" in asked_part(page(client))
    del world.manager._take_apart
    part = asked_part(page(client))
    assert "From: thread 1" not in part and "review thread by you" in part and "cache.py 12" in part


def test_the_guide_you_have_goes_away_as_soon_as_a_new_one_is_begun(site):
    client, world = site
    first = finished(client, world)
    step, item = marks(page(client))

    def send(session, **fields):
        return client.post("/pr/PR2/guide/marks", data={"session": session, **fields}, headers=FETCH)

    assert send(first, step=step, item=item, done="1").status_code == send(first, at=step).status_code == 204
    dialog = page(client).split("data-again ")[1].split("</dialog>")[0]
    assert "This guide goes away as soon as you begin a new one, with what you marked in it. It does not come back" in words(dialog)

    make(client)
    second = next(each for each in world.manager.store.all() if each.is_active).id
    shown = page(client)
    assert "data-session" not in shown and 'class="guide-page"' not in shown and "data-making" in shown
    # A page that still has it on show can do nothing more with it.
    stale = send(first, questions="1")
    assert stale.status_code == 409 and "newer guide" in stale.text
    assert client.get("/pr/PR2/guide/file", params={"session": first, "item": item}).status_code == 404

    outline, steps = as_written(world.tree)
    write_guide(world.config.guides_dir / second / "guide", outline, {1: steps[1]})
    shown = page(client)
    assert f'data-session="{second}"' in shown and "You can start reading now." in shown
    assert ' data-at=""' in shown and "0 of 2 done" in shown and "data-done" not in section(shown, "step-2")
    # What you do with the new one as it is written is still there once it is whole.
    one, its_item = marks(shown, 1)
    assert send(second, step=one, item=its_item, done="1").status_code == send(second, at=one).status_code == 204
    write_guide(world.config.guides_dir / second / "guide", outline, steps)
    world.finish(second)
    shown = page(client)
    assert f'data-session="{second}"' in shown and "1 of 2 done" in shown and f' data-at="{one}"' in shown


def test_a_new_guide_that_fails_does_not_bring_back_the_one_before_it(site):
    client, world = site
    finished(client, world)
    make(client)
    second = next(each for each in world.manager.store.all() if each.is_active)
    world.finish(second.id, is_error=True, subtype="error_during_execution", result="Usage limit reached")
    shown = page(client)
    assert "data-session" not in shown and "Usage limit reached" in shown and "No guide to this pull request yet." in shown
    assert 'action="/pr/PR2/guide"' in shown                              # to make another


def test_a_new_guide_that_cannot_be_begun_leaves_the_one_you_have(site):
    client, world = site
    first = finished(client, world)
    refused = client.post("/pr/PR2/guide", data={"effort": "utmost"}, headers=FETCH)
    assert refused.status_code == 409 and "Effort must be one of" in refused.text
    assert f'data-session="{first}"' in page(client)


def test_looking_at_a_guide_is_what_makes_it_old_news(site):
    client, world = site
    session = finished(client, world)
    assert "Guide ready" in client.get("/").text
    assert client.post(f"/session/{session}/seen", headers=FETCH).status_code == 204
    assert "Guide ready" not in client.get("/").text
    # A review is looked at in its terminal, and this does not count as that.
    review = world.manager.start(world.manager._pull_request(only_session(world)))
    world.finish(review.id)
    client.post(f"/session/{review.id}/seen", headers=FETCH)
    assert world.get(review.id).seen_at is None


def test_a_sensitive_pull_requests_guide_is_masked(site):
    client, world = site
    finished(client, world, "PR4")
    shown = page(client, "PR4")
    assert "hidden while sensitive pull requests are masked" in shown and "libraries" not in shown and "ghsa" not in shown
    client.cookies.set("show_sensitive", "1")
    assert "libraries/cache.py" in page(client, "PR4")


def test_what_earlier_guides_cost_is_said_before_you_make_another(site):
    client, world = site
    finished(client, world)
    costs = json.loads(html_text.unescape(re.search(r'data-costs="([^"]*)"', page(client))[1]))
    assert costs == {"opus xhigh": "Your last guide with these cost $2.87."}
    finished(client, world, effort="low")
    finished(client, world)
    costs = json.loads(html_text.unescape(re.search(r'data-costs="([^"]*)"', page(client))[1]))
    assert costs["opus xhigh"] == "Your last 2 guides with these cost $2.87 each." and "opus low" in costs


def test_a_guide_of_an_older_commit_says_so_even_where_there_is_no_telling_what_changed(site):
    client, world = site
    finished(client, world)
    note = "The pull request has newer commits than this guide, which covers "
    assert note not in page(client)                 # the last sync did not know of its commit, but GitHub does
    world.push(BIGGER)
    synced(world)
    world.look_error = "could not read from GitHub"
    shown = page(client)
    assert note in shown and "What they change could not be worked out. could not read from GitHub" in shown and "Update the guide" not in shown
    world.manager.guide_files = lambda *asked: None               # as on another machine that shares your notes
    world.manager._looked.clear()
    assert note in page(client) and "could not be worked out" not in page(client) and "Looking at" not in page(client)


def test_a_guide_that_failed_says_why_and_offers_to_make_another(site):
    client, world = site
    make(client)
    world.finish(only_session(world).id, is_error=True, subtype="error_during_execution", result="Usage limit reached")
    shown = page(client)
    assert "The guide was not finished. Usage limit reached" in shown and "data-guide-make" in shown


def test_a_kept_guide_this_app_did_not_write_is_as_good_as_none(site):
    client, world = site
    finished(client, world)
    path = guide.guide_folder(world.config, "openedx/openedx-core", 2, sensitive=False) / "guide.json"
    kept = json.loads(path.read_text())
    kept["outline"]["steps"][0]["added"] = "many"
    path.write_text(json.dumps(kept))
    assert "No guide to this pull request yet." in page(client)


def test_guides_need_a_notes_folder_as_reviews_do(tmp_path):
    world = GuideWorld(tmp_path)
    world.manager.config = world.config = parse_config({}, base_dir=tmp_path)
    client, _ = _site(tmp_path, world)
    assert "To make guides, set <code>notes_dir</code>" in page(client) and "data-guide-make" not in page(client)
    assert client.post("/pr/PR2/guide", headers=FETCH).status_code == 409


def test_the_switch_says_what_it_shows(site):
    client, world = site
    finished(client, world)
    assert 'Questions<span class="guide-wide"> to ask</span> <span' in page(client) and "Author questions" not in page(client)


def test_the_bar_has_a_list_of_the_steps_by_name_with_what_there_is_to_know_of_each(site):
    client, world = site
    session = finished(client, world)
    shown = page(client)
    start, first, second = choices(shown)
    titles = [words(title) for title in re.findall(r'<span class="guide-what"><b>(.*?)</b>', section(shown, "overview"))]
    assert start == ([], "Overview 0 of 2 done") and [first[0], second[0]] == strip(shown) == [[], []]
    assert first[1].startswith(f"1 {titles[0]}") and second[1].startswith(f"2 {titles[1]}")
    assert "Hardest part" in second[1] and "Hardest part" not in first[1]
    assert "1 question to ask" in second[1] and "question" not in first[1]
    # Over the step is the pull request, which a step says nowhere else. A narrow panel leaves out what is only for a wide one.
    title = re.search(r"<h1[^>]*>(.*?)</h1>", section(shown, "overview"))[1]
    summary = shown.split('<details class="step-menu">')[1].split("</summary>")[0]
    line = summary.split('<span class="guide-pr" hidden>')[1].split('<span class="guide-at">')[0]
    assert f'title="openedx/openedx-core#2: {title}"' in summary and words(line) == f"openedx/ openedx-core #2 · {title}"
    assert words(re.sub(r'<span class="[^"]*guide-wide">.*?</span>', "", line)) == "openedx-core #2"
    # The list has a box over it to find a file or a function with, which each step has the names of.
    assert re.search(r'<input id="step-find" type="search"[^>]*>', shown) and '<div id="guide-find" class="guide-find" role="search" hidden>' in shown
    held = [json.loads(html_text.unescape(each)) for each in re.findall(r'data-held="([^"]*)"', shown)]
    assert [[path for path, _ in each["files"]] for each in held] == [["libraries/lookup.py"], ["libraries/cache.py", "libraries/errors.py"]]
    assert [name for name, *_ in held[1]["names"]] == ["remembered", "find_once", "LibraryNotFound"] and held[1]["names"][0][2] in marks(shown, 2)
    # The bar's own words for where you are are guide.js's. Until it has said them, they are right for the overview.
    assert '<span class="guide-at">Overview</span>' in shown and 'aria-label="Previous step" aria-keyshortcuts="ArrowLeft"' in shown and 'aria-label="Next step" aria-keyshortcuts="ArrowRight"' in shown

    client.post("/pr/PR2/guide/marks", data={"session": session, "step": marks(shown, 1)[0], "done": "1"}, headers=FETCH)
    shown = page(client)
    assert choices(shown)[0][1] == "Overview 1 of 2 done" and choices(shown)[1][0] == ["is-done"] and strip(shown) == [["is-done"], []]


def test_the_map_library_is_served_with_its_license(tmp_path):
    client = TestClient(create_app(parse_config({}, base_dir=tmp_path), background_sync=False, watch_sessions=False, allowed_hosts=("testserver",)))
    for name in ("dagre.min.js", "LICENSE", "README.md"):
        assert client.get(f"/static/vendor/dagre/{name}").status_code == 200


# ------------------------------------------------------- questions about one


def asked_part(shown):
    return shown.split('class="guide-asked"')[1].split("<template")[0]


def test_you_can_ask_about_lines_and_the_answer_is_shown_with_them(site):
    client, world = site
    session, question = guided(client, world)
    shown = page(client)
    assert " data-can-ask" in shown and "data-ask-item" in shown and shown.count("<tr data-row") > 10
    assert "Ask about this step, or select lines below to ask about them" in shown and "Draw this" in shown
    assert 'data-later="2030-01-01T13:00:00Z" data-later-cost="$0.17"' in shown
    before = client.get(f"/pr/PR2/guide/status?session={session}").json()

    asked = client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    assert asked.status_code == 204, asked.text
    during = client.get(f"/pr/PR2/guide/status?session={session}").json()
    assert during["asked"] != before["asked"] and during["version"] == before["version"]        # only the questions are new
    waiting = page(client)
    assert " data-answering" in waiting and "data-stop-answer" in waiting and "Why move it to the end?" in asked_part(waiting)
    (world.config.session_logs_dir / f"{session}.answer.jsonl").write_text(json.dumps({"type": "assistant", "message": {
        "id": "a", "content": [{"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": f"{world.tree}/libraries/lookup.py"}}]}}) + "\n")
    world.manager.tick()
    assert client.get(f"/pr/PR2/guide/status?session={session}").json()["doing"] == "Read libraries/lookup.py"

    world.answered(session)
    assert client.get(f"/pr/PR2/guide/status?session={session}").json()["asked"] not in (before["asked"], during["asked"])
    done = page(client)
    part = asked_part(done)
    assert " data-answering" not in done and f'data-item="{question["item"]}"' in part and 'data-first="2"' in part and 'data-last="3"' in part
    assert "About lines 11 to 12" in part and "<code>move_to_end</code>" in part and "review thread by you" in part
    assert "Moves to the end" in words(part) and "41 s, about" in words(part) and "Claude’s inference" in part
    assert "with what you marked and asked in it" in done

    # What Claude or you wrote is text on the page, whatever is in it.
    client.post("/pr/PR2/guide/ask", data={**question, "item": "", "question": "<script>x</script>"}, headers=FETCH)
    world.answered(session, "<img src=x onerror=y>", at="2030-01-01T12:03:00Z")
    part = asked_part(page(client))
    assert "<script>x" not in part and "<img" not in part and "&lt;img src=x" in part
    ids = re.findall(r'data-question="(\w+)"', part)
    assert len(ids) == 2 and client.post("/pr/PR2/guide/ask/remove", data={"session": session, "question": ids[1]}, headers=FETCH).status_code == 204
    assert re.findall(r'data-question="(\w+)"', asked_part(page(client))) == ids[:1]


def test_only_what_is_in_the_guide_can_be_asked_about(site):
    client, world = site
    session, question = guided(client, world)
    launched = len(world.launched)
    for wrong, status in (
        ({"last": 99}, 404), ({"first": "x"}, 404), ({"step": "f" * 20}, 404), ({"item": "../x"}, 404), ({"again": "../x"}, 404),
        ({"question": " \n "}, 422), ({"session": "00000000-0000-4000-8000-000000000000"}, 409),
    ):
        assert client.post("/pr/PR2/guide/ask", data={**question, **wrong}, headers=FETCH).status_code == status, wrong
    assert client.post("/pr/NONE/guide/ask", data=question, headers=FETCH).status_code == 404
    assert len(world.launched) == launched
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    again = client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    assert (again.status_code, again.text) == (409, "Claude is still answering your last question. Ask this one once it has.")
    client.post("/pr/PR2/guide/ask/stop", data={"session": session}, headers=FETCH)
    assert len(world.signals) == 1


def test_a_session_open_in_a_terminal_is_asked_once_that_is_ended(tmp_path):
    world = GuideWorld(tmp_path)
    open_ones, ended = {"all"}, []

    class Terminals:
        """Every session's terminal is open until it is ended."""
        revision = 0
        has_keyboard = staticmethod(lambda session_id: False)
        live = staticmethod(lambda: frozenset())
        adopt = let_go = staticmethod(lambda: frozenset())

        def unless_open(self, session_id, do):
            if open_ones:
                return False
            do()
            return True

        def close(self, session_id):
            ended.append(session_id)
            open_ones.clear()

    client, _ = _site(tmp_path, world, terminals=Terminals())
    session, question = guided(client, world)
    launched = len(world.launched)
    refused = client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    assert refused.status_code == 423 and "is open in its terminal, and can only be in one place at a time." in refused.text
    assert ended == [] and len(world.launched) == launched
    assert client.post("/pr/PR2/guide/ask", data={**question, "end": "1"}, headers=FETCH).status_code == 204
    assert ended == [session] and len(world.launched) == launched + 1


def test_a_guide_whose_session_cannot_be_asked_says_why_and_keeps_its_answers(site):
    client, world = site
    session, question = guided(client, world)
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    world.answered(session)
    client.post(f"/session/{session}/remove", headers=FETCH)
    shown = page(client)
    assert " data-can-ask" not in shown and "data-ask-item" not in shown
    assert "is not on this machine&#39;s list, so it cannot be asked anything. Make the guide again to ask about it." in shown
    assert "The first look at a library" in asked_part(shown) and "<textarea" not in asked_part(shown)


def test_what_claude_reads_for_an_answer_is_masked_with_the_rest(tmp_path):
    client, world = _site(tmp_path, GuideWorld(tmp_path))
    session, question = guided(client, world)
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    conn = db.connect(world.config.cache_db_path)
    conn.execute("UPDATE pull_requests SET is_sensitive = 1 WHERE id = 'PR2'")
    conn.commit()
    conn.close()
    world.manager.answer_so_far = lambda session_id: "Read secret.py"
    assert client.get(f"/pr/PR2/guide/status?session={session}").json()["doing"] == ""


# ---------------------------------------------- where lines are in their file


def test_the_whole_file_of_an_item_can_be_shown(site):
    client, world = site
    session, question = guided(client, world)
    assert page(client).count("data-whole-file") == 3
    asked = f"/pr/PR2/guide/file?session={session}&item={question['item']}"
    shown = client.get(asked)
    assert shown.status_code == 200
    text = words(shown.text)
    assert "libraries/cache.py Lines 9 to 17 of 19, marked. The whole file is new in this pull request." in text
    assert shown.text.count("<tr data-row") == 19 and shown.text.count(" is-here") == 9 and "<textarea" not in shown.text
    # Only what is in the guide can be asked for, and by nothing but its mark.
    for wrong in (asked.replace(question["item"], "f" * 20), asked.replace(question["item"], "../x"), asked.replace(session, "0" * 36), "/pr/PR2/guide/file"):
        assert client.get(wrong).status_code in (404, 410), wrong
    assert client.get(asked.replace("PR2", "NONE")).status_code == 404

    # It is masked with the rest of a sensitive pull request.
    conn = db.connect(world.config.cache_db_path)
    conn.execute("UPDATE pull_requests SET is_sensitive = 1 WHERE id = 'PR2'")
    conn.commit()
    conn.close()
    assert client.get(asked).status_code == 404


def test_a_guide_whose_commit_is_gone_still_shows_and_offers_no_whole_file(site):
    client, world = site
    session, question = guided(client, world)
    world.tree.rename(world.tree.with_name("elsewhere"))
    shown = page(client)
    assert "data-whole-file" not in shown and '<span class="hl-k">def</span> <span class="hl-f">remembered</span>' in shown
    gone = client.get(f"/pr/PR2/guide/file?session={session}&item={question['item']}")
    assert gone.status_code == 410 and "is no longer on this machine" in gone.text
    # The clone that checkouts come from does as well as the checkout.
    clone = world.config.repos_dir / "openedx" / "openedx-core.git"
    clone.parent.mkdir(parents=True)
    git(world.tree.with_name("elsewhere"), "clone", "--quiet", "--bare", ".", str(clone))
    assert "data-whole-file" in page(client)


def test_the_page_says_what_an_excerpt_is_inside_of(site):
    client, world = site
    def inner(outline, steps):
        steps[2]["places"][0].update(start=12, end=15)

    finished(client, world, change=inner)
    step = section(page(client), "step-2")
    assert re.findall(r'<tr class="guide-within"><td>(\d+)</td>', step) == ["9", "10"]
    assert step.index("guide-within") < step.index("<tr data-row")


def test_you_can_follow_up_on_a_question_the_guide_answers(site):
    client, world = site
    session, question = guided(client, world)
    step = section(page(client), "step-2")
    why = re.search(r'<div class="guide-why guide-fold" data-fold="(\w+)"', step)[1]
    assert f'data-step="{question["step"]}" data-why="{why}"' in step and "Ask a follow-up" in step
    asked = {"session": session, "step": question["step"], "why": why, "question": "Why not 1,000?"}
    assert client.post("/pr/PR2/guide/ask", data={**asked, "why": "f" * 20}, headers=FETCH).status_code == 404
    assert client.post("/pr/PR2/guide/ask", data=asked, headers=FETCH).status_code == 204
    assert "following up on this" in world.launched[-1]["prompt"] and "Why is there a limit?" in world.launched[-1]["prompt"]
    world.answered(session, "Nobody says.\n\nFrom: inference")
    part = asked_part(page(client))
    # It has no heading or box of its own: it goes under that question's answer, before the box there.
    assert 'class="guide-talk is-after"' in part and f'data-why="{why}"' in part and "<textarea" not in part and "<h3>" not in part
    assert 'data-asked-of="cache.py, after “Why is there a limit?”" data-in="libraries/cache.py"' in part and "Nobody says." in part
    client.post(f"/session/{session}/remove", headers=FETCH)
    assert "Ask a follow-up" not in page(client) and "Nobody says." in asked_part(page(client))


# ---------------------------------------------------------- new commits


@pytest.fixture
def behind(site):
    """A guide, with a session to go on with, that a new commit has left behind."""
    client, world = site
    session, question = guided(client, world)
    world.push(BIGGER)
    synced(world)
    return client, world, session, question


def update(client, session, **fields):
    return client.post("/pr/PR2/guide/update", data={"session": session, **fields}, headers=FETCH)


def test_new_commits_are_marked_on_the_overview_in_the_bar_and_on_the_step(behind):
    client, world, session, _ = behind
    launched = len(world.launched)
    shown = page(client)
    start = words(section(shown, "overview"))
    assert "1 new commit since this guide was made. It changes code in step 2 ." in start and "in no step" not in start
    assert start.count("Changed since") == 1 and "newer commits than this guide" not in start
    _, first, second = choices(shown)
    assert strip(shown) == [first[0], second[0]] and "is-changed" not in first[0] and "is-changed" in second[0]
    assert "Changed by new commits" in second[1] and "new commits" not in first[1]
    step = section(shown, "step-2")
    assert "New commits change this step. On GitHub, see cache.py 5 , cache.py 22-24 . What it shows here is as it was at" in words(step)
    assert re.search(r'files#diff-[0-9a-f]{64}R22-R24" title="libraries/cache.py"', step)
    assert "New commits change" not in section(shown, "step-1")
    # Its items show what they did, so none of them is marked. And it took nothing of Claude to say so.
    assert "Changed since" not in step.split('class="guide-item"')[1] and len(world.launched) == launched
    assert 'data-update-guide>Update the guide…</button>' in shown and f"/pull/2/files/{world.kept_of()['head']}.." in shown


def test_an_item_whose_lines_changed_says_so(site):
    client, world = site
    guided(client, world)
    world.push({"libraries/errors.py": "class LibraryNotFound(KeyError):\n    pass\n"})
    synced(world)
    _, cache, errors = section(page(client), "step-2").split('class="guide-item"')
    assert "Changed since" in errors and "Changed since" not in cache


def test_new_lines_in_no_step_are_said_with_where_they_are(site):
    client, world = site
    guided(client, world)
    world.push({"libraries/admin.py": "def clear():\n    pass\n"})
    synced(world)
    start = section(page(client), "overview")
    assert "No code in its steps has changed. 2 new changed lines are in no step: admin.py 1-2 ." in words(start)
    assert "is-changed" not in page(client) and "data-update-guide" in start


def test_the_dialog_has_the_guides_own_model_and_effort_and_what_reading_it_again_costs(behind):
    client, world, session, _ = behind
    long = said("2030-01-01T12:00:00Z", "Written.")
    long["message"]["usage"] = {"output_tokens": 1000, "cache_read_input_tokens": 305_000}
    world.note_transcript(session, world.transcripts[session], long)
    dialog = page(client).split('id="update-guide"')[1].split("</dialog>")[0]
    assert '<option value="opus" selected>' in dialog and '<option value="xhigh" selected>' in dialog
    said_of = json.loads(html_text.unescape(re.search(r'data-reading="([^"]*)"', dialog)[1]))
    assert said_of["opus"] == ["2030-01-01T13:00:00Z", "$2.45"] and said_of["sonnet"] == ["", "$1.22"]
    assert "It writes the outline and step 2 again. The other step stays as it is, with what you marked and asked there" in words(dialog)


def test_an_update_from_the_page_and_back(behind):
    client, world, session, question = behind
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    world.answered(session)
    first = marks(page(client), 1)[0]
    client.post("/pr/PR2/guide/marks", data={"session": session, "step": first, "done": "1"}, headers=FETCH)
    before = client.get("/pr/PR2/guide/status").json()["version"]
    assert update(client, session, model="sonnet", effort="low").status_code == 204
    command = world.launched[-1]["command"]
    assert command[command.index("--model") + 1] == "sonnet" and "Updating guide" in client.get("/").text

    # Until it is done, the guide is the one there was, to go on with. A question waits, and what is written of it stays.
    shown = page(client)
    assert "Claude is updating the guide for the new commits." in shown and "data-updating" in shown and "data-can-ask" in shown
    assert "data-update-guide" not in shown and "Make it again" not in shown and "Not written" not in shown and 'title="Stop updating the guide.' in shown
    assert client.post("/pr/PR2/guide/ask", data=question, headers=FETCH).status_code == 409
    assert client.post("/pr/PR2/guide/marks", data={"session": session, "questions": "1"}, headers=FETCH).status_code == 204
    world.update_written(session)
    world.now = "2030-01-01T12:04:00Z"
    status = client.get("/pr/PR2/guide/status").json()
    assert status["making"] and status["version"] != before

    world.update_ended(session, at="2030-01-01T12:05:00Z")
    shown = page(client)
    assert client.get("/pr/PR2/guide/status").json()["version"] not in (before, status["version"]) and "data-updating" not in shown
    start = words(section(shown, "overview"))
    assert "Updated just now for new commits. The cache keeps 1,000 libraries, and one can be forgotten." in start
    assert "1 of 2 done" in start and "Changed since" not in shown and "new commit" not in start.replace("new commits", "")
    assert "for $2.87, and updated just now with sonnet at low effort, for about" in start and "It covers " + git(world.tree, "rev-parse", "HEAD")[:7] in start
    step = section(shown, "step-2")
    assert "What changed: The limit went from 500 to 1,000, and forget is new." in words(step) and 'data-was="2"' in shown
    assert step.count("guide-fresh") == 2                                          # the step's own, and its new item's
    assert "is-fresh" in choices(shown)[2][0] and "Updated for new commits" in choices(shown)[2][1] and strip(shown)[1] == choices(shown)[2][0]
    talk = shown.split('<div class="guide-asked"')[1]
    assert 'data-n="2"' in talk and "Asked before the guide was updated" in talk and "data-questions" in shown


def test_an_update_that_fails_says_so_over_the_guide_there_was(behind):
    client, world, session, _ = behind
    head = world.kept_of()["head"]
    update(client, session)
    world.update_ended(session, at="2030-01-01T12:05:00Z", text="Usage limit reached", is_error=True, code=1)
    assert "Update failed" in client.get("/").text
    shown = page(client)
    assert "The guide could not be updated, and is as it was. Usage limit reached" in shown and f'data-commit="{head}"' in shown
    assert "data-update-guide" in shown and "This is as far as it got" not in shown
    client.post(f"/session/{session}/seen", headers=FETCH)
    assert "Update failed" not in client.get("/").text and "Usage limit reached" in page(client)
    # The pull request is where it was: in your turn, as one with a guide.
    assert "/pr/PR2" in lane(client.get("/").text, "your_turn", "ready")


def test_an_update_can_be_stopped_from_the_page(behind):
    client, world, session, _ = behind
    update(client, session)
    assert client.post(f"/session/{session}/stop", headers=FETCH).status_code == 204
    world.runs[session].code = -15
    world.manager.tick(transcripts=False)
    shown = page(client)
    assert "data-update-guide" in shown and "could not be updated" not in shown and "Changed since" in shown


def test_where_only_lines_moved_there_is_no_dialog_and_no_claude(site):
    client, world = site
    session, _ = guided(client, world)
    rebase(world.tree, {"libraries/lookup.py": '"""New at the top."""\n' + LOOKUP})
    synced(world)
    start = section(page(client), "overview")
    assert "The pull request was force-pushed after this guide was made. No code in its steps has changed" in words(start)
    assert 'name="alone" value="1"' in start and "data-update-guide" not in start and "/compare/" in start
    launched = len(world.launched)
    assert update(client, session, alone="1").status_code == 204
    start = section(page(client), "overview")
    assert len(world.launched) == launched and "force-pushed" not in start and "and updated 5m ago without Claude. It covers" in words(start)


def test_what_an_update_needs_to_have_the_session_to_itself(tmp_path):
    world = GuideWorld(tmp_path)

    class Terminals:
        """Every session's terminal is open until it is ended."""

        ended = []
        has_keyboard = staticmethod(lambda session_id: False)

        def live(self):
            return frozenset()

        def close(self, session_id):
            self.ended.append(session_id)

        def unless_open(self, session_id, do):
            if session_id not in self.ended:
                return False
            do()
            return True

    client, _ = _site(tmp_path, world, terminals=Terminals())
    session, _ = guided(client, world)
    world.push(BIGGER)
    synced(world)
    refused = update(client, session)
    assert refused.status_code == 423 and "is open in its terminal" in refused.text and not world.get(session).updating
    # What the app would do by itself needs nothing of the session. Here it finds that it cannot, and says so.
    assert update(client, session, alone="1").status_code == 204 and "those change what the guide shows" in world.get(session).error
    assert update(client, session, end="1").status_code == 204 and world.get(session).updating


def test_who_can_update_which_guide(behind):
    client, world, session, _ = behind
    assert update(client, "00000000-0000-4000-8000-000000000000").status_code == 409
    assert client.post("/pr/NONE/guide/update", data={"session": session}, headers=FETCH).status_code == 404
    refused = update(client, session, effort="utmost")
    assert refused.status_code == 409 and "Effort must be one of" in refused.text
    # With the session gone, the guide says why, and there is still a way to make another.
    del world.transcripts[session]
    world.manager._transcripts.clear()
    shown = page(client)
    assert "so this guide cannot be brought up to date. Make it again to cover the new commits." in words(shown)
    assert "data-update-guide" not in shown and "Make it again…" in shown and "Changed since" in shown


def test_what_an_update_does_can_be_watched(behind):
    client, world, session, _ = behind
    update(client, session)
    (world.config.session_logs_dir / f"{session}.update.jsonl").write_text(json.dumps(said("2030-01-01T12:04:00Z", "Reading what changed.")) + "\n")
    told = client.get(f"/session/{session}/first-pass").json()
    assert told["active"] and told["prompt"].startswith("The pull request has new commits") and "Reading what changed." in json.dumps(told["entries"])


def test_nothing_of_new_commits_shows_while_a_sensitive_pull_request_is_masked(site):
    client, world = site
    finished(client, world, "PR4")
    world.push(BIGGER)
    synced(world, "PR4")
    assert "New commits" not in page(client, "PR4") and "cache.py" not in page(client, "PR4") and world.looked == []
    client.cookies.set("show_sensitive", "1")
    assert "Changed since" in page(client, "PR4")


# ------------------------------------------------------ what you take from a guide

CORE = "openedx/openedx-core"


def note(client, session, **what):
    return client.post("/pr/PR2/guide/note", data={"session": session, **what}, headers=FETCH)


def notes_of(world, number=2, repo=CORE, sensitive=False):
    return read_notes(world.config, repo, number, sensitive=sensitive).text


def folds(shown, kind, number=2):
    return re.findall(rf'<div class="guide-{kind} guide-fold"[^>]*data-fold="(\w+)"', section(shown, f"step-{number}"))


def test_what_a_guide_says_can_go_in_your_notes_with_where_it_is_from(site):
    client, world = site
    session, question = guided(client, world)
    client.post("/pr/PR2/guide/ask", data=question, headers=FETCH)
    world.answered(session)
    shown = page(client)
    step = question["step"]
    asked_id = re.search(r'data-question="(\w+)"', asked_part(shown))[1]
    assert shown.count('data-to-notes="why"') == 3 and 'data-to-notes="ask"' in shown and f'data-to-notes="question" data-mark="{asked_id}"' in shown

    assert note(client, session, step=step, why=folds(shown, "why")[0]).json() == {"added": True}
    assert notes_of(world) == (
        "`libraries/cache.py`, lines 9 to 17 (step 2 of the guide, “What the cache keeps, and for how long”)\n\n"
        "> **Why is there a limit?**\n>\n> **Claude:** The first version had none. You pointed out that it grew forever, and @alice chose 500.\n"
    )
    assert note(client, session, step=step, ask=folds(shown, "ask")[0]).status_code == 200
    assert "`libraries/errors.py`, lines 1 to 2 (step 2" in notes_of(world) and "> **Claude, to ask the author:** A key with no library" in notes_of(world)
    assert note(client, session, question=asked_id).status_code == 200
    mine = notes_of(world).split("lines 11 to 12 (step 2")[1]
    assert "> **You:** Why move it to the end?\n>\n> **Claude:** The first look" in mine and "> Asked for again → Moves to the end → Stays" in mine
    # Once is enough.
    before = notes_of(world)
    assert note(client, session, question=asked_id).json() == {"added": False} and notes_of(world) == before


def test_only_what_is_in_the_guide_can_go_in_your_notes(site):
    client, world = site
    session, question = guided(client, world)
    why = folds(page(client), "why")[0]
    for wrong in ({}, {"why": why}, {"step": question["step"]}, {"step": question["step"], "why": "f" * 20}, {"step": question["step"], "ask": why}, {"question": "abc"}):
        assert note(client, session, **wrong).status_code == 404, wrong
    assert note(client, "0" * 36, step=question["step"], why=why).status_code == 404
    assert note(client, "00000000-0000-4000-8000-000000000000", step=question["step"], why=why).status_code == 409
    assert client.post("/pr/NONE/guide/note", data={"session": session}, headers=FETCH).status_code == 404
    assert notes_of(world) == ""


def test_a_guide_being_written_and_one_whose_session_is_gone_have_things_for_your_notes_too(site):
    client, world = site
    make(client)
    session = only_session(world).id
    outline, steps = as_written(world.tree)
    write_guide(world.config.guides_dir / session / "guide", outline, {1: steps[1]})
    shown = page(client)
    step, _ = marks(shown, 1)
    assert note(client, session, step=step, why=folds(shown, "why", 1)[0]).json() == {"added": True}
    world.guide_written(session, outline, steps)
    world.finish(session)
    client.post(f"/session/{session}/remove", data={"pr": "PR2"}, headers=FETCH)
    shown = page(client)
    assert " data-can-ask" not in shown
    step, _ = marks(shown)
    assert note(client, session, step=step, why=folds(shown, "why")[0]).json() == {"added": True}
    assert "Why wrap `find`" in notes_of(world) and "Why is there a limit?" in notes_of(world)


def test_a_sensitive_pull_requests_guide_adds_to_the_notes_that_stay_on_this_machine(site):
    client, world = site
    session = finished(client, world, "PR4")
    client.cookies.set("show_sensitive", "1")
    shown = page(client, "PR4")
    step, _ = marks(shown)
    sent = {"session": session, "step": step, "why": folds(shown, "why")[0]}
    assert client.post("/pr/PR4/guide/note", data=sent, headers=FETCH).status_code == 200
    kept = read_notes(world.config, "openedx/openedx-core-ghsa-1234-abcd", 1, sensitive=True)
    assert "Why is there a limit?" in kept.text and kept.path.is_relative_to(world.config.data_dir)


# ........................................................ a review comment


class Review(FakeGitHub):
    """GitHub, with the pull request where the tests' own checkout has it, and what is in your pending review."""

    def __init__(self, tree, **how):
        super().__init__(**how)
        self.tree, self.at, self.down = tree, "", False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        pass

    def query(self, query, variables=None):
        if self.down:
            raise GitHubError("Could not reach GitHub")
        found = super().query(query, variables)
        if query == FIND_PENDING and found.data["node"]:
            found.data["node"]["headRefOid"] = git(self.tree, "rev-parse", "HEAD")
            for mine in found.data["node"]["reviews"]["nodes"]:
                mine["commit"]["oid"] = self.at or found.data["node"]["headRefOid"]
        return found


@pytest.fixture
def reviewing(tmp_path):
    world = GuideWorld(tmp_path)
    review = Review(world.tree)
    client, world = _site(tmp_path, world, review=review)
    session, question = guided(client, world)
    del question["question"]
    return client, world, review, question


def where(client, lines, pr_id="PR2"):
    return client.get(f"/pr/{pr_id}/guide/comment", params=lines, headers=FETCH)


def comment(client, lines, words, pr_id="PR2", **more):
    seal = more.pop("seal", None) or where(client, lines, pr_id).json()["seal"]
    return client.post(f"/pr/{pr_id}/guide/comment", data={**lines, "body": words, "seal": seal, **more}, headers=FETCH)


def test_a_comment_on_lines_of_a_guide_goes_where_the_page_says_it_will(reviewing):
    client, world, review, lines = reviewing
    said = where(client, lines).json()
    assert said["can"] and said["link"] is None and said["says"] == (
        "This goes on lines 11 to 12 of cache.py, in a new pending review. Only you can see it until you submit the review on GitHub."
    )
    assert [query for query, _ in review.sent] == [FIND_PENDING]                    # which only asks
    done = comment(client, lines, "Is this\r\nmeant?  ")
    assert done.status_code == 200 and done.json()["on"] == "lines 11 to 12 of cache.py"
    assert re.fullmatch(r"https://github.com/openedx/openedx-core/pull/2/files\?added=\w{8}#diff-[0-9a-f]{64}R11-R12", done.json()["href"])
    (sent,) = review.of(START_REVIEW)
    assert sent["commit"] == git(world.tree, "rev-parse", "HEAD") and sent["body"] is None
    assert sent["threads"] == [{"path": "libraries/cache.py", "body": "Is this\nmeant?", "line": 12, "side": "RIGHT", "startLine": 11, "startSide": "RIGHT"}]

    review.pending = True
    assert "of cache.py, in the pending review you have begun. Only you" in where(client, lines).json()["says"]
    assert comment(client, {**lines, "last": 2}, "One line").json()["on"] == "line 11 of cache.py"
    assert review.of(ADD_COMMENT)[0]["input"]["pullRequestReviewId"] == "REVIEW0" and len(review.of(START_REVIEW)) == 1


def test_nothing_is_added_where_the_page_did_not_say_it_would_be(reviewing):
    client, world, review, lines = reviewing
    seal = where(client, lines).json()["seal"]
    # Two more lines at the top of the file since: the comment would be on lines with other numbers.
    world.push({"libraries/cache.py": "# One.\n# Two.\n" + git(world.tree, "show", "HEAD:libraries/cache.py") + "\n"})
    refused = comment(client, lines, "Is this meant?", seal=seal)
    assert refused.status_code == 412 and refused.json()["says"].startswith("This goes on lines 13 to 14 of cache.py, as the newest commit numbers them, in a new")
    assert not review.of(START_REVIEW) and not review.of(ADD_COMMENT)
    assert comment(client, lines, "Is this meant?", seal=refused.json()["seal"]).status_code == 200
    assert review.of(START_REVIEW)[0]["threads"][0]["line"] == 14
    # Someone else's word for where it goes is no good, and neither is none.
    for seal in ("f" * 20, "x"):
        assert comment(client, lines, "Hm.", seal=seal).status_code == 412


def test_lines_that_changed_since_send_the_comment_to_the_file_with_a_link_to_them(reviewing):
    client, world, review, lines = reviewing
    head = git(world.tree, "rev-parse", "HEAD")
    world.push({"libraries/cache.py": git(world.tree, "show", "HEAD:libraries/cache.py").replace("move_to_end(key)", "move_to_end(key, True)") + "\n"})
    said = where(client, lines).json()
    assert said["says"].startswith("New commits have changed these lines. So this goes on cache.py as a whole, in a new pending review, with a link to the lines.")
    assert said["link"] == f"https://github.com/{CORE}/blob/{head}/libraries/cache.py#L11-L12"
    assert comment(client, lines, f"{said['link']}\n\nHm.").json()["on"] == "cache.py"
    (sent,) = review.of(ADD_COMMENT)
    assert sent["input"]["subjectType"] == "FILE" and "line" not in sent["input"]


def test_a_pending_review_begun_at_an_older_commit_takes_a_comment_on_lines_only_where_both_number_them_alike(reviewing):
    client, world, review, lines = reviewing
    review.pending, review.at = True, git(world.tree, "rev-parse", "HEAD")
    world.push({"libraries/lookup.py": "# Another file.\n" + git(world.tree, "show", "HEAD:libraries/lookup.py") + "\n"})
    assert "This goes on lines 11 to 12 of cache.py, in the pending review you have begun." in where(client, lines).json()["says"]
    world.push({"libraries/cache.py": "# One.\n" + git(world.tree, "show", "HEAD:libraries/cache.py") + "\n"})
    said = where(client, lines).json()
    assert "You began your pending review at another commit, where these lines have other numbers" in said["says"] and "cache.py as a whole" in said["says"]


def test_a_pending_review_at_a_commit_github_does_not_name_takes_it_on_the_file(reviewing):
    client, world, review, lines = reviewing
    review.pending, review.at = True, "not a commit"
    said = where(client, lines).json()
    assert said["link"] and "So this goes on cache.py as a whole, in the pending review you have begun" in said["says"]


def test_a_file_the_pull_request_does_not_change_takes_no_comment(reviewing):
    client, world, review, lines = reviewing
    item = re.findall(r'data-item="(\w+)"[^>]*data-unchanged aria-label="libraries/errors.py', section(page(client), "step-2"))[0]
    lines = {**lines, "item": item, "first": 0, "last": 1}
    said = where(client, lines).json()
    assert not said["can"] and "The pull request does not change errors.py, so GitHub takes no comment on it." in said["says"]
    assert comment(client, lines, "Hm.").status_code == 412 and not review.of(ADD_COMMENT) and not review.of(START_REVIEW)


def test_with_no_clone_of_the_guides_commit_a_comment_goes_on_the_file(reviewing):
    client, world, review, lines = reviewing
    review.tree = world.tree.with_name("elsewhere")
    world.tree.rename(review.tree)
    said = where(client, lines).json()
    assert said["can"] and said["link"].endswith("/libraries/cache.py#L11-L12")
    assert said["says"].startswith("This computer does not have the commits it takes to say where these lines are in the diff now. So this goes on cache.py")


def test_only_lines_of_the_guide_take_a_comment_and_only_one_with_something_in_it(reviewing):
    client, world, review, lines = reviewing
    for wrong in ({"item": "f" * 20}, {"item": ""}, {"step": "f" * 20}, {"first": 5, "last": 40}, {"first": "x"}, {"session": "0" * 36}):
        assert where(client, {**lines, **wrong}).status_code == 404, wrong
    assert where(client, lines, "NONE").status_code == 404
    seal = where(client, lines).json()["seal"]
    assert comment(client, lines, "  \n", seal=seal).status_code == 422
    assert comment(client, lines, "x" * 60_001, seal=seal).status_code == 413
    long = "Line.\n" * 5_000                                              # more than a form is read of elsewhere
    assert comment(client, lines, long, seal=seal).status_code == 200
    assert review.of(START_REVIEW)[0]["threads"][0]["body"] == long.strip()
    other = client.post("/pr/PR2/guide/comment", data=lines, headers={"Origin": "https://example.com"})
    assert other.status_code == 403


def test_what_github_says_is_said_in_the_box(reviewing):
    client, _, review, lines = reviewing
    review.refuse_lines = {12}
    refused = comment(client, lines, "Hm.")
    assert refused.status_code == 502 and refused.text == "GitHub did not take the comment: line must be part of the diff."
    seal = where(client, lines).json()["seal"]
    review.down = True
    assert where(client, lines).status_code == 502 and "GitHub could not be asked where this can go. Could not reach GitHub" in where(client, lines).text
    assert comment(client, lines, "Hm.", seal=seal).status_code == 502


def test_a_finished_pull_request_takes_notes_and_no_comment_and_a_masked_one_neither_shows_nor_says(reviewing):
    client, world, review, lines = reviewing
    assert " data-can-comment" in page(client) and "data-comment " in page(client) and 'id="comment-lines"' in page(client)

    def change(**values):
        conn = db.connect(world.config.cache_db_path)
        for column, value in values.items():
            conn.execute(f"UPDATE pull_requests SET {column} = ? WHERE id = 'PR2'", (value,))
        conn.commit()
        conn.close()

    change(state="MERGED")
    shown = page(client)
    assert " data-can-comment" not in shown and "data-comment " not in shown and 'id="comment-lines"' not in shown and 'data-to-notes="why"' in shown
    assert where(client, lines).status_code == 409 and note(client, lines["session"], step=lines["step"], why=folds(shown, "why")[0]).status_code == 200
    change(state="OPEN", is_sensitive=1)
    assert where(client, lines).status_code == 404 and "data-comment " not in page(client)
    assert comment(client, lines, "Hm.", seal="f" * 20).status_code == 404 and not review.of(START_REVIEW)


def test_a_comment_from_claudes_words_says_so_and_one_from_yours_does_not(reviewing):
    client, world, _, lines = reviewing
    client.post("/pr/PR2/guide/ask", data={**lines, "question": "Why move <it>?"}, headers=FETCH)
    world.answered(lines["session"], "Because.")
    shown = page(client)
    starts = [html_text.unescape(each) for each in re.findall(r'data-starts="([^"]*)"', shown)]
    mine = [each for each in starts if "Claude suggested" not in each]
    assert mine == ["Why move <it>?"] and "Because" not in "".join(starts)
    assert "Why is there a limit?\n\n<sub>Claude suggested this question.</sub>" in starts and "chose 500" not in "".join(starts)
    assert 'data-starts="Why move &lt;it&gt;?"' in shown


def test_on_a_machine_that_cannot_ask_lines_still_take_a_comment(reviewing):
    client, world, _, lines = reviewing
    client.post(f"/session/{lines['session']}/remove", data={"pr": "PR2"}, headers=FETCH)
    step = section(page(client), "step-2")
    assert "data-ask-item" not in step and step.count("data-comment-item") == 1       # not on the file that is not in the diff


# ------------------------------------------------------------- interactives


def interactive_in(client, world, text=INTERACTIVE, **more):
    """A guide with an interactive about two lines of it."""
    session, question = guided(client, world)
    asked = client.post("/pr/PR2/guide/ask", data={**question, "question": "Show <b>it</b>", "make": "interactive", **more}, headers=FETCH)
    assert asked.status_code == 204, asked.text
    name = world.manager.answering(session)["id"]
    path = interactive.written(world.config.guides_dir / session, name)
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    world.answered(session, INTERACTIVE_ANSWER)
    return session, name


def shown_in(client):
    return page(client).split('<section class="guide-interactive"')[1].split("</section>")[0]


def test_an_interactive_is_named_on_the_page_and_nothing_of_it_is_there(site):
    client, world = site
    session, name = interactive_in(client, world, INTERACTIVE + "<script>onThisPage()</script>")
    whole, box = page(client), shown_in(client)
    assert "onThisPage" not in whole and "<iframe" not in whole and "Show &lt;b&gt;it&lt;/b&gt;" in whole
    assert f'data-src="/pr/PR2/guide/interactive/{name}?session={session}&amp;v=1"' in box and "<b>What the cache keeps</b>" in box
    assert "worked out from the code, not measured" in words(box) and "Ask for a change" in box and "Use real numbers" in box
    assert whole.count("data-make ") >= 3 and "Make it interactive" in whole          # for lines, and for each step


def test_an_interactive_is_served_with_nothing_it_can_reach(site):
    client, world = site
    session, name = interactive_in(client, world)
    served = client.get(f"/pr/PR2/guide/interactive/{name}?session={session}")
    assert served.status_code == 200 and "Pick a library to look it up." in served.text and "<title>What the cache keeps</title>" in served.text
    policy = served.headers["Content-Security-Policy"]
    assert policy.startswith("sandbox allow-scripts; default-src 'none';") and "allow-same-origin" not in policy and "frame-ancestors 'self'" in policy
    assert served.headers["X-Content-Type-Options"] == "nosniff" and served.headers["Cache-Control"] == "no-store"
    for wrong in ("ffffffffffff", "..%2Fasked", "x"):
        assert client.get(f"/pr/PR2/guide/interactive/{wrong}?session={session}").status_code == 404
    assert client.get(f"/pr/PR2/guide/interactive/{name}?session=x").status_code == 404
    assert client.get(f"/pr/PR4/guide/interactive/{name}?session={session}").status_code == 404
    client.post("/pr/PR2/guide/ask/remove", data={"session": session, "question": name}, headers=FETCH)
    assert client.get(f"/pr/PR2/guide/interactive/{name}?session={session}").status_code == 404


def test_a_change_to_an_interactive_is_asked_for_and_shown(site):
    client, world = site
    session, name = interactive_in(client, world)
    asked = {"session": session, "question": name}
    assert client.post("/pr/PR2/guide/interactive/change", data=asked, headers=FETCH).status_code == 422
    assert client.post("/pr/PR2/guide/interactive/change", data={**asked, "question": "ffffffffffff", "words": "x"}, headers=FETCH).status_code == 409
    assert client.post("/pr/PR2/guide/interactive/change", data={**asked, "words": "Start <i>small</i>"}, headers=FETCH).status_code == 204
    box = shown_in(client)
    assert "Changing it: Start &lt;i&gt;small&lt;/i&gt;" in box and "data-stop-answer" in box and "Ask for a change" not in box and "v=1" in box
    interactive.written(world.config.guides_dir / session, name).write_text(INTERACTIVE + "<p>Small</p>")
    world.answered(session, INTERACTIVE_ANSWER, at="2030-01-01T12:10:00Z")
    assert "Changed as you asked: Start &lt;i&gt;small&lt;/i&gt;" in shown_in(client) and "v=2" in shown_in(client)


def test_real_numbers_are_asked_for_in_a_terminal_that_is_started_for_it(tmp_path):
    world = GuideWorld(tmp_path, environments={"box": {"label": "Dev box", "prompt": "Use the box for {number}."}})
    began, open_ones = [], []

    class Terminals:
        def has_keyboard(self, session_id):
            return False

        def live(self):
            return frozenset()

        def unless_open(self, session_id, do):
            if session_id in open_ones:
                return False
            do()
            return True

        def open(self, session_id, cols, rows, saying=""):
            began.append(saying)
            open_ones.append(session_id)
            return None, True

        def close(self, session_id):
            open_ones.clear()

    client, _ = _site(tmp_path, world, terminals=Terminals())
    session, name = interactive_in(client, world)
    assert '<input type="checkbox" name="environment" value="box"> Dev box' in shown_in(client)
    asked = {"session": session, "question": name, "environment": "box"}
    assert client.post("/pr/PR2/guide/interactive/measure", data=asked, headers=FETCH).status_code == 204
    assert len(began) == 1 and "Use the box for 2." in began[0] and "openedx/openedx-core#2" in began[0]
    assert "Asked for real numbers in the Claude tab" in words(shown_in(client)) and f'data-terminal="{session}"' in shown_in(client)
    # A second time while that terminal is open, it says so, and can end it.
    refused = client.post("/pr/PR2/guide/interactive/measure", data=asked, headers=FETCH)
    assert refused.status_code == 423 and "is open in its terminal" in refused.text and len(began) == 1
    assert client.post("/pr/PR2/guide/interactive/measure", data={**asked, "end": "1"}, headers=FETCH).status_code == 204 and len(began) == 2
    # The page's next look takes it in once it is written.
    before = client.get(f"/pr/PR2/guide/status?session={session}", headers=JSON).json()["asked"]
    path = interactive.written(world.config.guides_dir / session, name, measured=True)
    path.write_text("<p>Real</p>")
    os.utime(path, (time.time() - 5,) * 2)
    assert client.get(f"/pr/PR2/guide/status?session={session}", headers=JSON).json()["asked"] != before
    box = words(shown_in(client))
    assert "Claude says it ran the code for these numbers" in box and "Use real numbers" not in box
    assert "<p>Real</p>" in client.get(f"/pr/PR2/guide/interactive/{name}?session={session}").text


@pytest.mark.parametrize(("what", "says"), [
    ({}, ""),                                                                                     # its lines are as they were
    ({"item": "", "first": 0, "last": 0}, "Once the guide is updated, it can be made again."),        # about the step, which changed
])
def test_an_interactive_says_when_new_commits_changed_what_it_is_about(site, what, says):
    client, world = site
    session, name = interactive_in(client, world, **what)
    assert "guide-note" not in shown_in(client)
    world.push(BIGGER)
    synced(world)
    page(client)
    assert says in words(shown_in(client)) and ("guide-note" in shown_in(client)) == bool(says)
    world.update(session, pr=type("Pull", (), {"repo": "openedx/openedx-core", "number": 2, "is_sensitive": False, "id": "PR2", "base_ref": "main"})())
    world.update_written(session)
    world.update_ended(session)
    box = shown_in(client)
    assert ("it may be wrong now" in box and "data-make-current" in box) == bool(says)


def test_a_sensitive_pull_requests_guide_offers_none(site):
    client, world = site
    client.cookies.set("show_sensitive", "1")
    finished(client, world, "PR4")
    assert "Make it interactive" not in page(client, "PR4") and "guide-page" in page(client, "PR4")
