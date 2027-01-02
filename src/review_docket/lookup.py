"""The pull request that the list's search box names, when it is not on your list: what GitHub says of it, to watch it.

Paste a pull request's link in the box, and if it is on your list, its row is found. If it is not, the page's script
has the server ask GitHub about it, and what came of that is drawn where the rows would be (_offer.html): its title,
with a button to watch it, or why it cannot be watched. A short name, as owner/repo#12, says less: it may be an issue,
and the digits of its number are typed one at a time. So that one is looked up only when you ask.

An answer is kept for a few minutes, in memory alone, so that redrawing the list asks for nothing again.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import queries
from .config import Config
from .github import GitHubClient, GitHubError
from .refs import Named, named
from .state import StateStore
from .views import HIDDEN_REF, HIDDEN_TITLE, Board, long_age, safe_url

KEPT_FOR = timedelta(minutes=5)
MOST_KEPT = 50


def from_form(form: dict[str, str]) -> Named | None:
    """The pull request that a form of the offer's names by its repository and number."""
    return named(f"{form.get('repo', '')}#{form.get('number', '')}")


# ------------------------------------------------------------ asking GitHub


@dataclass(frozen=True)
class Answer:
    """What GitHub said of one: a pull request ('pr'), an issue ('issue'), nothing you can read ('nothing'), or that it
    could not be asked ('failed')."""

    kind: str
    at: datetime
    id: str = ""
    repo: str = ""                  # as GitHub has it now: a repository that was renamed answers to its old name too
    number: int = 0
    title: str = ""
    author: str | None = None
    url: str | None = None
    state: str = ""                 # OPEN, CLOSED or MERGED
    is_draft: bool = False
    is_private: bool = False
    ended_at: str | None = None
    message: str = ""               # why it could not be asked

    @property
    def key(self) -> str:
        return f"{self.repo}#{self.number}".lower()


def ask(client: GitHubClient, asked: Named, at: datetime) -> Answer:
    """Ask GitHub what `asked` is. Nothing is changed there."""
    owner, _, name = asked.repo.partition("/")
    try:
        result = client.query(queries.NAMED, {"owner": owner, "name": name, "number": asked.number})
    except GitHubError as error:
        return Answer("failed", at, message=str(error))
    node = (result.data.get("repository") or {}).get("issueOrPullRequest")
    if not node:
        # What is not there, and what your token may not see, GitHub calls NOT_FOUND. Anything else it says why.
        why = [error.get("message", "?") for error in result.errors if error.get("type") != "NOT_FOUND"]
        return Answer("failed", at, message="; ".join(why)) if why else Answer("nothing", at)
    is_pull = node.get("__typename") == "PullRequest"
    return Answer(
        "pr" if is_pull else "issue",
        at,
        id=node["id"],
        repo=node["repository"]["nameWithOwner"],
        number=node["number"],
        title=node["title"],
        author=(node.get("author") or {}).get("login"),
        url=safe_url(node.get("url")),
        state=node.get("prState") or node.get("issueState") or "",
        is_draft=bool(node.get("isDraft")),
        is_private=bool(node["repository"]["isPrivate"]),
        ended_at=node.get("mergedAt") or node.get("closedAt"),
    )


class Lookups:
    """The answers of the last few minutes, by what was asked."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._answers: dict[str, Answer] = {}

    def keep(self, asked: Named, answer: Answer) -> None:
        with self._lock:
            self._answers.pop(asked.key, None)           # so that the one asked last is the last of them
            self._answers[asked.key] = answer
            while len(self._answers) > MOST_KEPT:
                del self._answers[next(iter(self._answers))]

    def get(self, asked: Named, now: datetime) -> Answer | None:
        with self._lock:
            answer = self._answers.get(asked.key)
        return answer if answer is not None and now - answer.at < KEPT_FOR else None


def refusal(answer: Answer, config: Config, now: datetime) -> str:
    """Why what GitHub answered with cannot be watched, or nothing if it can: an open pull request that a sync would keep."""
    if answer.kind == "issue":
        return "It is an issue. Only pull requests can be watched."
    if answer.state != "OPEN":
        how = "merged" if answer.state == "MERGED" else "closed without being merged"
        return f"It was {how} {long_age(answer.ended_at, now)} ago. Only an open pull request can be watched."
    if config.track.is_excluded(answer.repo):
        return "Your configuration leaves its repository out of your list: exclude_repos, under [track]."
    if not config.sensitive.track and is_sensitive(answer, config):
        return "It is sensitive, and your configuration keeps those off this machine: track, under [sensitive]."
    return ""


def is_sensitive(answer: Answer, config: Config) -> bool:
    return config.sensitive.is_sensitive(answer.repo, answer.is_private)


# --------------------------------------------------------------- the offer


@dataclass(frozen=True)
class Offer:
    """What the list shows in place of its rows for one that the search box names and that is not on it.

    `stage` is how far it has got: 'short', a name to look up if you ask; 'finding', a link, which the page's script has
    the server look up unasked; 'found', with a button to watch it; 'watching', until a sync brings it onto the list;
    'refused', for an issue or one that cannot be watched, with its link to GitHub and nothing else; 'nothing', where
    GitHub shows you none; and 'failed', to try again.
    """

    stage: str
    asked: Named
    url: str
    id: str = ""
    ref: str = ""
    title: str = ""
    hidden: bool = False
    author: str | None = None
    icon: str = ""                  # what it is and how it stands: pr-open, pr-draft, pr-merged, pr-closed, issue-open…
    note: str = ""


def build_offer(board: Board, answer: Answer | None, config: Config, store: StateStore, *, syncing: bool, now: datetime) -> Offer | None:
    """The offer for what the search box names, or None when it names nothing, or something the list has to show for it."""
    asked = board.named
    if asked is None or board.named_id or board.shown or board.finished_shown:
        return None
    if answer is None:
        if asked.kind == "issue":
            return Offer("refused", asked, asked.url, icon="issue-open", title=f"{asked.ref} is an issue",
                         note="Only pull requests can be watched.")
        if asked.kind == "pull":
            return Offer("finding", asked, asked.url, title=asked.ref, note="Looking it up on GitHub…")
        return Offer("short", asked, asked.url, title=f"{asked.ref} is not on your list", note="Look it up on GitHub to see what it is.")
    if answer.kind == "failed":
        return Offer("failed", asked, asked.url, title=asked.ref, note=f"GitHub could not be asked about it. {answer.message}")
    if answer.kind == "nothing":
        return Offer("nothing", asked, asked.url, title=f"Nothing to watch at {asked.ref}",
                     note="GitHub has no pull request there that you can read. Check the address, and that your token can see the repository.")

    hidden = is_sensitive(answer, config) and not board.show_sensitive
    why_not = refusal(answer, config, now)
    if why_not:
        stage, note = "refused", why_not
    elif store.get(answer.repo, answer.number, sensitive=is_sensitive(answer, config)).followed:
        stage = "watching"
        note = f"Watching it. It joins your list {'once the sync under way is done' if syncing else 'with the next sync'}."
    else:
        stage, note = "found", "It is not on your list. Watch it to keep it here while it is open. GitHub is not told."
    state = "draft" if answer.state == "OPEN" and answer.is_draft else answer.state.lower()
    return Offer(
        stage, asked,
        url=asked.url if hidden else answer.url or asked.url,
        id=answer.id,
        ref=HIDDEN_REF if hidden else f"{answer.repo}#{answer.number}",
        title=(HIDDEN_TITLE if answer.kind == "pr" else "Sensitive issue, masked") if hidden else answer.title,
        hidden=hidden,
        author=answer.author,
        icon=f"{answer.kind}-{state}",
        note=note,
    )
