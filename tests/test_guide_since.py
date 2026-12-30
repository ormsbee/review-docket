"""What new commits do to a guide, and a guide brought up to date with them."""

import json

import pytest

from review_docket import guide, guide_since
from review_docket.checkout import CheckoutError

from .guide_case import (
    BIGGER,
    CACHE,
    LOOKUP,
    LOOKUP_AFTER,
    TESTS,
    as_written,
    git,
    make_tree,
    push,
    rebase,
    talk,
    updated,
    write_guide,
)

SESSION = "00000000-0000-4000-8000-000000000001"
ABOUT = {"at": "2030-01-02T12:00:00Z", "model": "claude-opus-5-6", "effort": "high", "asked_for": ["opus", "high"], "cost": 0.5}


class Case:
    """A guide that is kept, of the made-up pull request, and what happens to it next."""

    def __init__(self, tmp_path, change=None):
        self.tree = make_tree(tmp_path / "tree")
        self.work, self.folder = tmp_path / "work", tmp_path / "notes" / "pr-7-guide"
        working = guide.Working(self.work)
        made = working.prepare(self.tree, "main", talk())
        outline, steps = as_written(self.tree)
        if change:
            change(outline, steps)
        write_guide(working.written, outline, steps)
        guide.keep(self.folder, {"session": SESSION, "repo": "acme/widgets", "number": 7, "complete": True, "state": "finished",
                                "made_at": "2030-01-01T12:00:00Z", "model": "claude-opus-5-6", "effort": "xhigh", "cost": 2.5}, made, working.read(self.tree))

    @property
    def kept(self):
        return guide.kept_guide(self.folder)

    def since(self):
        head, base = git(self.tree, "rev-parse", "HEAD"), git(self.tree, "merge-base", "refs/remotes/origin/main", "HEAD")
        return guide_since.compare(self.tree, self.kept, guide.change_between(self.tree, base, head))

    def mark(self, step, item=None, **how):
        about = self.kept["outline"]["steps"][step - 1]["mark"]
        items = guide.items_of(self.kept, about)
        guide.set_marks(self.folder, SESSION, step=about, items=items, item=None if item is None else items[item], **how)

    def ask(self, question, step, item=None, first=0, last=0, why=None):
        kept = self.kept
        about = kept["outline"]["steps"][step - 1]["mark"]
        place = guide.items_of(kept, about)[item] if item is not None else None
        follows = guide.why_mark(kept["steps"][step - 1]["whys"][why]) if why is not None else None
        found = guide.asked_about(kept, about, place, first, last, why=follows)
        entry = {
            "id": f"{len(guide.asked(self.folder, SESSION)):012x}", **{part: found[part] for part in guide.ABOUT}, "question": question,
            "asked_at": "2030-01-01T13:00:00Z", "answered_at": "2030-01-01T13:00:10Z", "answer": "Because.",
            "sources": [{"kind": "thread", "ref": 1}, {"kind": "code", "ref": "libraries/cache.py", "line": 5}],
        }
        guide.keep_asked(self.folder, SESSION, entry)
        return guide.talk_key(entry)

    def update(self, outline, steps, said=None, **about):
        """What Claude wrote takes the place of the guide, once it is checked. Says what in it did not hold."""
        since = self.since()
        work = guide_since.Renewing.next(self.work)
        work.gather(since, guide.Talk(said or talk(), before=self.kept))
        write_guide(work.written, outline, steps)
        draft = work.read(self.tree)
        if draft.complete:
            guide_since.keep(self.folder, work.checker(self.tree), draft, {**ABOUT, **about})
        return draft.problems

    def alone(self):
        since = self.since()
        checker = guide_since.Renewed(since, since.now)
        draft = guide.Draft(checker.as_it_was(), {step.n: since.step(step.n, step.n) for step in since.steps})
        return guide_since.keep(self.folder, checker, draft, {"at": "2030-01-02T12:00:00Z", "free": True, "asked_for": ["opus", "xhigh"]})

    def shown(self):
        return guide.shown(self.kept, guide.marks(self.folder, SESSION), repo="acme/widgets", number=7)

    def talks(self):
        return guide.talks(self.kept, guide.asked(self.folder, SESSION), repo="acme/widgets", number=7, marked=guide.marks(self.folder, SESSION))

    def told(self):
        return guide_since.for_page(self.since(), repo="acme/widgets", number=7)


@pytest.fixture
def case(tmp_path):
    return Case(tmp_path)


def lines_of(found):
    return [each["words"] for each in found]


# ------------------------------------------------------- what became of it


def test_nothing_new_is_nothing_changed(case):
    since = case.since()
    assert since.changed == [] and not since.elsewhere and not since.for_claude and since.commits == 0


def test_a_commit_that_touches_one_step_marks_that_one(case):
    push(case.tree, BIGGER)
    since = case.since()
    assert since.changed == [2] and since.commits == 1 and not since.rewritten and since.for_claude and not since.elsewhere
    told = case.told()
    assert list(told["steps"]) == [2] and lines_of(told["steps"][2]["lines"]) == ["cache.py 5", "cache.py 22-24"]
    # Nothing it shows is different, only what it covers.
    assert told["steps"][2]["items"] == set() and since.steps[1].items == set()
    assert told["steps"][2]["lines"][0]["href"].endswith("R5") and told["to_write"] == [2]
    assert told["compare"] == f"https://github.com/acme/widgets/pull/7/files/{case.kept['head']}..{git(case.tree, 'rev-parse', 'HEAD')}"


def test_an_item_that_no_longer_shows_what_it_did_is_marked(case):
    push(case.tree, {"libraries/cache.py": CACHE.replace("return dict(_seen[key])", "return _seen[key]")})
    step = case.told()["steps"][2]
    first, second = guide.items_of(case.kept, case.kept["outline"]["steps"][1]["mark"])
    assert step["items"] == {first} != {second} and lines_of(step["lines"]) == ["cache.py 17"]


def test_lines_that_a_commit_takes_out_change_their_step(case):
    push(case.tree, {"tests/test_cache.py": TESTS[: TESTS.index("\n\ndef test_a_caller")]})
    since = case.since()
    assert since.changed == [2] and case.told()["steps"][2]["gone"] and not case.told()["steps"][2]["lines"]
    assert since.steps[1].rests_on == ["tests/test_cache.py:10"]


def test_code_that_an_item_shows_from_outside_the_pull_request_counts(case):
    push(case.tree, {"libraries/errors.py": "class LibraryNotFound(KeyError):\n    pass\n"})
    since = case.since()
    assert since.changed == [2] and since.steps[1].items == {1}


def test_new_lines_that_no_step_covers_are_said(case):
    push(case.tree, {"libraries/admin.py": "def clear():\n    pass\n", "libraries/errors.py": "class LibraryNotFound(Exception):\n    pass\n\n\nclass CatalogGone(Exception):\n    pass\n"})
    since, told = case.since(), case.told()
    assert since.changed == [] and since.for_claude
    assert lines_of(told["elsewhere"]) == ["admin.py 1-2", "errors.py 3-6"] and told["elsewhere_count"] == 6


def test_what_tools_write_is_not_counted(case):
    push(case.tree, {"uv.lock": "version = 3\n", "libraries/schema_pb2.py": "# Generated by protoc. DO NOT EDIT: generated code\nX = 1\n"})
    assert not case.since().for_claude


def test_a_change_of_blank_lines_and_brackets_alone_is_none(case):
    push(case.tree, {"libraries/cache.py": CACHE.replace("            if len(_seen)", "\n            if len(_seen)")})
    since = case.since()
    assert since.changed == [] and not since.for_claude
    # The item has the new line in it, and what you did with it is still there, though what it says has changed that much.
    case.mark(2, 0, done=True)
    before = case.shown()["steps"][1]["places"][0]["mark"]
    case.alone()
    place = case.shown()["steps"][1]["places"][0]
    assert place["done"] and place["mark"] != before and len(place["rows"]) == 10


MORE = '"""Find content libraries.\n\nThe catalog is a text file,\nwith a library to a line.\n"""\n'


def test_lines_that_only_moved_have_not_changed(case):
    rebase(case.tree, {"libraries/lookup.py": LOOKUP.replace('"""Find content libraries."""\n', MORE), "other.py": "X = 1\n"})
    since = case.since()
    assert since.rewritten and since.changed == [] and not since.elsewhere and not since.for_claude
    told = case.told()
    assert told["compare"].startswith("https://github.com/acme/widgets/compare/")
    # The step goes on as it was, with the numbers its lines have now.
    before = case.kept
    after = case.alone()
    was, now = before["steps"][0]["places"][0], after["steps"][0]["places"][0]
    assert (was["start"], was["end"], now["start"], now["end"]) == (3, 9, 7, 13)
    assert [row[3] for row in was["rows"]] == [row[3] for row in now["rows"]] and now["rows"][0][2] == 7
    assert [each["mark"] for each in before["outline"]["steps"]] == [each["mark"] for each in after["outline"]["steps"]]
    assert after["steps"][0]["sources"][0] == {"kind": "code", "ref": "libraries/lookup.py", "line": 11}
    assert after["head"] == git(case.tree, "rev-parse", "HEAD") and after["outline"]["missed"] == []


def test_a_block_that_moved_within_its_file_has_not_changed(case):
    once, change = TESTS[TESTS.index("def test_a_library"): TESTS.index("\n\ndef test_a_caller")], TESTS[TESTS.index("def test_a_caller"):]
    head = TESTS[: TESTS.index("def test_a_library")]
    push(case.tree, {"tests/test_cache.py": f"{head}{change}\n\n{once}"})
    since = case.since()
    assert since.changed == [] and not since.elsewhere
    # Two lines that change places are no block: which comes first can matter.
    swapped = LOOKUP_AFTER.replace("from .cache import remembered\nfrom .errors import LibraryNotFound\n", "from .errors import LibraryNotFound\nfrom .cache import remembered\n")
    push(case.tree, {"libraries/lookup.py": swapped})
    assert case.since().changed == [1]


def test_a_force_push_is_compared_file_by_file(case):
    before = case.kept["head"]
    write = BIGGER["libraries/cache.py"]
    (case.tree / "libraries" / "cache.py").write_text(write)
    git(case.tree, "commit", "--quiet", "--all", "--amend", "-m", "fix: keep only the last 1,000")
    since = case.since()
    assert since.rewritten and since.changed == [2] and lines_of(case.told()["steps"][2]["lines"]) == ["cache.py 5", "cache.py 22-24"]
    assert before not in git(case.tree, "log", "--format=%H").split()


def test_what_the_target_branch_did_is_no_change_of_the_pull_requests(case):
    rebase(case.tree, {"libraries/lookup.py": LOOKUP.replace("    raise LibraryNotFound(key)\n", "    raise LibraryNotFound(key)\n\n\ndef count():\n    return 0\n")})
    since = case.since()
    assert since.changed == [] and not since.elsewhere
    # Where a step shows it, it is.
    rebase(case.tree, {"libraries/lookup.py": LOOKUP.replace("as a dictionary.", "as a dictionary, or not at all.")})
    assert case.since().steps[0].items == {0}


def test_the_target_branch_taking_the_change_in_leaves_a_step_with_nothing(case):
    git(case.tree, "update-ref", "refs/remotes/origin/main", "HEAD")
    push(case.tree, {"other.py": "X = 1\n"})
    since = case.since()
    assert since.changed == [1, 2] and lines_of(case.told()["elsewhere"]) == ["other.py 1"]


def test_a_file_with_a_new_name_is_the_same_file(case):
    case.mark(2, done=True)
    push(case.tree, {}, renamed={"libraries/cache.py": "libraries/remembering.py"})
    since = case.since()
    assert since.changed == [] and not since.elsewhere and not since.for_claude
    old = case.kept
    after = case.alone()
    assert after["steps"][1]["places"][0]["path"] == "libraries/remembering.py"
    assert after["outline"]["steps"][1]["files"] == ["remembering.py", "test_cache.py"]
    # What you did goes by the file's name as well, and it goes with it.
    assert guide.place_mark(old["steps"][1]["places"][0]) != guide.place_mark(after["steps"][1]["places"][0])
    assert case.shown()["steps"][1]["done"]


def test_a_renamed_file_that_changed_as_well_marks_its_step(case):
    push(case.tree, {"libraries/remembering.py": BIGGER["libraries/cache.py"]}, renamed={"libraries/cache.py": "libraries/remembering.py"})
    since = case.since()
    assert since.changed == [2] and lines_of(case.told()["steps"][2]["lines"]) == ["remembering.py 5", "remembering.py 22-24"]


def test_a_removed_line_that_is_back_changes_its_step(tmp_path):
    def covers_the_comment(outline, steps):
        outline["steps"][0]["covers"].append({"path": "schema.sql", "side": "old", "start": 1, "end": 1})
        outline["left_out"].pop(0)

    case = Case(tmp_path, covers_the_comment)
    push(case.tree, {"other.py": "X = 1\n"})
    assert case.since().changed == []
    push(case.tree, {"schema.sql": "-- libraries, one to a row\nCREATE TABLE libraries (id INTEGER, body TEXT);\n++ not SQL either, but it begins as the name of a file does\n"})
    assert case.since().changed == [1]


def test_what_was_left_out_still_is(case):
    push(case.tree, {"libraries/admin.py": "X = 1\n"})
    since = case.since()
    assert set(since.left.values()) == {"a comment"} and len(since.left) == 2
    # A guide kept before the app noted which lines they were goes by the file.
    kept = case.kept
    for item in kept["outline"]["left_out"]:
        del item["lines"]
    again = guide_since.compare(case.tree, kept, since.now)
    assert again.left == since.left


def test_a_step_that_was_never_written_is_to_be_written_and_has_not_changed(tmp_path):
    case = Case(tmp_path, lambda outline, steps: steps.pop(1))
    push(case.tree, BIGGER)
    since = case.since()
    assert since.changed == [2] and [step.stays for step in since.steps] == [False, False] and case.told()["to_write_said"] == "1 and 2"


def test_a_commit_that_is_not_here_is_an_error_and_no_answer(case):
    kept = {**case.kept, "head": "0" * 40}
    with pytest.raises(CheckoutError):
        guide_since.compare(case.tree, kept, case.since().now)


# ------------------------------------------------------ threads and comments


def test_threads_and_comments_keep_their_numbers(case):
    said = talk()
    said["reviewThreads"]["nodes"].insert(0, {"path": "libraries/lookup.py", "line": 7, "originalLine": 7, "isResolved": False, "comments": {"nodes": [
        {"author": {"__typename": "User", "login": "dana"}, "body": "Why a decorator?", "url": "https://github.com/acme/widgets/pull/7#discussion_r9"},
    ]}})
    said["comments"]["nodes"].insert(0, {"author": {"__typename": "User", "login": "dana"}, "createdAt": "2029-12-31T09:00:00Z", "body": "Nice.",
                                         "url": "https://github.com/acme/widgets/pull/7#issuecomment-9"})
    assert [who for _, who in guide.Talk(said).places()["threads"]] == ["dana", "me"]           # as a new guide would have them
    again = guide.Talk(said, before=case.kept)
    places = again.places()
    assert [who for _, who in places["threads"]] == ["me", "dana"] and places["where"] == ["cache.py 6", "lookup.py 7"]
    assert [who for _, who in places["comments"]] == ["alice", "me", "dana"] and again.new() == {"threads": [2], "comments": [3]}
    assert "## Thread 2: libraries/lookup.py line 7 (open)" in again.text() and "## Comment 3: @dana" in again.text()


def test_a_thread_that_is_gone_from_github_leaves_its_number_empty(case):
    said = talk()
    said["reviewThreads"]["nodes"] = [{"path": "libraries/lookup.py", "line": 7, "originalLine": 7, "isResolved": False, "comments": {"nodes": [
        {"author": {"__typename": "User", "login": "dana"}, "body": "Why?", "url": "https://github.com/acme/widgets/pull/7#discussion_r9"},
    ]}}]
    again = guide.Talk(said, before=case.kept)
    places = again.places()
    assert places["threads"][0] == ("https://github.com/acme/widgets/pull/7#discussion_r2", "me") and places["where"] == ["cache.py 6", "lookup.py 7"]
    assert "## Thread 1: it is no longer on the pull request" in again.text() and again.new()["threads"] == [2]


def test_a_thread_is_the_same_by_any_of_its_comments(case):
    said = talk()
    del said["reviewThreads"]["nodes"][1]["comments"]["nodes"][0]                 # what it began with was deleted
    assert guide.Talk(said, before={**case.kept, "threads": [["https://github.com/acme/widgets/pull/7#discussion_r3", "me"]]}).new()["threads"] == []


# --------------------------------------------------------- bringing it up to date


def test_claude_is_told_what_changed_and_what_can_stay(case):
    newest = push(case.tree, {**BIGGER, "libraries/admin.py": "def clear():\n    pass\n"})
    since = case.since()
    work = guide_since.Renewing.next(case.work)
    said = guide.Talk(talk(), before=case.kept)
    work.gather(since, said)
    prompt = guide_since.update_prompt(since, work, said, case.tree)
    assert 'step 2, "What the cache keeps, and for how long": new or changed, libraries/cache.py:5, libraries/cache.py:20-24' in prompt
    assert 'can stay as they are: step 1, "Every lookup goes through a cache"' in prompt
    assert "These new changed lines are in no step: libraries/admin.py:1-2" in prompt
    assert f"New since: {newest[:10]}." in prompt and "There are no new ones." in prompt and "force push" not in prompt
    assert "Write these in guide/update-1/" in prompt and "- material/update-1/since.txt" in prompt
    changed = (case.work / "material" / "update-1" / "since.txt").read_text()
    assert "     5        - MOST = 500" in changed and "            5 + MOST = 1000" in changed and "=== libraries/admin.py  +2 -0" in changed
    assert "lookup" not in changed
    assert (case.work / "material" / "diff.txt").read_text() != (case.work / "material" / "update-1" / "diff.txt").read_text()


def test_what_only_came_with_the_target_branch_is_left_out_of_what_claude_reads(case):
    rebase(case.tree, {"libraries/lookup.py": LOOKUP.replace('"""Find content libraries."""\n', MORE)})
    push(case.tree, BIGGER)
    since = case.since()
    work = guide_since.Renewing.next(case.work)
    said = guide.Talk(talk(), before=case.kept)
    work.gather(since, said)
    changed = (case.work / "material" / "update-1" / "since.txt").read_text()
    assert "MOST = 1000" in changed and "The catalog is a text file" not in changed
    prompt = guide_since.update_prompt(since, work, said, case.tree)
    assert "after a force push" in prompt
    # The commits it knows, under the hashes they had, are not new.
    assert f"New since: {git(case.tree, 'rev-parse', '--short=10', 'HEAD')}." in prompt


def test_an_update_writes_the_steps_that_changed_and_keeps_the_rest(case):
    push(case.tree, BIGGER)
    before = case.kept
    assert case.update(*updated(case.tree)) == {}
    after = case.kept
    assert after["head"] == git(case.tree, "rev-parse", "HEAD") and (after["session"], after["cost"]) == (SESSION, 2.5)
    assert after["steps"][0]["explain"] == before["steps"][0]["explain"] and after["outline"]["missed"] == []
    assert [item["reason"] for item in after["outline"]["left_out"]] == ["a comment"] * 2          # which Claude did not say again
    shown = case.shown()
    assert [step["fresh"] for step in shown["steps"]] == ["", "Updated"] and "1,000 libraries" in shown["changed"]
    assert "<code>forget</code> is new" in shown["steps"][1]["changed"]
    assert [place["fresh"] for place in shown["steps"][1]["places"]] == [False, False, True]
    assert after["update"]["was"] == {"1": 1, "2": 2} and after["update"]["from"] == before["head"]


def test_an_update_keeps_what_you_did_with_what_is_as_it_was(case):
    case.mark(1, done=True)
    case.mark(2, 0, done=True)
    case.mark(2, 1, done=True)
    key = case.ask("Why wrap it?", 1, 0, 3, 4)
    case.ask("And whole?", 1)
    lines = case.ask("Why move it?", 2, 0, 2, 3)
    after = case.ask("Is that all?", 2, why=1)                     # "Why return a copy?", which the update keeps word for word
    gone = case.ask("Why 500?", 2, why=0)
    limit = case.ask("How big is one?", 2)
    guide.set_marks(case.folder, SESSION, item=key, closed=True)
    push(case.tree, BIGGER)
    assert case.update(*updated(case.tree)) == {}

    first, second = case.shown()["steps"]
    assert first["done"] and [place["done"] for place in second["places"]] == [True, True, False] and not second["done"]
    talks = {talk["turns"][0]["question"]: talk for talk in case.talks()}
    assert len(talks) == 6
    assert (talks["Why wrap it?"]["key"], talks["Why wrap it?"]["open"], talks["Why wrap it?"]["n"]) == (key, False, 1)
    assert not talks["Why wrap it?"]["turns"][0]["before"]
    moved = talks["Why move it?"]
    assert (moved["item"], moved["first"], moved["last"], moved["words"]) == (second["places"][0]["mark"], 2, 3, "lines 11 to 12") and moved["key"] != lines
    assert moved["step"] == second["mark"] and moved["turns"][0]["before"]
    copied = talks["Is that all?"]
    assert copied["why"] and not copied["apart"] and copied["key"] != after
    assert not talks["How big is one?"]["apart"] and talks["How big is one?"]["key"] != limit
    # The question of Claude's that this went on from has another answer now, and is the same question.
    answered = talks["Why 500?"]
    assert answered["why"] == second["places"][0]["whys"][0]["mark"] and not answered["apart"] and answered["key"] != gone
    # What an answer rested on is pinned to the commit it was given at.
    assert f"/blob/{case.kept['update']['from']}/libraries/cache.py#L5" in moved["turns"][0]["sources"][1]["href"]


def test_the_step_you_had_open_is_the_one_a_guide_opens_at_after_an_update(case):
    def at():
        shown = case.shown()
        return next((step["n"] for step in shown["steps"] if step["mark"] == shown["at"]), 0)

    was = case.kept["outline"]["steps"][1]["mark"]
    guide.keep_place(case.folder, SESSION, was)
    assert at() == 2
    push(case.tree, BIGGER)
    assert case.update(*updated(case.tree)) == {}
    assert at() == 2 and case.shown()["at"] != was          # its lines say something else now, and so its mark is another


def test_a_guide_whose_step_you_had_open_is_gone_opens_at_the_start(case):
    guide.keep_place(case.folder, SESSION, case.kept["outline"]["steps"][1]["mark"])
    push(case.tree, BIGGER)
    outline, steps = updated(case.tree)
    del outline["steps"][1]["was"]                             # Claude put another step in the place of that one
    assert case.update(outline, steps) == {}
    assert case.shown()["at"] == ""


def test_a_follow_up_to_a_question_that_is_gone_is_by_itself_in_its_step(case):
    case.ask("Is that all?", 2, why=1)
    push(case.tree, BIGGER)
    outline, steps = updated(case.tree)
    del steps[2]["whys"][1]
    assert case.update(outline, steps) == {}
    lost, = case.talks()
    assert (lost["n"], lost["apart"], lost["after"], lost["open"]) == (2, True, "Why return a copy?", False) and not lost["rows"]
    guide.set_marks(case.folder, SESSION, item=lost["key"], opened=True)
    assert case.talks()[0]["open"]


def test_a_conversation_about_lines_that_are_gone_keeps_them(case):
    case.ask("Why a copy?", 2, 0, 8, 8)
    push(case.tree, {"libraries/cache.py": CACHE.replace("return dict(_seen[key])", "return _seen[key]")})
    outline, steps = updated(case.tree)
    outline["steps"][1]["covers"][0]["end"] = 19
    steps[2]["places"].pop()
    assert case.update(outline, steps) == {}
    lost, = case.talks()
    assert lost["apart"] and lost["n"] == 2 and lost["words"] == "line 17" and lost["path"] == "libraries/cache.py"
    assert lost["rows"] == [{"line": 17, "kind": "+", "code": "        return dict(_seen[key])"}]
    # It is still there after the next update, with the lines it was about at first.
    push(case.tree, {"libraries/cache.py": CACHE})
    assert case.since().changed == [2]
    assert case.update(outline, steps) == {}
    again, = case.talks()
    assert again["apart"] and again["rows"] == lost["rows"]


def test_a_step_can_go_and_what_you_asked_in_it_is_on_the_overview(case):
    case.ask("Why wrap it?", 1, 0, 3, 4)
    push(case.tree, {"libraries/lookup.py": LOOKUP})
    assert case.since().changed == [1]
    outline, steps = as_written(case.tree)
    outline["map"] = {"groups": [{"id": "a", "label": "A"}], "nodes": [{"id": "c", "group": "a", "label": "cache", "step": 1}], "edges": []}
    outline["steps"] = [{"n": 1, "was": 2, "keep": True, "title": outline["steps"][1]["title"]}]
    outline["left_out"] = []
    assert case.update(outline, {}) == {}
    talk, = case.talks()
    assert (talk["n"], talk["step"], talk["title"]) == (0, "", "Every lookup goes through a cache") and len(talk["rows"]) == 2
    assert [step["n"] for step in case.shown()["steps"]] == [1]


def test_steps_can_change_places_and_keep_what_you_did(case):
    case.mark(1, done=True)
    case.ask("Why wrap it?", 1, 0, 3, 4)
    push(case.tree, {"libraries/admin.py": "def clear():\n    pass\n"})
    outline, steps = as_written(case.tree)
    first, second = outline["steps"]
    outline["steps"] = [
        {"n": 1, "was": None, "title": "Clearing it", "why_here": "First.", "covers": [{"path": "libraries/admin.py", "side": "new", "start": 1, "end": 2}]},
        {"n": 2, "was": 2, "keep": True}, {"n": 3, "was": 1, "keep": True},
    ]
    new = {"n": 1, "explain": "A way to clear it.", "sources": [], "places": [{"path": "libraries/admin.py", "side": "new", "start": 1, "end": 2, "note": "All of it."}],
           "whys": [], "diagram": None, "ask_author": []}
    assert case.update(outline, {1: new}) == {}
    shown = case.shown()
    assert [step["plain"] for step in shown["steps"]] == ["Clearing it", second["title"], first["title"]]
    assert [step["fresh"] for step in shown["steps"]] == ["New", "", ""] and [step["was"] for step in shown["steps"]] == ["", 2, 1]
    assert [step["done"] for step in shown["steps"]] == [False, False, True] and case.talks()[0]["n"] == 3


def test_an_update_is_checked_as_a_guide_is(case):
    push(case.tree, {**BIGGER, "libraries/admin.py": "def clear():\n    pass\n"})
    outline, steps = updated(case.tree)
    outline["steps"][1].update(keep=True)
    outline["steps"][0].update(was=9)
    problems = " ".join(case.update(outline, steps)["guide/update-1/outline.json"])
    assert 'step 1 gives as its "was" 9' in problems and 'step 1 has "keep", and needs in "was"' in problems
    assert 'step 2 has "keep", but the code of what was step 2 changed: write it again' in problems
    assert 'what was step 1 is as it was, and is not among the "steps"' in problems
    assert "libraries/admin.py:1-2 (added lines)" in problems
    outline, steps = updated(case.tree)
    steps[2]["sources"] = [{"kind": "commit", "ref": "deadbeef"}]
    found = case.update(outline, steps)
    assert "it gives a source that does not exist" in found["guide/update-2/step-2.json"][0]


def test_lines_of_a_step_that_stays_are_its_own_whatever_another_step_says(case):
    push(case.tree, BIGGER)
    outline, steps = updated(case.tree)
    outline["steps"][1]["covers"].append({"path": "libraries/lookup.py", "side": "new", "start": 1, "end": 20})
    assert case.update(outline, steps) == {}
    assert case.kept["outline"]["steps"][0]["added"] == 2 and "lookup.py" not in case.kept["outline"]["steps"][1]["files"]


def test_a_commit_that_a_force_push_made_anew_is_found_and_one_that_is_gone_is_not_lost(case):
    second = case.kept["steps"][1]["sources"][0]["ref"]
    rebase(case.tree, {"other.py": "X = 1\n"})
    after = case.alone()
    now = after["steps"][1]["sources"][0]
    assert now == {"kind": "commit", "ref": git(case.tree, "rev-parse", "--short=10", "HEAD")} and now["ref"] != second
    git(case.tree, "commit", "--quiet", "--amend", "-m", "fix: another first line")
    last = case.alone()["steps"][1]["sources"][0]
    assert last == {**now, "gone": True}
    source = case.shown()["steps"][1]["sources"][0]
    assert source["href"] == f"https://github.com/acme/widgets/commit/{now['ref']}" and not source["on_pr"]


def test_a_step_you_have_not_been_done_with_is_still_news_after_the_next_update(case):
    push(case.tree, BIGGER)
    case.update(*updated(case.tree))
    rebase(case.tree, {"other.py": "X = 1\n"})
    case.alone()
    shown = case.shown()
    assert [step["fresh"] for step in shown["steps"]] == ["", "Updated"] and "1,000" in shown["changed"] and shown["steps"][1]["changed"]
    case.mark(2, done=True)
    git(case.tree, "commit", "--quiet", "--amend", "-m", "Another")
    case.alone()
    assert [step["fresh"] for step in case.shown()["steps"]] == ["", ""] and case.shown()["steps"][1]["done"]


def test_a_step_you_were_done_with_that_was_written_again_is_news_until_you_look_at_it(case):
    case.mark(1, done=True)
    case.mark(2, done=True)
    push(case.tree, BIGGER)
    outline, steps = updated(case.tree)
    # Claude found something in the first step that no longer holds, and wrote it again. Its item says what it did.
    first, _ = as_written(case.tree)
    outline["steps"][0] = {**first["steps"][0], "was": 1}
    again = json.loads(json.dumps(as_written(case.tree)[1][1]))
    again.update(explain="`find` is wrapped by `remembered`, which can forget.", changed="What is remembered can be forgotten.")
    assert case.update(outline, {**steps, 1: again}) == {}
    first, second = case.shown()["steps"]
    assert (first["done"], first["fresh"], bool(first["news"])) == (True, "Updated", True)
    assert (second["done"], second["fresh"], second["news"]) == (False, "Updated", "")
    # It still is after the app has moved its lines. Once you have looked, it is not, though it goes on saying what changed.
    rebase(case.tree, {"other.py": "X = 1\n"})
    case.alone()
    first = case.shown()["steps"][0]
    assert first["fresh"] == "Updated" and first["news"]
    guide.set_marks(case.folder, SESSION, item=first["news"], opened=True)
    first = case.shown()["steps"][0]
    assert first["fresh"] == "" and first["done"] and first["changed"]
    # And a step you get done with is no news from then on.
    case.mark(2, done=True)
    assert case.shown()["steps"][1]["fresh"] == ""


def reworded(steps):
    for step in steps.values():
        for place in step["places"]:
            place["note"] = f"In other words: {place['note']}"


def test_an_item_stays_done_while_its_code_is_as_it_was_whatever_claude_says_of_it_now(case):
    case.mark(1, done=True)
    case.mark(2, done=True)
    case.mark(2, 1, closed=False)                                  # done, and opened again
    push(case.tree, BIGGER)
    outline, steps = updated(case.tree)
    outline["steps"][0] = {**as_written(case.tree)[0]["steps"][0], "was": 1}
    steps[1] = as_written(case.tree)[1][1]
    reworded(steps)
    assert case.update(outline, steps) == {}
    first, second = case.shown()["steps"]
    assert first["done"] and (first["fresh"], bool(first["news"])) == ("Updated", True)          # which you still hear of
    assert [place["done"] for place in second["places"]] == [True, True, False]                   # the last is of new code
    assert [place["open"] for place in second["places"]] == [False, True, True]


def test_an_item_whose_code_changed_is_not_done_any_more(case):
    case.mark(2, done=True)
    for index, (was, now) in enumerate([
        ("return dict(_seen[key])", "return _seen[key]"),          # a line that says something else
        ("            _seen.popitem(last=False)\n", ""),            # one taken out
        ("        _seen.move_to_end(key)\n", "        _seen.move_to_end(key)\n        check(key)\n"),       # and one put in
    ]):
        text = (case.tree / "libraries" / "cache.py").read_text()
        assert was in text
        push(case.tree, {"libraries/cache.py": text.replace(was, now)})
        lines = text.replace(was, now).count("\n")
        outline, steps = as_written(case.tree)
        outline["left_out"] = []
        outline["steps"] = [{"n": 1, "was": 1, "keep": True}, {**outline["steps"][1], "was": 2}]
        outline["steps"][1]["covers"][0]["end"] = lines
        steps = {2: {**steps[2], "whys": []}}
        steps[2]["places"][0]["end"] = min(17, lines)
        reworded(steps)
        assert case.update(outline, steps) == {}
        assert [place["done"] for place in case.shown()["steps"][1]["places"]] == [False, True], index
        case.mark(2, 0, done=True)


def test_a_part_of_an_item_you_were_done_with_is_done_and_one_you_were_not_done_with_is_not(tmp_path):
    def within(outline, steps):                                    # the second step shows some of the same lines twice
        steps[2]["places"] = [{**steps[2]["places"][0], "start": start, "end": end, "note": note} for start, end, note in ((9, 17, "All of it."), (11, 12, "A hit."))]
        steps[2]["whys"], steps[2]["ask_author"] = [], []

    case = Case(tmp_path, change=within)
    case.mark(2, 0, done=True)
    push(case.tree, BIGGER)
    outline, steps = updated(case.tree)
    place = steps[2]["places"][0]
    steps[2].update(whys=[], ask_author=[], places=[
        {**place, "start": start, "end": end, "note": note} for start, end, note in (
            (9, 13, "The first half."), (14, 17, "The second."), (11, 12, "A hit, in other words."), (5, 10, "The limit, and where it begins."),
        )
    ])
    assert case.update(outline, steps) == {}
    assert [place["done"] for place in case.shown()["steps"][1]["places"]] == [True, True, False, False]


def test_a_guide_from_the_first_versions_of_the_app_can_be_updated(case):
    kept = json.loads((case.folder / "guide.json").read_text())
    outline = kept["outline"]
    old = {**kept, "version": 1, "stops": [step and {**step, "diagram": None} for step in kept["steps"]], "threads": [address for address, _ in kept["threads"]],
           "outline": {**outline, "stops": outline["steps"], "map": {**outline["map"], "nodes": [{**node, "stop": node["step"]} for node in outline["map"]["nodes"]]}}}
    for part in ("steps", "comments", "where"):
        del old[part]
    del old["outline"]["steps"]
    guide.write_json(case.folder / "guide.json", old)
    case.mark(1, done=True)
    push(case.tree, BIGGER)
    assert case.update(*updated(case.tree)) == {}
    assert case.kept["version"] == 2 and "stops" not in case.kept and case.shown()["steps"][0]["done"]
    assert [tuple(each) for each in case.kept["comments"]][0][1] == "alice" and case.kept["threads"][0][1] == "me"


def test_what_is_not_as_this_app_wrote_it_takes_no_update_down(case):
    push(case.tree, BIGGER)
    guide.write_asked(case.folder, SESSION, [{"id": "x"}, {"id": "y", "step": 1, "item": [], "first": "z", "last": None}])
    assert case.update(*updated(case.tree)) == {} and len(guide.asked(case.folder, SESSION)) == 2


# ---------------------------------------------- from one version of a file to the next


@pytest.mark.parametrize("out, into, want", [
    ([], [(1, "a")], {1: 2, 5: 6}),                                             # a line put in before all the rest
    ([(2, "b")], [], {1: 1, 2: None, 3: 2}),                                    # one taken out
    ([(2, "b")], [(2, "x"), (3, "y")], {1: 1, 2: None, 3: 4}),                  # one that became two
    ([(2, "b"), (9, "i")], [(4, "new"), (5, "new")], {3: 2, 4: 3, 5: 6, 8: 9, 10: 10}),
])
def test_where_a_line_went(out, into, want):
    lines = guide_since._Lines("a.py", [(out, into)])
    assert {line: lines.now(line) for line in want} == want


def test_a_block_that_moved_is_found_and_a_short_one_is_not():
    block = ["def first_of_all():", "    return 'a value'", "# the end of it"]
    out = [(10 + at, text) for at, text in enumerate(block)]
    into = [(40 + at, text) for at, text in enumerate(["something new", *block])]
    assert guide_since._moved(out, into) == {10: 41, 11: 42, 12: 43}
    assert guide_since._moved(out[:2], into) == {} and guide_since._moved([(1, "}"), (2, "}"), (3, "}")], [(5, "}"), (6, "}"), (7, "}")]) == {}
    # Lines apart from each other are no block, though they were together before.
    assert guide_since._moved(out, [(40, block[0]), (50, block[1]), (60, block[2])]) == {}
