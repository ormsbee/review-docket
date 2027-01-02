"""How much there is to read in a pull request, as a stand-in for how long a review of it would take.

A row marks the two ends: one that is quick to review, which need not wait its turn, and a large one, to put off or
to have a guide made for. The ones between have no mark, since there is nothing to do differently about them.

GitHub's own count of changed lines is a poor measure of that. More than half the changed lines of the pull requests
this was tried on were tests, which go faster than the code they are about, and one of the largest did little but
delete. So each file's lines are counted by what they ask of a reader. The weights are a judgment, not a measurement:
each file's own counts are what the cache keeps, so a change to them here takes effect without a sync. Where the two
ends are is yours to set: `quick_under` and `large_from` under [status].
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from .config import StatusConfig

OF_A_TEST = 0.5            # what a line of a test counts for, next to a line of code or docs
OF_A_REMOVAL = 0.25        # and a line taken out, next to one put in

# Files no one reads: lock files and pinned requirements, translations, snapshots, minified and vendored code, and the
# API description openedx-platform generates.
GENERATED = re.compile(
    r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|[^/]*-openapi\.ya?ml)$"
    r"|(^|/)requirements/([^/]+/)*[^/]+\.txt$"
    r"|\.(lock|po|pot|mo|snap|map|svg|min\.js|min\.css)$"
    r"|(^|/)(node_modules|vendor|dist|__snapshots__)/",
    re.IGNORECASE,
)
TEST = re.compile(
    r"(^|/)(tests?|__tests__|test_data|fixtures)/"
    r"|(^|/)(test_[^/]*|tests|conftest|[^/]*_test|[^/]*\.(test|spec))\.\w+$",
    re.IGNORECASE,
)

File = tuple[str, int, int]        # its path, and how many lines of it were added and removed


@dataclass(frozen=True)
class Size:
    """A pull request at either end: what its row's mark is, and says."""

    kind: str       # 'quick' or 'large'
    label: str      # "Large: about 1,100 lines to read"
    counts: str     # "+1,365 −481 in 31 files", as GitHub counts them


def lines_to_read(additions: int, deletions: int, files: Iterable[File]) -> float:
    """The lines of a pull request, each counted for what it asks of a reader. `additions` and `deletions` are
    GitHub's totals. What they have beyond `files` counts as code: GitHub lists a pull request's first 100 files, and
    the cache has none of one that has not been fetched since it began to keep them."""
    total = 0.0
    for path, added, removed in files:
        additions -= added
        deletions -= removed
        if GENERATED.search(path):
            continue
        total += (added + removed * OF_A_REMOVAL) * (OF_A_TEST if TEST.search(path) else 1)
    return total + max(0, additions) + max(0, deletions) * OF_A_REMOVAL


def size_of(
    additions: int | None, deletions: int | None, changed_files: int | None, files: Iterable[File],
    *, quick_under: int = StatusConfig.quick_under, large_from: int = StatusConfig.large_from,
) -> Size | None:
    """The mark for a pull request, or None for one that is neither quick nor large, or that GitHub gave no counts of."""
    if additions is None or deletions is None:
        return None
    lines = lines_to_read(additions, deletions, files)
    if lines < quick_under:
        kind, about = "quick", _about(lines, most=quick_under)
    elif lines >= large_from:
        kind, about = "large", _about(lines, least=large_from)
    else:
        return None
    count = changed_files or 0
    return Size(kind, f"{kind.capitalize()}: {about} to read", f"+{additions:,} −{deletions:,} in {count:,} file{'' if count == 1 else 's'}")


def _about(lines: float, *, least: int = 0, most: int | None = None) -> str:
    """A number of lines, as roughly as it is known: "about 1,100 lines", "about 20 lines", "3 lines". Rounding does not
    take it past `least` or `most`, the end it was marked by, which can be any number."""
    if lines < 1:
        return "next to nothing"
    if lines < 10:
        exact = round(lines)
        return f"{exact} line{'' if exact == 1 else 's'}"
    step = 5 if lines < 100 else 10 if lines < 1000 else 100
    rough = max(least, round(lines / step) * step)
    return f"about {rough if most is None else min(most, rough):,} lines"


def files_by_pr(conn: sqlite3.Connection) -> dict[str, list[File]]:
    """The files that each open pull request on your list changes."""
    found: dict[str, list[File]] = {}
    for row in conn.execute(
        "SELECT pr_files.* FROM pr_files JOIN pull_requests ON pull_requests.id = pr_files.pr_id "
        "WHERE pull_requests.tracked = 1 AND pull_requests.state = 'OPEN'"
    ):
        found.setdefault(row["pr_id"], []).append((row["path"], row["additions"], row["deletions"]))
    return found
