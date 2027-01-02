"""The browser interface: one page of lanes, and a detail view for each pull request.

The server is for one person on one machine. It listens on the loopback address
only, refuses requests addressed to any other host name, and refuses writes that
come from another site, because the cache behind it can hold sensitive pull requests.
The socket that carries a terminal is held to the same rule: only this app's own
pages may open one.
"""

from __future__ import annotations

import asyncio
import dataclasses
import functools
import hashlib
import json
import re
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, quote, urlencode, urlparse

import anyio
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import claude, db, finished, guide_github, guide_since, interactive, pending, queries, synclog
from . import guide as guides
from .ai import PassStats, ReadingPass
from .checkout import CheckoutError
from .config import EFFORTS, Config
from .github import GitHubClient, GitHubError, find_token
from .history import Recorder, build_history, listed_ids, note_reading, seen_url, spent_today
from .lookup import Answer, Lookups, ask, build_offer, from_form, is_sensitive, refusal
from .mentions import build_mentions, count_new
from .notes import NotesChanged, add_to_notes, read_notes, write_notes
from .sessions import BLANK, GUIDE, Looked, PullRequest, SessionError, SessionManager, describe, editor_name
from .state import StateStore
from .status import FINISHED, LANE_TITLES, LANES
from .sync import Syncer, SyncStats
from .terminal import TerminalManager, holders_dir
from .usage import UsageKeeper, build_view
from .views import (
    GROUPINGS,
    REVIEW_STATES,
    ROLES,
    TITLE_TYPES,
    Filters,
    build_board,
    build_detail,
    launch_options,
    safe_url,
    short_age,
    snooze_span,
    span_words,
)

HERE = Path(__file__).parent
# Whether the list of keys names a Mac's keys for the desktop window. The window always runs this server itself,
# so the computer this runs on is the window's.
ON_A_MAC = sys.platform == "darwin"
SENSITIVE_COOKIE = "show_sensitive"
SESSION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
# How many of your Claude Code sessions a Claude panel lists, with or without a search, and how many a search
# there looks through: the latest that many, which on most machines is all of them.
SHOWN = 20
SEARCHED = 2000
GUIDE_MARK = re.compile(r"[0-9a-f]{20}")      # what names a step of a guide, or an item of one, by what it says: see guide.py
GUIDE_QUESTION = re.compile(r"[0-9a-f]{12}")  # and what names a question you asked about one
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}
# The terminal's page alone may style itself from script: the terminal emulator sets its
# colours and sizes that way. Nothing on that page comes from GitHub; what Claude prints is
# drawn as text in the terminal's cells, never as markup.
TERMINAL_CSP = SECURITY_HEADERS["Content-Security-Policy"].replace("style-src 'self'", "style-src 'self' 'unsafe-inline'")
TYPED_AT_ONCE = 1_000_000      # bytes: the most one message from the page may type into a terminal
NOTES_BODY_MOST = 12_000_000   # bytes: the most a save of a pull request's notes may send, as the form encodes it
COMMENT_BODY_MOST = 1_000_000  # bytes: the same, for a review comment
STOP_CHECK = 0.1               # seconds: how often a fetch waiting behind a sync looks whether the app is closing


class SyncManager:
    """Does the slow work in the background, one job at a time: syncing with GitHub, and having Claude read.

    Jobs queue up behind one another, so a request to read a pull request made
    while a sync is running simply happens next.

    `run` syncs and returns the sync's SyncStats; `read` reads and returns the pass's
    PassStats. Each says whether the job changed anything the pages show. `refresh` fetches
    one pull request again and says whether that did; it is not queued (see refresh).
    """

    def __init__(self, config: Config, run=None, read=None, refresh=None) -> None:
        self.config = config
        self._run_sync = run or self._sync_with_github
        self._run_read = read or self._read_with_claude
        self._run_refresh = refresh or self._refresh_with_github
        self._lock = threading.Lock()
        # Held while GitHub's answers are written to the cache: by a sync, or by fetching one pull request again.
        self._github = threading.Lock()
        self._jobs: list[tuple] = []
        self._current: tuple | None = None
        self._stop = threading.Event()
        self._reading: ReadingPass | None = None     # the reading pass under way, to stop it with the app
        self.error: str | None = None
        self.finished_at: str | None = None
        self.summary: str | None = None
        self.read_error: str | None = None
        self.over_budget = False     # the latest reading stopped because the day's readings had cost the budget
        self.read_summary: str | None = None
        self.progress: str | None = None
        self.next_sync_at: float | None = None       # when the timer syncs next, while this app syncs in the background
        # What the GitHub client of the latest sync or fetch sent and was answered, for the log: see _sync_with_github.
        self._traffic: dict | None = None
        self.generation = 0          # goes up whenever a job ends, so pages can say so
        # Goes up whenever a job ends having changed what the pages show, or failed and may have, so pages
        # know to redraw. A sync that found nothing new leaves it, and the list as you have it.
        self.changes = 0
        # What the job that ended last was: a sync, a reading, or one pull request fetched again.
        self.last_job: str | None = None
        # Called when each job is done, before the pages hear of it: History looks at what the job changed. It says
        # whether it changed something the pages show itself, as when a row's time in Recently finished is up.
        self.after_job = None

    def start(self, *, full: bool = False, again: bool = False, cause: str | None = None) -> bool:
        """Queue a sync unless one is already queued or running. Returns whether one was queued.

        `again` queues one behind a sync that is running, though not behind one already queued: what the running
        one began with is out of date, as when you have just chosen to track a pull request. `cause` says what
        started it, for the log (synclog.CAUSES): by default, a change you made if `again`, else the timer.
        """
        with self._lock:
            waiting = (*self._jobs, *((self._current,) if self._current and not again else ()))
            if any(job[0] == "sync" for job in waiting):
                return False
        return self._enqueue(("sync", full, cause or ("change" if again else "schedule")), behind=again)

    def refresh(self, pr_id: str) -> bool | None:
        """Fetch one pull request from GitHub again, now, and say whether that changed anything the pages show.

        It runs on the caller's thread rather than waiting its turn behind the queued jobs, as a reading
        pass can take minutes. It does wait for a sync that is running, which writes the same rows. Once
        done, it counts as a job that has ended. Whatever went wrong is raised. None if the app is
        closing, before or while it waits: nothing is fetched then (see stop).
        """
        started, clock = db.utc_now(), time.monotonic()
        traffic = None
        try:
            if not self._wait_for_github():
                return None
            try:
                self._traffic = None
                try:
                    changed = self._run_refresh(pr_id)
                finally:
                    traffic = self._traffic
            finally:
                self._github.release()
        except Exception as error:
            self._log("refresh", "github", started, clock, traffic, error=str(error) or error.__class__.__name__)
            raise
        self._log("refresh", "github", started, clock, traffic, updated=int(bool(changed)))
        if self.after_job is not None and self.after_job():
            changed = True
        with self._lock:
            self.generation += 1
            if changed:
                self.changes += 1
            self.last_job = "refresh"
        if changed and self.config.ai.after_sync:
            self.start_read(only=pr_id, cause="after-change")      # as after a sync: what changed is read again
        return changed

    def _wait_for_github(self) -> bool:
        """Take the lock a sync holds while it writes GitHub's answers, waiting for one under way to finish.

        Not once the app is closing. The server waits for requests under way before it closes, and one
        waiting out a sync, which takes a while, would keep the window from closing for as long as the
        server waits. So it gives up then, without the lock, and says so.
        """
        while not self._github.acquire(timeout=STOP_CHECK):
            if self._stop.is_set():
                return False
        if self._stop.is_set():
            self._github.release()
            return False
        return True

    def start_read(self, *, only: str | None = None, force: bool = False, cause: str = "you") -> bool:
        """Queue a reading pass: every pull request that has changed, or just one."""
        if not self.config.ai.enabled:
            return False
        return self._enqueue(("read", only, force, cause))

    def _enqueue(self, job: tuple, *, behind: bool = False) -> bool:
        """Queue a job, unless the same one is queued already, or running (`behind` queues it after that one)."""
        with self._lock:
            if self._stop.is_set() or job in self._jobs or (job == self._current and not behind):
                return False
            self._jobs.append(job)
            if self._current is not None:
                return True
            self._current = self._jobs.pop(0)
        threading.Thread(target=self._work, daemon=True, name="review-docket-sync").start()
        return True

    def _work(self) -> None:
        while True:
            job = self._current
            changed = True
            try:
                if job[0] == "sync":
                    changed = self._do_sync(job[1], job[2])
                else:
                    changed = self._do_read(job[1], job[2], job[3])
                if self.after_job is not None and self.after_job():
                    changed = True
            finally:
                with self._lock:
                    self.generation += 1
                    if changed:
                        self.changes += 1
                    self.last_job = job[0]
                    self.progress = None
                    self._current = self._jobs.pop(0) if self._jobs else None
                    idle = self._current is None
            # Out here, not in the finally: there a return would swallow whatever the job raised.
            if idle:
                return

    def _do_sync(self, full: bool, cause: str) -> bool:
        """Sync, and say whether that changed anything. One that failed may have, partway through."""
        changed = True
        started, clock = db.utc_now(), time.monotonic()
        stats = traffic = None
        try:
            with self._github:
                self._traffic = None
                try:
                    stats = self._run_sync(full)
                finally:
                    traffic = self._traffic
            self.summary = stats.summary()
            changed = stats.changed
            self.error = None
        except Exception as error:  # noqa: BLE001 - whatever went wrong is shown to the user
            self.error = str(error) or error.__class__.__name__
        finally:
            self.finished_at = db.utc_now()
        if stats is not None:
            traffic = traffic or {"requests": stats.requests, "points": stats.cost, "remaining": stats.remaining}
            self._log("sync", cause, started, clock, traffic, tracked=stats.tracked,
                      updated=stats.fetched + stats.no_longer_tracked)
        else:
            self._log("sync", cause, started, clock, traffic, error=self.error)
        if self.error is None and self.config.ai.enabled and self.config.ai.after_sync:
            with self._lock:
                if not self._stop.is_set() and not any(job[0] == "read" and job[1] is None for job in self._jobs):
                    self._jobs.insert(0, ("read", None, False, "after-sync"))
        return changed

    def _do_read(self, only: str | None, force: bool, cause: str) -> bool:
        """Read, and say whether that changed anything: a reading stored, or a failed one noted."""
        def progress(done: int, total: int) -> None:
            self.progress = f"{done} of {total}"

        started, clock = db.utc_now(), time.monotonic()
        try:
            stats = self._run_read(only, force, progress)
        except Exception as error:  # noqa: BLE001 - whatever went wrong is shown to the user
            self.read_error = str(error) or error.__class__.__name__
            self.over_budget = False
            self._log("read", cause, started, clock, None, error=self.read_error)
            return True
        stats = stats or PassStats()         # a stand-in for Claude in the tests may give nothing back
        self.read_error = stats.error
        self.over_budget = stats.over_budget
        self.read_summary = stats.summary()
        # A pass that found nothing to read is most of them, one after every sync, and not worth a line.
        if stats.read or stats.failed or stats.error:
            self._log("read", cause, started, clock, None, error=stats.error, updated=stats.read,
                      failed=stats.failed, cost_usd=stats.cost_usd)
        return bool(stats.read or stats.failed)

    def _log(self, job: str, cause: str, started: str, clock: float, traffic: dict | None, **figures) -> None:
        """Add a line to the log the top bar's age opens."""
        synclog.record(self.config.cache_db_path, synclog.Attempt(
            job, cause, started, round(time.monotonic() - clock, 2), **(traffic or {}), **figures,
        ))

    def _sync_with_github(self, full: bool) -> SyncStats:
        conn = db.connect(self.config.cache_db_path)
        try:
            with GitHubClient(find_token()) as github:
                try:
                    return Syncer(self.config, conn, github).run(full=full)
                finally:
                    self._traffic = synclog.traffic(github)
        finally:
            conn.close()

    def _refresh_with_github(self, pr_id: str) -> bool:
        conn = db.connect(self.config.cache_db_path)
        try:
            with GitHubClient(find_token()) as github:
                try:
                    return Syncer(self.config, conn, github).refresh(pr_id)
                finally:
                    self._traffic = synclog.traffic(github)
        finally:
            conn.close()

    def _read_with_claude(self, only: str | None, force: bool, progress):
        conn = db.connect(self.config.cache_db_path)
        reading = ReadingPass(
            self.config, conn, note=functools.partial(note_reading, self.config), spent=functools.partial(spent_today, self.config),
        )
        try:
            with self._lock:
                self._reading = reading
            if self._stop.is_set():          # stopped while the pass was being set up
                reading.stop()
            return reading.run(only=only, force=force, progress=progress)
        finally:
            with self._lock:
                self._reading = None
            conn.close()

    def snapshot(self, last_sync: str | None) -> dict:
        job = self._current
        return {
            "running": job is not None,
            "phase": job[0] if job else None,
            "progress": self.progress,
            "last_sync": last_sync,
            "error": self.error,
            "summary": self.summary,
            "read_error": self.read_error,
            "over_budget": self.over_budget,
            "next_sync_at": self.next_sync_at,
            "read_summary": self.read_summary,
            "generation": self.generation,
            "changes": self.changes,
            "last_job": self.last_job,
        }

    def keep_fresh(self, minutes: int, last_sync: str | None) -> None:
        """Sync every `minutes` on a background thread, starting now if the cache is older than that."""
        if minutes <= 0:
            return

        def loop() -> None:
            due = _is_older_than(last_sync, minutes)
            cause = "start"
            while not self._stop.is_set():
                if due:
                    self.start(cause=cause)
                due, cause = True, "schedule"
                self.next_sync_at = time.time() + minutes * 60
                self._stop.wait(minutes * 60)

        threading.Thread(target=loop, daemon=True, name="review-docket-sync-timer").start()

    def stop(self) -> None:
        """Stop for good, as the app closes: no more syncs, nothing queued, and no more reading.

        A sync under way is left to finish or be cut off with the process: what it
        writes is written whole or not at all. A pull request waiting to be fetched
        again behind it is not fetched (see refresh).
        """
        with self._lock:
            self._stop.set()
            self._jobs.clear()
            reading = self._reading
        if reading is not None:
            reading.stop()


def _is_older_than(timestamp: str | None, minutes: int) -> bool:
    if not timestamp:
        return True
    then = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return datetime.now(timezone.utc) - then > timedelta(minutes=minutes)


def create_app(
    config: Config,
    *,
    sync_manager: SyncManager | None = None,
    session_manager: SessionManager | None = None,
    terminal_manager: TerminalManager | None = None,
    background_sync: bool = True,
    watch_sessions: bool = True,
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost"),
    clock=None,
    on_quit=None,
    github=None,
    usage: UsageKeeper | None = None,
) -> FastAPI:
    """The web app. `on_quit`, if given, stops the server it runs in: see the /quit route. `github`, if given,
    makes the client that asks GitHub for a review from the list of mentions. `usage`, if given, keeps the figures
    the Claude usage meter shows, and makes its checks."""
    # Make the cache now, before a request or a job can open it, and whether or not this app syncs in the
    # background. The first open of a new cache switches it to WAL, and SQLite refuses that at once, without
    # waiting, while another connection has the file open: the first request and History's look after the
    # first sync would otherwise both find it empty, and one of them would fail.
    db.connect(config.cache_db_path).close()
    manager = sync_manager or SyncManager(config)
    connect_github = github or (lambda: GitHubClient(find_token()))
    # The pull requests you asked for your own review on from the list of mentions, while this app has run: the
    # list says so until the next sync brings them onto your list, and offers to take the request back.
    requested_here: set[str] = set()
    # What GitHub said of the pull requests you named in the search box, these last few minutes.
    lookups = Lookups()
    sessions = session_manager or SessionManager(config)
    terminals = terminal_manager or TerminalManager(sessions, holders_dir(config.data_dir))
    sessions.has_keyboard = terminals.has_keyboard      # a turn that ends in the terminal you are typing in is not news
    store = StateStore(config.state_dir, config.local_state_dir)
    # History looks after every sync and every reading, and after each change made here that can move a row.
    recorder = Recorder(config, store, sessions=sessions.store.by_pr, clock=clock)
    # The meter on the list's top bar: figures from each first pass, from a check whenever it is opened, and, while
    # this app syncs in the background, from a check after a sync once the figures are a few minutes old.
    usage = usage or UsageKeeper(config, clock=clock)
    sessions.on_usage = usage.note

    def now() -> datetime:
        return clock() if clock else datetime.now(timezone.utc)

    def stamp() -> str:
        """Now, as the cache and your choices write a time."""
        return now().astimezone(timezone.utc).strftime(db.TIME_FORMAT)

    # The pull requests in Recently finished at the last look, to tell when one has left it with nothing else changing.
    finished_seen: set[str] | None = None

    def settle_finished() -> bool:
        """End the Claude terminals of the pull requests that have left Recently finished, their time there up or
        cleared by you, and say whether any has left it since the last look, for the pages to redraw.

        A terminal is ended only once no pull request on your list, open or in Recently finished, has its session: a
        session can be on several. The session itself is kept, with its transcript, for Claude Code to resume.
        """
        nonlocal finished_seen
        at = now()
        live = terminals.live()
        # The pull requests whose sessions have a terminal running, and which of those sessions they are.
        holding: dict[str, set[str]] = {}
        for pr_id, listed in (sessions.store.by_pr() if live else {}).items():
            running = {session.id for session in listed} & live
            if running:
                holding[pr_id] = running
        conn = open_db()
        try:
            lane = set(finished.standing(conn, config, store, at))
            left = finished.left(conn, config, store, at, holding) if holding else set()
            if left:
                marks = ", ".join("?" for _ in holding)
                still_open = {
                    row[0] for row in conn.execute(
                        f"SELECT id FROM pull_requests WHERE tracked = 1 AND state = 'OPEN' AND id IN ({marks})", list(holding),
                    )
                }
                kept = {session_id for pr_id in (lane | still_open) & holding.keys() for session_id in holding[pr_id]}
                ending = {session_id for pr_id in left for session_id in holding[pr_id]} - kept
                for session_id in sorted(ending):
                    terminals.close(session_id)
        finally:
            conn.close()
        gone = bool(finished_seen is not None and finished_seen - lane)
        finished_seen = lane
        return gone

    def after_job() -> bool:
        recorder.record_quietly()
        try:
            gone = settle_finished()
        except Exception:  # noqa: BLE001 - it is looked at again after the next job; the job itself stands
            gone = False
        if background_sync:
            usage.check_soon()
        return gone

    manager.after_job = after_job
    # How old the list may get before the top bar says so, and whether it syncs by itself at all.
    stale_after = synclog.stale_after(config.server.sync_minutes, background_sync)
    scheduled = background_sync and config.server.sync_minutes > 0

    def sync_view(conn, state: dict) -> synclog.SyncView:
        """The top bar's age, and the panel it opens."""
        return synclog.build_view(conn, state, stale_after=stale_after, scheduled=scheduled, now=clock() if clock else None)

    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.globals["asset_version"] = str(int(time.time()))
    templates.env.globals["snooze_span"] = snooze_span(config.status.snooze_days)
    templates.env.globals["on_a_mac"] = lambda: ON_A_MAC

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if background_sync:
            conn = db.connect(config.cache_db_path)
            try:
                last_sync = db.get_meta(conn, "last_sync")
            finally:
                conn.close()
            manager.keep_fresh(config.server.sync_minutes, last_sync)
        if watch_sessions:
            sessions.start_watching()
        await run_in_threadpool(terminals.adopt)       # the terminals left running when the app last closed
        usage.learn_names_soon()                       # on a thread: the meter says "one model" until it is done
        yield
        manager.stop()
        usage.stop()
        sessions.stop_watching()     # running reviews carry on; the next start picks them up again
        await run_in_threadpool(terminals.let_go)      # and so do terminals, for the next start to join

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    # For the server to call as it begins to close, before it waits for the requests under way: no more jobs, and a
    # pull request waiting behind a sync to be fetched again gives up rather than keep it waiting (see SyncManager.refresh).
    # The window's server calls it (see cli.BackgroundServer). Closing calls it again, which does no harm.
    app.state.closing = manager.stop

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS") and _is_cross_site(request):
            return PlainTextResponse("Requests from other sites are refused.", status_code=403)
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    # Added last so that it runs first: a request for any other host name is refused outright.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    def open_db():
        return db.connect(config.cache_db_path)

    def wants_sensitive(request: Request) -> bool:
        return request.cookies.get(SENSITIVE_COOKIE) == "1"

    def sessions_version() -> tuple[str, bool]:
        """A value that changes whenever the board should redraw its sessions, and whether any is in motion."""
        version, moving = sessions.store.version()
        return f"{version}.{terminals.revision}", moving

    def filters_from(request: Request) -> Filters:
        query = request.query_params
        group = query.get("group", "none")
        role = query.get("role")
        state = query.get("state")
        kind = (query.get("type") or "").lower()
        return Filters(
            group_by=group if group in GROUPINGS else "none",
            role=role if role in ROLES else None,
            state=state if state in REVIEW_STATES else None,
            repo=query.get("repo") or None,
            label=query.get("label") or None,
            epic=query.get("epic") or None,
            author=query.get("author") or None,
            kind=kind if kind in TITLE_TYPES else None,
            query=(query.get("q") or "").strip()[:200] or None,
            pinned=query.get("pinned") == "1",
            session=query.get("session") == "1",
        )

    @app.get("/", response_class=HTMLResponse)
    def board(request: Request):
        filters = filters_from(request)
        # A redraw of the list, for the page's script, carries what else on the page it has to bring up to date.
        partial = request.query_params.get("partial") == "1"
        conn = open_db()
        try:
            data = build_board(
                conn, config, store, filters,
                show_sensitive=wants_sensitive(request), sessions=sessions.store.by_pr(),
                in_terminal=terminals.live(), now=clock() if clock else None, used=sessions.store.used(),
                called_now=called_now,
            )
            mentions_new = count_new(conn, config, store, clock() if clock else None)
            state = manager.snapshot(data.last_sync)
            synced = None if partial else sync_view(conn, state)
        finally:
            conn.close()
        answer = lookups.get(data.named, now()) if data.named else None
        offer = build_offer(data, answer, config, store, syncing=state["running"], now=now())

        def link(**changes) -> str:
            params = filters.params(**changes)
            return "/?" + urlencode(params) if params else "/"

        return templates.TemplateResponse(
            request,
            "_board.html" if partial else "board.html",
            {
                "board": data,
                "offer": offer,
                "filters": filters,
                "link": link,
                "groupings": GROUPINGS,
                "roles": ROLES,
                "sync": state,
                "synced": synced,
                "stale_after": stale_after,
                "sessions_version": sessions_version()[0],
                "partial": partial,
                "mentions_on": config.mentions.enabled,
                "mentions_new": mentions_new,
                "usage": build_view(usage) if usage.on else None,
            },
        )

    def called_now(asked) -> str | None:
        """What GitHub calls a pull request that you named, if it has been asked about it lately."""
        answer = lookups.get(asked, now())
        return answer.key if answer is not None and answer.repo else None

    def look_up(asked):
        """Ask GitHub about a pull request that the search box names, and keep what it says."""
        try:
            with connect_github() as client:
                answer = ask(client, asked, now())
        except GitHubError as error:          # no token to ask with
            answer = Answer("failed", now(), message=str(error))
        lookups.keep(asked, answer)
        return answer

    @app.post("/look-up")
    async def look_up_named(request: Request):
        """Ask GitHub about the pull request that the search box names. The list, drawn again, says what came of it."""
        asked = from_form(await _form(request))
        if asked is None:
            return PlainTextResponse("Name a pull request by its repository and number.", status_code=400)
        await run_in_threadpool(look_up, asked)
        return _done(request)

    @app.post("/watch")
    async def watch_named(request: Request):
        """Track the pull request that the search box names, by hand, or stop (`followed=0`). It joins your list with
        the next sync, which starts now. GitHub is asked about it first, unless it was a moment ago: whether it is
        open, and whether it is sensitive, which says where your choice may be kept."""
        form = await _form(request)
        asked, followed = from_form(form), form.get("followed") == "1"
        if asked is None:
            return PlainTextResponse("Name a pull request by its repository and number.", status_code=400)
        answer = lookups.get(asked, now())
        if answer is None or answer.kind == "failed":
            answer = await run_in_threadpool(look_up, asked)
        if answer.kind == "failed":
            return PlainTextResponse(f"GitHub could not be asked about it. {answer.message}", status_code=502)
        if answer.kind == "nothing":
            return PlainTextResponse("GitHub has no pull request there that you can read.", status_code=404)
        why_not = refusal(answer, config, now()) if followed or answer.kind != "pr" else ""
        if why_not:
            return PlainTextResponse(why_not, status_code=409)
        store.set_followed(answer.repo, answer.number, sensitive=is_sensitive(answer, config), followed=followed)
        manager.start(again=True)
        return _done(request)

    def load_detail(request: Request, pr_id: str):
        conn = open_db()
        try:
            return build_detail(
                conn, config, store, pr_id,
                show_sensitive=wants_sensitive(request), sessions={pr_id: sessions.store.for_pr(pr_id)},
                in_terminal=terminals.live(), now=clock() if clock else None, used=sessions.store.used(),
            )
        finally:
            conn.close()

    @app.get("/pr/{pr_id}", response_class=HTMLResponse)
    def detail(request: Request, pr_id: str):
        data = load_detail(request, pr_id)
        if data is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        template = "_detail.html" if request.query_params.get("partial") == "1" else "detail.html"
        # The counters let a page of its own notice, as the list does, when it has gone stale.
        return templates.TemplateResponse(
            request,
            template,
            {
                "detail": data, "sessions_version": sessions_version()[0],
                "generation": manager.generation, "changes": manager.changes,
            },
        )

    @app.get("/pr/{pr_id}/github")
    def to_github(pr_id: str):
        """Send the browser on to the pull request's own page on GitHub.

        Masked rows link here and not to GitHub directly, so that the address shown
        when the pointer rests on the link does not name a sensitive repository.
        """
        row = on_list(pr_id, "url")
        url = safe_url(row["url"]) if row else None
        if url is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        return RedirectResponse(url, status_code=302)

    def in_lane(conn, pr_id: str) -> bool:
        """Whether a pull request is in Recently finished now: see finished.py."""
        return pr_id in finished.standing(conn, config, store, now(), only=[pr_id])

    def on_list(pr_id: str, columns: str = "repo, number, is_sensitive"):
        """A pull request on your list, with the columns named, and its state: one tracked, or one in Recently
        finished, which has merged or closed and is there to look back at. None for any other."""
        conn = open_db()
        try:
            row = conn.execute(f"SELECT {columns}, tracked, state FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()
            return row if row is not None and (row["tracked"] or in_lane(conn, pr_id)) else None
        finally:
            conn.close()

    def pr_identity(pr_id: str):
        """A pull request on your list, to show or keep something of yours about it: see on_list."""
        return on_list(pr_id)

    def finished_refusal(pr_id: str, words: str) -> Response | None:
        """The answer to a change that nothing in Recently finished takes, for a pull request there: None otherwise."""
        conn = open_db()
        try:
            here = in_lane(conn, pr_id)
        finally:
            conn.close()
        return PlainTextResponse(words, status_code=409) if here else None

    @app.post("/pr/{pr_id}/pin")
    async def pin(request: Request, pr_id: str):
        form = await _form(request)
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        store.set_pinned(
            row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), pinned=form.get("pinned") == "1", at=stamp(),
        )
        if row["state"] != "OPEN":
            # In Recently finished, a pin set there keeps it; unpinned once its time is up, it leaves the list now.
            await run_in_threadpool(settle_finished)
        return _done(request)

    @app.post("/pr/{pr_id}/lane")
    async def move(request: Request, pr_id: str):
        form = await _form(request)
        lane = form.get("lane") or None
        if lane == "snoozed":
            # From a page drawn when Snoozed was a lane of its own: it means a snooze.
            return await snooze(request, pr_id)
        if lane == FINISHED:
            return PlainTextResponse(
                "Nothing can be moved to Recently finished: a pull request goes there when it merges or closes.",
                status_code=409,
            )
        if lane is not None and lane not in LANES:
            return PlainTextResponse("There is no such lane.", status_code=400)
        refused = finished_refusal(pr_id, "It has finished, so it stays in Recently finished: it cannot be moved to a lane.")
        if refused is not None:
            return refused
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        store.set_lane(row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), lane=lane, at=stamp())
        await run_in_threadpool(recorder.record_quietly)
        return _done(request)

    @app.post("/pr/{pr_id}/snooze")
    async def snooze(request: Request, pr_id: str):
        """Snooze a pull request, or wake it with `snoozed=0`. It stays in its lane, at the foot of it while snoozed."""
        form = await _form(request)
        refused = finished_refusal(pr_id, "Nothing in Recently finished is snoozed. Clear it to take it off the list.")
        if refused is not None:
            return refused
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        waking = form.get("snoozed") == "0"
        store.set_snoozed(row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), at=None if waking else stamp())
        return _done(request)

    @app.post("/pr/{pr_id}/clear")
    async def clear(request: Request, pr_id: str):
        """Clear a pull request off Recently finished, now and for good: it does not come back, whatever happens on it
        after. Its Claude terminals are ended, each that no other pull request on your list has; the sessions are
        kept, to be resumed. A pin set there does not keep it."""
        conn = open_db()
        try:
            row = conn.execute("SELECT repo, number, is_sensitive FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()
            here = row is not None and in_lane(conn, pr_id)
        finally:
            conn.close()
        if not here:
            return PlainTextResponse("Only a pull request in Recently finished can be cleared.", status_code=404)
        store.set_cleared(row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), at=stamp())
        await run_in_threadpool(settle_finished)
        return _done(request)

    def tracked_pull(pr_id: str) -> PullRequest | None:
        conn = open_db()
        try:
            row = conn.execute(
                "SELECT id, repo, number, title, url, author, base_ref, head_ref, is_sensitive "
                "FROM pull_requests WHERE id = ? AND tracked = 1",
                (pr_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return PullRequest(
            id=row["id"], repo=row["repo"], number=row["number"], title=row["title"] or "", url=row["url"] or "",
            author=row["author"] or "", base_ref=row["base_ref"] or "", head_ref=row["head_ref"] or "",
            is_sensitive=bool(row["is_sensitive"]),
        )

    @app.post("/pr/{pr_id}/session")
    async def start_session(request: Request, pr_id: str):
        form = await _form(request)
        refused = finished_refusal(pr_id, "It has finished, so no Claude session can be started or connected on it here.")
        if refused is not None:
            return refused
        pull = tracked_pull(pr_id)
        if pull is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        try:
            started = sessions.start(
                pull, profile=form.get("profile") or None, model=form.get("model") or None, effort=form.get("effort") or None,
                environments=await _form_list(request, "environment"),
            )
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        sessions.use(pull.id, started.id)        # you asked for it: its Claude tab shows it, as you would expect
        await run_in_threadpool(recorder.record_quietly)      # a review in hand counts as one begun
        # A page that goes on to show the review asks which one it was.
        return JSONResponse({"session": started.id}) if _wants_json(request) else _done(request)

    @app.post("/pr/{pr_id}/blank")
    async def start_blank(request: Request, pr_id: str):
        """Start a blank session for a pull request: Claude Code in a terminal, with the pull request checked out."""
        form = await _form(request)
        refused = finished_refusal(pr_id, "It has finished, so no Claude session can be started or connected on it here.")
        if refused is not None:
            return refused
        pull = tracked_pull(pr_id)
        if pull is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        try:
            started = sessions.start_blank(
                pull, name=form.get("name") or None, model=form.get("model") or None, effort=form.get("effort") or None,
                environments=await _form_list(request, "environment"),
            )
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        sessions.use(pull.id, started.id)
        await run_in_threadpool(recorder.record_quietly)
        return JSONResponse({"session": started.id}) if _wants_json(request) else _done(request)

    @app.post("/pr/{pr_id}/editor")
    async def open_in_editor(request: Request, pr_id: str):
        """Open a pull request's checkout in your editor, for the strip's button and the list's e key.

        One with no checkout yet is checked out first, which the answer waits for: the first in a repository has it
        cloned, which can take some minutes. Says where it opened, for a page that asks for JSON.
        """
        pull = tracked_pull(pr_id)
        if pull is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        try:
            tree = await run_in_threadpool(sessions.open_in_editor, pull)
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        return JSONResponse({"opened": _folder(str(tree))}) if _wants_json(request) else _done(request)

    @app.get("/pr/{pr_id}/status")
    def pr_status(request: Request, pr_id: str):
        """Where a pull request stands, for the strip over its panels in the desktop window.

        Its lane and why, and how long it has waited and since anyone acted, as its row says
        them; none of it is masked on a row. And the review its Claude panel shows, if it has
        one, which is the one you had in front of you there last, else the one its row shows:
        the window learns it here even while the list, which also says, is put away. And
        its address on GitHub, which the window needs to tell a link to it from any other. The
        window shows it nowhere, so it is given even while the pull request is masked; its
        GitHub panel goes there in any case. And what the session its row shows is doing, as
        the row says it, for the mark on its Claude tab; null with no session. For one in Recently
        finished, `finished` says how it ended, its reason who did it and when, and its times when
        it leaves the list. And for the strip's button that opens its checkout, what to call your
        editor and where the checkout is, null while it has none.
        """
        data = load_detail(request, pr_id)
        if data is None:
            return JSONResponse({"tracked": False}, status_code=404)
        view = data.view
        short, said = view.times
        review = view.tab_session
        session = view.session
        # One in Recently finished is on the list too, and the window opens it again next time.
        return JSONResponse({
            "tracked": True, "lane": view.lane, "lane_title": LANE_TITLES[view.lane], "reason": view.status.reason,
            "finished": view.finished or None,
            "times": short, "said": said, "review": review, "github": safe_url(data.row["url"]) or "",
            # Why it is on your list, when you only watch it: the strip shows binoculars, as the row does.
            "watching": view.watching,
            # A session that makes a guide is the Guide tab's to mark.
            "claude": {"kind": session.kind, "label": session.label, "sentence": session.sentence,
                       "panel": "guide" if session.guide else "claude"} if session else None,
            "editor": editor_name(config.sessions.editor),
            "checkout": _folder(str(tree)) if (tree := checkout_of(pr_id)) else None,
        })

    def checkout_of(pr_id: str) -> Path | None:
        pull = tracked_pull(pr_id)
        return sessions.checkout_of(pull) if pull is not None else None

    def picker(request: Request, pr_id: str, current: str) -> dict:
        """What a pull request's Claude tab offers to switch to: its sessions, newest first, with `current` the one
        it shows ("" for the page that starts or connects one). And the other pull requests that have the current
        one too, which the tab warns of: a session on several is carried on in one terminal for all of them.

        A review started here is described by how it was started; a session of yours from elsewhere, by the
        name Claude Code gives it; a blank session, by the name you gave it in Claude Code or here. A name can
        describe a sensitive pull request's flaw, so while those are masked it is left out for a session on
        one, or whose folder, branch or name mentions an advisory. Each says when it was last worked in: when
        its transcript was last written, or its record's latest time.
        """
        lists = sessions.store.by_pr()
        listed = lists.get(pr_id, [])
        now = clock() if clock else datetime.now(timezone.utc)
        live = terminals.live()
        show_sensitive = wants_sensitive(request)
        views = [describe(session, now, in_terminal=session.id in live) for session in listed]
        others = [listed_for for listed_for, listed_there in lists.items()
                  if listed_for != pr_id and current and any(session.id == current for session in listed_there)]
        conn = open_db()
        try:
            marks = ", ".join("?" for _ in others)
            rows = conn.execute(
                f"SELECT id, repo, number, title, is_sensitive, tracked FROM pull_requests WHERE id IN ({marks}) "
                "ORDER BY repo, number", others,
            ).fetchall() if others else []
            if any(not row["tracked"] for row in rows):
                lane = finished.standing(conn, config, store, now, only=[row["id"] for row in rows])
                rows = [row for row in rows if row["tracked"] or row["id"] in lane]     # on your list, open or not
            sensitive = set() if show_sensitive else {row[0] for row in conn.execute("SELECT id FROM pull_requests WHERE is_sensitive = 1")}
            own = conn.execute("SELECT is_sensitive, state FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()
        finally:
            conn.close()
        ended = own is not None and own["state"] != "OPEN"     # merged or closed: on the list, it is in Recently finished
        shared = []
        for row in rows:
            masked = bool(row["is_sensitive"]) and not show_sensitive
            shared.append({
                "id": row["id"],
                "ref": "A sensitive pull request" if masked else f"{row['repo']}#{row['number']}",
                "title": "" if masked else row["title"] or "",
            })
        in_claude = sessions.as_claude_has_them([session.id for session in listed])
        worked = {
            session.id: short_age(max(session.worked_at, in_claude[session.id].last_at if session.id in in_claude else ""), now)
            for session in listed
        }
        names = {}
        for record in listed:
            local = in_claude.get(record.id)
            if record.profile == BLANK:
                name = (local.named if local else None) or record.name      # renamed in Claude Code, or as named here
            elif record.profile:
                continue                      # a review started here, described by how it was started
            else:
                name = local.title if local else None
            if not name:
                continue
            said = " ".join(part for part in (local.cwd if local else None, local.branch if local else None, name) if part).casefold()
            on_sensitive = record.is_sensitive or any(
                listed_for in sensitive for listed_for, listed_there in lists.items()
                if any(session.id == record.id for session in listed_there)
            )
            if show_sensitive or not (on_sensitive or "ghsa" in said):
                names[record.id] = name
        chosen = next((view for view in views if view.id == current), None)
        record = next((session for session in listed if session.id == current), None)
        return {
            "pr": pr_id,
            "sessions": views,
            "current": chosen,
            "names": names,
            "worked": worked,
            # A review or a blank session, as well as connecting one. Not on one in Recently finished.
            "can_start": config.sessions.notes_dir is not None and not ended,
            "finished": ended,
            # Whether what the session on show says of itself is hidden: it, or this pull request, is sensitive.
            "masked": not show_sensitive and (bool(own and own[0]) or bool(record and record.is_sensitive)),
            "shared": shared,
            # Another of its sessions is waiting on you: the picker says so while it is shut.
            "others_need_you": any(view.needs_you for view in views if view.id != current),
        }

    @app.get("/pr/{pr_id}/claude", response_class=HTMLResponse)
    def claude_panel(request: Request, pr_id: str):
        """The Claude panel of a pull request with no session to show: start a review or a blank session, or
        connect a session you have.

        Once it has one, the panel's list of sessions offers the same, in dialogs of its own.
        """
        data = load_detail(request, pr_id)
        if data is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        # The name a blank session started here goes by unless given one, which names the pull request.
        blank_name = "" if data.view.hidden else claude.blank_name(data.row["repo"], data.row["number"])
        return templates.TemplateResponse(request, "claude.html", {"detail": data, "blank_name": blank_name})

    @app.get("/pr/{pr_id}/notes")
    def notes_panel(request: Request, pr_id: str):
        """A pull request's Notes panel: your own notes on it, in a box that saves as you type (see notes.py).

        Asked for as JSON, just the notes and the version of the file they are, for the page to see whether
        they have changed somewhere else. While a sensitive pull request is masked, its notes are not shown.
        """
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        sensitive = bool(row["is_sensitive"])
        hidden = sensitive and not wants_sensitive(request)
        notes = None if hidden else read_notes(config, row["repo"], row["number"], sensitive=sensitive)
        if _wants_json(request):
            return JSONResponse({"hidden": True} if notes is None else {"text": notes.text, "version": notes.version, "added": notes.added})
        return templates.TemplateResponse(request, "notes.html", {
            "id": pr_id,
            "ref": "A sensitive pull request" if hidden else f"{row['repo']}#{row['number']}",
            "notes": notes,
            "where": None if notes is None else _folder(str(notes.path)),
        })

    # ------------------------------------------------------- the guide

    def guide_page_data(request: Request, pr_id: str) -> dict | None:
        """What a pull request's Guide tab shows: a guide being made, the one kept, or the way to make one. None for a
        pull request not on your list."""
        row = on_list(pr_id, "repo, number, title, is_sensitive, additions, deletions, changed_files, head_sha")
        if row is None:
            return None
        sensitive = bool(row["is_sensitive"])
        page = {"id": pr_id, "ref": f"{row['repo']}#{row['number']}", "title": row["title"] or "", "hidden": False, "version": guide_version(pr_id)}
        if sensitive and not wants_sensitive(request):
            return {**page, "ref": "A sensitive pull request", "title": "", "hidden": True}
        now = clock() if clock else datetime.now(timezone.utc)
        made = sessions.guides_of(pr_id)
        latest = made[0] if made else None
        making = latest if latest is not None and latest.is_active else None
        folder = guides.guide_folder(config, row["repo"], row["number"], sensitive=sensitive)
        # A guide being made is the only one there is, from before it has anything to show. One being brought up to date is
        # there to go on with as it was, until that is done.
        updating = next((session for session in made if session.updating), None)
        if made and not sensitive:
            sessions.take_measured(made[0].id, folder)
        kept = sessions.guide_so_far(making) if making is not None and updating is None else guides.kept_guide(folder)
        shown, files, about, since = None, None, None, None
        finished = finished_refusal(pr_id, "") is not None
        reader = sessions.reader()
        if kept is not None:
            files = sessions.guide_files(kept, row["repo"], row["number"])
            try:
                if making is None or updating is not None:
                    about = {
                        "ago": short_age(str(kept.get("made_at") or ""), now) if kept.get("made_at") else "",
                        "how": f"{kept.get('model')} at {kept.get('effort')} effort", "cost": kept.get("cost"),
                        "updated": _guide_update(kept, now), "newer": bool(row["head_sha"]) and row["head_sha"] != str(kept["head"]),
                    }
                    if about["newer"] and not finished and (pull := tracked_pull(pr_id)) is not None:
                        since = sessions.new_commits(pull, kept, row["head_sha"])
                        if since is not None and since.known and since.since is None:
                            about["newer"], since = False, None     # the guide knows more than the last sync did
                places = guide_github.Places(kept, row["repo"], row["number"], files, since.since if since is not None else None)
                shown = guides.shown(
                    kept, guides.marks(folder, kept["session"]), repo=row["repo"], number=row["number"], reader=reader, files=files, to=places,
                )
            except (KeyError, TypeError, ValueError):
                kept, about, since = None, None, None        # not as this app wrote it: as good as none
        talks, why_not, later = [], "", None
        if shown is not None:
            answering = sessions.answering(shown["session"])
            asked = [sessions.taken_apart(shown["session"], each) for each in guides.asked(folder, shown["session"])]
            if answering is not None:                # in the place it had, if you are asking it again
                asked = [answering if each.get("id") == answering["id"] else each for each in asked]
                asked += [] if answering in asked else [answering]
            talks = guides.talks(kept, asked, repo=row["repo"], number=row["number"], reader=reader, marked=guides.marks(folder, shown["session"]))
            # While the guide is being brought up to date, you can write a question, and ask it once that is done.
            why_not = "" if updating is not None else sessions.why_not_ask(shown["session"])
            later = None if why_not or updating is not None else sessions.asking_later(shown["session"])
        options = launch_options(config)
        models = tuple(dict.fromkeys((config.guide.model, *options.models)))
        news = guide_news(kept, since, row, models) if since is not None and shown is not None else None
        for talk in talks:
            _note_old_interactives(talk, (news or {}).get("steps") or {})
        # One that did not get to its end says why, whether there is any of it to show or not.
        ended = latest if latest is not None and making is None and latest.state in ("failed", "stopped") else None
        view = describe(making or ended, now) if making or ended else None
        return {
            **page, "guide": shown, "news": news, "can_make": not sensitive, "environments": options.environments,
            "updating": updating is not None, "cost_so_far": sessions.cost_so_far(making) if making else None,
            "getting": sessions.getting(making.id) if making else "",
            "not_updated": next((session.error for session in made if session.not_updated and shown and session.id == shown["session"]), ""),
            "about": about, "talks": talks, "why_not_ask": why_not, "later": later, "whole": files is not None,
            "asked": asked_version(folder, shown["session"]) if shown else "", "answering": bool(shown) and sessions.answering(shown["session"]) is not None,
            "making": view if making else None, "ended": view if ended else None,
            "finished": finished, "can_comment": row["state"] == "OPEN" and not finished, "enabled": options.enabled, "models": models, "efforts": EFFORTS,
            "model": config.guide.model, "effort": config.guide.effort, "costs": _guide_costs(sessions, models),
            "lines": (row["additions"] or 0) + (row["deletions"] or 0), "files": row["changed_files"] or 0,
        }

    def guide_news(kept: dict, looked: Looked, row, models: tuple[str, ...]) -> dict:
        """What the Guide tab says of commits newer than the guide, and what it takes to bring the guide up to date with them."""
        if not looked.known or looked.since is None:
            return {"known": False, "error": looked.error}
        found = guide_since.for_page(looked.since, repo=row["repo"], number=row["number"])
        session = sessions.store.get(kept["session"])
        model, effort = sessions.goes_on_with(session, kept) if session is not None else ("", "")
        choices = tuple(dict.fromkeys(filter(None, (model, *models))))
        return {
            "known": True, "error": "", **found, "model": model, "effort": effort, "models": choices,
            "why_not": sessions.why_not_update(kept["session"], of_claude=found["for_claude"]),
            "reading": sessions.reading_again(kept["session"], choices) if found["for_claude"] else {},
        }

    def guide_version(pr_id: str) -> str:
        """Changes whenever the Guide tab has something else to show."""
        made = sessions.guides_of(pr_id)
        latest = made[0] if made else None
        looked = sessions.looked_stamp(pr_id)
        if latest is None:
            return "none" + looked
        # A guide that was brought up to date is by the same session as before, in the same state.
        return ".".join((
            latest.id[:8], latest.state, "s" if latest.stop_requested_at else "", sessions.guide_stamp(latest) if latest.is_active else "",
            "f" if latest.not_updated else "", (latest.head_sha or "")[:7], looked,
        ))

    def asked_version(folder: Path, session: str) -> str:
        """Changes whenever there is a question or an answer more, or less, in a guide."""
        return f"{guides.asked_stamp(folder)}.{(sessions.answering(session) or {}).get('id', '')}"

    @app.get("/pr/{pr_id}/guide", response_class=HTMLResponse)
    def guide_page(request: Request, pr_id: str):
        """A pull request's Guide tab: a guide to it (see guide.py), or the way to make one.

        `partial` is what the page asks for again as a guide is written, to take in what is new.
        """
        data = guide_page_data(request, pr_id)
        if data is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        template = "_guide.html" if request.query_params.get("partial") == "1" else "guide.html"
        return templates.TemplateResponse(request, template, {"page": data})

    @app.get("/pr/{pr_id}/guide/file", response_class=HTMLResponse)
    def guide_file(request: Request, pr_id: str):
        """The whole file that an item of a guide shows lines of, with those lines and the pull request's changes marked.

        The page names the item, by its mark, and never the file.
        """
        row = on_list(pr_id, "repo, number, is_sensitive")
        sensitive = row is not None and bool(row["is_sensitive"])
        if row is None or (sensitive and not wants_sensitive(request)):
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        session, item = request.query_params.get("session") or "", request.query_params.get("item") or ""
        making = next((made for made in sessions.guides_of(pr_id) if made.id == session and made.is_active), None)
        kept = (sessions.guide_so_far(making) if making else None) or guides.kept_guide(
            guides.guide_folder(config, row["repo"], row["number"], sensitive=sensitive)
        )
        if kept is None or kept["session"] != session or not GUIDE_MARK.fullmatch(item):
            return PlainTextResponse("Those lines are not in this guide. Reload to see it as it is.", status_code=404)
        gone = "The commit this guide was made at is no longer on this machine, so the whole file cannot be shown here."
        files = sessions.guide_files(kept, row["repo"], row["number"])
        if files is None:
            return PlainTextResponse(gone, status_code=410)
        try:
            found = guides.whole_file(kept, item, files, repo=row["repo"])
        except ValueError as error:
            return PlainTextResponse(str(error), status_code=413)
        except CheckoutError:
            found = None
        if found is None:
            return PlainTextResponse(gone, status_code=410)
        return templates.TemplateResponse(request, "_guide_file.html", {"file": found})

    @app.get("/pr/{pr_id}/guide/status")
    def guide_status(request: Request, pr_id: str):
        """Whether the Guide tab has something new to show, and what a guide being made has come to so far.

        With `session`, the one that made the guide on show, it also says where that guide's questions stand. The page says
        with `looking` that you have the keyboard in it: an answer that comes while you do is not news on the list.
        """
        row = on_list(pr_id, "repo, number, is_sensitive")
        if row is None:
            return JSONResponse({"tracked": False}, status_code=404)
        made = sessions.guides_of(pr_id)
        making = made[0] if made and made[0].is_active else None
        cost = sessions.cost_so_far(making) if making else None
        answer = {"version": guide_version(pr_id), "making": making is not None, "cost": cost}
        session = request.query_params.get("session") or ""
        if SESSION_ID.fullmatch(session):
            if request.query_params.get("looking") == "1" and any(each.id == session for each in made):
                sessions.looking_at_guide(session)
            sensitive = bool(row["is_sensitive"])
            folder = guides.guide_folder(config, row["repo"], row["number"], sensitive=sensitive)
            if not sensitive and any(each.id == session for each in made):
                sessions.take_measured(session, folder)
            answer["asked"] = asked_version(folder, session)
            # What Claude reads names the pull request's files, so it is masked like the rest.
            answer["doing"] = sessions.answer_so_far(session) if not sensitive or wants_sensitive(request) else ""
        return JSONResponse(answer)

    @app.post("/pr/{pr_id}/guide")
    async def make_guide(request: Request, pr_id: str):
        """Have Claude make a guide to a pull request, with the model and effort chosen for it."""
        form = await _form(request)
        refused = finished_refusal(pr_id, "It has finished, so no guide to it can be made here.")
        if refused is not None:
            return refused
        pull = tracked_pull(pr_id)
        if pull is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        try:
            started = sessions.start_guide(pull, model=form.get("model") or None, effort=form.get("effort") or None)
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        await run_in_threadpool(recorder.record_quietly)      # a guide counts as a review begun
        return JSONResponse({"session": started.id}) if _wants_json(request) else _done(request)

    @app.post("/pr/{pr_id}/guide/update")
    async def update_guide(request: Request, pr_id: str):
        """Bring a pull request's guide up to date with its new commits, with the model and effort chosen for it.

        With `alone`, the page said that it takes nothing of Claude. As with a question, the answer is 423 while a terminal
        has the guide's session, and `end` ends the terminal first.
        """
        form = await _form(request)
        refused = finished_refusal(pr_id, "It has finished, so its guide cannot be brought up to date here.")
        if refused is not None:
            return refused
        found, pull = await guide_asked_of(form, pr_id), tracked_pull(pr_id)
        if isinstance(found, Response):
            return found
        if pull is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        folder, session, alone = found[0], found[1]["session"], form.get("alone") == "1"
        update = functools.partial(
            sessions.update_guide, pull, session, folder, model=form.get("model") or None, effort=form.get("effort") or None, alone=alone,
        )
        # What the app does by itself takes nothing of the session, so a terminal can have it meanwhile.
        return await with_the_guides_session(request, form, session, update, "The guide could not be updated", shared=alone)

    @app.post("/pr/{pr_id}/guide/marks")
    async def mark_guide(request: Request, pr_id: str):
        """Note one thing you did with a guide: that you are done with an item of a step, or with the whole step, or not
        after all; an item closed, or opened again; the questions for the author shown, or put away; or, with `at`, the step
        you went to, or "overview"."""
        form = await _form(request)
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        session, step, item = form.get("session") or "", form.get("step") or None, form.get("item") or None
        if any(mark is not None and not GUIDE_MARK.fullmatch(mark) for mark in (step, item)):
            return PlainTextResponse("That is not a guide.", status_code=404)
        found = await run_in_threadpool(guide_on_show, row, pr_id, session)
        if isinstance(found, Response):
            return found
        folder, kept = found
        if at := form.get("at"):
            if at != "overview" and at not in {about["mark"] for about in kept["outline"]["steps"]}:
                return PlainTextResponse("That is not in this guide. Reload to see it as it is.", status_code=404)
            await run_in_threadpool(guides.keep_place, folder, session, "" if at == "overview" else at)
            return _done(request)
        said = {part: {"1": True, "0": False}.get(form.get(part) or "") for part in ("done", "closed", "opened", "questions")}
        items = guides.items_of(kept, step) if step else []
        if said["done"] is not None and item is not None and item not in items:
            return PlainTextResponse("That is not in this guide. Reload to see it as it is.", status_code=404)
        await run_in_threadpool(functools.partial(guides.set_marks, folder, session, step=step, items=items, item=item, **said))
        return _done(request)

    def guide_on_show(row, pr_id: str, session: str) -> tuple[Path, dict] | Response:
        """The guide a page has on show, by the session that made it, finished or as far as it is written, and the folder it is
        kept in. Or what to answer instead."""
        if not SESSION_ID.fullmatch(session):
            return PlainTextResponse("That is not a guide.", status_code=404)
        folder = guides.guide_folder(config, row["repo"], row["number"], sensitive=bool(row["is_sensitive"]))
        kept = guides.kept_guide(folder)
        if session != (kept or {}).get("session"):
            making = next((made for made in sessions.guides_of(pr_id) if made.id == session and made.is_active), None)
            kept = sessions.guide_so_far(making) if making is not None else None
            if kept is None:
                return PlainTextResponse("There is a newer guide to this pull request. Reload to see it.", status_code=409)
        return folder, kept

    @app.post("/pr/{pr_id}/guide/note")
    async def note_from_guide(request: Request, pr_id: str):
        """Put something a guide says at the end of your notes on the pull request, with where it is from: one of Claude's
        questions with its answer, a question for the author, or one of yours with its answer.

        The page names it by its mark. The words come from the guide, never from the page. A pull request that has finished
        takes notes, and so does one whose guide's session is gone.
        """
        form = await _form(request)
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)

        def add() -> Response:
            found = guide_on_show(row, pr_id, form.get("session") or "")
            if isinstance(found, Response):
                return found
            folder, kept = found
            entries = [sessions.taken_apart(kept["session"], each) for each in guides.asked(folder, kept["session"])]
            try:
                said = guides.for_notes(kept, entries, **{part: form.get(part) or "" for part in ("step", "why", "ask", "question")})
            except (KeyError, TypeError, ValueError):
                said = None                       # not as this app wrote it
            if said is None:
                return PlainTextResponse("That is not in this guide. Reload to see it as it is.", status_code=404)
            try:
                added = add_to_notes(config, row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), said=said)
            except (OSError, ValueError) as error:
                return PlainTextResponse(str(error), status_code=413 if isinstance(error, ValueError) else 500)
            return JSONResponse({"added": added})

        return await run_in_threadpool(add)

    def commented_on(request: Request, pr_id: str, asked, client) -> dict | Response:
        """Where a review comment on some lines of a guide would go, with the pull request as GitHub has it now: the lines, by
        the marks its page gives them, and what the page says of it. Or what to answer instead."""
        row = on_list(pr_id, "repo, number, is_sensitive, base_ref")
        if row is None or (row["is_sensitive"] and not wants_sensitive(request)):
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        if row["state"] != "OPEN":
            return PlainTextResponse("It has finished, so no review comment is added to it from here.", status_code=409)
        found = guide_on_show(row, pr_id, asked.get("session") or "")
        if isinstance(found, Response):
            return found
        _, kept = found
        try:
            about = guides.asked_about(
                kept, asked.get("step") or "", asked.get("item") or "", int(asked.get("first") or 0), int(asked.get("last") or 0),
            )
        except (KeyError, TypeError, ValueError):
            about = None
        if about is None or not about["rows"]:
            return PlainTextResponse("Those lines are not in this guide. Reload to see it as it is.", status_code=404)
        now = pending.standing(client, pr_id)
        spot = sessions.comment_spot(kept, row["repo"], row["number"], row["base_ref"] or "", about, now)
        files = sessions.guide_files(kept, row["repo"], row["number"])
        return {"row": row, "now": now, "spot": spot, "page": _comment_page(kept, row["repo"], about, spot, files, begun=bool(now.review))}

    @app.get("/pr/{pr_id}/guide/comment")
    def where_a_comment_goes(request: Request, pr_id: str):
        """Say where a review comment on some lines of a guide would go, before it is written. It asks GitHub how the pull
        request stands, and sends it nothing of yours."""
        try:
            with connect_github() as client:
                found = commented_on(request, pr_id, request.query_params, client)
        except GitHubError as error:
            return PlainTextResponse(f"GitHub could not be asked where this can go. {error}", status_code=502)
        return found if isinstance(found, Response) else JSONResponse(found["page"])

    @app.post("/pr/{pr_id}/guide/comment")
    async def comment_from_guide(request: Request, pr_id: str):
        """Put a review comment you have written on some lines of a guide in your pending review on GitHub, beginning one if you
        have none. Nothing here submits a review: see pending.py.

        It goes where the page said it would, or nowhere. `seal` names what the page said. If that is not so any more, because
        of a new commit, say, the answer is 412 with where it would go now, and nothing has been sent.
        """
        body = await request.body()
        if len(body) > COMMENT_BODY_MOST:
            return PlainTextResponse("That is longer than GitHub allows.", status_code=413)
        form = {key: values[-1] for key, values in parse_qs(body.decode("utf-8", errors="replace")).items()}
        words = (form.get("body") or "").replace("\r\n", "\n").strip()
        if not words:
            return PlainTextResponse("Write the comment first.", status_code=422)
        if len(words) > pending.MOST_WORDS:
            return PlainTextResponse("That is longer than GitHub allows.", status_code=413)

        def add() -> Response:
            with connect_github() as client:
                found = commented_on(request, pr_id, form, client)
                if isinstance(found, Response):
                    return found
                spot, where = found["spot"], found["page"]
                if where["seal"] != form.get("seal") or not spot.path:
                    return JSONResponse(where, status_code=412)
                comment = pending.Comment(spot.path, words, spot.line, spot.side, spot.start_line, spot.start_side)
                pending.add_comment(client, pr_id, comment, found["now"])
            href = spot.on_github(found["row"]["repo"], found["row"]["number"])
            # An address of its own, so that a GitHub panel that has the page already gets it again, with the comment in it.
            href = href and href.replace("/files#", f"/files?added={uuid.uuid4().hex[:8]}#")
            on = f"{spot.lines} of {PurePosixPath(spot.path).name}" if spot.lines else PurePosixPath(spot.path).name
            return JSONResponse({"on": on, "href": href})

        try:
            return await run_in_threadpool(add)
        except GitHubError as error:
            return PlainTextResponse(f"GitHub did not take the comment: {str(error).rstrip('.')}.", status_code=502)

    async def guide_asked_of(form: dict, pr_id: str) -> tuple[Path, dict] | Response:
        """The guide that a request about its questions is for, and the folder it is kept in, or what to answer instead."""
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        folder = guides.guide_folder(config, row["repo"], row["number"], sensitive=bool(row["is_sensitive"]))
        kept = await run_in_threadpool(guides.kept_guide, folder)
        if kept is None or kept["session"] != form.get("session"):
            return PlainTextResponse("There is a newer guide to this pull request. Reload to see it.", status_code=409)
        return folder, kept

    @app.post("/pr/{pr_id}/guide/ask")
    async def ask_about_guide(request: Request, pr_id: str):
        """Put a question about a guide to the session that made it: about a step, about some lines of an item of one, or
        after a question that the guide itself answers. With `make`, the answer is to be an interactive (see interactive.py).

        That session can be in one place at a time. While a terminal has it, the answer is 423, and why; with `end`, the
        terminal is ended first.
        """
        form = await _form(request)
        found = await guide_asked_of(form, pr_id)
        if isinstance(found, Response):
            return found
        folder, kept = found
        try:
            about = guides.asked_about(
                kept, form.get("step") or "", form.get("item") or None, int(form.get("first") or 0), int(form.get("last") or 0), why=form.get("why") or None,
            )
        except (KeyError, TypeError, ValueError):
            about = None
        again = form.get("again") or ""
        if about is None or (again and not GUIDE_QUESTION.fullmatch(again)):
            return PlainTextResponse("Those lines are not in this guide. Reload to see it as it is.", status_code=404)
        question = guides.as_asked(form.get("question") or "")
        if not question:
            return PlainTextResponse("Write a question first.", status_code=422)
        session = kept["session"]
        ask = functools.partial(sessions.ask, session, folder, about, question, again=again, makes=form.get("make") == "interactive")
        return await with_the_guides_session(request, form, session, ask, "The question could not be sent")

    @app.get("/pr/{pr_id}/guide/interactive/{question}")
    def show_interactive(request: Request, pr_id: str, question: str):
        """An interactive that Claude wrote for a guide, by the question that asked for it: a page of its own, for a frame.

        It is the one page here that runs a script of Claude's. What it is served with leaves it nothing to do that with: see
        interactive.py. The app's other pages never have its words as anything but text.
        """
        row = pr_identity(pr_id)
        if row is None or row["is_sensitive"]:
            return PlainTextResponse("There is no such interactive.", status_code=404)
        found = guide_on_show(row, pr_id, request.query_params.get("session") or "")
        if isinstance(found, Response):
            return found
        folder, kept = found
        entry = next((each for each in guides.asked(folder, kept["session"]) if each.get("id") == question), {})
        try:
            text = interactive.read(interactive.kept_at(folder, question))
            title = str(entry["interactive"]["title"])
        except (interactive.Unusable, KeyError, TypeError):
            return PlainTextResponse("There is no such interactive.", status_code=404)
        return HTMLResponse(interactive.page(title, text), headers=interactive.HEADERS)

    @app.post("/pr/{pr_id}/guide/interactive/change")
    async def change_interactive(request: Request, pr_id: str):
        """Have Claude change an interactive as `words` say."""
        form = await _form(request)
        found = await guide_asked_of(form, pr_id)
        if isinstance(found, Response):
            return found
        words = guides.as_asked(form.get("words") or "")
        if not words:
            return PlainTextResponse("Say what to change first.", status_code=422)
        session = found[1]["session"]
        change = functools.partial(sessions.change_interactive, session, found[0], form.get("question") or "", words)
        return await with_the_guides_session(request, form, session, change, "Claude could not be asked")

    @app.post("/pr/{pr_id}/guide/interactive/measure")
    async def measure_interactive(request: Request, pr_id: str):
        """Ask in the terminal of the session that made a guide for one of its interactives with real numbers. The terminal is
        started for it, with `environment` for what else it is given. While one is open already, the answer is 423, and why;
        with `end`, that one is ended first."""
        form = await _form(request)
        found, environments = await guide_asked_of(form, pr_id), await _form_list(request, "environment")
        if isinstance(found, Response):
            return found
        folder, session, name = found[0], found[1]["session"], form.get("question") or ""

        def begin() -> None:
            saying = sessions.measure_interactive(session, folder, name, environments)
            begun.append(saying)

        begun: list[str] = []
        response = await with_the_guides_session(request, form, session, begin, "Claude could not be asked")
        if not begun:
            return response
        try:
            # As wide as most panels. The page that shows it says how large it really is as soon as it does.
            _, fresh = await run_in_threadpool(terminals.open, session, 110, 40, begun[0])
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        if not fresh:
            return PlainTextResponse("The session was opened in its terminal meanwhile. Ask again.", status_code=409)
        await run_in_threadpool(sessions.note_measuring, session, folder, name)
        return response

    async def with_the_guides_session(request: Request, form: dict, session: str, do, failed: str, *, shared: bool = False) -> Response:
        """Do something that goes on with the session that made a guide, once no terminal has it: see ask_about_guide. `shared`
        is for what a terminal can have the session during."""
        def alone() -> bool:
            if shared:
                do()
                return True
            if form.get("end") == "1":
                terminals.close(session)
            return terminals.unless_open(session, do)

        try:
            done = await run_in_threadpool(alone)
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        except OSError as error:
            return PlainTextResponse(f"{failed}: {error}", status_code=500)
        if not done:
            made = sessions.store.get(session)
            busy = made is not None and made.later_state == "working"
            return PlainTextResponse(
                "The session that made this guide is open in its terminal, and can only be in one place at a time. "
                + ("Claude is at work there: ending it now cuts that short." if busy else "It is kept, and you can open it there again later."),
                status_code=423,
            )
        return _done(request)

    @app.post("/pr/{pr_id}/guide/ask/stop")
    async def stop_answer(request: Request, pr_id: str):
        """Stop Claude answering a question about a guide."""
        found = await guide_asked_of(form := await _form(request), pr_id)
        if isinstance(found, Response):
            return found
        await run_in_threadpool(sessions.stop_answer, form["session"])
        return _done(request)

    @app.post("/pr/{pr_id}/guide/ask/remove")
    async def remove_question(request: Request, pr_id: str):
        """Take a question and its answer out of a guide."""
        found = await guide_asked_of(form := await _form(request), pr_id)
        if isinstance(found, Response):
            return found
        await run_in_threadpool(guides.drop_asked, found[0], form["session"], form.get("question") or "")
        return _done(request)

    @app.post("/session/{session_id}/seen")
    def seen_session(request: Request, session_id: str):
        """Note that you have looked at a guide, so that its row stops saying it is ready. Only a guide: any other session
        is looked at in its terminal, which says so itself."""
        def seen(session_id: str) -> None:
            session = sessions.store.get(session_id)
            if session is not None and session.profile == GUIDE:
                sessions.note_seen(session_id)

        return session_action(request, session_id, seen)

    @app.post("/pr/{pr_id}/notes")
    async def save_notes(request: Request, pr_id: str):
        """Save a pull request's notes, over the version of the file named `base`. Refused, with the version the
        file is now, if it has changed since: see write_notes.

        Read in full, not as _form reads a form: cut short, the notes would be saved cut short.
        """
        body = await request.body()
        if len(body) > NOTES_BODY_MOST:
            return PlainTextResponse("These notes are too long to save.", status_code=413)
        form = {
            key: values[-1]
            for key, values in parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True).items()
        }
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        try:
            notes = await run_in_threadpool(
                functools.partial(
                    write_notes, config, row["repo"], row["number"], sensitive=bool(row["is_sensitive"]),
                    text=form.get("text", "").replace("\r\n", "\n"), base=form.get("base", ""),
                    writer=form.get("writer", "")[:100], sequence=_whole(form.get("sequence")), taken=_whole(form.get("taken")),
                )
            )
        except NotesChanged as changed:
            return JSONResponse({"changed": True, "version": changed.current.version}, status_code=409)
        except (OSError, ValueError) as error:
            return PlainTextResponse(str(error), status_code=413 if isinstance(error, ValueError) else 500)
        # What the app has added to them that the page has not seen is in the file after what the page sent.
        return JSONResponse({"version": notes.version, **({"text": notes.text, "more": notes.more} if notes.more else {})})

    @app.get("/pr/{pr_id}/claude/picker", response_class=HTMLResponse)
    def claude_picker(request: Request, pr_id: str):
        """Just the parts of the Claude panel's bar that change, which its page redraws to keep them current:
        the list of sessions, and what the session on show has cost, with its menu."""
        if pr_identity(pr_id) is None:
            return PlainTextResponse("That pull request is not tracked, or has closed.", status_code=404)
        current = request.query_params.get("session", "")
        current = current if SESSION_ID.fullmatch(current) else ""
        return templates.TemplateResponse(request, "_claude_bar.html", {"picker": picker(request, pr_id, current)})

    @app.get("/claude/sessions")
    def local_sessions(request: Request):
        """Your Claude Code sessions on this machine, newest first, for a Claude panel to offer to connect:
        the latest 20 (SHOWN), with a search or without one.

        `pr` is the pull request asking: those already its own say so, and those on its branch
        are marked. `q` narrows them to those whose name, folder, branch or ID has every one of
        its words, looking through all of them and not only the latest. One on a sensitive pull
        request, or working where a security advisory's name is, keeps its title, folder and
        branch to itself while sensitive pull requests are masked, and a search finds it by its
        ID alone, so that what is hidden cannot be guessed at.
        """
        pr_id = request.query_params.get("pr", "")
        words = (request.query_params.get("q") or "").casefold().split()[:12]
        show_sensitive = wants_sensitive(request)
        pull = tracked_pull(pr_id) if pr_id else None
        records = {session.id: session for session in sessions.store.all()}
        theirs: dict[str, set[str]] = {}
        for listed_for, listed in sessions.store.by_pr().items():
            for session in listed:
                theirs.setdefault(session.id, set()).add(listed_for)
        now = clock() if clock else datetime.now(timezone.utc)
        found = []
        for local in sessions.local_sessions(most=SEARCHED if words else SHOWN):
            record = records.get(local.id)
            said = " ".join(part for part in (local.cwd, local.branch, local.title) if part).casefold()
            hidden = not show_sensitive and ((record is not None and record.is_sensitive) or "ghsa" in said)
            searched = local.id if hidden else f"{said} {local.id}"
            if not all(word in searched for word in words):
                continue
            if len(found) == SHOWN:
                break
            here = pull is not None and pull.id in theirs.get(local.id, ())
            elsewhere = None
            if record is not None and not here:
                elsewhere = "a sensitive pull request" if record.is_sensitive and not show_sensitive else f"{record.repo}#{record.number}"
            found.append({
                "id": local.id,
                "title": None if hidden else local.title,
                "folder": None if hidden else _folder(local.cwd),
                "branch": None if hidden else local.branch,
                "hidden": hidden,
                "active": short_age(local.last_at, now),
                "on_branch": bool(pull and pull.head_ref and local.branch == pull.head_ref and not hidden),
                "here": here,
                "elsewhere": elsewhere,
            })
        return JSONResponse({"sessions": found})

    @app.post("/pr/{pr_id}/connect")
    async def connect_session(request: Request, pr_id: str):
        """Make a session of yours on this machine one of this pull request's, to carry on in its Claude panel."""
        form = await _form(request)
        session_id = (form.get("session") or "").strip().lower()
        if not SESSION_ID.fullmatch(session_id):
            return PlainTextResponse("That is not a Claude Code session.", status_code=400)
        refused = finished_refusal(pr_id, "It has finished, so no Claude session can be started or connected on it here.")
        if refused is not None:
            return refused
        pull = tracked_pull(pr_id)
        if pull is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        try:
            await run_in_threadpool(sessions.connect, pull, session_id)      # it reads the session's transcript
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        sessions.use(pull.id, session_id)
        await run_in_threadpool(recorder.record_quietly)
        return JSONResponse({"session": session_id}) if _wants_json(request) else _done(request)

    def session_action(request: Request, session_id: str, act) -> Response:
        if not SESSION_ID.fullmatch(session_id):
            return PlainTextResponse("That is not a session.", status_code=404)
        try:
            act(session_id)
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        return _done(request)

    # Plain functions, not coroutines: opening a session can take a few seconds, and
    # FastAPI runs these on worker threads so the rest of the page stays responsive.
    @app.post("/session/{session_id}/open")
    def open_session(request: Request, session_id: str):
        """Carry the session on in the Claude desktop app. A session lives in one place at a time,
        so a terminal that has it here is ended first."""
        def move(session_id: str) -> None:
            terminals.close(session_id)
            sessions.open(session_id)

        return session_action(request, session_id, move)

    @app.post("/session/{session_id}/stop")
    def stop_session(request: Request, session_id: str):
        response = session_action(request, session_id, sessions.stop)
        recorder.record_quietly()          # a review stopped no longer counts as one begun
        return response

    @app.post("/session/{session_id}/remove")
    async def remove_session(request: Request, session_id: str):
        """Take a session off the list of the pull request `pr`. One that is on no other list is forgotten,
        and its terminal ended; one on others stays on them, its terminal with it. Without `pr`, off every list."""
        pr_id = (await _form(request)).get("pr") or None

        def remove(session_id: str) -> None:
            if sessions.remove(session_id, pr_id):
                terminals.close(session_id)

        response = await run_in_threadpool(session_action, request, session_id, remove)
        await run_in_threadpool(recorder.record_quietly)
        return response

    @app.post("/pr/{pr_id}/used")
    async def use_session(request: Request, pr_id: str):
        """Note the session a pull request's Claude tab has in front of you, so that it shows it again next time.

        The answer says whether that is news: whether the tab last showed another.
        """
        session_id = ((await _form(request)).get("session") or "").strip().lower()
        if not SESSION_ID.fullmatch(session_id):
            return PlainTextResponse("That is not a session.", status_code=404)
        try:
            changed = sessions.use(pr_id, session_id)
        except SessionError as error:
            return PlainTextResponse(str(error), status_code=409)
        return JSONResponse({"changed": changed})

    @app.post("/session/{session_id}/post")
    def post_review(request: Request, session_id: str):
        """Put the review a session drafted on GitHub, as a pending review that only you can see."""
        return session_action(request, session_id, sessions.post_draft)

    @app.post("/session/{session_id}/clear")
    def clear_stuck(request: Request, session_id: str):
        """Set a session that reads as Stuck? back to Idle. It stays so until Claude next writes in it."""
        return session_action(request, session_id, sessions.clear_stuck)

    @app.get("/sessions/status")
    def sessions_status():
        version, moving = sessions_version()
        return JSONResponse({"version": version, "moving": moving})

    # ------------------------------------------- a session, in a terminal

    @app.get("/session/{session_id}/terminal", response_class=HTMLResponse)
    def terminal_page(request: Request, session_id: str):
        """The page that draws a session's terminal. Loading it starts nothing: its socket does.

        `pr` is the pull request whose Claude panel shows it: a session can be on several. Without
        it, or with one whose list it is not on, it is shown as the one it was started for.
        """
        session = sessions.store.get(session_id) if SESSION_ID.fullmatch(session_id) else None
        if session is None:
            return PlainTextResponse("That session is not in the list any more.", status_code=404)
        listed_for = [pr_id for pr_id, listed in sessions.store.by_pr().items() if any(each.id == session.id for each in listed)]
        asked = request.query_params.get("pr", "")
        pr_id = asked if asked in listed_for else session.pr_id if session.pr_id in listed_for or not listed_for else listed_for[0]
        row = on_list(pr_id, "repo, number, title, is_sensitive")
        sensitive = session.is_sensitive or bool(row is not None and row["is_sensitive"])
        masked = sensitive and not wants_sensitive(request)
        ref = f"{row['repo']}#{row['number']}" if row is not None else f"{session.repo}#{session.number}"
        response = templates.TemplateResponse(
            request,
            "terminal.html",
            {
                "session": session,
                "pr_id": pr_id,
                # A first pass under way is shown as it goes; one that never began says why, the same way.
                "first_pass": session.is_active or not session.cwd,
                "ref": "Sensitive pull request" if masked else ref,
                "theme": config.sessions.terminal_theme,
                "also_in_desktop": sessions.also_in_desktop(session.id),
                "picker": picker(request, pr_id, session.id) if row is not None else None,
                "blank": session.profile == BLANK,
                # For the panel's dialogs that start a review or a blank session, or connect one you have.
                "launch": launch_options(config),
                "blank_name": "" if masked or row is None else claude.blank_name(row["repo"], row["number"]),
            },
        )
        response.headers["Content-Security-Policy"] = TERMINAL_CSP
        return response

    @app.get("/session/{session_id}/first-pass")
    def first_pass(request: Request, session_id: str):
        """What a review's first pass has done, for its Claude tab to show while it runs.

        `at` is the byte of the pass's stream to go on from: what the last answer said.
        The answer also says where the pass stands, and once it is over, how it ended.
        """
        session = sessions.store.get(session_id) if SESSION_ID.fullmatch(session_id) else None
        if session is None:
            return PlainTextResponse("That session is not in the list any more.", status_code=404)
        try:
            at = max(int(request.query_params.get("at", "0")), 0)
        except ValueError:
            at = 0
        view = describe(session, clock() if clock else datetime.now(timezone.utc))
        stream, prompt = sessions.stream_of(session)
        # What Claude reads and writes names the pull request, so it is masked like the rest.
        masked = session.is_sensitive and not wants_sensitive(request)
        lines, following, more = [], at, False
        if not masked:
            lines, following, more = claude.read_lines(stream, at)
        answer = {
            "active": session.is_active,
            "state": session.state,
            "status": view.label,             # what it has cost is in the bar beside it
            "openable": view.can_open,
            "error": ("The reason is hidden while masked." if masked else session.error) if session.error else None,
            "hidden": masked,
            "entries": [told for line in lines for told in claude.shown(line, session.checkout)],
            "at": following,
            "more": more,
        }
        if at == 0 and not masked and prompt.is_file():
            answer["prompt"] = prompt.read_text(encoding="utf-8", errors="replace")
        return JSONResponse(answer)

    @app.post("/session/{session_id}/terminal/close")
    def close_terminal(request: Request, session_id: str):
        """End the terminal a session is running in. The session itself is kept, to be resumed."""
        return session_action(request, session_id, terminals.close)

    @app.websocket("/session/{session_id}/terminal/socket")
    async def terminal_socket(websocket: WebSocket, session_id: str):
        """Carry a terminal to the page that draws it: what Claude prints one way, what is typed the other.

        The page speaks first, with the size it has room for. That starts Claude Code
        on the session if no terminal is running for it, and joins the one that is otherwise.
        """
        # A page on any site can try to open a socket here, and the browser would let it.
        # Only this app's own pages may have one.
        if not _is_same_origin(websocket) or not SESSION_ID.fullmatch(session_id):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        try:
            first = await websocket.receive_json()
        except (WebSocketDisconnect, ValueError, KeyError):
            return
        first = first if isinstance(first, dict) else {}
        try:
            terminal, fresh = await run_in_threadpool(terminals.open, session_id, first.get("cols"), first.get("rows"))
        except SessionError as error:
            try:
                await websocket.send_json({"type": "error", "message": str(error)})
                await websocket.close()
            except (WebSocketDisconnect, RuntimeError):
                pass                               # the page went away before it could be told
            return

        loop = asyncio.get_running_loop()
        heard: asyncio.Queue = asyncio.Queue()
        page = object()                            # stands for this page, among those showing the terminal

        def tell(data: bytes | None) -> None:      # called on the terminal's own thread
            try:
                loop.call_soon_threadsafe(heard.put_nowait, data)
            except RuntimeError:
                pass                               # the server is shutting down

        async def speak() -> None:
            while True:
                data = await heard.get()
                if data is None:
                    await websocket.send_json({"type": "exit", "code": terminal.exit_code})
                    return
                await websocket.send_bytes(data)

        async def listen() -> None:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("bytes") is not None:
                    await run_in_threadpool(terminal.write, message["bytes"][:TYPED_AT_ONCE])
                    continue
                try:
                    said = json.loads(message.get("text") or "")
                except ValueError:
                    continue
                if isinstance(said, dict) and said.get("type") == "resize":
                    await run_in_threadpool(terminal.resize, said.get("cols"), said.get("rows"))
                elif isinstance(said, dict) and said.get("type") == "focus":
                    # The page has the keyboard, or has let go of it: how the app knows what you have looked at.
                    await run_in_threadpool(terminals.focus, session_id, page, said.get("focused") is True)

        backlog, alive = terminal.watch(tell)
        try:
            if not fresh:
                await run_in_threadpool(terminal.resize, first.get("cols"), first.get("rows"))
            await websocket.send_json({"type": "live", "fresh": fresh})
            if backlog:
                await websocket.send_bytes(backlog)
            if not alive:
                await websocket.send_json({"type": "exit", "code": terminal.exit_code})
                return
            # A task group, not tasks of our own: whatever cancels this handler, such as the
            # server as it shuts down, cancels both halves with it, in a way the server knows
            # for its own. Tasks of our own were left running by that, or, if it came as they
            # were being wound up, turned it into a cancellation the server did not know.
            async with anyio.create_task_group() as both:
                async def until_either_ends(half) -> None:
                    try:
                        await half()
                    except (WebSocketDisconnect, RuntimeError):
                        pass                       # the page went away mid-sentence
                    both.cancel_scope.cancel()     # one half ending ends the other

                both.start_soon(until_either_ends, speak)
                both.start_soon(until_either_ends, listen)
        except (WebSocketDisconnect, RuntimeError):
            pass                                   # the page went away mid-sentence
        finally:
            terminal.unwatch(tell)
            # A page that goes without a word, as when its pane is closed, has let go of the keyboard. Not awaited:
            # this has to happen even when the handler is being torn down around it.
            terminals.focus(session_id, page, False)
            try:
                await websocket.close()
            except (WebSocketDisconnect, RuntimeError):
                pass                               # closed already, or the page has gone and cannot be told

    # ---------------------------------------------------- mentions of you

    @app.get("/mentions", response_class=HTMLResponse)
    def mention_list(request: Request):
        """Where you, or a team you are on, were mentioned lately: a page of its own, or for the list's dialog."""
        conn = open_db()
        try:
            data = build_mentions(
                conn, config, store, show_sensitive=wants_sensitive(request), now=clock() if clock else None,
                requested=requested_here,
            )
        finally:
            conn.close()
        partial = request.query_params.get("partial") == "1"
        return templates.TemplateResponse(
            request, "_mentions.html" if partial else "mentions.html",
            {"mentions": data, "requested": requested_here, "span": span_words(config.mentions.days)},
        )

    @app.post("/mentions/seen")
    async def mentions_seen(request: Request):
        """Note that you have opened the list of mentions: every mention found up to `at` is no longer new."""
        at = (await _form(request)).get("at") or ""
        now = (clock() if clock else datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", at) or at > now:
            at = now
        store.set_mentions_seen(at)
        return _done(request)

    def mention_thread(thread_id: str):
        conn = open_db()
        try:
            return conn.execute("SELECT * FROM mention_threads WHERE id = ?", (thread_id,)).fetchone()
        finally:
            conn.close()

    @app.get("/mentions/{thread_id}/github")
    def mention_to_github(thread_id: str):
        """Send the browser on to an issue or pull request that mentioned you, for a masked row of the list."""
        row = mention_thread(thread_id)
        url = safe_url(row["url"]) if row else None
        if url is None:
            return PlainTextResponse("That is not in the list of mentions.", status_code=404)
        return RedirectResponse(url, status_code=302)

    def open_pull(thread_id: str):
        """A pull request from the list of mentions that is still open, or None."""
        row = mention_thread(thread_id)
        return row if row is not None and row["kind"] == "pr" and row["state"] == "OPEN" else None

    @app.post("/mentions/{thread_id}/track")
    async def track(request: Request, thread_id: str):
        """Track a pull request that mentioned you, by hand: it joins your list with the next sync, which starts now."""
        followed = (await _form(request)).get("followed", "1") == "1"
        row = open_pull(thread_id) if followed else mention_thread(thread_id)
        if row is None:
            return PlainTextResponse("Only an open pull request can be watched.", status_code=404)
        store.set_followed(row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), followed=followed)
        manager.start(again=True)
        return _done(request)

    @app.post("/pr/{pr_id}/track")
    async def track_pull(request: Request, pr_id: str):
        """Track a pull request by hand, or stop: the lane marker's list on a row, and its Undo.

        Stopping takes the row off the list at once, unless something else keeps it there; the sync that starts
        brings the cache up to date. Tracking again needs it open.
        """
        followed = (await _form(request)).get("followed") == "1"
        conn = open_db()
        try:
            row = conn.execute("SELECT repo, number, is_sensitive, state FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()
        finally:
            conn.close()
        if row is None or followed and row["state"] != "OPEN":
            return PlainTextResponse("Only an open pull request can be watched.", status_code=404)
        store.set_followed(row["repo"], row["number"], sensitive=bool(row["is_sensitive"]), followed=followed)
        manager.start(again=True)
        return _done(request)

    def change_my_review(pr_id: str, repo: str, number: int, *, reviewing: bool) -> None:
        """Add yourself to a pull request's reviewers on GitHub (`reviewing`), or take yourself off them."""
        with connect_github() as client:
            viewer = client.query(queries.VIEWER_ID).data["viewer"]
            if reviewing:
                client.mutate(queries.REQUEST_MY_REVIEW, {"pr": pr_id, "me": viewer["id"]})
            else:
                owner, _, name = repo.partition("/")
                client.rest(
                    "DELETE", f"/repos/{quote(owner)}/{quote(name)}/pulls/{int(number)}/requested_reviewers",
                    {"reviewers": [viewer["login"]]},
                )

    @app.post("/pr/{pr_id}/watch-instead")
    async def watch_instead(request: Request, pr_id: str):
        """Watch instead of reviewing, from the lane marker's list on a row whose review was asked of you by name:
        take yourself off its reviewers on GitHub, and keep it on your list, tracked by hand. Its Undo
        (`watching=0`) asks GitHub for your review again, and stops tracking it by hand if that is what this began.

        The row is one you watch at once, before the sync that starts brings word from GitHub, and stays one until
        someone asks for your review again or you review it after all. A review asked of a team you are in is not
        offered this: GitHub cannot take one person off a team's request.
        """
        form = await _form(request)
        watching = form.get("watching") == "1"
        conn = open_db()
        try:
            row = conn.execute(
                "SELECT repo, number, is_sensitive, state, viewer_request FROM pull_requests WHERE id = ? AND tracked = 1",
                (pr_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None or row["state"] != "OPEN":
            return PlainTextResponse("Only an open pull request on your list can be watched instead.", status_code=404)
        sensitive = bool(row["is_sensitive"])
        current = store.get(row["repo"], row["number"], sensitive=sensitive)
        if watching and row["viewer_request"] != "direct":
            return PlainTextResponse(
                "Your review was not asked of you by name, so there is no request of yours to take back.", status_code=409
            )
        if not watching and not current.stepped_back_at:
            return PlainTextResponse("You have not stepped back from reviewing this one.", status_code=404)
        try:
            await run_in_threadpool(change_my_review, pr_id, row["repo"], row["number"], reviewing=not watching)
        except GitHubError as error:
            what = "take you off its reviewers" if watching else "ask for your review again"
            return PlainTextResponse(f"GitHub would not {what}: {error}", status_code=409)
        if watching:
            at = clock().strftime(db.TIME_FORMAT) if clock else db.utc_now()
            store.set_stepped_back(row["repo"], row["number"], sensitive=sensitive, at=at, followed=True)
        else:
            # The form asks to stop tracking it by hand only where stepping back began that.
            followed = current.followed and form.get("followed") != "0"
            store.set_stepped_back(row["repo"], row["number"], sensitive=sensitive, at=None, followed=followed)
        await run_in_threadpool(recorder.record_quietly)
        manager.start(again=True)
        return _done(request)

    @app.post("/pr/{pr_id}/review-instead")
    async def review_instead(request: Request, pr_id: str):
        """Review instead of watching, from the lane marker's list on a row you only watch: add yourself to its
        reviewers on GitHub. The sync that starts brings it back as a review asked of you. If you had stepped back
        from reviewing it, with Watch instead of reviewing, that is over; watching it by hand is not, which Stop
        watching ends.

        Its Undo (`reviewing=0`) takes you off its reviewers again. Where the form says `was=stepped-back`, you had
        stepped back from reviewing it, and the Undo makes it one you stepped back from again, at once.
        """
        form = await _form(request)
        reviewing = form.get("reviewing") == "1"
        conn = open_db()
        try:
            row = conn.execute(
                "SELECT repo, number, is_sensitive, state, viewer_is_author, viewer_request FROM pull_requests "
                "WHERE id = ? AND tracked = 1",
                (pr_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None or row["state"] != "OPEN":
            return PlainTextResponse("Only an open pull request on your list can be reviewed instead.", status_code=404)
        if row["viewer_is_author"]:
            return PlainTextResponse("You opened it, so you cannot be one of its reviewers.", status_code=409)
        sensitive = bool(row["is_sensitive"])
        current = store.get(row["repo"], row["number"], sensitive=sensitive)
        if reviewing and row["viewer_request"] == "direct" and not current.stepped_back_at:
            return PlainTextResponse("Your review is already asked of you.", status_code=409)
        try:
            await run_in_threadpool(change_my_review, pr_id, row["repo"], row["number"], reviewing=reviewing)
        except GitHubError as error:
            what = "add you as a reviewer" if reviewing else "take you off its reviewers"
            return PlainTextResponse(f"GitHub would not {what}: {error}", status_code=409)
        if reviewing and current.stepped_back_at:
            store.set_stepped_back(row["repo"], row["number"], sensitive=sensitive, at=None, followed=current.followed)
        elif not reviewing and form.get("was") == "stepped-back":
            at = clock().strftime(db.TIME_FORMAT) if clock else db.utc_now()
            store.set_stepped_back(row["repo"], row["number"], sensitive=sensitive, at=at, followed=current.followed)
        await run_in_threadpool(recorder.record_quietly)
        manager.start(again=True)
        return _done(request)

    @app.post("/mentions/{thread_id}/request-review")
    def request_my_review(request: Request, thread_id: str):
        """Ask GitHub for your own review on a pull request that mentioned you. The sync that starts brings it onto
        your list, as a review requested of you."""
        row = open_pull(thread_id)
        if row is None:
            return PlainTextResponse("Only an open pull request can be reviewed.", status_code=404)
        try:
            with connect_github() as client:
                me = client.query(queries.VIEWER_ID).data["viewer"]["id"]
                client.mutate(queries.REQUEST_MY_REVIEW, {"pr": thread_id, "me": me})
        except GitHubError as error:
            return PlainTextResponse(f"GitHub would not add you as a reviewer: {error}", status_code=409)
        requested_here.add(thread_id)
        manager.start(again=True)
        return _done(request)

    @app.post("/mentions/{thread_id}/withdraw")
    def withdraw_my_review(request: Request, thread_id: str):
        """Take back a request for your own review that you made from the list of mentions."""
        row = mention_thread(thread_id)
        if row is None or thread_id not in requested_here:
            return PlainTextResponse("There is no review request of yours from here to take back.", status_code=404)
        try:
            with connect_github() as client:
                login = client.query(queries.VIEWER_ID).data["viewer"]["login"]
                owner, _, name = row["repo"].partition("/")
                client.rest(
                    "DELETE", f"/repos/{quote(owner)}/{quote(name)}/pulls/{int(row['number'])}/requested_reviewers",
                    {"reviewers": [login]},
                )
        except GitHubError as error:
            return PlainTextResponse(f"GitHub would not take back the request: {error}", status_code=409)
        requested_here.discard(thread_id)
        manager.start(again=True)
        return _done(request)

    # ------------------------------------------------------------- history

    @app.get("/history", response_class=HTMLResponse)
    def history_list(request: Request):
        """Where your pull requests moved, one day at a time: a page of its own, or for the list's dialog. `day`
        says which, as YYYY-MM-DD, and today without it. `ended` shows only those that ended the day one way: in a
        lane, or merged, closed or dropped. `q` shows only those that match it."""
        try:
            day = date.fromisoformat(request.query_params.get("day") or "")
        except ValueError:
            day = None
        conn = open_db()
        try:
            # Those in Recently finished are on the list too: their entries show them there, as the open ones' do.
            listed = listed_ids(conn) | set(finished.standing(conn, config, store, now()))
        finally:
            conn.close()
        data = build_history(
            config, listed, show_sensitive=wants_sensitive(request), now=clock() if clock else None, day=day,
            ended=request.query_params.get("ended") or None, q=request.query_params.get("q") or "", error=recorder.error,
        )
        partial = request.query_params.get("partial") == "1"
        return templates.TemplateResponse(request, "_history.html" if partial else "history.html", {"history": data})

    @app.get("/history/{pr_id}/github")
    def history_to_github(pr_id: str):
        """Send the browser on to a pull request in History, for a masked one, whose address must not show."""
        url = safe_url(seen_url(config, pr_id))
        if url is None:
            return PlainTextResponse("That pull request is not in History.", status_code=404)
        return RedirectResponse(url, status_code=302)

    # --------------------------------------------------------- Claude usage

    @app.get("/usage", response_class=HTMLResponse)
    def usage_panel(request: Request):
        """What the meter's panel shows: how close you are to each limit, from the newest figures there are."""
        if not usage.on:
            return PlainTextResponse("Turn Claude on in config.toml, for readings or for reviews, to see its usage.", status_code=404)
        return templates.TemplateResponse(request, "_usage.html", {"usage": build_view(usage)})

    @app.post("/usage/check", response_class=HTMLResponse)
    def usage_check(request: Request):
        """Have Claude Code give fresh figures, as the meter is opened, and show them. A check made less than a
        minute ago stands: opening the meter again soon after shows its figures."""
        if not usage.on:
            return PlainTextResponse("Turn Claude on in config.toml, for readings or for reviews, to see its usage.", status_code=404)
        usage.check()
        return templates.TemplateResponse(request, "_usage.html", {"usage": build_view(usage)})

    @app.post("/sensitive")
    async def sensitive(request: Request):
        form = await _form(request)
        response = _done(request)
        if form.get("show") == "1":
            response.set_cookie(SENSITIVE_COOKIE, "1", httponly=True, samesite="strict")
        else:
            response.delete_cookie(SENSITIVE_COOKIE)
        return response

    @app.post("/quit")
    def quit_serving():
        """Stop serving, if this server may be stopped that way. One started by `review-docket serve` may.

        The desktop window asks this of a Review Docket it finds on its port, so that
        its own server can take the port and end when the window does. The window's
        own server says no: closing the window is the way to stop that one.
        """
        if on_quit is None:
            return PlainTextResponse(
                "This Review Docket belongs to the desktop window. Close the window to stop it.", status_code=409
            )
        on_quit()
        return PlainTextResponse("Stopping.", status_code=202)

    @app.post("/sync")
    async def sync(request: Request):
        form = await _form(request)
        manager.start(full=form.get("full") == "1", cause="you")
        return sync_status()

    @app.get("/sync/details", response_class=HTMLResponse)
    def sync_details(request: Request):
        """The panel the top bar's age opens: the last sync, GitHub's rate limit, and the attempts before."""
        conn = open_db()
        try:
            synced = sync_view(conn, manager.snapshot(db.get_meta(conn, "last_sync")))
        finally:
            conn.close()
        return templates.TemplateResponse(request, "_sync.html", {"synced": synced})

    @app.post("/refresh")
    async def refresh(request: Request):
        """Fetch one pull request on your list from GitHub again, at once, and say whether that changed anything.

        The desktop window asks, a moment after its GitHub panel sent GitHub a change to a pull request: a
        review, a merge, a comment. It names the pull request as its page on GitHub does, by repository and
        number, and has its other pages redraw if something changed. One not on your list is not fetched:
        the next sync puts it there, if what you did makes it belong there. One in Recently finished is on it.
        """
        form = await _form(request)
        repo, number = form.get("repo", "")[:300], form.get("number", "")
        if "/" not in repo or not re.fullmatch(r"[0-9]{1,9}", number):
            return PlainTextResponse("Name a pull request by its repository and number.", status_code=400)
        conn = open_db()
        try:
            row = conn.execute(
                "SELECT id, tracked FROM pull_requests WHERE repo = ? COLLATE NOCASE AND number = ?", (repo, int(number)),
            ).fetchone()
            # One in Recently finished is on your list still, and is fetched again to see what people do on it there.
            if row is not None and not row["tracked"] and not in_lane(conn, row["id"]):
                row = None
        finally:
            conn.close()
        if row is None:
            return JSONResponse({"tracked": False}, status_code=404)
        try:
            changed = await run_in_threadpool(manager.refresh, row["id"])
        except Exception as error:  # noqa: BLE001 - said to the window, which leaves it to the next sync
            return PlainTextResponse(f"Could not fetch it from GitHub: {str(error) or error.__class__.__name__}", status_code=502)
        if changed is None:
            return PlainTextResponse("Review Docket is closing: it was not fetched.", status_code=503)
        return JSONResponse({"tracked": True, "id": row["id"], "changed": changed})

    @app.post("/read")
    async def read_all(request: Request):
        """Have Claude read the conversations that have changed, or all of them over again."""
        form = await _form(request)
        if not config.ai.enabled:
            return PlainTextResponse("Turn on [ai] in config.toml to have Claude read conversations.", status_code=409)
        manager.start_read(force=form.get("all") == "1")
        return sync_status()

    @app.post("/pr/{pr_id}/read")
    def read_one(request: Request, pr_id: str):
        if not config.ai.enabled:
            return PlainTextResponse("Turn on [ai] in config.toml to have Claude read conversations.", status_code=409)
        refused = finished_refusal(pr_id, "It has finished, and Claude reads only open pull requests.")
        if refused is not None:
            return refused
        row = pr_identity(pr_id)
        if row is None:
            return PlainTextResponse("That pull request is not tracked.", status_code=404)
        if row["is_sensitive"] and not config.ai.sensitive:
            return PlainTextResponse("Sensitive pull requests are not read ([ai] sensitive is off).", status_code=409)
        manager.start_read(only=pr_id, force=True)
        return sync_status()

    @app.get("/sync/status")
    def sync_status():
        conn = open_db()
        try:
            last_sync = db.get_meta(conn, "last_sync")
            state = manager.snapshot(last_sync)
            # What the page's script needs to keep the top bar's age current as time passes: see synclog.bar.
            state["failed"] = "sync" if synclog.sync_failed(conn) else synclog.failure(None, state)
            state["stale_after"] = stale_after
        finally:
            conn.close()
        if usage.on:
            # How the meter on the list's top bar looks, which the page asks after as it asks after syncs.
            shown = build_view(usage)
            state["usage"] = {"level": shown.level or "ok", "label": shown.label}
        return JSONResponse(state)

    return app


async def _form(request: Request) -> dict[str, str]:
    """Read a URL-encoded form body."""
    body = (await request.body())[:10_000].decode("utf-8", errors="replace")
    return {key: values[-1] for key, values in parse_qs(body).items()}


def _whole(value: str | None) -> int:
    """A whole number a form sent, or 0 for anything else."""
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 16 else 0


async def _form_list(request: Request, key: str) -> list[str]:
    """Every value a URL-encoded form body gives `key`, as a group of checkboxes sends them."""
    body = (await request.body())[:10_000].decode("utf-8", errors="replace")
    return [value for value in parse_qs(body).get(key, []) if value]


def _note_old_interactives(talk: dict, changed: dict) -> None:
    """Say which of the interactives in a conversation are about code that is not as it was when they were made. `changed` has the
    steps that commits newer than the guide changed, each with its items that did."""
    about = changed.get(talk["n"])
    behind = about is not None and (talk["item"] in about["items"] if talk["item"] else True)
    for turn in talk["turns"]:
        if turn["interactive"]:
            # Behind: until the guide is updated, Claude has the old code. Gone: it is about lines the guide no longer has.
            turn["interactive"]["old"] = (
                "gone" if talk["apart"] else "behind" if behind else "changed" if turn["before"] and not talk["item"] and not talk["why"] else ""
            )


def _is_cross_site(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is not None:
        return urlparse(origin).netloc != request.headers.get("host", "")
    return request.headers.get("sec-fetch-site") not in (None, "same-origin", "none")


def _is_same_origin(websocket: WebSocket) -> bool:
    """Say whether a socket is being opened by a page of this app. Browsers always say where they are from."""
    origin = websocket.headers.get("origin")
    return origin is not None and urlparse(origin).netloc == websocket.headers.get("host", "")


# Why a review comment goes on a file and not on the lines it is about: see guide_github.py.
ON_THE_FILE = {
    guide_github.OUTSIDE: "GitHub takes comments only on lines that the pull request's diff shows, and it does not show these.",
    guide_github.CHANGED: "New commits have changed these lines.",
    guide_github.REVIEW: "You began your pending review at another commit, where these lines have other numbers, and GitHub does not say which it goes by.",
    guide_github.AWAY: "This computer does not have the commits it takes to say where these lines are in the diff now.",
}


def _comment_page(kept: dict, repo: str, about: dict, spot: guide_github.Spot, files: guides.Files | None, *, begun: bool) -> dict:
    """Where a review comment would go, for the box it is written in: what that says, a link to the lines where it cannot
    go on them, and a seal, which is another if any of it is."""
    review = "in the pending review you have begun" if begun else "in a new pending review"
    unseen = "Only you can see it until you submit the review on GitHub."
    name, link = PurePosixPath(spot.path or about["path"]).name, None
    if not spot.path:
        says = (f"The pull request does not change {name}, so GitHub takes no comment on it. Drag over the numbers of the lines this can go on, "
                "in any step, and the box goes there.")
    elif spot.line is not None:
        last = about["rows"][-1]
        moved = spot.line != (last[1] if spot.side == "LEFT" else last[2] or spot.line)
        newer = ", as the newest commit numbers them," if moved else ""
        says = f"This goes on {spot.lines} of {name}{newer or ','} {review}. {unseen}"
    else:
        says = f"{ON_THE_FILE[spot.why]} So this goes on {name} as a whole, {review}, with a link to the lines. {unseen}"
        lines = [row[2] for row in about["rows"] if row[2] is not None]
        old = [] if lines else [row[1] for row in about["rows"]]
        path = files.before(about["path"]) if old and files is not None else about["path"]
        link = guides.file_on_github(repo, str(kept["base"] if old else kept["head"]), path, (lines or old)[0], (lines or old)[-1])
    seal = hashlib.sha256(json.dumps([begun, link, *dataclasses.astuple(spot)]).encode()).hexdigest()[:20]
    return {"can": bool(spot.path), "says": says, "link": link, "seal": seal}


def _guide_update(kept: dict, now: datetime) -> dict | None:
    """How a guide was last brought up to date with new commits, for the foot of its overview and the top of it."""
    update = kept.get("update")
    if not isinstance(update, dict):
        return None
    return {
        "ago": short_age(str(update.get("at") or ""), now), "how": "" if update.get("free") else f"{update.get('model')} at {update.get('effort')} effort",
        "cost": update.get("cost"), "commits": update.get("commits") or 0,
    }


def _guide_costs(sessions: SessionManager, models: tuple[str, ...]) -> dict[str, str]:
    """What earlier guides came to, in words, by the model and effort they were made with, for those there are any of."""
    said = {}
    for model in models:
        for effort in EFFORTS:
            costs = sessions.guide_costs(model, effort)
            if len(costs) == 1:
                said[f"{model} {effort}"] = f"Your last guide with these cost ${costs[0]:.2f}."
            elif costs:
                least, most = f"${min(costs):.2f}", f"${max(costs):.2f}"
                said[f"{model} {effort}"] = f"Your last {len(costs)} guides with these cost {least if least == most else f'{least} to {most}'} each."
    return said


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _folder(cwd: str | None) -> str | None:
    """A folder as you would write it: under your home folder, from ~."""
    if not cwd:
        return None
    home = str(Path.home())
    return "~" + cwd[len(home):] if cwd == home or cwd.startswith(home + "/") else cwd


def _done(request: Request) -> Response:
    """Answer a form post: nothing for the page's own script, a redirect back for a plain form."""
    if request.headers.get("x-requested-with") == "fetch":
        return Response(status_code=204)
    referer = urlparse(request.headers.get("referer", ""))
    back = referer.path if referer.path.startswith("/") and not referer.path.startswith("//") else "/"
    if referer.query:
        back += "?" + referer.query
    return RedirectResponse(back, status_code=303)
