"""Making a tour: a session like a review's, held to reading, whose files the app checks and keeps."""

import json
from datetime import datetime

import pytest

from review_docket import tour
from review_docket.checkout import Checkout
from review_docket.sessions import TOUR, SessionError, describe, draft_of, for_tab, foremost

from .test_sessions import PR, SECRET, World
from .tour_case import as_written, git, make_tree, talk, write_tour


class TourWorld(World):
    """A World whose checkouts are real, since a tour reads them."""

    def __init__(self, tmp_path, **settings):
        super().__init__(tmp_path, **settings)
        self.tree = make_tree(tmp_path / "tree")
        for number in (1, 2, 7):             # the pull requests of these tests, and of the web app's
            git(self.tree, "update-ref", f"refs/remotes/origin/pr/{number}", "HEAD")
        self.asked = []
        self.manager._converse = self.converse

    def note_transcript(self, session_id, path, *lines):
        """Write what Claude Code keeps of a session, which has the whole count of what each message used."""
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        self.transcripts[session_id] = path

    def converse(self, pr_id):
        self.asked.append(pr_id)
        return talk()

    def prepare(self, **asked):
        super().prepare(**asked)
        return Checkout(self.tree, git(self.tree, "rev-parse", "HEAD"))

    def launch(self, command, **where):
        so_far = where["log_path"].read_text() if where["log_path"].exists() else ""
        run = super().launch(["--session-id", command[3], *command], **where)
        where["log_path"].write_text(so_far)            # the real one adds to the log, as when a tour is put right
        self.launched[-1]["command"] = command
        return run

    def tour_written(self, session_id, outline=None, steps=None):
        good, good_steps = as_written(self.tree)
        write_tour(self.config.tours_dir / session_id / "tour", outline or good, good_steps if steps is None else steps)

    def kept(self, pr=PR):
        return tour.kept_tour(tour.tour_folder(self.config, pr.repo, pr.number, sensitive=pr.is_sensitive))


@pytest.fixture
def world(tmp_path):
    return TourWorld(tmp_path)


def test_a_tour_is_held_to_reading_and_to_writing_itself(world):
    session = world.manager.start_tour(PR)
    run = world.launched[0]
    folder = world.config.tours_dir / session.id
    assert run["cwd"] == folder and world.asked == ["PR1"]
    command = run["command"]
    assert command[:4] == ["claude", "-p", "--session-id", session.id]
    assert command[command.index("--name") + 1] == "Tour widgets#7: Fix the parser"
    assert command[command.index("--tools") + 1] == "Read,Grep,Glob,Write"
    assert command[command.index("--allowedTools") + 1:] == ["Read", "Grep", "Glob", "Edit(tour/**)"]
    assert command[command.index("--permission-mode") + 1] == "dontAsk"
    assert {"--restricted", "--safe-mode", "--strict-mcp-config"} <= set(command)
    assert "--max-budget-usd" not in command and "--add-dir" not in command
    assert json.loads(command[command.index("--settings") + 1]) == {"permissions": {"additionalDirectories": [str(world.tree)]}}
    assert run["prompt"].startswith("Make a guided tour") and str(world.tree) in run["prompt"]
    assert (folder / "material" / "diff.txt").exists() and (folder / "tour").is_dir()
    saved = world.get(session.id)
    assert (saved.profile, saved.state, saved.permission_mode) == (TOUR, "running", "")
    assert saved.head_sha == git(world.tree, "rev-parse", "HEAD")


def test_the_model_and_effort_are_your_settings_or_what_you_choose(tmp_path):
    world = TourWorld(tmp_path, tour={"model": "sonnet", "effort": "medium", "instructions": "Say more about the JavaScript."})
    first = world.manager.start_tour(PR)
    assert (first.model, first.effort) == ("sonnet", "medium")
    assert world.launched[0]["prompt"].endswith("Say more about the JavaScript.\n")
    world.tour_written(first.id)
    world.finish(first.id)
    second = world.manager.start_tour(PR, model="fable", effort="xhigh")
    assert (second.model, second.effort) == ("fable", "xhigh")
    with pytest.raises(SessionError, match="does not look like a model"):
        world.manager.start_tour(PR, model="--evil")
    with pytest.raises(SessionError, match="Effort must be one of"):
        world.manager.start_tour(PR, effort="utmost")


def test_a_finished_tour_is_kept_beside_your_notes(world):
    session = world.manager.start_tour(PR)
    world.tour_written(session.id)
    world.finish(session.id, cost=2.5)
    assert world.get(session.id).state == "finished" and len(world.launched) == 1
    kept = world.kept()
    assert (kept["session"], kept["complete"], kept["cost"], kept["effort"]) == (session.id, True, 2.5, "xhigh")
    assert [step["n"] for step in kept["steps"]] == [1, 2]
    assert world.posted == [] and draft_of(world.get(session.id)) is None       # it is no review to post


def test_claude_is_asked_once_to_put_right_what_does_not_hold(world):
    session = world.manager.start_tour(PR)
    outline, steps = as_written(world.tree)
    steps[1]["sources"].append({"kind": "commit", "ref": "deadbeef"})
    world.tour_written(session.id, outline, steps)
    world.finish(session.id, cost=2.0)
    assert world.get(session.id).state == "running" and world.kept() is None
    again = world.launched[1]
    assert again["command"][:4] == ["claude", "-p", "--resume", session.id] and "--name" not in again["command"]
    assert again["log"] == world.launched[0]["log"] and "Edit(tour/**)" in again["command"]
    assert "- tour/step-1.json: it gives a source that does not exist" in again["prompt"]
    # It is no better the second time. That was its one chance: the tour is kept, without what does not hold.
    world.finish(session.id, cost=2.3)
    assert world.get(session.id).state == "finished" and len(world.launched) == 2
    assert world.get(session.id).run_cost_usd == 2.3
    assert [source["kind"] for source in world.kept()["steps"][0]["sources"]] == ["code", "description"]


def test_the_one_chance_is_remembered_across_a_restart(world):
    session = world.manager.start_tour(PR)
    outline, steps = as_written(world.tree)
    world.tour_written(session.id, outline, {1: steps[1]})
    world.finish(session.id)
    assert "- tour/step-2.json: it is missing." in world.launched[1]["prompt"]
    world.manager._working.clear()
    world.manager._runs.clear()
    world.finish(session.id)
    assert len(world.launched) == 2 and world.get(session.id).state == "finished"
    kept = world.kept()
    assert kept["complete"] is False and kept["steps"][1] is None


def test_a_tour_whose_correction_fails_is_still_a_tour(world):
    session = world.manager.start_tour(PR)
    outline, steps = as_written(world.tree)
    del steps[2]
    world.tour_written(session.id, outline, steps)
    world.finish(session.id)
    world.finish(session.id, is_error=True, subtype="error_during_execution", result="Usage limit reached")
    assert (world.get(session.id).state, world.get(session.id).error) == ("finished", None)


def test_claude_that_writes_no_tour_has_failed(world):
    session = world.manager.start_tour(PR)
    world.finish(session.id)
    assert "tour/outline.json: it is missing" in world.launched[1]["prompt"]
    world.finish(session.id)
    saved = world.get(session.id)
    assert (saved.state, saved.error) == ("failed", "Claude finished, but wrote no tour that could be read.") and world.kept() is None


def test_a_stopped_tour_is_kept_as_far_as_it_got_but_never_over_a_whole_one(world):
    outline, steps = as_written(world.tree)
    first = world.manager.start_tour(PR)
    world.tour_written(first.id, outline, {1: steps[1]})
    world.manager.stop(first.id)
    world.runs[first.id].code = -15
    world.manager.tick()
    assert world.get(first.id).state == "stopped" and len(world.launched) == 1
    assert (world.kept()["session"], world.kept()["complete"], world.kept()["state"]) == (first.id, False, "stopped")

    second = world.manager.start_tour(PR)
    world.tour_written(second.id)
    world.finish(second.id)
    third = world.manager.start_tour(PR)
    world.tour_written(third.id, outline, {1: steps[1]})
    world.manager.stop(third.id)
    world.runs[third.id].code = -15
    world.manager.tick()
    assert world.kept()["session"] == second.id


def test_an_old_claude_code_is_named_as_the_reason(world):
    session = world.manager.start_tour(PR)
    world.launched[0]["errors"].write_text("error: unknown option '--restricted'\n")
    world.runs[session.id].code = 1
    world.manager.tick()
    assert world.get(session.id).state == "failed" and "Update it with `claude update`" in world.get(session.id).error


def test_a_sensitive_pull_requests_tour_never_leaves_this_machine(world):
    session = world.manager.start_tour(SECRET)
    assert session.name == "Tour widgets-ghsa-1234#2"
    world.tour_written(session.id)
    world.finish(session.id)
    folder = tour.tour_folder(world.config, SECRET.repo, SECRET.number, sensitive=True)
    assert world.config.data_dir in folder.parents and world.kept(SECRET) is not None


def test_what_a_tour_has_cost_so_far_comes_from_its_transcript(world, tmp_path):
    """The stream a run writes gives each message's usage as it begins, with next to none of what Claude writes."""
    session = world.manager.start_tour(PR)
    message = {"id": "m1", "model": "claude-opus-5-6", "content": [{"type": "text", "text": "Reading."}], "stop_reason": None}
    world.write(session.id, {"type": "assistant", "message": {**message, "usage": {"input_tokens": 1_000_000, "output_tokens": 8}}})
    world.manager.tick()
    assert world.view(session.id).cost == "~$4.00"                 # all there is to go by, before there is a transcript
    world.note_transcript(session.id, tmp_path / "t.jsonl", {
        "type": "assistant", "timestamp": "2030-01-01T12:00:01Z",
        "message": {**message, "stop_reason": "end_turn", "usage": {"input_tokens": 1_000_000, "output_tokens": 100_000}},
    })
    world.write(session.id, {"type": "system", "subtype": "status"})
    world.manager.tick()
    assert world.view(session.id).cost == "~$6.00"
    # One that is stopped has no exact figure, so this is what stands.
    world.manager.stop(session.id)
    world.runs[session.id].code = -15
    world.manager.tick()
    assert world.view(session.id).cost == "~$6.00"


def test_bots_you_have_named_are_left_out_of_what_claude_reads(tmp_path):
    world = TourWorld(tmp_path, status={"bots": ["Alice"]})
    session = world.manager.start_tour(PR)
    said = (world.config.tours_dir / session.id / "material" / "conversation.md").read_text()
    assert "@me" in said and "four times as fast" not in said and "@alice: Yes" not in said


# ------------------------------------------------ beside a review


def test_a_tour_can_be_made_while_a_review_runs_and_takes_its_checkout(world):
    review = world.manager.start(PR)
    world.prepared_in.clear()
    made = world.manager.start_tour(PR)
    assert world.prepared_in == []                   # the review has it, so it is not brought up to date under it
    assert world.get(made.id).checkout == world.get(review.id).checkout == str(world.tree)
    with pytest.raises(SessionError, match="A tour of this pull request is already being made"):
        world.manager.start_tour(PR)
    with pytest.raises(SessionError, match="A review of this pull request is already running"):
        world.manager.start(PR)


def test_a_review_can_start_while_a_tour_is_made(world):
    world.manager.start_tour(PR)
    review = world.manager.start(PR)
    assert world.get(review.id).state == "running"


def test_a_blank_session_waits_for_a_tour_as_for_a_review(world):
    world.manager.start_tour(PR)
    with pytest.raises(SessionError, match="A tour of this pull request is running. Start the session once it is done."):
        world.manager.start_blank(PR)


def test_tours_count_toward_how_many_may_run(tmp_path):
    world = TourWorld(tmp_path, sessions={"max_running": 1})
    world.manager.start_tour(PR)
    with pytest.raises(SessionError, match="1 tours are already running, which is the limit"):
        world.manager.start(SECRET)


def test_a_checkout_with_work_in_it_is_left_alone_and_the_tour_gets_its_own(world):
    (world.tree / "libraries" / "cache.py").write_text("# half done\n")
    session = world.manager.start_tour(PR)
    apart = world.config.tours_dir / f"{session.id}.checkout"
    assert world.get(session.id).checkout == str(apart) and "OrderedDict" in (apart / "libraries" / "cache.py").read_text()
    assert (world.tree / "libraries" / "cache.py").read_text() == "# half done\n"
    world.tour_written(session.id)
    world.finish(session.id)
    assert world.kept()["complete"]
    world.manager.remove(session.id)
    assert not apart.exists() and not (world.config.tours_dir / session.id).exists() and world.kept() is not None


# ------------------------------------------------- what the pages say


def test_a_row_says_where_a_tour_stands(world):
    session = world.manager.start_tour(PR)
    said = world.view(session.id)
    assert (said.kind, said.label, said.tour, said.reviews) == ("running", "Making a tour", True, True)
    world.tour_written(session.id)
    world.finish(session.id)
    said = world.view(session.id)
    assert (said.kind, said.label, said.needs_you, said.can_post) == ("ready", "Tour ready", True, False)
    assert said.how == "Tour, with opus at xhigh effort"
    world.manager.note_seen(session.id)
    assert (world.view(session.id).kind, world.view(session.id).label) == ("open", "Idle")


def test_a_review_comes_before_a_tour_with_nothing_new_to_say(world):
    review = world.manager.start(PR)
    world.finish(review.id)
    world.manager.note_seen(review.id)
    made = world.manager.start_tour(PR)
    world.tour_written(made.id)
    views = [describe(session, world_now(world)) for session in world.manager.store.for_pr("PR1")]
    assert foremost(views).id == made.id and for_tab(views, None).id == review.id        # at work, so the row shows it
    world.finish(made.id)
    world.manager.note_seen(made.id)
    views = [describe(session, world_now(world)) for session in world.manager.store.for_pr("PR1")]
    assert foremost(views).id == review.id and for_tab(views, made.id).id == made.id


def world_now(world):
    return datetime.fromisoformat(world.now.replace("Z", "+00:00"))


def test_what_earlier_tours_cost_is_by_model_and_effort(world):
    for cost, chosen in ((2.0, {}), (3.0, {}), (9.0, {"model": "fable"})):
        session = world.manager.start_tour(PR, **chosen)
        world.tour_written(session.id)
        world.finish(session.id, cost=cost)
    assert sorted(world.manager.tour_costs("opus", "xhigh")) == [2.0, 3.0]
    assert world.manager.tour_costs("fable", "xhigh") == [9.0] and world.manager.tour_costs("haiku", "low") == []


def test_carried_on_in_a_terminal_claude_asks_as_it_does_anywhere(world, tmp_path):
    session = world.manager.start_tour(PR)
    world.tour_written(session.id)
    world.finish(session.id)
    world.transcripts[session.id] = tmp_path / "transcript.jsonl"
    command, cwd = world.manager.terminal_command(session.id)
    assert cwd == world.config.tours_dir / session.id and command[:3] == ["claude", "--resume", session.id]
    assert "--restricted" not in command and "--permission-mode" not in command and str(world.tree) in " ".join(command)
