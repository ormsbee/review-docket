"""Recently finished: pull requests that merged or closed while they were on your list, kept there a while.

It is a place for finished and abandoned work to keep its context to look back at: its Claude sessions, your
notes, its details. A sync notes a pull request as it sees it merge or close while it is on your list (see
sync.Syncer._note_finished). One that left your list some other way first never comes here, even if it merges
later: a review request withdrawn, one you stopped watching, one in a repository you excluded. Nor does one that
was only ever related to a pull request on your list.

It stays for `finished_days` under [status] (a day, unless told otherwise) after the latest of when it finished,
as GitHub has it, and the last thing a person did on it: a comment, a review, a push and the like. Bots do not
count, as they do not pass the turn anywhere else (see status.py). So a conversation that carries on after the
merge keeps it here as long as people keep at it. A pin set once it has finished keeps it until you unpin it; a pin
from before does not. Clearing one by hand is final: it does not come back, whatever happens on it after, unless
it is reopened and finishes again. Reopened, it leaves, for wherever the rules put it.

Nothing moves one into another lane, and nothing moves one here: not the rules, Claude's readings or sessions,
Stalled, or you.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .config import Config
from .db import TIME_FORMAT
from .state import PrState, StateStore
from .status import FINISHED, LANE_TITLES

LANE = FINISHED
TITLE = LANE_TITLES[FINISHED]
ENDED = {"MERGED": "merged", "CLOSED": "closed"}
# What a person does on a pull request that keeps it here longer: anything on its timeline but its being mentioned
# somewhere else, which is nothing done on it.
ACTS = (
    "comment", "review", "commit", "force_pushed", "review_requested", "review_request_removed", "review_dismissed",
    "ready_for_review", "converted_to_draft", "labeled", "unlabeled", "merged", "closed", "reopened",
)


@dataclass(frozen=True)
class Finish:
    """How a pull request in Recently finished ended, and how long it stays."""

    ended: str              # 'merged' or 'closed'
    at: str | None          # when, as GitHub has it
    by: str | None          # who merged or closed it, from its timeline
    active_at: str | None   # the last thing a person did on it, its finish among them: its time here runs from this
    leaves_at: str          # when that time is up
    kept: bool              # a pin set since it finished keeps it here past that


def hint(days: int) -> str:
    """What the lane's heading says of it."""
    span = "day" if days == 1 else f"{days} days"
    return f"Merged or closed in the last {span}. Pin one to keep it here."


def standing(
    conn: sqlite3.Connection,
    config: Config,
    store: StateStore,
    now: datetime,
    *,
    only: Collection[str] | None = None,
    choices: Mapping[str, PrState] | None = None,
) -> dict[str, Finish]:
    """Every pull request in Recently finished at `now`, by ID; or of those in `only`, the ones that are.

    `choices` are your choices about every pull request, as StateStore.all gives them, for a caller that has them
    already; without them, each one asked about is read from the store.
    """
    settings = config.status
    cutoff = (now - timedelta(days=settings.finished_days)).astimezone(timezone.utc).strftime(TIME_FORMAT)
    survivors: dict[str, tuple[sqlite3.Row, str | None, bool]] = {}
    for row in _marked(conn, only):
        if config.track.is_excluded(row["repo"]):
            continue                 # excluded since: this machine follows nothing there
        if choices is not None:
            choice = choices.get(f"{row['repo']}#{row['number']}".lower(), PrState())
        else:
            choice = store.get(row["repo"], row["number"], sensitive=bool(row["is_sensitive"]))
        at = finished_at(row)
        if choice.cleared_at and (at is None or choice.cleared_at >= at):
            continue
        kept = bool(choice.pinned and choice.pinned_at and (at is None or choice.pinned_at >= at))
        # Nothing a person did on it can be later than GitHub's own last change to it, so one that has not
        # changed since the cutoff is gone without a look at its timeline.
        latest = max(filter(None, (row["updated_at"], at)), default=None)
        if not kept and latest is not None and latest <= cutoff:
            continue
        survivors[row["id"]] = (row, at, kept)
    if not survivors:
        return {}

    bots = {name.lower() for name in settings.bots}
    last_act: dict[str, str] = {}
    by: dict[str, str | None] = {}
    marks = ", ".join("?" for _ in survivors)
    for event in conn.execute(
        f"SELECT pr_id, kind, actor, actor_is_bot, created_at FROM pr_events WHERE pr_id IN ({marks}) "
        "ORDER BY created_at, id", list(survivors),
    ):
        pr_id, kind = event["pr_id"], event["kind"]
        if kind == ENDED.get(survivors[pr_id][0]["state"]):
            by[pr_id] = event["actor"]
        if kind not in ACTS or event["actor_is_bot"] or (event["actor"] or "").lower() in bots:
            continue
        last_act[pr_id] = max(last_act.get(pr_id, ""), event["created_at"])
    for thread in conn.execute(
        f"SELECT pr_id, last_author, last_comment_at FROM pr_threads WHERE pr_id IN ({marks}) "
        "AND last_comment_at IS NOT NULL", list(survivors),
    ):
        # A reply in a review thread is a person's: the sync skips bots when it notes who answered last.
        if (thread["last_author"] or "").lower() not in bots:
            last_act[thread["pr_id"]] = max(last_act.get(thread["pr_id"], ""), thread["last_comment_at"])

    found: dict[str, Finish] = {}
    for pr_id, (row, at, kept) in survivors.items():
        active_at = max(filter(None, (at, last_act.get(pr_id))), default=None) or row["updated_at"]
        leaves = (_parse(active_at) if active_at else now) + timedelta(days=settings.finished_days)
        if not kept and leaves <= now:
            continue
        found[pr_id] = Finish(
            ended=ENDED[row["state"]], at=at, by=by.get(pr_id), active_at=active_at,
            leaves_at=leaves.astimezone(timezone.utc).strftime(TIME_FORMAT), kept=kept,
        )
    return found


def left(
    conn: sqlite3.Connection, config: Config, store: StateStore, now: datetime, only: Collection[str]
) -> set[str]:
    """Of the pull requests in `only`, those that were in Recently finished and are no longer: their time there is up,
    or you cleared them. One reopened since is not among them: it is open, and on your list or not as any other is."""
    marked = {row["id"] for row in _marked(conn, only)}
    return marked - set(standing(conn, config, store, now, only=marked))


def finished_at(row: Mapping) -> str | None:
    """When a pull request merged or closed, as GitHub has it."""
    if row["state"] == "MERGED":
        return row["merged_at"] or row["closed_at"]
    return row["closed_at"]


def _marked(conn: sqlite3.Connection, only: Collection[str] | None) -> list[sqlite3.Row]:
    """The pull requests that merged or closed while on your list, and have not been reopened since."""
    query = (
        "SELECT id, repo, number, state, is_sensitive, merged_at, closed_at, updated_at FROM pull_requests "
        "WHERE finished_on_list_at IS NOT NULL AND state IN ('MERGED', 'CLOSED')"
    )
    if only is None:
        return conn.execute(query).fetchall()
    ids = list(dict.fromkeys(only))
    if not ids:
        return []
    marks = ", ".join("?" for _ in ids)
    return conn.execute(f"{query} AND id IN ({marks})", ids).fetchall()


def _parse(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
