"""The demo server that previews start: made-up pull requests, and nothing of yours touched."""

import time
from datetime import datetime, timezone

from review_docket import db, guide
from review_docket.config import parse_config
from review_docket.sessions import PullRequest
from review_docket.state import StateStore
from review_docket.views import Filters, build_board

from . import demo_server


def test_the_demo_puts_made_up_pull_requests_in_every_lane(tmp_path):
    config = parse_config({"paths": {"data_dir": "data", "state_dir": "state"}}, base_dir=tmp_path)
    now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    demo_server.seed(config, now=now)
    conn = db.connect(config.cache_db_path)
    board = build_board(conn, config, StateStore(config.state_dir, config.local_state_dir), Filters(), show_sensitive=False, now=now)
    rows = {lane.key: [row.ref for group in lane.groups for row in group.rows] for lane in board.lanes}
    assert all(rows.values()), rows
    assert sum(map(len, rows.values())) == 10 and board.total == 7
    # Recently finished, last: one merged, one closed, and one merged days ago that your pin keeps, first.
    finished = [row for group in board.lanes[-1].groups for row in group.rows]
    assert [(row.ref, row.finished, row.leaves[0]) for row in finished] == [
        ("openedx/openedx-core#97", "merged", "kept by your pin"),
        ("openedx/openedx-platform#1998", "merged", "leaves in 22h"),
        ("openedx/openedx-platform#1990", "closed", "leaves in 15h"),
    ]


def test_the_demo_never_syncs_reads_or_runs_reviews(tmp_path, monkeypatch):
    served = []
    monkeypatch.setattr("review_docket.cli.run_serve", lambda config, **kwargs: served.append((config, kwargs)) or 0)
    assert demo_server.main(["--port", "8659", "--home", str(tmp_path / "demo")]) == 0
    config, kwargs = served[0]
    usage, github, syncs = (kwargs.pop(name) for name in ("usage", "github", "syncs"))
    assert kwargs == {"port": 8659, "background_sync": False}
    # Nothing asks GitHub for anything: not a sync, not a pull request fetched again, and not a comment on one.
    assert syncs._run_refresh("D1") is False and syncs._run_sync(True).fetched == 0
    assert isinstance(github(), demo_server.DemoReview)
    # The Claude usage meter is on, with checks that make figures up rather than run Claude.
    assert usage.on and usage._run is demo_server.demo_check and usage.report is not None
    assert not config.ai.enabled and config.sessions.notes_dir is None and config.server.sync_minutes == 0
    assert config.data_dir.is_relative_to(tmp_path)


def test_the_demo_has_a_guide_with_a_step_done_and_a_question_answered(tmp_path):
    config = parse_config({"paths": {"data_dir": "data", "state_dir": "state"}}, base_dir=tmp_path)
    demo_server.seed_guide(config, tmp_path / "guide")
    folder = guide.guide_folder(config, demo_server.CORE, 101, sensitive=False)
    kept = guide.kept_guide(folder)
    shown = guide.shown(kept, guide.marks(folder, kept["session"]), repo=demo_server.CORE, number=101)
    assert [step["done"] for step in shown["steps"]] == [True, False]
    talk, = guide.talks(kept, guide.asked(folder, kept["session"]), repo=demo_server.CORE, number=101)
    assert talk["turns"][0]["answer"] and len(talk["turns"][0]["sources"]) == 4


def test_the_demo_can_have_new_commits_and_a_stand_in_to_update_the_guide_with(tmp_path, monkeypatch):
    monkeypatch.setenv("STAND_IN_SECONDS", "0")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "mine"))            # which it takes the place of, and this puts back
    served = []
    monkeypatch.setattr("review_docket.cli.run_serve", lambda config, **kwargs: served.append((config, kwargs)) or 0)
    assert demo_server.main(["--home", str(tmp_path / "demo"), "--new-commits"]) == 0
    config, sessions = served[0][0], served[0][1]["sessions"]
    assert config.sessions.claude == str(tmp_path / "demo" / "stand-in-claude") and not config.sessions.post_reviews
    conn = db.connect(config.cache_db_path)
    head, = conn.execute("SELECT head_sha FROM pull_requests WHERE id = 'D1'").fetchone()
    conn.close()
    folder = guide.guide_folder(config, demo_server.CORE, 101, sensitive=False)
    pull = PullRequest(id="D1", repo=demo_server.CORE, number=101, title="", url="", author="alice", base_ref="main", head_ref="", is_sensitive=False)
    sessions._spawn = lambda work, *args: work(*args)
    found = sessions.new_commits(pull, guide.kept_guide(folder), head)
    assert found.since.changed == [2] and found.since.elsewhere and found.since.commits == 2
    sessions.update_guide(pull, demo_server.GUIDE_SESSION, folder)
    until = time.monotonic() + 30
    while sessions.store.get(demo_server.GUIDE_SESSION).is_active and time.monotonic() < until:
        time.sleep(0.05)
        sessions.tick(named=False)
    kept = guide.kept_guide(folder)
    assert kept["head"] == head and len(kept["steps"]) == 3 and sessions.store.get(demo_server.GUIDE_SESSION).error is None
