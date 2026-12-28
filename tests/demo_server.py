"""Serve Review Docket over made-up pull requests, for trying a change in a browser.

    uv run python -m tests.demo_server [--port 8651] [--home FOLDER] [--new-commits]

Everything it reads and writes is in a folder of its own: a new temporary one each time,
removed when it stops, or --home to keep one between runs. It never reads your
configuration, never calls GitHub, and never runs Claude: readings and review sessions are
both off. So it is safe to leave running. `review-docket serve` is
not: it uses your own data, syncs with GitHub and has Claude read in the background, and
two of those over one data folder fight (see cli.hold_data_lock). .claude/launch.json
starts this one for previews.

A review comment drafted in the guide goes to a stand-in for GitHub, which keeps it until the
demo stops and prints what it was sent.

With --new-commits, the pull request that has a guide has two commits newer than it, and
guides can be made, updated, and asked about, with stand_in_claude.py for Claude.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEMO_PORT = 8651
CORE = "openedx/openedx-core"
PLATFORM = "openedx/openedx-platform"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.demo_server", description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT") or DEMO_PORT))
    parser.add_argument("--home", type=Path, help="keep the demo's files here between runs (default: a new temporary folder)")
    parser.add_argument("--new-commits", action="store_true", help="have the guide be behind its pull request, with a stand-in for Claude to update it")
    args = parser.parse_args(argv)
    home = (args.home or Path(tempfile.mkdtemp(prefix="review-docket-demo-"))).resolve()
    try:
        return serve(home, args.port, new_commits=args.new_commits)
    finally:
        if args.home is None:
            shutil.rmtree(home, ignore_errors=True)


def serve(home: Path, port: int, *, new_commits: bool = False) -> int:
    home.mkdir(parents=True, exist_ok=True)
    # Before anything looks for a configuration or a data folder: nothing of yours is read or written.
    os.environ["XDG_CONFIG_HOME"] = str(home / "xdg-config")
    os.environ["XDG_DATA_HOME"] = str(home / "xdg-data")
    os.environ.pop("REVIEW_DOCKET_CONFIG", None)

    from review_docket import cli
    from review_docket.config import parse_config

    raw = {
        "paths": {"data_dir": "data", "state_dir": "state"},
        "server": {"sync_minutes": 0},       # and no [sessions] notes_dir: a review would run Claude for real
        "ai": {"enabled": False},
    }
    more = {}
    if new_commits:
        raw["sessions"] = {"notes_dir": "notes", "claude": str(stand_in(home)), "clone_url": f"{home}/github/{{repo}}", "post_reviews": False}
    config = parse_config(raw, base_dir=home)
    if not config.cache_db_path.exists():
        seed(config, head=seed_new_commits(config, home / "github" / CORE) if new_commits else seed_guide(config, home / "guide"))
    if new_commits:
        from review_docket.sessions import SessionManager

        from .guide_case import talk

        more["sessions"] = SessionManager(config, converse=lambda pr_id: talk())
    from review_docket.sync import SyncStats
    from review_docket.web import SyncManager

    # A sync, or fetching one pull request again after a comment, would ask GitHub for these with your token.
    syncs = SyncManager(config, run=lambda full: SyncStats(), refresh=lambda pr_id: False)
    review = DemoReview(head_of(config, "D1"))
    print(f"Demo data in {home}")
    return cli.run_serve(config, port=port, background_sync=False, usage=demo_usage(config), github=lambda: review, syncs=syncs, **more)


def head_of(config, pr_id: str) -> str:
    from review_docket import db

    conn = db.connect(config.cache_db_path)
    try:
        return conn.execute("SELECT head_sha FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()[0]
    finally:
        conn.close()


class DemoReview:
    """In GitHub's place for the one thing the demo can send it: a pending review of yours, with its comments."""

    def __init__(self, head: str) -> None:
        self.head, self.begun = head, False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        pass

    def query(self, query: str, variables: dict | None = None):
        from review_docket import pending
        from review_docket.github import GitHubError, QueryResult

        if query == pending.FIND_PENDING:
            mine = [{"id": "REVIEW", "commit": {"oid": self.head}}] if self.begun else []
            return QueryResult({"node": {"headRefOid": self.head, "reviews": {"nodes": mine}}})
        if query not in (pending.START_REVIEW, pending.ADD_COMMENT):
            raise GitHubError("The demo does not call GitHub.")
        self.begun = True
        print("Sent to the stand-in for GitHub:", json.dumps(variables, indent=2), flush=True)
        if query == pending.START_REVIEW:
            return QueryResult({"addPullRequestReview": {"pullRequestReview": {"id": "REVIEW"}}})
        return QueryResult({"addPullRequestReviewThread": {"thread": {"id": "THREAD"}}})

    def mutate(self, mutation: str, variables: dict | None = None) -> dict:
        return self.query(mutation, variables).data

    def rest(self, *_asked) -> None:
        from review_docket.github import GitHubError

        raise GitHubError("The demo does not call GitHub.")


def stand_in(home: Path) -> Path:
    """The command to run for `claude`, which keeps its transcripts in the demo's folder."""
    os.environ["CLAUDE_CONFIG_DIR"] = str(home / "claude")
    command = home / "stand-in-claude"
    # Said again, since the app gives Claude Code none of the variables that are about Claude Code.
    command.write_text(f'#!/bin/sh\nCLAUDE_CONFIG_DIR="{home / "claude"}" exec "{sys.executable}" "{Path(__file__).with_name("stand_in_claude.py")}" "$@"\n')
    command.chmod(0o755)
    return command


DEMO_SCOPE = "demo0fable"


def demo_usage(config):
    """The Claude usage meter, shown as though Claude were on, with made-up figures: its checks never run Claude."""
    from review_docket.usage import UsageKeeper

    keeper = UsageKeeper(config, on=True, run=demo_check)
    if keeper.report is None:
        # As a first pass on Fable would have given them some minutes ago, which names Fable's own limit.
        keeper.note(demo_figures(claimed=True), model="claude-fable-5-2", at=time.time() - 6 * 60)
    return keeper


def demo_check(arguments: list[str], prompt: str) -> str:
    """What a check on Haiku prints, after about as long as one takes."""
    time.sleep(1.5)
    lines = (
        {"type": "system", "subtype": "init", "model": "claude-haiku-5-5"},
        {"type": "rate_limit_event", "rate_limit_info": demo_figures(claimed=False)},
        {"type": "result", "subtype": "success", "is_error": False, "result": "OK"},
    )
    return "\n".join(json.dumps(line) for line in lines)


def demo_figures(*, claimed: bool) -> dict:
    """A 5-hour window a third spent, a week half spent, and Fable's own week past 75%."""
    now = time.time()
    week = now + 4 * 86400 + 3600
    fable = {"utilization": 0.81, "resets_at": week, "at_limit": False}
    return {
        "status": "allowed",
        "unifiedWindows": {
            "five_hour": {"utilization": 0.38, "resetsAt": now + 72 * 60, "status": "allowed"},
            "seven_day": {"utilization": 0.48, "resetsAt": week, "status": "allowed"},
        },
        "usageScopes": {"claimed": {"usage_scope": DEMO_SCOPE, **fable}, "others": {}} if claimed else {"others": {DEMO_SCOPE: fable}},
        "overageStatus": "allowed",
        "isUsingOverage": False,
    }


GUIDE_SESSION = "00000000-0000-4000-8000-000000000101"


def seed_new_commits(config, github: Path) -> str:
    """The same guide, in a session that can be gone on with, and two commits since. `github` is the repository to have the
    pull request on it. Says which commit that is at now."""
    from review_docket import checkout, guide, sessions

    from .guide_case import BIGGER, git, make_tree, push

    make_tree(github)
    git(github, "update-ref", "refs/pull/101/head", "HEAD")
    tree = checkout.prepare(repos_dir=config.repos_dir, checkouts_dir=config.checkouts_dir, clone_url=config.sessions.clone_url,
                            repo=CORE, number=101, base_ref="main").path
    made = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    head = seed_guide(config, config.guides_dir, tree=tree, work=config.guides_dir / GUIDE_SESSION)
    sessions.SessionStore(config.sessions_db_path).add(
        id=GUIDE_SESSION, pr_id="D1", repo=CORE, number=101, name="Guide openedx-core#101", profile=sessions.GUIDE, profile_label=sessions.GUIDE_LABEL,
        model="opus", effort="high", permission_mode="", state="finished", cwd=str(config.guides_dir / GUIDE_SESSION), checkout=str(tree), head_sha=head,
        created_at=made, started_at=made, finished_at=made, seen_at=made, run_cost_usd=1.12,
    )
    transcript = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "demo" / f"{GUIDE_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text(json.dumps({"type": "assistant", "timestamp": made, "message": {
        "id": "m1", "model": "claude-opus-5-6", "stop_reason": "end_turn", "content": [{"type": "text", "text": "The guide is written."}],
        "usage": {"input_tokens": 2, "output_tokens": 1000, "cache_read_input_tokens": 136_000},
    }}) + "\n")
    folder = guide.guide_folder(config, CORE, 101, sensitive=False)
    kept = guide.kept_guide(folder)
    second = kept["outline"]["steps"][1]["mark"]
    first = guide.items_of(kept, second)[0]
    guide.set_marks(folder, GUIDE_SESSION, step=second, items=guide.items_of(kept, second), item=first, done=True)
    push(github, BIGGER, "feat: keep more, and let one be forgotten")
    head = push(github, {"libraries/admin.py": '"""What an operator can do."""\n\nfrom . import cache\n\n\ndef forget_all():\n    for key in list(cache._seen):\n        cache.forget(key)\n'},
                "feat: forget all of them at once")
    git(github, "update-ref", "refs/pull/101/head", "HEAD")
    return head


def seed_guide(config, folder: Path, *, tree: Path | None = None, work: Path | None = None) -> str:
    """Keep a guide to the first pull request, as though Claude had made one two hours ago, with one of its steps done and
    a question asked about the other. Says which commit it is of."""
    from review_docket import guide

    from .guide_case import answer, as_written, make_tree, talk, write_guide

    tree = tree or make_tree(folder / "checkout")
    working = guide.Working(work or folder / "work")
    change = working.prepare(tree, "main", talk())
    write_guide(working.written, *as_written(tree))
    draft = working.read(tree)
    kept = guide.guide_folder(config, CORE, 101, sensitive=False)
    guide.keep(kept, {
        "session": GUIDE_SESSION, "repo": CORE, "number": 101, "complete": True, "state": "finished",
        "made_at": (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model": "claude-opus-5-6", "effort": "high", "cost": 1.12,
    }, change, draft)
    whole = guide.kept_guide(kept)
    first = whole["outline"]["steps"][0]["mark"]
    guide.set_marks(kept, whole["session"], step=first, items=guide.items_of(whole, first), done=True)
    step = guide.shown(whole, guide.Marks(), repo=CORE, number=101)["steps"][1]
    about = guide.asked_about(whole, step["mark"], step["places"][0]["mark"], 2, 3)
    guide.keep_asked(kept, whole["session"], {
        "id": "000000000101", **{part: about[part] for part in guide.ABOUT},
        "question": "Why move it to the end?", "asked_at": "2030-01-01T12:00:00Z", "answered_at": "2030-01-01T12:00:14Z", "cost": 0.18,
        **working.checker(tree).answer(answer(tree)),
    })
    return change.head


def seed(config, now: datetime | None = None, *, head: str = "sha-101") -> None:
    """Fill the demo's cache with a sync of made-up pull requests, one or more in each lane.

    Recently finished takes two: a sync while three of them are open on the list, and another once two have merged and
    one has closed. The one that merged three days ago is pinned since, which keeps it there.
    """
    from review_docket import db
    from review_docket.state import StateStore
    from review_docket.sync import Syncer

    from .fakes import FakeGitHub, pr_node, sized

    now = now or datetime.now(timezone.utc)

    def ago(days: float = 0, hours: float = 0) -> str:
        return (now - timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

    me = {"__typename": "User", "login": "me"}
    github = FakeGitHub(viewer="me")
    github.add_pr(
        pr_node("D1", CORE, 101, title="feat: add a cache for content libraries", author={"login": "alice"}, headRefOid=head,
                **sized(("openedx_content/cache.py", 118, 12), ("openedx_content/api.py", 40, 26), ("tests/openedx_content/test_cache.py", 54, 0)),
                createdAt=ago(1), updatedAt=ago(1), reviewRequests={"nodes": [{"requestedReviewer": me}]},
                body="Adds a small cache in front of the library lookups.\n\nCloses #90."),
        "review-requested:@me",
    )
    github.add_pr(
        pr_node(
            "D2", CORE, 102, title="fix: parse dates in the importer", author={"login": "bob"},
            **sized(("importer/dates.py", 9, 6), ("tests/importer/test_dates.py", 9, 0)),
            createdAt=ago(6), updatedAt=ago(hours=3),
            viewerLatestReview={"reviewState": "CHANGES_REQUESTED", "submittedAt": ago(4), "reviewCommit": {"oid": "old"}},
            latestOpinionatedReviews={"nodes": [{"author": me, "reviewState": "CHANGES_REQUESTED", "submittedAt": ago(4)}]},
            timelineItems={"totalCount": 3, "nodes": [
                _review("E1", "me", ago(4), "CHANGES_REQUESTED", "A few things inline."),
                _commit("E2", ago(hours=5), "Use the tokenizer", "bob"),
                _comment("E3", "bob", ago(hours=3), "Addressed everything, ready for another look."),
            ]},
        ),
        "reviewed-by:@me",
    )
    github.add_pr(
        pr_node(
            "D3", PLATFORM, 2001, title="refactor: move grading signals into their own app", author={"login": "carol"},
            **sized(("lms/djangoapps/grades/signals/handlers.py", 700, 300), ("lms/djangoapps/grades/tests/test_signals.py", 665, 181)),
            createdAt=ago(9), updatedAt=ago(2),
            # Reviewed at the head commit: nothing pushed since, so it is the author's turn.
            viewerLatestReview={"reviewState": "CHANGES_REQUESTED", "submittedAt": ago(2), "reviewCommit": {"oid": "sha-2001"}},
            latestOpinionatedReviews={"nodes": [{"author": me, "reviewState": "CHANGES_REQUESTED", "submittedAt": ago(2)}]},
            timelineItems={"totalCount": 1, "nodes": [_review("E4", "me", ago(2), "CHANGES_REQUESTED", "The tests need a look.")]},
        ),
        "reviewed-by:@me",
    )
    github.add_pr(
        pr_node(
            "D7", PLATFORM, 2003, title="fix: keep the course outline in order after a move", author={"login": "frank"},
            **sized(("cms/djangoapps/contentstore/outline.py", 61, 33), ("cms/djangoapps/contentstore/tests/test_outline.py", 35, 0)),
            createdAt=ago(5), updatedAt=ago(1), reviewDecision="REVIEW_REQUIRED",       # the repository wants two approvals
            viewerLatestReview={"reviewState": "APPROVED", "submittedAt": ago(1), "reviewCommit": {"oid": "sha-2003"}},
            latestOpinionatedReviews={"nodes": [{"author": me, "reviewState": "APPROVED", "submittedAt": ago(1)}]},
            timelineItems={"totalCount": 1, "nodes": [_review("E6", "me", ago(1), "APPROVED")]},
        ),
        "reviewed-by:@me",
    )
    github.add_pr(
        pr_node(
            "D4", CORE, 103, title="docs: explain how to run the importer", author={"login": "me"}, viewerDidAuthor=True,
            **sized(("docs/importer.rst", 45, 1)),
            createdAt=ago(3), updatedAt=ago(1), reviewDecision="APPROVED",
            latestOpinionatedReviews={"nodes": [{"author": {"__typename": "User", "login": "dana"}, "reviewState": "APPROVED",
                                                 "submittedAt": ago(1)}]},
            timelineItems={"totalCount": 1, "nodes": [_review("E5", "dana", ago(1), "APPROVED", "Looks good.")]},
        ),
        "author:@me",
    )
    github.add_pr(
        pr_node("D5", PLATFORM, 2002, title="feat: let staff export grades as CSV", author={"login": "erin"},
                **sized(("lms/djangoapps/grades/export.py", 240, 70), ("lms/djangoapps/grades/tests/test_export.py", 183, 20)),
                createdAt=ago(70), updatedAt=ago(45), reviewRequests={"nodes": [{"requestedReviewer": me}]}),
        "review-requested:@me",
    )
    github.add_pr(
        pr_node("D6", CORE, 104, title="chore: upgrade the test requirements", author={"login": "me"}, viewerDidAuthor=True,
                isDraft=True, **sized(("requirements/test.txt", 60, 58), ("requirements/test.in", 4, 3)),
                createdAt=ago(2), updatedAt=ago(hours=8)),
        "author:@me",
    )
    github.add_pr(
        pr_node("D8", PLATFORM, 1998, title="fix: show the right due date on the progress page", author={"login": "alice"},
                createdAt=ago(4), updatedAt=ago(1), reviewRequests={"nodes": [{"requestedReviewer": me}]}),
        "review-requested:@me",
    )
    github.add_pr(
        pr_node("D9", PLATFORM, 1990, title="refactor: drop the old XBlock runtime shim", author={"login": "frank"},
                createdAt=ago(8), updatedAt=ago(2), reviewRequests={"nodes": [{"requestedReviewer": me}]}),
        "review-requested:@me",
    )
    github.add_pr(
        pr_node("D10", CORE, 97, title="feat: add a course import API", author={"login": "erin"},
                createdAt=ago(10), updatedAt=ago(4), reviewRequests={"nodes": [{"requestedReviewer": me}]}),
        "review-requested:@me",
    )
    conn = db.connect(config.cache_db_path)
    try:
        Syncer(config, conn, github).run()
        for pr_id, kind, who, when in (("D8", "MERGED", "alice", ago(hours=2)), ("D9", "CLOSED", "frank", ago(hours=9)),
                                       ("D10", "MERGED", "dana", ago(3))):
            pr = github.prs[pr_id]
            ended = {"__typename": "MergedEvent" if kind == "MERGED" else "ClosedEvent", "id": f"{pr_id}-ended",
                     "actor": {"__typename": "User", "login": who}, "createdAt": when}
            pr.update(prState=kind, closedAt=when, mergedAt=when if kind == "MERGED" else None, updatedAt=when,
                      reviewRequests={"nodes": []}, timelineItems={"totalCount": 1, "nodes": [ended]})
        stats = Syncer(config, conn, github).run()
    finally:
        conn.close()
    StateStore(config.state_dir, config.local_state_dir).set_pinned(CORE, 97, sensitive=False, pinned=True, at=ago(2))
    seed_log(config, now, stats)


def seed_log(config, now: datetime, stats) -> None:
    """Made-up lines for the log the top bar's age opens: a morning of syncs, one that failed, a pull request fetched
    after a change on GitHub, a reading, and last, the sync that seeded the demo."""
    from review_docket import synclog
    from review_docket.synclog import Attempt

    def ago(minutes: float) -> str:
        return (now - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    hour = (now + timedelta(minutes=35)).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        Attempt("sync", "start", ago(185), 5.8, requests=18, bytes=412_000, points=18, tracked=6, updated=6),
        Attempt("sync", "schedule", ago(175), 1.3, requests=4, bytes=39_000, points=4, tracked=6, updated=0),
        Attempt("sync", "schedule", ago(165), 31.2, requests=6, error="GitHub kept returning 502: Bad Gateway"),
        Attempt("sync", "schedule", ago(155), 3.9, requests=12, bytes=188_000, points=12, tracked=6, updated=3),
        Attempt("read", "after-sync", ago(154), 52.0, updated=3, cost_usd=0.24),
        Attempt("sync", "you", ago(40), 4.1, requests=14, bytes=202_000, points=14, tracked=6, updated=2),
        Attempt("refresh", "github", ago(12), 0.8, requests=1, bytes=24_000, points=1, updated=1),
        Attempt("read", "after-change", ago(11), 14.0, updated=1, cost_usd=0.06, failed=0),
        Attempt("sync", "start", ago(0), 2.6, requests=stats.requests, bytes=96_000, points=stats.cost,
                remaining=4_870, quota=5_000, reset_at=hour, tracked=stats.tracked, updated=stats.fetched),
    ]
    for line in lines:
        synclog.record(config.cache_db_path, line)


def _comment(event_id: str, who: str, at: str, body: str) -> dict:
    return {"__typename": "IssueComment", "id": event_id, "author": {"__typename": "User", "login": who},
            "createdAt": at, "url": f"https://github.com/{CORE}/pull/102#c-{event_id}", "body": body}


def _review(event_id: str, who: str, at: str, state: str, body: str = "") -> dict:
    return {"__typename": "PullRequestReview", "id": event_id, "author": {"__typename": "User", "login": who},
            "reviewState": state, "submittedAt": at, "createdAt": at, "url": f"https://github.com/{CORE}/pull/102#r-{event_id}",
            "body": body, "reviewCommit": {"oid": "old"}, "comments": {"totalCount": 0}}


def _commit(event_id: str, at: str, message: str, who: str) -> dict:
    return {"__typename": "PullRequestCommit", "id": event_id,
            "prCommit": {"oid": event_id, "committedDate": at, "messageHeadline": message, "author": {"name": who, "user": {"login": who}}}}


if __name__ == "__main__":
    sys.exit(main())
