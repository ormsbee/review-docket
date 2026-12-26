"""Posting a drafted review to GitHub as a pending review, with GitHub itself faked."""

import json

import pytest

from review_docket.github import GitHubError, QueryResult
from review_docket.pending import (
    ADD_COMMENT,
    FIND_PENDING,
    SET_SUMMARY,
    START_REVIEW,
    Comment,
    Draft,
    DraftError,
    Standing,
    add_comment,
    parse_draft,
    post,
    read_draft,
    standing,
)

DRAFT = {
    "body": "Looks right overall.\n\nTwo things to change.",
    "comments": [
        {"path": "src/parser.py", "line": 42, "body": "This loses the last token."},
        {"path": "src/parser.py", "start_line": 10, "line": 14, "body": "Could be one loop."},
        {"path": "src/old.py", "line": 7, "side": "LEFT", "body": "Why was this check removed?"},
        {"path": "docs/format.md", "body": "Needs a note on versions."},
    ],
}


# ------------------------------------------------------------ the draft


def test_a_draft_is_a_summary_and_comments_on_lines(tmp_path):
    path = tmp_path / "pr-7-review.json"
    path.write_text(json.dumps(DRAFT))
    draft = read_draft(path)
    assert draft.body == "Looks right overall.\n\nTwo things to change."
    assert draft.comments == (
        Comment("src/parser.py", "This loses the last token.", line=42),
        Comment("src/parser.py", "Could be one loop.", line=14, start_line=10),
        Comment("src/old.py", "Why was this check removed?", line=7, side="LEFT"),
        Comment("docs/format.md", "Needs a note on versions."),
    )
    assert [comment.place for comment in draft.comments] == [
        "src/parser.py:42", "src/parser.py:10-14", "src/old.py:7 (as it was)", "docs/format.md",
    ]
    # Either part may be missing, but not both.
    assert parse_draft('{"body": "  Fine as it is. "}') == Draft("Fine as it is.")
    assert parse_draft('{"comments": [{"path": "a.py", "line": 1, "body": "x"}]}').body == ""


@pytest.mark.parametrize("text, why", [
    ("not json", "not well-formed JSON"),
    ("[]", 'an object with a "body"'),
    ("{}", "neither a summary nor any comments"),
    ('{"body": "   ", "comments": []}', "neither a summary nor any comments"),
    ('{"body": 3}', '"body" should be text'),
    ('{"body": "x", "comments": {}}', '"comments" should be a list'),
    ('{"comments": ["x"]}', "comment 1 should be an object"),
    ('{"comments": [{"line": 1, "body": "x"}]}', 'comment 1 needs a "path"'),
    ('{"comments": [{"path": "/etc/passwd", "line": 1, "body": "x"}]}', 'comment 1 needs a "path"'),
    ('{"comments": [{"path": "a/../../b", "line": 1, "body": "x"}]}', 'comment 1 needs a "path"'),
    ('{"comments": [{"path": "a.py", "line": 1, "body": " "}]}', "comment 1 has nothing to say"),
    ('{"comments": [{"path": "a.py", "line": "12", "body": "x"}]}', '"line" that is not a line number'),
    ('{"comments": [{"path": "a.py", "line": 0, "body": "x"}]}', '"line" that is not a line number'),
    ('{"comments": [{"path": "a.py", "line": true, "body": "x"}]}', '"line" that is not a line number'),
    ('{"comments": [{"path": "a.py", "line": 5, "start_line": 5, "body": "x"}]}', '"start_line" that does not come before'),
    ('{"comments": [{"path": "a.py", "start_line": 2, "body": "x"}]}', '"start_line" that does not come before'),
    ('{"comments": [{"path": "a.py", "line": 5, "side": "BOTH", "body": "x"}]}', '"side" that is neither'),
    ('{"body": "x", "comments": [{"path": "a.py", "line": 1, "body": "ok"}, {"path": "b.py", "body": ""}]}', "comment 2 has nothing to say"),
])
def test_a_draft_that_cannot_be_posted_says_why(text, why):
    with pytest.raises(DraftError, match=why):
        parse_draft(text)


def test_a_draft_that_is_too_much_is_refused_before_anything_is_sent(tmp_path):
    many = {"comments": [{"path": "a.py", "line": 1, "body": "x"}] * 301}
    with pytest.raises(DraftError, match="301 comments"):
        parse_draft(json.dumps(many))
    with pytest.raises(DraftError, match="summary is longer"):
        parse_draft(json.dumps({"body": "x" * 60_001}))
    with pytest.raises(DraftError, match="comment 1 is longer"):
        parse_draft(json.dumps({"comments": [{"path": "a.py", "line": 1, "body": "x" * 60_001}]}))
    huge = tmp_path / "huge.json"
    huge.write_text(" " * 1_000_001)
    with pytest.raises(DraftError, match="far too large"):
        read_draft(huge)
    with pytest.raises(DraftError, match="could not be read"):
        read_draft(tmp_path / "missing.json")


# ------------------------------------------------------------- posting


class FakeGitHub:
    """Answers the four requests posting makes, and keeps what it was sent."""

    def __init__(self, *, pending=False, known=True, refuse_lines=(), refuse_commit=False, refuse_summary=False):
        self.pending, self.known = pending, known
        self.refuse_lines, self.refuse_commit, self.refuse_summary = set(refuse_lines), refuse_commit, refuse_summary
        self.sent = []

    def query(self, query, variables=None):
        self.sent.append((query, variables))
        if query == FIND_PENDING:
            nodes = [{"id": "REVIEW0", "commit": {"oid": "older"}}] if self.pending else []
            return QueryResult({"node": {"headRefOid": "newest", "reviews": {"nodes": nodes}} if self.known else None})
        if query == START_REVIEW:
            if any(thread["line"] in self.refuse_lines for thread in variables.get("threads", ())):
                return QueryResult({"addPullRequestReview": None}, [{"message": "line must be part of the diff"}])
            if self.refuse_commit and variables["commit"]:
                return QueryResult({"addPullRequestReview": None}, [{"message": "commitOID is not part of the pull request"}])
            return QueryResult({"addPullRequestReview": {"pullRequestReview": {"id": "REVIEW1"}}})
        if query == ADD_COMMENT:
            given = variables["input"]
            if given.get("line") in self.refuse_lines or given.get("subjectType") == "FILE" and "FILE" in self.refuse_lines:
                return QueryResult({"addPullRequestReviewThread": None}, [{"message": "line must be part of the diff"}])
            return QueryResult({"addPullRequestReviewThread": {"thread": {"id": f"T{len(self.sent)}"}}})
        if query == SET_SUMMARY:
            if self.refuse_summary:
                raise GitHubError("GitHub returned 502")
            return QueryResult({"updatePullRequestReview": {"pullRequestReview": {"id": variables["review"]}}})
        raise AssertionError(query)

    def of(self, query):
        return [variables for sent, variables in self.sent if sent == query]


def test_a_draft_is_posted_as_a_pending_review_with_its_comments_on_their_lines():
    github = FakeGitHub()
    outcome = post(github, "PR7", parse_draft(json.dumps(DRAFT)), commit="abc123")
    assert outcome.posted
    assert outcome.note == (
        "Posted to GitHub as a pending review, with 4 comments on the lines. Nobody else can see it until you submit it."
    )
    assert github.of(START_REVIEW) == [{"pr": "PR7", "body": DRAFT["body"], "commit": "abc123"}]
    assert github.of(ADD_COMMENT) == [
        {"input": {"pullRequestReviewId": "REVIEW1", "path": "src/parser.py", "body": "This loses the last token.", "line": 42, "side": "RIGHT"}},
        {"input": {"pullRequestReviewId": "REVIEW1", "path": "src/parser.py", "body": "Could be one loop.",
                   "line": 14, "side": "RIGHT", "startLine": 10, "startSide": "RIGHT"}},
        {"input": {"pullRequestReviewId": "REVIEW1", "path": "src/old.py", "body": "Why was this check removed?", "line": 7, "side": "LEFT"}},
        {"input": {"pullRequestReviewId": "REVIEW1", "path": "docs/format.md", "body": "Needs a note on versions.", "subjectType": "FILE"}},
    ]
    assert github.of(SET_SUMMARY) == []


def test_nothing_this_module_sends_can_submit_a_review():
    """A review is pending for as long as no event is named. None ever is."""
    from review_docket import pending

    for text in (pending.FIND_PENDING, pending.START_REVIEW, pending.ADD_COMMENT, pending.SET_SUMMARY):
        assert "event" not in text and "submitPullRequestReview" not in text
    github = FakeGitHub()
    post(github, "PR7", parse_draft(json.dumps(DRAFT)))
    assert "event" not in json.dumps([variables for _, variables in github.sent])


# ------------------------------------------------- one comment of your own

ON_LINES = Comment("a.py", "Is this meant?", line=14, start_line=12)


def test_a_comment_goes_in_the_pending_review_you_have_and_nothing_else_of_it_changes():
    github = FakeGitHub(pending=True)
    now = standing(github, "PR7")
    assert now == Standing("newest", "REVIEW0", "older")
    add_comment(github, "PR7", ON_LINES, now)
    assert [query for query, _ in github.sent] == [FIND_PENDING, ADD_COMMENT]
    assert github.of(ADD_COMMENT) == [{"input": {
        "pullRequestReviewId": "REVIEW0", "path": "a.py", "body": "Is this meant?", "line": 14, "side": "RIGHT", "startLine": 12, "startSide": "RIGHT",
    }}]


def test_a_comment_begins_a_pending_review_at_the_commit_its_lines_are_of():
    github = FakeGitHub()
    now = standing(github, "PR7")
    assert now == Standing("newest")
    add_comment(github, "PR7", ON_LINES, now)
    (begun,) = github.of(START_REVIEW)
    assert (begun["commit"], begun["body"]) == ("newest", None) and github.of(ADD_COMMENT) == []       # both in one request
    assert begun["threads"] == [{"path": "a.py", "body": "Is this meant?", "line": 14, "side": "RIGHT", "startLine": 12, "startSide": "RIGHT"}]
    assert "event" not in json.dumps([variables for _, variables in github.sent])

    # A range can begin on a line the pull request removes and end on one it adds. A file takes a comment as a whole.
    github = FakeGitHub(pending=True)
    now = standing(github, "PR7")
    add_comment(github, "PR7", Comment("a.py", "Hm.", line=9, start_line=8, start_side="LEFT"), now)
    add_comment(github, "PR7", Comment("a.py", "Hm."), now)
    ranged, whole = (sent["input"] for sent in github.of(ADD_COMMENT))
    assert (ranged["startSide"], ranged["startLine"], ranged["side"], ranged["line"]) == ("LEFT", 8, "RIGHT", 9)
    assert whole == {"pullRequestReviewId": "REVIEW0", "path": "a.py", "body": "Hm.", "subjectType": "FILE"}


def test_a_comment_github_refuses_is_an_error_and_goes_nowhere_else():
    github = FakeGitHub(refuse_lines={14})
    with pytest.raises(GitHubError, match="line must be part of the diff"):
        add_comment(github, "PR7", ON_LINES, standing(github, "PR7"))
    assert len(github.of(START_REVIEW)) == 1                          # not tried again at another commit, where line 14 is another
    github = FakeGitHub(refuse_lines={14}, pending=True)
    with pytest.raises(GitHubError, match="line must be part of the diff"):
        add_comment(github, "PR7", ON_LINES, standing(github, "PR7"))
    assert github.of(SET_SUMMARY) == []                               # and not put in the summary, which is yours
    github = FakeGitHub(refuse_lines={"FILE"})
    with pytest.raises(GitHubError, match="has nothing in it: you can discard that on GitHub"):
        add_comment(github, "PR7", Comment("a.py", "Hm."), standing(github, "PR7"))


def test_a_pending_review_you_already_have_is_left_alone():
    github = FakeGitHub(pending=True)
    outcome = post(github, "PR7", Draft("Fine."))
    assert not outcome.posted and "already have a pending review" in outcome.note
    assert [query for query, _ in github.sent] == [FIND_PENDING]             # nothing was written


def test_a_comment_github_will_not_place_goes_into_the_summary_and_the_rest_still_post():
    github = FakeGitHub(refuse_lines={14, 7})
    outcome = post(github, "PR7", parse_draft(json.dumps(DRAFT)))
    assert outcome.posted
    assert "with 2 comments on the lines" in outcome.note
    assert "GitHub would not put 2 comments on a line, so they are in the review's summary instead." in outcome.note
    assert len(github.of(ADD_COMMENT)) == 4
    (summary,) = github.of(SET_SUMMARY)
    assert summary["review"] == "REVIEW1"
    assert summary["body"].startswith("Looks right overall.\n\nTwo things to change.\n\n---\n\nThese comments could not be placed")
    assert "**`src/parser.py:10-14`**\n\nCould be one loop." in summary["body"]
    assert "**`src/old.py:7 (as it was)`**\n\nWhy was this check removed?" in summary["body"]
    assert "This loses the last token." not in summary["body"]               # that one is on its line

    # One comment, with no summary of its own, and the summary cannot be changed either: it is said, not hidden.
    github = FakeGitHub(refuse_lines={3}, refuse_summary=True)
    outcome = post(github, "PR7", Draft("", (Comment("a.py", "Hm.", line=3),)))
    assert outcome.posted and "1 comment could not be added (line must be part of the diff; GitHub returned 502)" in outcome.note


def test_a_review_written_against_a_commit_that_has_gone_is_posted_against_the_newest():
    github = FakeGitHub(refuse_commit=True)
    assert post(github, "PR7", Draft("Fine."), commit="gone").posted
    assert [variables["commit"] for variables in github.of(START_REVIEW)] == ["gone", None]
    assert post(FakeGitHub(), "PR7", Draft("Fine.")).note == (
        "Posted to GitHub as a pending review. Nobody else can see it until you submit it."
    )


def test_a_pull_request_github_will_not_show_or_start_a_review_on_is_an_error():
    with pytest.raises(GitHubError, match="does not show this pull request"):
        post(FakeGitHub(known=False), "PR7", Draft("Fine."))

    class Refusing(FakeGitHub):
        def query(self, query, variables=None):
            if query == START_REVIEW:
                return QueryResult({"addPullRequestReview": None}, [{"message": "Resource not accessible"}])
            return super().query(query, variables)

    with pytest.raises(GitHubError, match="Resource not accessible"):
        post(Refusing(), "PR7", Draft("Fine."), commit="abc")
