"""How much there is to read in a pull request, and which are marked as quick to review or large."""

import re

import pytest

from review_docket.effort import lines_to_read, size_of


def test_code_and_docs_count_in_full_tests_half_and_removed_lines_a_quarter():
    assert lines_to_read(10, 0, [("openedx/core/api.py", 10, 0)]) == 10
    assert lines_to_read(10, 0, [("docs/decisions/0001-sizes.rst", 10, 0)]) == 10
    assert lines_to_read(10, 0, [("tests/openedx/test_api.py", 10, 0)]) == 5
    assert lines_to_read(0, 40, [("openedx/core/api.py", 0, 40)]) == 10
    assert lines_to_read(0, 40, [("tests/openedx/test_api.py", 0, 40)]) == 5


@pytest.mark.parametrize("path", [
    "uv.lock", "package-lock.json", "frontend/pnpm-lock.yaml", "requirements/edx/base.txt", "requirements/dev.txt",
    "conf/locale/fr/LC_MESSAGES/django.po", "src/__snapshots__/App.test.jsx.snap", "static/vendor/jquery.js",
    "dist/index.js", "static/app.min.js", "docs/lms-openapi.yaml",
])
def test_files_no_one_reads_count_for_nothing(path):
    assert lines_to_read(500, 400, [(path, 500, 400)]) == 0


@pytest.mark.parametrize("path, is_test", [
    ("tests/test_api.py", True), ("lms/djangoapps/grades/tests/utils.py", True), ("src/Card.test.tsx", True),
    ("src/Card.spec.js", True), ("conftest.py", True), ("xblock/tests.py", True), ("common/test_data/course.xml", True),
    ("lms/djangoapps/grades/api.py", False), ("src/contest.py", False), ("src/latest.js", False), ("src/testing_center.py", False),
    ("requirements/dev.in", False),
])
def test_tests_are_told_by_where_they_are_and_what_they_are_called(path, is_test):
    assert lines_to_read(10, 0, [(path, 10, 0)]) == (5 if is_test else 10)


def test_lines_of_files_the_cache_does_not_have_count_as_code():
    # GitHub lists a pull request's first 100 files, and none is known until the first sync that asks for them.
    assert lines_to_read(700, 100, [("tests/test_api.py", 200, 20)]) == 102.5 + 500 + 20
    assert lines_to_read(700, 100, []) == 725


def test_only_the_two_ends_are_marked():
    def kind(lines):
        size = size_of(lines, 0, 1, [("api.py", lines, 0)])
        return size and size.kind

    assert [kind(lines) for lines in (0, 49, 50, 499, 500, 6000)] == ["quick", "quick", None, None, "large", "large"]


def test_the_ends_are_where_you_set_them():
    def kind(lines, **ends):
        size = size_of(lines, 0, 1, [("api.py", lines, 0)], **ends)
        return size and size.kind

    assert [kind(lines, quick_under=100, large_from=300) for lines in (99, 100, 299, 300)] == ["quick", None, None, "large"]
    assert [kind(lines, quick_under=200, large_from=200) for lines in (199, 200)] == ["quick", "large"]      # none between
    assert [kind(lines, quick_under=0) for lines in (0, 1, 500)] == [None, None, "large"]


def test_a_large_removal_is_not_large_to_review_and_one_of_unknown_size_has_no_mark():
    assert size_of(1, 1500, 31, [("openedx/core/old.py", 1, 1500)]) is None
    assert size_of(None, None, None, []) is None


@pytest.mark.parametrize("added, removed, count, label, counts", [
    (18, 6, 2, "Quick: about 20 lines to read", "+18 −6 in 2 files"),
    (3, 1, 1, "Quick: 3 lines to read", "+3 −1 in 1 file"),
    (1, 0, 1, "Quick: 1 line to read", "+1 −0 in 1 file"),
    (0, 0, 4, "Quick: next to nothing to read", "+0 −0 in 4 files"),
    (565, 20, 9, "Large: about 570 lines to read", "+565 −20 in 9 files"),
    (1365, 481, 31, "Large: about 1,500 lines to read", "+1,365 −481 in 31 files"),
])
def test_the_words_give_a_rough_figure_and_then_githubs_own(added, removed, count, label, counts):
    size = size_of(added, removed, count, [("api.py", added, removed)])
    assert (size.label, size.counts) == (label, counts)


@pytest.mark.parametrize("quick_under, large_from", [(50, 500), (53, 504), (98, 1040), (8, 12), (1, 1)])
def test_what_a_mark_says_never_contradicts_where_the_ends_are(quick_under, large_from):
    # Rounding must not have a quick one say more than the most that is quick, nor a large one less than the least.
    def said(lines, kind):
        size = size_of(lines, 0, 1, [], quick_under=quick_under, large_from=large_from)
        assert size.kind == kind
        number = re.search(r"([\d,]+) lines? to read", size.label)
        return int(number[1].replace(",", "")) if number else 0      # "next to nothing"

    assert all(said(lines, "quick") <= quick_under for lines in range(quick_under))
    assert all(said(lines, "large") >= large_from for lines in range(large_from, large_from + 200))


def test_an_end_that_is_not_a_round_number_is_given_as_it_is():
    assert size_of(504, 0, 1, [], large_from=504).label == "Large: about 504 lines to read"
    assert size_of(570, 0, 1, [], large_from=504).label == "Large: about 570 lines to read"
