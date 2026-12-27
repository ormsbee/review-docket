"""Making a tour: a session like a review's, held to reading, whose files the app checks and keeps."""

import json
from datetime import datetime

import pytest

from review_docket import tour
from review_docket.checkout import Checkout, CheckoutError
from review_docket.sessions import TOUR, SessionError, describe, draft_of, for_tab, foremost

from .test_sessions import PR, SECRET, World
from .tour_case import BIGGER, answer, as_written, git, make_tree, push, talk, updated, write_tour


class TourWorld(World):
    """A World whose checkouts are real, since a tour reads them."""

    def __init__(self, tmp_path, **settings):
        super().__init__(tmp_path, **settings)
        self.tree = make_tree(tmp_path / "tree")
        for number in (1, 2, 7):             # the pull requests of these tests, and of the web app's
            git(self.tree, "update-ref", f"refs/remotes/origin/pr/{number}", "HEAD")
        self.asked = []
        self.manager._converse = self.converse
        self.looked = []             # the pull requests whose newest commits GitHub was asked for
        self.look_error = None
        self.manager._look = self.look

    def note_transcript(self, session_id, path, *lines):
        """Write what Claude Code keeps of a session, which has the whole count of what each message used."""
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        self.transcripts[session_id] = path

    def converse(self, pr_id):
        self.asked.append(pr_id)
        return talk()

    def look(self, tree, number, base_ref):
        """What GitHub has is what the tests' own checkout is at."""
        self.looked.append(number)
        if self.look_error:
            raise CheckoutError(self.look_error)
        return git(self.tree, "rev-parse", "HEAD"), git(self.tree, "merge-base", f"refs/remotes/origin/{base_ref}", "HEAD")

    def push(self, files, **how):
        """Another commit on the pull request."""
        return push(self.tree, files, **how)

    def update(self, session_id, pr=PR, **chosen):
        self.manager.update_tour(pr, session_id, tour.tour_folder(self.config, pr.repo, pr.number, sensitive=pr.is_sensitive), **chosen)

    def update_written(self, session_id, outline=None, steps=None, *, number=1):
        good, good_steps = updated(self.tree)
        write_tour(self.config.tours_dir / session_id / "tour" / f"update-{number}", outline or good, good_steps if steps is None else steps)

    def update_ended(self, session_id, *, at="2030-01-02T09:06:00Z", code=0, text="Updated.", **result):
        """Claude is done with its part of an update, or gives up, and its process ends."""
        self.now = at
        with self.transcripts[session_id].open("a") as transcript:
            transcript.write(json.dumps(said(at, text)) + "\n")
        with (self.config.session_logs_dir / f"{session_id}.update.jsonl").open("a") as log:
            log.write(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 9, "result": text, **result}) + "\n")
        self.runs[session_id].code = code
        self.manager.tick(transcripts=False)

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

    def toured(self, pr=PR):
        """Make a tour and see it through, with a transcript of it to go on from, as Claude Code keeps one."""
        session = self.manager.start_tour(pr)
        self.tour_written(session.id)
        self.finish(session.id, cost=2.5)
        self.note_transcript(session.id, self.tree.with_name(f"{session.id}.jsonl"), said(self.now, "Written."))
        return session.id

    def ask(self, session_id, question="Why move it to the end?", *, first=2, last=3, whole=False, **more):
        folder = tour.tour_folder(self.config, PR.repo, PR.number, sensitive=False)
        kept = self.kept()
        step = tour.shown(kept, tour.Marks(), repo=PR.repo, number=PR.number)["steps"][1]
        about = tour.asked_about(kept, step["mark"], *(() if whole else (step["places"][0]["mark"], first, last)))
        self.manager.ask(session_id, folder, about, question, **more)

    def answered(self, session_id, text=None, *, at="2030-01-01T12:00:41Z", code=0, **result):
        """Claude answers, or fails to, and its process ends."""
        self.now = at
        if text is None:
            text = answer(self.tree)
        with self.transcripts[session_id].open("a") as transcript:
            transcript.write(json.dumps(said(at, text)) + "\n")
        with (self.config.session_logs_dir / f"{session_id}.answer.jsonl").open("a") as log:
            log.write(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 9, "result": text, **result}) + "\n")
        self.runs[session_id].code = code
        self.manager.tick(transcripts=False)

    def questions(self, session_id):
        return tour.asked(tour.tour_folder(self.config, PR.repo, PR.number, sensitive=False), session_id)

    def kept_of(self, repo="openedx/openedx-core", number=2):
        """The tour of the web app's own pull request."""
        return tour.kept_tour(tour.tour_folder(self.config, repo, number, sensitive=False))

    def kept(self, pr=PR):
        return tour.kept_tour(tour.tour_folder(self.config, pr.repo, pr.number, sensitive=pr.is_sensitive))


def said(at, text, stop="end_turn", **more):
    """A message of Claude's as a transcript has it, that used 20,000 tokens it had read before and wrote 1,000."""
    return {"type": "assistant", "timestamp": at, "message": {
        "id": f"m-{at}", "model": "claude-opus-5-6", "stop_reason": stop, "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 0, "output_tokens": 1000, "cache_read_input_tokens": 20_000}, **more,
    }}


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


def test_a_stopped_tour_is_kept_as_far_as_it_got(world):
    outline, steps = as_written(world.tree)
    first = world.manager.start_tour(PR)
    world.tour_written(first.id, outline, {1: steps[1]})
    world.manager.stop(first.id)
    world.runs[first.id].code = -15
    world.manager.tick()
    assert world.get(first.id).state == "stopped" and len(world.launched) == 1
    assert (world.kept()["session"], world.kept()["complete"], world.kept()["state"]) == (first.id, False, "stopped")


def test_a_tour_is_put_away_as_another_is_begun_and_deleted_once_that_is_whole(world):
    folder = tour.tour_folder(world.config, PR.repo, PR.number, sensitive=False)

    def there():
        return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())

    first = world.toured()
    world.ask(first)
    world.answered(first)
    tour.set_marks(folder, first, questions=True)
    assert there() == ["asked.json", "marks.json", "tour.json"]
    second = world.manager.start_tour(PR)
    put_away = ["replaced/asked.json", "replaced/marks.json", "replaced/tour.json"]
    assert world.kept() is None and there() == put_away
    # It wrote nothing, and so there is nothing to put away for the next. What there is of that one is kept, over no other.
    world.finish(second.id, is_error=True, subtype="error_during_execution", result="Usage limit reached")
    assert world.kept() is None and there() == put_away
    third = world.manager.start_tour(PR)
    assert there() == put_away
    outline, steps = as_written(world.tree)
    world.tour_written(third.id, outline, {1: steps[1]})
    world.manager.stop(third.id)
    world.runs[third.id].code = -15
    world.manager.tick()
    assert world.kept()["session"] == third.id and there() == [*put_away, "tour.json"]
    fourth = world.toured()
    assert world.kept()["session"] == fourth and there() == ["tour.json"]


def test_a_tour_that_cannot_be_put_away_stays_and_no_other_is_begun(world, monkeypatch):
    first = world.toured()

    def full(folder):
        raise OSError("No space left on device")

    monkeypatch.setattr(tour, "put_away", full)
    with pytest.raises(SessionError, match="could not be put away to make another: No space left"):
        world.manager.start_tour(PR)
    assert world.kept()["session"] == first and not any(session.is_active for session in world.manager.store.all())


def test_a_question_about_a_tour_is_dropped_as_another_is_begun(world):
    first = world.toured()
    world.ask(first)
    world.manager.start_tour(PR)
    assert world.signals == [(world.runs[first].pid, 15)]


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


# ------------------------------------------------------- questions about one


def test_a_question_goes_on_with_the_session_that_made_the_tour_and_can_only_read(world):
    made = world.toured()
    world.ask(made)
    run = world.launched[-1]
    command = run["command"]
    assert command[:4] == ["claude", "-p", "--resume", made] and run["cwd"] == world.config.tours_dir / made
    assert command[command.index("--tools") + 1] == "Read,Grep,Glob"
    assert command[command.index("--allowedTools") + 1:] == ["Read", "Grep", "Glob"]
    assert (command[command.index("--model") + 1], command[command.index("--effort") + 1]) == ("opus", "xhigh")
    assert {"--restricted", "--safe-mode", "--strict-mcp-config"} <= set(command) and "--max-budget-usd" not in command
    assert "libraries/cache.py, lines 11 to 12" in run["prompt"] and "Why move it to the end?" in run["prompt"] and "other commits" not in run["prompt"]
    # What the tour's own run wrote is left alone, and the tour's session is not one that is being made again.
    assert run["log"].name == f"{made}.answer.jsonl" and world.get(made).state == "finished"
    assert world.manager.answering(made)["question"] == "Why move it to the end?" and world.questions(made) == []


def test_an_answer_is_kept_with_the_tour_and_what_it_cost(world):
    made = world.toured()
    world.ask(made)
    world.answered(made)
    kept, = world.questions(made)
    assert (kept["question"], kept["words"], kept["asked_at"], kept["answered_at"]) == (
        "Why move it to the end?", "lines 11 to 12", "2030-01-01T12:00:00Z", "2030-01-01T12:00:41Z",
    )
    assert kept["answer"].startswith("The first look at a library") and len(kept["sources"]) == 4 and kept["diagram"]
    assert kept["cost"] == pytest.approx(20_000 * 0.2e-6 + 1000 * 20e-6, rel=0.6)       # the answer's own, not the tour's
    assert world.manager.answering(made) is None and not list(world.config.session_logs_dir.glob("*.question.json"))
    assert world.kept()["session"] == made and world.kept()["cost"] == 2.5


def test_an_answer_you_see_come_is_no_news_on_the_list(world):
    made = world.toured()
    world.manager.note_seen(made)
    world.ask(made)
    world.now = "2030-01-01T12:00:40Z"
    world.manager.looking_at_tour(made)
    world.answered(made)
    assert world.view(made).label == "Idle"
    # One that comes while you are elsewhere is.
    world.ask(made, "And if it is not there?")
    world.answered(made, "Then it is looked up.", at="2030-01-01T12:05:00Z")
    assert world.view(made).label == "Finished"


def test_one_question_at_a_time(world):
    made = world.toured()
    world.ask(made)
    with pytest.raises(SessionError, match="still answering your last question"):
        world.ask(made, "Another?")
    # Nor can a terminal have the session meanwhile, or the list let go of it.
    with pytest.raises(SessionError, match="answering a question about the tour"):
        world.manager.terminal_command(made)
    with pytest.raises(SessionError, match="answering a question about the tour"):
        world.manager.remove(made)
    world.answered(made)
    assert world.manager.terminal_command(made)[0][:3] == ["claude", "--resume", made]
    world.ask(made, "Another?")
    assert len(world.launched) == 3
    world.answered(made, "Yes.")
    world.manager.remove(made)
    assert not list(world.config.session_logs_dir.glob(f"{made}*"))


def test_an_answer_outlives_a_restart_of_the_app(world):
    made = world.toured()
    world.ask(made)
    manager = world.manager
    restarted = type(manager)(
        world.config, store=manager.store, find_transcript=world.transcripts.get, is_running=lambda pid, session_id: pid == 5001 and session_id == made,
        clock=lambda: world.now, desktop_knows=lambda session_id: False, recent_sessions=lambda most=30: [],
    )
    restarted.tick(transcripts=False)
    assert restarted.answering(made)["question"] == "Why move it to the end?"
    world.manager = restarted
    restarted._is_running = lambda pid, session_id: False
    world.answered(made)
    assert [entry["answer"][:9] for entry in world.questions(made)] == ["The first"]


def test_a_question_that_gets_no_answer_says_why_and_can_be_asked_again(world):
    made = world.toured()
    world.ask(made)
    world.answered(made, "Usage limit reached.", code=1, is_error=True)
    failed, = world.questions(made)
    assert failed["error"] == "Usage limit reached." and "answer" not in failed
    world.ask(made, again=failed["id"])
    world.answered(made, "Because.")
    entry, = world.questions(made)
    assert (entry["id"], entry["answer"]) == (failed["id"], "Because.") and "error" not in entry


def test_an_answer_can_be_stopped(world):
    made = world.toured()
    world.ask(made)
    with world.transcripts[made].open("a") as transcript:
        transcript.write(json.dumps(said("2030-01-01T12:00:05Z", "Let me look.", stop="tool_use")) + "\n")
    world.manager.stop_answer(made)
    world.manager.stop_answer(made)
    assert world.signals == [(5001, 15)]
    world.now = "2030-01-01T12:00:20Z"
    world.manager.tick(transcripts=False)
    assert world.signals[1:] == [(5001, 9)]            # it did not end when asked to
    world.runs[made].code = -9
    world.manager.tick(transcripts=False)
    assert world.questions(made)[0]["error"] == "You stopped this before Claude had answered."
    # Its row does not go on to say that Claude is at work in it, or stuck.
    for now in ("2030-01-01T12:00:25Z", "2030-01-01T12:30:00Z"):
        world.now = now
        world.manager.tick(transcripts=True)
        assert world.view(made).label == "Idle"


def test_a_tour_made_afresh_does_not_take_an_answer_to_the_one_before(world):
    made = world.toured()
    world.ask(made)
    newer = world.toured()
    world.answered(made)
    assert world.questions(made) == world.questions(newer) == [] and world.manager.answering(made) is None


def test_claude_is_told_when_the_checkout_has_moved_on(world):
    made = world.toured()
    head = git(world.tree, "rev-parse", "HEAD")
    git(world.tree, "commit", "--quiet", "--allow-empty", "-m", "More")
    world.ask(made)
    assert f"since the tour was made, which was at {head}." in world.launched[-1]["prompt"]
    world.answered(made)
    world.tree.rename(world.tree.with_name("elsewhere"))
    world.ask(made, "And now?")
    assert "no longer in the folder it was in" in world.launched[-1]["prompt"]
    # The answer is kept, though there is nothing left to check a line of code against.
    world.tree.with_name("elsewhere").rename(world.tree.with_name("gone"))
    world.answered(made, "It still holds.\n\nFrom: thread 1; code libraries/cache.py:12", at="2030-01-01T12:09:00Z")
    assert [source["kind"] for source in world.questions(made)[1]["sources"]] == ["thread"]


def test_when_a_session_cannot_be_asked_it_says_why(world):
    session = world.manager.start_tour(PR)
    why = world.manager.why_not_ask
    assert why(session.id) == "You can ask about the tour once all of it is written."
    world.tour_written(session.id)
    world.finish(session.id)
    assert "Claude Code has no record of the session" in why(session.id)
    world.note_transcript(session.id, world.tree.with_name("t.jsonl"), said(world.now, "Written."))
    assert why(session.id) == ""
    assert "is not on this machine's list" in why("00000000-0000-4000-8000-000000000000")
    (world.config.tours_dir / session.id).rename(world.tree.with_name("moved"))
    assert "The folder this tour was made in is gone" in why(session.id)


def test_a_question_asked_much_later_says_what_reading_it_all_again_costs(world):
    made = world.toured()
    # 21,000 tokens are little, and are not worth a word.
    assert world.manager.asking_later(made)[1:] == ("$0.17",)
    small = said(world.now, "Hm.")
    small["message"]["usage"] = {"output_tokens": 10}
    world.note_transcript(made, world.transcripts[made], small)
    assert world.manager.asking_later(made) is None
    long = said("2030-01-01T12:00:00.250Z", "Written.")
    long["message"]["usage"] = {"input_tokens": 2, "output_tokens": 998, "cache_read_input_tokens": 300_000, "cache_creation_input_tokens": 5_000}
    world.note_transcript(made, world.transcripts[made], long, {"type": "user", "timestamp": "2030-01-01T12:00:02Z", "message": {"content": "x"}})
    assert world.manager.asking_later(made) == ("2030-01-01T13:00:00Z", "$2.45")
    assert world.manager.asking_later("00000000-0000-4000-8000-000000000000") is None


# ---------------------------------------------- brought up to date with new commits


@pytest.fixture
def behind(world):
    """A world with a tour, made a day before, that a new commit has left behind. Its session is the world's `made`."""
    world.made = world.toured()
    world.manager.note_seen(world.made)
    world.before = world.kept()
    world.newest = world.push(BIGGER)
    world.now = "2030-01-02T09:00:00Z"
    return world


def test_an_update_goes_on_with_the_session_that_made_the_tour(behind):
    behind.update(behind.made)
    run, folder = behind.launched[-1], behind.config.tours_dir / behind.made
    command = run["command"]
    assert command[:4] == ["claude", "-p", "--resume", behind.made] and run["cwd"] == folder
    assert command[command.index("--tools") + 1] == "Read,Grep,Glob,Write"
    assert command[command.index("--allowedTools") + 1:] == ["Read", "Grep", "Glob", "Edit(tour/**)"]
    assert (command[command.index("--model") + 1], command[command.index("--effort") + 1]) == ("opus", "xhigh")
    assert {"--restricted", "--safe-mode", "--strict-mcp-config"} <= set(command) and "--max-budget-usd" not in command
    assert 'step 2, "What the cache keeps, and for how long"' in run["prompt"] and str(behind.tree) in run["prompt"]
    assert run["log"].name == f"{behind.made}.update.jsonl" and (folder / "material" / "update-1" / "since.txt").exists()
    said = behind.view(behind.made)
    assert (said.kind, said.label) == ("running", "Updating tour") and behind.get(behind.made).updating
    assert behind.kept() == behind.before and behind.manager.tour_so_far(behind.get(behind.made)) is None


def test_the_update_takes_the_tours_place_once_it_is_written(behind):
    behind.update(behind.made)
    behind.update_written(behind.made)
    behind.manager.tick(transcripts=False)
    assert behind.kept() == behind.before                       # it is all there, but Claude is not done
    behind.update_ended(behind.made)
    kept, saved = behind.kept(), behind.get(behind.made)
    assert kept["head"] == saved.head_sha == behind.newest and saved.state == "finished" and len(behind.launched) == 2
    assert (kept["cost"], kept["model"], kept["made_at"]) == (2.5, "opus", behind.before["made_at"])
    assert kept["update"]["cost"] == pytest.approx(20_000 * 0.2e-6 + 1000 * 20e-6) and kept["update"]["asked_for"] == ["opus", "xhigh"]
    # What the tour itself cost is as it was, and the update is among what came after. It is news on the row.
    assert saved.run_cost_usd == 2.5 and behind.view(behind.made).label == "Finished"
    assert not list(behind.config.session_logs_dir.glob("*.update.json"))
    # What a question goes by is of the new commit from here on.
    behind.ask(behind.made, "And now?")
    assert "taken to other commits" not in behind.launched[-1]["prompt"]
    folder = behind.config.tours_dir / behind.made
    assert "MOST = 1000" in (folder / "material" / "diff.txt").read_text()
    assert json.loads(folder.with_name(f"{behind.made}.change.json").read_text())["head"] == behind.newest
    behind.answered(behind.made, "Yes.\n\nFrom: code libraries/cache.py:24", at="2030-01-02T09:10:00Z")
    assert behind.questions(behind.made)[0]["sources"] == [{"kind": "code", "ref": "libraries/cache.py", "line": 24}]


def test_marks_and_conversations_of_a_step_that_did_not_change_outlive_an_update(behind):
    folder = tour.tour_folder(behind.config, PR.repo, PR.number, sensitive=False)
    first = behind.before["outline"]["steps"][0]["mark"]
    behind.ask(behind.made)
    behind.answered(behind.made, "Because.")
    tour.set_marks(folder, behind.made, step=first, items=tour.items_of(behind.before, first), done=True)
    behind.now = "2030-01-02T09:00:00Z"
    behind.update(behind.made)
    behind.update_written(behind.made)
    behind.update_ended(behind.made)
    shown = tour.shown(behind.kept(), tour.marks(folder, behind.made), repo=PR.repo, number=PR.number)
    assert [step["done"] for step in shown["steps"]] == [True, False]
    talk, = tour.talks(behind.kept(), behind.questions(behind.made), repo=PR.repo, number=PR.number)
    assert talk["n"] == 2 and talk["item"] == shown["steps"][1]["places"][0]["mark"] and not talk["apart"]


def test_the_model_and_effort_of_an_update_can_be_chosen_and_questions_go_on_with_them(behind):
    with pytest.raises(SessionError, match="does not look like a model"):
        behind.update(behind.made, model="--evil")
    with pytest.raises(SessionError, match="Effort must be one of"):
        behind.update(behind.made, effort="utmost")
    behind.update(behind.made, model="sonnet", effort="medium")
    command = behind.launched[-1]["command"]
    assert (command[command.index("--model") + 1], command[command.index("--effort") + 1]) == ("sonnet", "medium")
    behind.update_written(behind.made)
    behind.update_ended(behind.made)
    behind.ask(behind.made, "And now?")
    command = behind.launched[-1]["command"]
    assert (command[command.index("--model") + 1], command[command.index("--effort") + 1]) == ("sonnet", "medium")
    # What tours cost to make is by what they were made with.
    assert behind.manager.tour_costs("opus", "xhigh") == [2.5] and behind.manager.tour_costs("sonnet", "medium") == []


def test_claude_has_one_chance_to_put_right_what_does_not_hold_in_an_update(behind):
    behind.update(behind.made)
    outline, steps = updated(behind.tree)
    steps[2]["sources"] = [{"kind": "commit", "ref": "deadbeef"}]
    behind.update_written(behind.made, outline, steps)
    behind.update_ended(behind.made)
    again = behind.launched[-1]
    assert len(behind.launched) == 3 and again["command"][:4] == ["claude", "-p", "--resume", behind.made]
    assert "- tour/update-1/step-2.json: it gives a source that does not exist" in again["prompt"] and behind.kept() == behind.before
    behind.update_ended(behind.made, at="2030-01-02T09:09:00Z")
    assert len(behind.launched) == 3 and behind.kept()["head"] == behind.newest and behind.kept()["steps"][1]["sources"] == []


@pytest.mark.parametrize("how, why", [
    ({"is_error": True, "code": 1, "text": "Usage limit reached"}, "Usage limit reached"),
    ({}, "Claude finished, but did not write all of what it was asked to."),
])
def test_an_update_that_fails_leaves_the_tour_as_it_was(behind, how, why):
    behind.update(behind.made)
    outline, _ = updated(behind.tree)
    behind.update_written(behind.made, outline, {})
    behind.update_ended(behind.made, **how)
    if not how:                                                  # it had its chance to write what was missing
        assert "- tour/update-1/step-2.json: it is missing." in behind.launched[-1]["prompt"]
        behind.update_ended(behind.made, at="2030-01-02T09:09:00Z")
    saved = behind.get(behind.made)
    assert behind.kept() == behind.before and (saved.state, saved.error, saved.head_sha) == ("finished", why, behind.before["head"])
    assert (behind.view(behind.made).kind, behind.view(behind.made).label) == ("done", "Update failed")
    behind.manager.note_seen(behind.made)
    assert (behind.view(behind.made).kind, behind.view(behind.made).label) == ("open", "Idle") and behind.get(behind.made).error == why
    # It can be tried again, in a part of the folder of its own, and asked about meanwhile.
    behind.ask(behind.made, "Still there?")
    assert behind.get(behind.made).error is None and "taken to other commits" in behind.launched[-1]["prompt"]
    behind.answered(behind.made, "Yes.", at="2030-01-02T09:12:00Z")
    behind.update(behind.made)
    behind.update_written(behind.made, number=2)
    behind.update_ended(behind.made, at="2030-01-02T09:20:00Z")
    assert behind.kept()["head"] == behind.newest and behind.get(behind.made).error is None


def test_an_update_can_be_stopped(behind):
    behind.update(behind.made)
    behind.update_written(behind.made)
    behind.manager.stop(behind.made)
    assert [signum for _, signum in behind.signals] == [15]
    assert behind.view(behind.made).label == "Stopping"
    behind.runs[behind.made].code = -15
    behind.manager.tick(transcripts=False)
    saved = behind.get(behind.made)
    assert behind.kept() == behind.before and (saved.state, saved.error, saved.stop_requested_at) == ("finished", None, None)
    assert behind.view(behind.made).label == "Idle"


def test_what_goes_wrong_before_claude_begins_is_said_too(behind):
    behind.look_error = "`git fetch` failed: could not read from GitHub"
    behind.update(behind.made)
    assert len(behind.launched) == 1 and "could not read from GitHub" in behind.get(behind.made).error and behind.kept() == behind.before
    behind.look_error = None
    git(behind.tree, "reset", "--quiet", "--hard", behind.before["head"])
    behind.update(behind.made)
    assert behind.get(behind.made).error == "This tour covers the pull request's newest commit already."


def test_an_update_outlives_a_restart_of_the_app(behind):
    behind.update(behind.made)
    behind.update_written(behind.made)
    manager = behind.manager
    alive = [True]
    restarted = type(manager)(
        behind.config, store=manager.store, find_transcript=behind.transcripts.get, is_running=lambda pid, session_id: alive[0],
        clock=lambda: behind.now, desktop_knows=lambda session_id: False, recent_sessions=lambda most=30: [],
    )
    restarted.tick(transcripts=False)
    assert restarted.store.get(behind.made).state == "running"
    alive[0], behind.manager = False, restarted
    behind.update_ended(behind.made)
    assert behind.kept()["head"] == behind.newest and behind.kept()["update"]["cost"]


def test_an_update_the_app_was_restarted_before_claude_began_says_so(behind):
    behind.manager._spawn = lambda work, *args: None             # it never gets to it
    behind.update(behind.made)
    assert behind.view(behind.made).label == "Updating tour"
    manager = behind.manager
    behind.manager = type(manager)(behind.config, store=manager.store, find_transcript=behind.transcripts.get, clock=lambda: behind.now)
    behind.manager.tick(transcripts=False, named=False)
    saved = behind.get(behind.made)
    assert saved.state == "finished" and "The app was restarted" in saved.error and behind.kept() == behind.before


def test_an_update_and_a_question_wait_for_each_other(behind):
    behind.ask(behind.made)
    with pytest.raises(SessionError, match="answering a question about this tour. Update it once"):
        behind.update(behind.made)
    behind.answered(behind.made, "Because.", at="2030-01-02T09:01:00Z")
    behind.update(behind.made)
    with pytest.raises(SessionError, match="bringing this tour up to date"):
        behind.ask(behind.made)
    with pytest.raises(SessionError, match="already being brought up to date"):
        behind.update(behind.made)
    with pytest.raises(SessionError, match="A tour of this pull request is already being made"):
        behind.manager.start_tour(PR)
    with pytest.raises(SessionError, match="Stop the tour before removing it"):
        behind.manager.remove(behind.made)
    with pytest.raises(SessionError, match="still running here"):
        behind.manager.terminal_command(behind.made)


def test_nothing_is_left_of_an_update_when_its_session_is_removed(behind):
    behind.update(behind.made)
    behind.update_ended(behind.made, is_error=True, code=1)
    behind.manager.remove(behind.made)
    assert not list(behind.config.session_logs_dir.glob(f"{behind.made}*")) and not list(behind.config.tours_dir.glob(f"{behind.made}*"))
    assert behind.kept() == behind.before


def test_where_only_lines_moved_the_app_does_it_without_claude(world):
    made = world.toured()
    git(world.tree, "commit", "--quiet", "--amend", "-m", "fix: keep only the last 500 libraries")
    git(world.tree, "commit", "--quiet", "--allow-empty", "-m", "Nothing")
    world.transcripts.clear()                                     # it takes nothing of the session, either
    world.update(made, alone=True)
    kept = world.kept()
    assert len(world.launched) == 1 and kept["head"] == git(world.tree, "rev-parse", "HEAD") == world.get(made).head_sha
    assert kept["update"]["free"] and world.get(made).state == "finished" and world.view(made).label == "Tour ready"
    assert world.asked == ["PR1"]                                 # nor of GitHub, but for the commits
    world.note_transcript(made, world.tree.with_name("t.jsonl"), said(world.now, "Written."))
    world.ask(made)
    assert "only moved its lines" in world.launched[-1]["prompt"] and "taken to other commits" not in world.launched[-1]["prompt"]


def test_an_update_you_were_told_is_free_does_not_go_on_to_cost_something(behind):
    behind.update(behind.made, alone=True)
    assert len(behind.launched) == 1 and "those change what the tour shows" in behind.get(behind.made).error


def test_a_checkout_with_work_in_it_is_left_alone_by_an_update(behind):
    (behind.tree / "libraries" / "lookup.py").write_text("# half done\n")
    behind.update(behind.made)
    apart = behind.config.tours_dir / f"{behind.made}.checkout"
    assert behind.get(behind.made).checkout == str(apart) and git(apart, "rev-parse", "HEAD") == behind.newest
    assert (behind.tree / "libraries" / "lookup.py").read_text() == "# half done\n"
    behind.update_written(behind.made)
    behind.update_ended(behind.made)
    # The next one takes that same copy to the next commit.
    git(behind.tree, "stash")
    newest = behind.push({"libraries/admin.py": "X = 1\n"})
    (behind.tree / "libraries" / "lookup.py").write_text("# half done\n")
    behind.update(behind.made)
    assert git(apart, "rev-parse", "HEAD") == newest


def test_a_review_that_starts_during_an_update_takes_its_checkout_as_it_is(behind):
    behind.update(behind.made)
    behind.prepared_in.clear()
    review = behind.manager.start(PR)
    assert behind.prepared_in == [] and behind.get(review.id).head_sha == behind.newest


def test_when_a_tour_cannot_be_updated_it_says_why(behind):
    why = behind.manager.why_not_update
    assert why(behind.made) == ""
    del behind.transcripts[behind.made]
    behind.manager._transcripts.clear()
    assert "Claude Code has no record of the session" in why(behind.made) and "Make it again to cover the new commits." in why(behind.made)
    assert why(behind.made, of_claude=False) == ""
    with pytest.raises(SessionError, match="no record"):
        behind.update(behind.made)
    assert "is not on this machine's list" in why("00000000-0000-4000-8000-000000000000")


def test_what_reading_it_all_again_costs_is_by_the_model(world):
    made = world.toured()
    long = said("2030-01-01T12:00:00Z", "Written.")
    long["message"]["usage"] = {"output_tokens": 1000, "cache_read_input_tokens": 305_000}
    world.note_transcript(made, world.transcripts[made], long)
    # The one that worked in it last has it ready for an hour. The others have yet to read it.
    assert world.manager.reading_again(made, ["opus", "sonnet", "claude-opus-5-6", "nobody"]) == {
        "opus": ("2030-01-01T13:00:00Z", "$2.45"), "claude-opus-5-6": ("2030-01-01T13:00:00Z", "$2.45"), "sonnet": ("", "$1.22"),
    }


def test_new_commits_are_looked_for_once_and_again_if_that_failed(behind):
    behind.looked.clear()
    look = lambda: behind.manager.new_commits(PR, behind.kept(), behind.newest)     # noqa: E731
    found = look()
    assert found.known and found.since.changed == [2] and look() is found and behind.looked == [7]
    # A commit nothing else needs any more is kept, for the tour to be compared with.
    assert git(behind.tree, "rev-parse", "refs/review-docket/tour/7") == behind.before["head"]
    behind.look_error = "offline"
    newer = behind.push({"other.py": "X = 1\n"})
    look = lambda: behind.manager.new_commits(PR, behind.kept(), newer)     # noqa: E731
    assert look().error == "offline" and look().error == "offline" and behind.looked == [7, 7]
    behind.look_error, behind.now = None, "2030-01-02T09:05:00Z"
    assert look().known and behind.looked == [7, 7, 7]
    # Nothing can be said on a machine that does not have the tour's commit.
    assert behind.manager.new_commits(PR, {**behind.kept(), "head": "0" * 40}, newer) is None
