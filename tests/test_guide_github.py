"""Where GitHub has the lines a guide shows: for the links to them, and for a review comment on them."""

import pytest

from review_docket import guide
from review_docket.guide_github import AWAY, CHANGED, OUTSIDE, REVIEW, UNCHANGED, Places, Spot, agreed, find
from review_docket.guide_since import compare

from .guide_case import BIGGER, CACHE, LOOKUP, LOOKUP_AFTER, as_written, git, make_tree, push, rebase, talk, write_guide

REPO, NUMBER = "acme/widgets", 7


@pytest.fixture
def tree(tmp_path):
    return make_tree(tmp_path / "tree")


def ends(tree):
    head = git(tree, "rev-parse", "HEAD")
    return git(tree, "merge-base", "origin/main", head), head


def lines(tree, path, start, end, side="new"):
    """Some lines as a guide shows them, and the clone's files at that commit."""
    base, head = ends(tree)
    checker = guide.Checker(tree, guide.change_between(tree, base, head))
    place = {"path": path, "side": side, "start": start, "end": end}
    return checker.rows(place, checker.file(path, side)), guide.Files(tree, base, head)


def spot(tree, path, shown):
    """Where a comment on them goes with the pull request as it is now."""
    rows, files = shown
    base, head = ends(tree)
    return find(files, path, rows, base=base, head=head)


def test_lines_of_the_diff_take_a_comment_and_so_do_the_ones_around_a_change(tree):
    assert spot(tree, "libraries/cache.py", lines(tree, "libraries/cache.py", 11, 12)) == Spot("libraries/cache.py", 12, "RIGHT", 11, "RIGHT")
    assert spot(tree, "libraries/cache.py", lines(tree, "libraries/cache.py", 5, 5)) == Spot("libraries/cache.py", 5)
    # Line 9 is not changed. It is one of the three GitHub shows after a line that is.
    shown = spot(tree, "libraries/lookup.py", lines(tree, "libraries/lookup.py", 7, 9))
    assert shown == Spot("libraries/lookup.py", 9, "RIGHT", 7, "RIGHT") and shown.lines == "lines 7 to 9"


def test_lines_the_diff_does_not_show_send_a_comment_to_the_file_and_a_file_it_does_not_have_takes_none(tree):
    assert spot(tree, "libraries/lookup.py", lines(tree, "libraries/lookup.py", 14, 15)) == Spot("libraries/lookup.py", why=OUTSIDE)
    # Some that it shows and some that it does not are no range that GitHub would take.
    assert spot(tree, "libraries/lookup.py", lines(tree, "libraries/lookup.py", 9, 14)) == Spot("libraries/lookup.py", why=OUTSIDE)
    assert spot(tree, "libraries/errors.py", lines(tree, "libraries/errors.py", 1, 2)) == Spot("", why=UNCHANGED)


def test_a_range_is_in_one_part_of_the_diff_and_says_which_side_each_end_is_on(tree):
    long = "\n".join(f"line {n}" for n in range(1, 41)) + "\n"
    rebase(tree, {"long.txt": long})
    push(tree, {"long.txt": long.replace("line 5\n", "five\n").replace("line 30\n", "thirty\n")})
    rows, files = lines(tree, "long.txt", 4, 6)
    assert [row[0] for row in rows] == [" ", "-", "+", " "]
    base, head = ends(tree)
    assert find(files, "long.txt", rows, base=base, head=head) == Spot("long.txt", 6, "RIGHT", 4, "RIGHT")
    # What was removed is by its old number, and a range can begin there and end on a new line.
    removed = find(files, "long.txt", rows[1:2], base=base, head=head)
    assert removed == Spot("long.txt", 5, "LEFT") and removed.lines == "removed line 5"
    both = find(files, "long.txt", rows[1:3], base=base, head=head)
    assert both == Spot("long.txt", 5, "RIGHT", 5, "LEFT") and both.lines == "removed line 5 to line 5"
    assert both.on_github(REPO, NUMBER).endswith("L5-R5")
    # Both ends are in the diff here, but not in one part of it.
    assert spot(tree, "long.txt", lines(tree, "long.txt", 5, 30)).why == OUTSIDE


def test_after_new_commits_a_comment_goes_on_the_same_code_by_its_new_numbers(tree):
    shown = lines(tree, "libraries/cache.py", 11, 12)
    push(tree, {"libraries/cache.py": CACHE.replace("MOST = 500", "# How many to keep.\nMOST = 500")})
    assert spot(tree, "libraries/cache.py", shown) == Spot("libraries/cache.py", 13, "RIGHT", 12, "RIGHT")


@pytest.mark.parametrize("now", [
    CACHE.replace("_seen.move_to_end(key)", "_seen.move_to_end(key, last=True)"),               # one of the lines
    CACHE.replace("            _seen.move_to_end", "            log(key)\n            _seen.move_to_end"),       # a new one between them
    CACHE.replace("        if key in _seen:\n            _seen.move_to_end(key)\n        else:\n", "        if key not in _seen:\n"),
])
def test_lines_that_new_commits_changed_take_no_comment_themselves(tree, now):
    assert now != CACHE
    shown = lines(tree, "libraries/cache.py", 11, 12)
    push(tree, {"libraries/cache.py": now})
    assert spot(tree, "libraries/cache.py", shown) == Spot("libraries/cache.py", why=CHANGED)


def test_a_file_that_was_renamed_or_is_no_longer_changed(tree):
    shown, other = lines(tree, "libraries/cache.py", 11, 12), lines(tree, "libraries/lookup.py", 7, 9)
    push(tree, {"libraries/lookup.py": LOOKUP}, renamed={"libraries/cache.py": "libraries/memory.py"})
    assert spot(tree, "libraries/cache.py", shown) == Spot("libraries/memory.py", 12, "RIGHT", 11, "RIGHT")
    assert spot(tree, "libraries/lookup.py", other).path == ""


def test_a_force_push_is_compared_in_the_same_way(tree):
    shown = lines(tree, "libraries/lookup.py", 7, 9)
    rebase(tree, {"libraries/errors.py": "class LibraryNotFound(KeyError):\n    pass\n"})
    assert spot(tree, "libraries/lookup.py", shown) == Spot("libraries/lookup.py", 9, "RIGHT", 7, "RIGHT")


def test_two_commits_have_to_agree_on_the_lines():
    here, there = Spot("a.py", 12), Spot("a.py", 14)
    assert agreed([here]) == agreed([here, here]) == here
    assert agreed([here, there]) == Spot("a.py", why=REVIEW)
    assert agreed([here, Spot("a.py", why=CHANGED)]) == Spot("a.py", why=REVIEW)
    assert agreed([Spot("a.py", why=OUTSIDE), there]) == Spot("a.py", why=OUTSIDE)
    assert AWAY != REVIEW


# --------------------------------------------------------------- the links


@pytest.fixture
def kept(tree, tmp_path):
    working = guide.Working(tmp_path / "work")
    change = working.prepare(tree, "main", talk())
    outline, steps = as_written(tree)
    steps[1]["places"].append({"path": "libraries/lookup.py", "side": "new", "start": 14, "end": 16, "note": "As before."})
    write_guide(working.written, outline, steps)
    return guide.keep(tmp_path / "kept", {"session": "s"}, change, working.read(tree))


def links(kept, tree, since=None):
    base, head = kept["base"], kept["head"]
    to = Places(kept, REPO, NUMBER, guide.Files(tree, base, head) if tree else None, since)
    return [to(place) for step in kept["steps"] for place in step["places"]]


def test_a_link_goes_to_the_lines_the_diff_shows_or_to_the_file(kept, tree):
    lookup, rest, cache, errors = links(kept, tree)
    assert lookup["href"].endswith("R3-R9") and lookup["says"] == "Show lines 3 to 9 on GitHub" and lookup["on_pr"]
    assert rest["href"] == guide.changed_on_github(REPO, NUMBER, "libraries/lookup.py") and "not in the part of it that GitHub shows" in rest["says"]
    assert cache["href"].endswith("R9-R17")
    # GitHub's list of changed files does not have this one, so the link is to the file, at the guide's commit.
    assert errors["href"] == f"https://github.com/{REPO}/blob/{kept['head']}/libraries/errors.py#L1-L2" and not errors["on_pr"]


def test_without_a_clone_the_links_are_as_good_as_the_guide_knows(kept):
    lookup, rest, cache, errors = links(kept, None)
    assert lookup["href"].endswith("R3-R9") and rest["href"].endswith("R14-R16") and cache["on_pr"] and not errors["on_pr"]


def test_a_place_only_part_of_which_the_diff_shows_has_that_part_selected(kept, tree):
    place = {"path": "libraries/lookup.py", "side": "new", "start": 8, "end": 16}
    link = Places(kept, REPO, NUMBER, guide.Files(tree, kept["base"], kept["head"]))(place)
    assert link["href"].endswith("R8-R10") and link["says"] == "Show lines 8 to 10 on GitHub"


def test_after_new_commits_the_links_go_by_the_numbers_lines_have_now(kept, tree):
    push(tree, {"libraries/cache.py": "# New.\n" + CACHE, "libraries/lookup.py": LOOKUP_AFTER.replace("@remembered\n", "@remembered  # once\n")})
    since = compare(tree, kept, guide.change_between(tree, *ends(tree)))
    lookup, _, cache, _ = links(kept, tree, since)
    assert cache["href"].endswith("R10-R18")
    assert lookup["href"] == guide.changed_on_github(REPO, NUMBER, "libraries/lookup.py") and "New commits have changed these lines" in lookup["says"]


def test_the_newest_commit_may_leave_every_shown_line_where_it_was(kept, tree):
    push(tree, BIGGER)
    since = compare(tree, kept, guide.change_between(tree, *ends(tree)))
    assert [link["href"][-6:] for link in links(kept, tree, since)][2] == "R9-R17"
