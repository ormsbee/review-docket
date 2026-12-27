"""Check a pull request out for review, without touching any clone the user works in.

The app keeps its own bare clone of each repository under the data directory and
gives every pull request its own working tree made from it. The clone is partial
(file contents arrive when first needed) and fetches only the branches a review
uses, so even a very large repository is quick to set up.

A working tree that someone has changed is never overwritten: it is left where it
is, and the caller is told so.

A repository can be given a folder of its own for its working trees, such as one
inside a clone of yours that a development environment mounts, so that the
environment can run the pull request's code. The working tree is still made from
the app's own clone, and the clone it sits inside is not touched. git lets a
branch be checked out in one working tree at a time, so a pull request already
checked out elsewhere, from before the folder was set, stays where it is.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

REPO_NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
BRANCH_NAME = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./+-]*")
FETCH_TIMEOUT = 900
QUICK_TIMEOUT = 120


class CheckoutError(Exception):
    """The pull request could not be checked out."""


@dataclass(frozen=True)
class Checkout:
    path: Path
    head_sha: str
    note: str = ""        # set when the working tree was left as it was found


def prepare(
    *,
    repos_dir: Path,
    checkouts_dir: Path,
    clone_url: str,
    repo: str,
    number: int,
    base_ref: str,
    checkout_dir: Path | None = None,
) -> Checkout:
    """Make sure pull request `number` of `repo` is checked out, at its newest commit if that is safe.

    It goes in `checkouts_dir`/<owner>/<name>/pr-<number>, or in `checkout_dir`/pr-<number>
    when the repository has a folder of its own.
    """
    if not REPO_NAME.fullmatch(repo) or ".." in repo:
        raise CheckoutError(f"{repo!r} is not a repository name this app will check out.")
    if not BRANCH_NAME.fullmatch(base_ref or "") or ".." in base_ref:
        raise CheckoutError(f"The pull request targets a branch with an unusual name ({base_ref!r}).")
    owner, name = repo.split("/")
    clone = repos_dir / owner / f"{name}.git"
    tree = (checkout_dir or checkouts_dir / owner / name) / f"pr-{number}"
    branch = f"pr-{number}"
    remote_head = f"refs/remotes/origin/pr/{number}"

    if not (clone / "HEAD").is_file():
        _create_clone(clone, clone_url.format(repo=repo))

    # Where this app last put the working tree. If it is somewhere else now, someone has
    # committed in it, and it is not ours to move.
    placed_ref = f"refs/review-docket/placed/{number}"
    _git(
        clone,
        "fetch", "--no-tags", "--filter=blob:none", "origin",
        f"+refs/heads/{base_ref}:refs/remotes/origin/{base_ref}",
        f"+refs/pull/{number}/head:{remote_head}",
        timeout=FETCH_TIMEOUT,
    )
    newest = _rev(clone, remote_head)
    if newest is None:
        raise CheckoutError(f"GitHub has no commits for {repo}#{number}.")

    _git(clone, "worktree", "prune")
    elsewhere = None if (tree / ".git").exists() else _checked_out_at(clone, branch)
    moved = ""
    if elsewhere is not None:
        moved = (
            f"The pull request was already checked out at {elsewhere}, so that checkout is used,"
            f" not a new one in {tree.parent}. A new one is made there once that folder is gone."
        )
        tree = elsewhere
    if not (tree / ".git").exists():
        if tree.exists() and any(tree.iterdir()):
            raise CheckoutError(f"{tree} exists but is not a checkout this app made. Move it aside and try again.")
        tree.parent.mkdir(parents=True, exist_ok=True)
        _git(clone, "worktree", "add", "--force", "-B", branch, str(tree), remote_head, timeout=FETCH_TIMEOUT)
        _git(clone, "update-ref", placed_ref, newest)
        return Checkout(tree, newest)

    current = _rev(tree, "HEAD")
    if current == newest:
        return Checkout(tree, newest, moved)
    if _git(tree, "status", "--porcelain", "--untracked-files=no").strip():
        left = "The checkout has uncommitted changes, so it was left at the commit it was on."
        return Checkout(tree, current or "", _joined(moved, left))
    if current != _rev(clone, placed_ref):
        return Checkout(tree, current or "", _joined(moved, "The checkout has commits of its own, so it was left where it was."))
    _git(tree, "reset", "--hard", newest, timeout=FETCH_TIMEOUT)
    _git(clone, "update-ref", placed_ref, newest)
    return Checkout(tree, newest, moved)


def commit_of(tree: Path) -> str | None:
    """The commit a checkout is at. None if there is no checkout there any more."""
    return _rev(tree, "HEAD") if tree.is_dir() else None


def has_commit(tree: Path, commit: str) -> bool:
    """Whether a checkout, or the clone behind one, has a commit."""
    return tree.is_dir() and _rev(tree, commit) is not None


def as_on_github(tree: Path, number: int) -> bool:
    """Whether a working tree holds its pull request as GitHub had it when last fetched, with nothing changed in it."""
    return (
        _rev(tree, "HEAD") == _rev(tree, f"refs/remotes/origin/pr/{number}")
        and not _git(tree, "status", "--porcelain", "--untracked-files=no").strip()
    )


def set_apart(tree: Path, number: int, path: Path, *, commit: str = "") -> Checkout:
    """Make another working tree beside `tree`, at `path`, of the pull request as GitHub has it: for when `tree` has work in it.

    With `commit`, it is of that commit. One this made before is taken there. Nobody works in these: Claude reads them.
    """
    newest = commit or f"refs/remotes/origin/pr/{number}"
    if (path / ".git").exists():
        _git(path, "checkout", "--force", "--detach", newest, timeout=FETCH_TIMEOUT)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        _git(tree, "worktree", "add", "--force", "--detach", str(path), newest, timeout=FETCH_TIMEOUT)
    return Checkout(path, _rev(path, "HEAD") or "")


def is_at(tree: Path, commit: str) -> bool:
    """Whether a working tree is at a commit, with nothing changed in it."""
    return _rev(tree, "HEAD") == commit and not _git(tree, "status", "--porcelain", "--untracked-files=no").strip()


def look(tree: Path, number: int, base_ref: str) -> tuple[str, str]:
    """Get a pull request's newest commits from GitHub, and nothing more. Says which commit it is at now, and where it left
    the branch it targets.

    They go under names of this app's own. No working tree moves, and neither does what git calls the pull request in
    one, since a review may be at work there. `tree` is any clone or checkout this app made.
    """
    if not BRANCH_NAME.fullmatch(base_ref or "") or ".." in base_ref:
        raise CheckoutError(f"The pull request targets a branch with an unusual name ({base_ref!r}).")
    head, base = (f"refs/review-docket/newest/{number}/{part}" for part in ("head", "base"))
    _git(
        tree, "fetch", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "origin",
        f"+refs/pull/{int(number)}/head:{head}", f"+refs/heads/{base_ref}:{base}", timeout=FETCH_TIMEOUT,
    )
    return _rev(tree, head) or "", _git(tree, "merge-base", base, head).strip()


def fetch_commit(tree: Path, commit: str) -> None:
    """Get one commit from GitHub, if this clone does not have it: one a force push took out of a pull request, perhaps."""
    if not has_commit(tree, commit):
        _git(tree, "fetch", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "origin", commit, timeout=FETCH_TIMEOUT)


def hold(tree: Path, number: int, commit: str) -> None:
    """Keep the commit a guide to a pull request was made at, and those before it, for as long as this clone is there. After a
    force push nothing else might, and git clears out what nothing needs."""
    _git(tree, "update-ref", f"refs/review-docket/guide/{int(number)}", commit)


# .......................................... a repository to look things up in


def clone_of(repos_dir: Path, clone_url: str, repo: str) -> Path:
    """The app's own clone of a repository, made if there is none, with nothing fetched yet."""
    if not REPO_NAME.fullmatch(repo) or ".." in repo:
        raise CheckoutError(f"{repo!r} is not a repository name this app will check out.")
    clone = repos_dir / f"{repo}.git"
    if not (clone / "HEAD").is_file():
        _create_clone(clone, clone_url.format(repo=repo))
    return clone


def fetch_branch(clone: Path, branch: str) -> str:
    """Get the newest commit of a branch, and say which it is."""
    if not BRANCH_NAME.fullmatch(branch) or ".." in branch:
        raise CheckoutError(f"The repository has a branch with an unusual name ({branch!r}).")
    _git(clone, "fetch", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
         timeout=FETCH_TIMEOUT)
    commit = _rev(clone, f"refs/remotes/origin/{branch}")
    if commit is None:
        raise CheckoutError(f"GitHub has no commits on {branch}.")
    return commit


def fetch_tag(clone: Path, names: tuple[str, ...]) -> str | None:
    """Get the commit of the first of these tags that the repository has, and say which commit it is. None if it has none."""
    return _fetch_first(clone, [f"refs/tags/{name}" for name in names if BRANCH_NAME.fullmatch(name.replace("@", "")) and ".." not in name])


def fetch_any(clone: Path, ref: str) -> str | None:
    """Get a commit by its whole hash, or what a branch or a tag is at. None if the repository has no such thing."""
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        try:
            fetch_commit(clone, ref)
        except CheckoutError:
            return None
        return _rev(clone, ref)
    if not BRANCH_NAME.fullmatch(ref) or ".." in ref:
        return None
    return _fetch_first(clone, [f"refs/tags/{ref}", f"refs/heads/{ref}"])


def _fetch_first(clone: Path, refs: list[str]) -> str | None:
    listed = {line.partition("\t")[2] for line in _git(clone, "ls-remote", "origin", *refs).splitlines()} if refs else ()
    ref = next((ref for ref in refs if ref in listed), None)
    if ref is None:
        return None
    ours = "refs/review-docket/outside/" + ref.removeprefix("refs/")
    _git(clone, "fetch", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "origin", f"+{ref}:{ours}", timeout=FETCH_TIMEOUT)
    return _rev(clone, ours)


def to_read(clone: Path, commit: str, path: Path) -> None:
    """Write a commit's files out at `path`, for Claude to read and nobody to work on.

    A link in the repository is written as a plain file that says where it leads. So none can lead out of the folder.
    """
    shutil.rmtree(path, ignore_errors=True)
    _git(clone, "worktree", "prune")
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(clone, "-c", "core.symlinks=false", "worktree", "add", "--force", "--detach", str(path), commit, timeout=FETCH_TIMEOUT)


def _checked_out_at(clone: Path, branch: str) -> Path | None:
    """The working tree of `clone` that has `branch` checked out, if one does and it is still there."""
    listed = _git(clone, "worktree", "list", "--porcelain")
    for block in listed.split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if fields.get("branch") == f"refs/heads/{branch}" and fields.get("worktree"):
            tree = Path(fields["worktree"])
            return tree if (tree / ".git").exists() else None
    return None


def _joined(*notes: str) -> str:
    return " ".join(note for note in notes if note)


def _create_clone(clone: Path, url: str) -> None:
    clone.mkdir(parents=True, exist_ok=True)
    try:
        _git(clone, "init", "--bare", "--quiet")
        _git(clone, "remote", "add", "origin", url)
        # A partial clone: commits and trees now, file contents when something reads them.
        _git(clone, "config", "remote.origin.promisor", "true")
        _git(clone, "config", "remote.origin.partialclonefilter", "blob:none")
        if url.startswith("https://github.com/") and shutil.which("gh"):
            # The app already talks to GitHub with the GitHub CLI's login; let git use it too,
            # for this clone only, so that private repositories work without more setup.
            _git(clone, "config", "--add", "credential.https://github.com.helper", "!gh auth git-credential")
    except CheckoutError:
        shutil.rmtree(clone, ignore_errors=True)
        raise


def _rev(directory: Path, ref: str) -> str | None:
    done = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        capture_output=True, text=True, timeout=QUICK_TIMEOUT, env=_env(),
    )
    return done.stdout.strip() or None if done.returncode == 0 else None


def _git(directory: Path, *args: str, timeout: int = QUICK_TIMEOUT) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(directory), *args], capture_output=True, text=True, timeout=timeout, env=_env()
        )
    except FileNotFoundError as error:
        raise CheckoutError("git is not installed where this app can find it.") from error
    except subprocess.TimeoutExpired as error:
        raise CheckoutError(f"`git {args[0]}` took longer than {timeout} seconds and was stopped.") from error
    if done.returncode != 0:
        said = " ".join((done.stderr or done.stdout).split())[-400:]
        raise CheckoutError(f"`git {args[0]}` failed: {said or 'no explanation given'}")
    return done.stdout


def ask_git(directory: Path, *args: str, timeout: int = FETCH_TIMEOUT) -> str:
    """What git says about a working tree this app made, for a caller that only reads (see guide.py).

    Decoded here, not by subprocess, which would also take a carriage return inside a line for the end of one and so
    throw out every line number after it. A file that is not UTF-8 is read as far as it can be. Long, because the clone
    fetches the contents of old versions when something first reads them.
    """
    try:
        done = subprocess.run(["git", "-C", str(directory), *args], capture_output=True, timeout=timeout, env=_env())
    except FileNotFoundError as error:
        raise CheckoutError("git is not installed where this app can find it.") from error
    except subprocess.TimeoutExpired as error:
        raise CheckoutError(f"`git {args[0]}` took longer than {timeout} seconds and was stopped.") from error
    if done.returncode != 0:
        said = " ".join(done.stderr.decode("utf-8", errors="replace").split())[-400:]
        raise CheckoutError(f"`git {args[0]}` failed: {said or 'no explanation given'}")
    return done.stdout.decode("utf-8", errors="replace")


def _env() -> dict[str, str]:
    """Never let git stop to ask a question: there is nobody at this terminal to answer."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return env
