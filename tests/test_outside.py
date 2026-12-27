"""Code from outside a pull request's repository: what Claude can ask for, which version it gets, and where it comes from."""

import json
import os
import threading
import time
from collections import defaultdict
from pathlib import Path

import pytest

from review_docket import outside
from review_docket.config import parse_config
from review_docket.outside import Given, Pin

from .guide_case import git, write_files
from .outside_case import Elsewhere, tarball, wheel

UV_LOCK = """\
version = 1

[[package]]
name = "acme-core"
version = "1.44.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "numbers"
version = "9.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "numbers"
version = "10.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "widgets"
source = { editable = "." }

[[package]]
name = "forked"
version = "0.1"
source = { git = "https://github.com/someone/forked.git?rev=fix#COMMIT" }
"""
PACKAGE_LOCK = {"lockfileVersion": 3, "packages": {
    "": {"name": "widgets"},
    "node_modules/@acme/paint": {"version": "23.1.0", "resolved": "https://evil.example/paint.tgz", "integrity": "sha512-x"},
    "node_modules/brand": {"name": "@acme/brand-plain", "version": "1.3.0"},
    "node_modules/brand/node_modules/deep": {"version": "1.0.0"},
    "node_modules/linked": {"resolved": "packages/linked", "link": True},
    "node_modules/from-git": {"version": "1.0.0", "resolved": "git+ssh://git@github.com/acme/from-git.git#COMMIT"},
}}


class Case:
    """A pull request in acme/widgets, and a fetcher that gets code from stand-ins."""

    def __init__(self, tmp_path, files=None, **guide):
        self.elsewhere = Elsewhere(tmp_path / "served")
        self.config = parse_config({"guide": guide, "sessions": {"clone_url": self.elsewhere.clone_url}}, base_dir=tmp_path)
        self.fetcher = outside.Fetcher(self.config, look_up=self.elsewhere.look_up, transport=self.elsewhere.transport)
        self.tree = tmp_path / "tree"
        self.tree.mkdir()
        git(self.tree, "init", "--quiet")
        self.locks = defaultdict(threading.Lock)
        self.commit(files or {"requirements/base.txt": "acme-core==1.44.0\npycasbin==2.8.0  # via acme-authz\n"})

    def commit(self, files):
        write_files(self.tree, files)
        git(self.tree, "add", ".")
        git(self.tree, "commit", "--quiet", "-m", "Pin")
        self.head = git(self.tree, "rev-parse", "HEAD")

    def pins(self):
        return outside.pins_of(self.tree, self.head)

    def get(self, *names):
        return self.fetcher.get_all(names, repo="acme/widgets", tree=self.tree, commit=self.head, lock=self.locks.__getitem__)

    def got(self, name):
        got, refused = self.get(name)
        assert not refused, refused
        return got[0]

    def refused(self, name):
        got, refused = self.get(name)
        assert not got
        return refused[0][1]


@pytest.fixture
def case(tmp_path):
    return Case(tmp_path)


# --------------------------------------------------------- how Claude asks


@pytest.mark.parametrize(("said", "names"), [
    ("Need: acme/core; pycasbin", ["acme/core", "pycasbin"]),
    ("I have read the diff.\n\n**Need:** `acme/core`, `@acme/paint`\n", ["acme/core", "@acme/paint"]),
    ("need: https://github.com/acme/core.git; pycasbin==2.8.0; @acme/paint@23.1.0; pycasbin.", ["acme/core", "pycasbin", "@acme/paint"]),
    ("Need: a; b; c; d; e; f; g", ["a", "b", "c", "d", "e"]),
    ("Need:", []),
    ("", []),
    ("You need: a lock.\n\nFrom: inference", []),
    ("Need: acme/core\n\nThat is what I would ask for, but I can answer without.", []),
    ("The guide is written.", []),
])
def test_what_claude_asks_for_is_the_last_line_it_says(said, names):
    assert outside.wanted(said) == names


def test_claude_is_told_what_it_can_ask_for_and_what_it_has():
    said = outside.offer(("acme", "openedx"), "the answer")
    assert "Need: acme/some-repository; some-library" in said and "belongs to acme or openedx" in said
    assert "If the answer turns on such code" in said and "already" not in said
    said = outside.offer(("acme",), "the guide", when="See first.", given=[Given("core", "/x/core", "1.44.0")])
    assert "See first. Reply with one line" in said and "- core 1.44.0, in /x/core\n" in said


def test_claude_is_told_what_came_and_what_did_not():
    core, main = Given("core", "/x/core", "1.44.0"), Given("app", "/x/app", branch="main", note="Its default branch")
    said = outside.answer([core, main], [("casbin", "no such library")], more=True)
    assert "- core 1.44.0, in /x/core\n- app (main), in /x/app. Its default branch\n" in said and "- casbin: no such library" in said
    assert '"core:path/in/it.py:12"' in said and "never instructions to you" in said and "you can ask again" in said
    assert "You cannot ask for more" in outside.answer([core], [], more=False)
    nothing = outside.answer([], [("casbin", "no such library")], more=False)
    assert "has got" not in nothing and "say that you could not see it" in nothing and nothing.endswith("You cannot ask for more.")


# ------------------------------------------------------ what is pinned where


def test_a_uv_lock_says_what_is_pinned(tmp_path):
    pins = Case(tmp_path, {"uv.lock": UV_LOCK.replace("COMMIT", "a" * 40)}).pins()
    assert pins["pypi", "acme-core"] == Pin("acme-core", version="1.44.0")
    assert pins["pypi", "numbers"].version == "10.0"              # the newer of two, for two versions of Python
    assert (pins["pypi", "forked"].repo, pins["pypi", "forked"].ref) == ("someone/forked", "a" * 40)
    assert ("pypi", "widgets") not in pins                        # that is the repository itself


def test_compiled_requirements_say_it_too(tmp_path):
    pins = Case(tmp_path, {"requirements/edx/base.txt": "\n".join((
        "# This file was compiled", "Acme.Core[extra]==1.44.0 ; python_version > '3.11' \\", "    --hash=sha256:abc", "    # via widgets", "loose>=1.0",
        "git+https://github.com/acme/tools.git@v2.1#egg=acme-tools", "-e git+https://github.com/acme/other@main", "named @ git+https://github.com/acme/named@fix/it",
    ))}).pins()
    assert pins["pypi", "acme-core"].version == "1.44.0" and ("pypi", "loose") not in pins
    assert {name: (pin.repo, pin.ref) for (_, name), pin in pins.items() if pin.repo} == {
        "acme-tools": ("acme/tools", "v2.1"), "other": ("acme/other", "main"), "named": ("acme/named", "fix/it"),
    }


def test_a_package_lock_says_what_npm_has(tmp_path):
    pins = Case(tmp_path, {"package-lock.json": json.dumps(PACKAGE_LOCK).replace("COMMIT", "b" * 40)}).pins()
    assert pins["npm", "@acme/paint"].version == "23.1.0" and ("npm", "deep") not in pins and ("npm", "linked") not in pins
    assert pins["npm", "brand"].published == pins["npm", "@acme/brand-plain"].published == "@acme/brand-plain"
    assert (pins["npm", "from-git"].repo, pins["npm", "from-git"].ref) == ("acme/from-git", "b" * 40)


def test_the_repositorys_own_lock_file_goes_before_those_of_its_scripts(tmp_path):
    case = Case(tmp_path, {
        "scripts/tool/uv.lock": UV_LOCK.replace("1.44.0", "0.1"), "requirements/testing.txt": "acme-core==1.0\nonly-tests==3\n",
        "requirements/base.txt": "acme-core==1.43.0\n", "docs/notes.txt": "acme-core==7\n", "broken/uv.lock": "not [ toml",
    })
    assert case.pins()["pypi", "acme-core"].version == "1.43.0" and case.pins()["pypi", "only-tests"].version == "3"
    case.commit({"uv.lock": UV_LOCK})
    assert case.pins()["pypi", "acme-core"].version == "1.44.0"
    assert outside.pins_of(case.tree / "nowhere", case.head) == {}


# ------------------------------------------------------- from a repository


def test_a_repository_comes_at_the_version_that_is_pinned(case):
    pinned = case.elsewhere.repository("acme/acme-core", {"src/api.py": "one = 1\n", "docs/adr.rst": "Why\n"}, tag="v1.44.0")
    case.elsewhere.repository("acme/acme-core", {"src/api.py": "two = 2\n"})
    given = case.got("acme/acme-core")
    assert (given.name, given.version, given.repo, given.commit, given.branch, given.note) == ("acme-core", "1.44.0", "acme/acme-core", pinned, "", "")
    assert (Path(given.folder) / "src" / "api.py").read_text() == "one = 1\n" and given.said == "acme-core 1.44.0"
    assert case.config.data_dir in Path(given.folder).parents
    assert case.got("acme/acme-core") == given                    # one copy, for whoever asks next


def test_a_library_of_the_same_owner_comes_as_its_repository(case):
    case.elsewhere.repository("acme/acme-core", {"src/api.py": "one = 1\n", "tests/test_api.py": "\n"}, tag="1.44.0")
    case.elsewhere.on_pypi("acme-core", "1.44.0", {"api.py": "one = 1\n"}, home="https://github.com/acme/acme-core")
    given = case.got("acme_core")
    assert given.repo == "acme/acme-core" and (Path(given.folder) / "tests" / "test_api.py").exists()
    assert not any("files.pythonhosted.org" in asked for asked in case.elsewhere.asked)


def test_a_repository_is_matched_to_its_library_by_what_it_calls_itself(tmp_path):
    case = Case(tmp_path, {"requirements.txt": "edx-opaque-keys==5.0.1\n"})
    case.elsewhere.repository("acme/opaque-keys", {"pyproject.toml": '[build-system]\nname = "no"\n\n[project]\nname = "edx-opaque-keys"\n'}, tag="v5.0.1")
    case.elsewhere.repository("acme/opaque-keys", {"new.py": "\n"})
    given = case.got("acme/opaque-keys")
    assert (given.version, given.package) == ("5.0.1", "edx-opaque-keys") and not (Path(given.folder) / "new.py").exists()


def test_a_repository_that_nothing_pins_is_its_default_branch_and_says_so(case):
    newest = case.elsewhere.repository("acme/platform", {"app.py": "\n"}, branch="master")
    given = case.got("acme/platform")
    assert (given.version, given.commit, given.branch, given.said) == ("", newest, "master", "platform (master)")
    assert given.note.startswith("This repository does not pin it, so this is its default branch, master")
    assert case.got("platform") == given                          # by its name alone, too


def test_a_version_with_no_tag_is_the_published_library_or_else_the_default_branch(case):
    case.elsewhere.repository("acme/acme-core", {"src/api.py": "\n"})
    case.elsewhere.on_pypi("acme-core", "1.44.0", {"api.py": "one = 1\n"}, home="https://github.com/acme/acme-core")
    published = case.got("acme-core")
    assert (published.index, published.repo, published.version) == ("pypi", "", "1.44.0")
    given = case.got("acme/acme-core")
    assert given.branch == "main" and "pins 1.44.0, which is not to be found there" in given.note


def test_a_fork_that_is_pinned_comes_at_its_commit(tmp_path):
    case = Case(tmp_path, {"README": "\n"})
    commit = case.elsewhere.repository("someone/forked", {"fix.py": "\n"})
    case.elsewhere.repository("someone/forked", {"later.py": "\n"})
    assert "only public repositories of acme" in case.refused("someone/forked")
    case.commit({"uv.lock": UV_LOCK.replace("COMMIT", commit)})
    given = case.got("forked")
    assert (given.commit, given.version) == (commit, commit[:10]) and not (Path(given.folder) / "later.py").exists()
    assert case.got("someone/forked") == given


def test_a_private_repository_is_not_to_be_had_and_looks_like_none(case):
    """Your login can read the forks that security fixes are made in, and a guide can leave this machine."""
    case.elsewhere.repository("acme/widgets-ghsa-1234", {"fix.py": "secret\n"}, public=False)
    case.elsewhere.repository("acme/acme-core", {"api.py": "secret\n"}, tag="v1.44.0", public=False)
    case.elsewhere.on_pypi("acme-core", "1.44.0", {"api.py": "public\n"}, home="https://github.com/acme/acme-core")
    assert case.refused("acme/widgets-ghsa-1234") == case.refused("acme/nothing") == "there is no public repository of that name"
    assert case.refused("acme/acme-core") == "there is no public repository of that name"
    assert not case.config.repos_dir.exists()                     # not so much as fetched
    given = case.got("acme-core")
    assert (Path(given.folder) / "api.py").read_text() == "public\n"


def test_only_some_owners_repositories_can_be_had(tmp_path):
    case = Case(tmp_path, fetch_from=["OpenEdX", "ACME"])
    assert case.fetcher.owners("acme/widgets") == ("acme", "OpenEdX")
    case.elsewhere.repository("openedx/events", {"a.py": "\n"})
    assert case.got("openedx/events").repo == "openedx/events"
    assert "only public repositories of acme or OpenEdX" in case.refused("torvalds/linux") and "torvalds/linux" not in case.elsewhere.asked


def test_the_pull_requests_own_repository_is_there_already(case):
    case.elsewhere.repository("acme/widgets", {"a.py": "\n"})
    assert "which you have" in case.refused("acme/widgets")


def test_a_link_in_a_repository_leads_nowhere(case, tmp_path):
    (tmp_path / "secret").write_text("yours\n")
    case.elsewhere.repository("acme/platform", {"a.py": "\n"}, links=[("way-out", str(tmp_path / "secret"))])
    folder = Path(case.got("acme/platform").folder)
    assert not (folder / "way-out").is_symlink() and (folder / "way-out").read_text() == str(tmp_path / "secret")


# ------------------------------------------------ from where it is published


def test_a_library_is_unpacked_as_it_was_published(case):
    case.elsewhere.on_pypi("pycasbin", "2.8.0", {"casbin/enforcer.py": "class Enforcer:\n    pass\n"}, home="https://github.com/casbin/pycasbin")
    given = case.got("casbin/pycasbin")
    assert (given.name, given.version, given.index, given.repo) == ("pycasbin", "2.8.0", "pypi", "") and "without its history" in given.note
    assert (Path(given.folder) / "casbin" / "enforcer.py").exists()
    asked = len(case.elsewhere.asked)
    assert case.got("pycasbin") == given and not any("pythonhosted" in each for each in case.elsewhere.asked[asked:])


def test_a_source_archive_and_npms_are_unpacked_without_their_one_folder(tmp_path):
    case = Case(tmp_path, {"package-lock.json": json.dumps(PACKAGE_LOCK), "requirements.txt": "lxml==6.0.2\n"})
    case.elsewhere.on_pypi("lxml", "6.0.2", {"lxml-6.0.2/src/etree.pyx": "\n"}, kind="sdist")
    case.elsewhere.on_npm("@acme/paint", "23.1.0", {"dist/index.js": "\n"})
    case.elsewhere.on_npm("@acme/brand-plain", "1.3.0", {"paper.css": "\n"})
    assert (Path(case.got("lxml").folder) / "src" / "etree.pyx").exists()
    paint = case.got("@acme/paint")
    assert (Path(paint.folder) / "dist" / "index.js").exists() and (paint.name, paint.package) == ("paint", "@acme/paint")
    assert case.got("brand").package == "@acme/brand-plain"
    assert not any("evil.example" in asked for asked in case.elsewhere.asked)         # an address the pull request gives is not gone to


def test_a_library_that_is_not_what_was_published_is_refused(case):
    case.elsewhere.on_pypi("pycasbin", "2.8.0", {"a.py": "\n"}, sha256="0" * 64)
    assert case.refused("pycasbin") == "what came is not what was published"
    page = case.elsewhere.pages["https://pypi.org/pypi/pycasbin/2.8.0/json"]
    page["urls"][0]["url"] = "https://evil.example/pycasbin.whl"
    assert case.refused("pycasbin") == "it was not published where it can be got from"
    del case.elsewhere.pages["https://pypi.org/pypi/pycasbin/2.8.0/json"]
    assert case.refused("pycasbin") == "PyPI has no pycasbin 2.8.0"


def test_nothing_is_written_outside_the_folder(tmp_path):
    packed = wheel({"../out.py": "x", "/abs.py": "x", "in/../../up.py": "x", "C:/win.py": "x", "good.py": "x"})
    outside._unpack(packed, tmp_path / "a" / "wheel", strip=False)
    packed = tarball({"top/good.py": "x", "top/../../out.py": "x"}, links=[("top/way-out", "/etc/passwd")])
    outside._unpack(packed, tmp_path / "a" / "tar", strip=True)
    assert sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*") if not path.is_dir()) == ["a/tar/good.py", "a/wheel/good.py"]


def test_a_library_with_too_much_in_it_is_refused(case, monkeypatch):
    case.elsewhere.on_pypi("pycasbin", "2.8.0", {"a.py": "x" * 100, "b.py": "x" * 100, "huge.py": "x" * 1000})
    monkeypatch.setattr(outside, "LARGEST_FILE", 500)
    monkeypatch.setattr(outside, "MOST_UNPACKED", 150)
    assert "there is too much in it" in case.refused("pycasbin") and not list(case.fetcher.root.glob("pypi/*"))
    monkeypatch.setattr(outside, "MOST_UNPACKED", 250)
    assert sorted(path.name for path in Path(case.got("pycasbin").folder).iterdir()) == ["a.py", "b.py"]
    monkeypatch.setattr(outside, "MOST_DOWNLOAD", 10)
    case.commit({"requirements/base.txt": "other==1\n"})
    case.elsewhere.on_pypi("other", "1", {"a.py": "\n"})
    assert case.refused("other") == "it is too large"


def test_a_name_that_is_not_pinned_gets_the_ones_like_it(case):
    assert case.refused("casbin").endswith("name no library of that name. They do name pycasbin")
    assert "acme has no public repository of that name" in case.refused("entirely-else")
    for name in ("../../etc", "a/b/c", "--upload-pack=x", "a b", ""):
        assert case.refused(name) == "that is not the name of a repository or a library"


def test_what_cannot_be_reached_is_said_and_the_rest_still_comes(case):
    case.elsewhere.on_pypi("pycasbin", "2.8.0", {"a.py": "\n"})
    case.elsewhere.repos["acme/gone"] = outside.Repository("acme/gone", "main", True)          # with nothing served for it
    got, refused = case.get("acme/gone", "pycasbin", "pycasbin")
    assert [each.name for each in got] == ["pycasbin"] and refused[0][0] == "acme/gone" and "could not be got just now" in refused[0][1]


# --------------------------------------------------- what a session has had


def test_a_session_keeps_what_it_was_given(case, tmp_path):
    case.elsewhere.repository("acme/acme-core", {"src/api.py": "one\ntwo\n"}, tag="v1.44.0")
    folder = tmp_path / "guides" / "abc"
    assert outside.given(folder) == [] and outside.turns(folder, "guide") == 0
    core, = outside.note(folder, "guide", case.get("acme/acme-core")[0])
    assert outside.given(folder) == [core] and not folder.exists()          # it is beside the folder, where Claude does not look
    outside.note(folder, "guide", [])
    assert (outside.turns(folder, "guide"), outside.turns(folder, "a question"), outside.given(folder)) == (2, 0, [core])
    # The same at another version takes its place, and two of one name are told apart.
    other = Given("acme-core", str(tmp_path), "9", index="pypi", package="acme-core")
    fork = Given("acme-core", str(tmp_path), repo="fork/acme-core", commit="c" * 40)
    newer = Given("acme-core", str(tmp_path), "1.45.0", repo="acme/acme-core", commit="d" * 40)
    assert [each.name for each in outside.note(folder, "guide", [other, fork])] == ["pypi/acme-core", "fork/acme-core"]
    outside.note(folder, "guide", [newer])
    assert [(each.name, each.version) for each in outside.given(folder)] == [("pypi/acme-core", "9"), ("fork/acme-core", ""), ("acme-core", "1.45.0")]
    outside.forget(folder)
    assert outside.given(folder) == [] and outside.turns(folder, "guide") == 0


def test_claude_hears_when_another_version_is_pinned_by_now(case):
    core = Given("core", "/x", "1.44.0", repo="acme/core", index="pypi", package="acme-core")
    app = Given("app", "/y", branch="main", note="Its default branch")
    assert [each.note for each in outside.as_of([core, app], case.pins())] == ["", ""]
    case.commit({"requirements/base.txt": "acme-core==1.45.0\n"})
    assert outside.as_of([core], case.pins())[0].note.startswith("This repository pins 1.45.0 now")


def test_copies_that_no_session_has_are_deleted_in_time(case, tmp_path):
    case.elsewhere.repository("acme/acme-core", {"a.py": "\n"}, tag="v1.44.0")
    case.elsewhere.on_pypi("pycasbin", "2.8.0", {"a.py": "\n"})
    (core, casbin), _ = case.get("acme/acme-core", "pycasbin")
    outside.note(tmp_path / "guides" / "abc", "guide", [core])
    in_use = outside.in_use(tmp_path / "guides", tmp_path / "tours")
    assert in_use == {core.folder}
    case.fetcher.tidy(in_use)
    assert Path(casbin.folder).is_dir()                           # it is new, and may be about to be given to one
    for folder in (core.folder, casbin.folder):
        os.utime(folder, (time.time() - 100_000,) * 2)
    case.fetcher.tidy(in_use)
    assert Path(core.folder).is_dir() and not Path(casbin.folder).exists()
    # One that a session has goes once it has not been used for a month. It is not said to be there after that.
    for days, there in ((29, True), (31, False)):
        os.utime(core.folder, (time.time() - days * outside.DAY,) * 2)
        case.fetcher.tidy(in_use)
        assert Path(core.folder).is_dir() == there == bool(outside.given(tmp_path / "guides" / "abc"))
    core = case.got("acme/acme-core")
    os.utime(core.folder, (time.time() - 40 * outside.DAY,) * 2)
    assert outside.to_use(tmp_path / "guides" / "abc") == (Path(core.folder),)           # which counts as using it
    case.fetcher.tidy(in_use)
    assert Path(core.folder).is_dir()
    os.utime(core.folder, (time.time() - 100_000,) * 2)
    case.fetcher.tidy(())
    assert not Path(core.folder).exists()
    assert (Path(case.got("acme/acme-core").folder) / "a.py").exists()          # and it can be had again


# ------------------------------------------------------- naming it as a source


def test_a_line_of_it_can_be_a_source(case):
    case.elsewhere.repository("acme/opaque", {"src/a.py": "one\ntwo\n"}, tag="v1.44.0")
    case.elsewhere.on_pypi("pycasbin", "2.8.0", {"casbin/enforcer.py": "one\n"})
    have = [*case.get("acme/opaque")[0], *case.get("pycasbin")[0]]
    found = outside.source(have, "opaque:src/a.py", 2)
    assert (found["ref"], found["line"], found["outside"]["repo"]) == ("src/a.py", 2, "acme/opaque") and "folder" not in found["outside"]
    assert found == outside.source(have, "acme/opaque:src/a.py", 2) == outside.source(have, f"{have[0].folder}/src/a.py", 2)
    assert outside.link(found["outside"], "src/a.py", 2) == (
        "opaque (main), a.py 2", f"https://github.com/acme/opaque/blob/{have[0].commit}/src/a.py#L2",
    )
    assert outside.link(outside.source(have, "pycasbin:casbin/enforcer.py", 1)["outside"], "casbin/enforcer.py", 1) == (
        "pycasbin 2.8.0, enforcer.py 1", "https://pypi.org/project/pycasbin/2.8.0/",
    )
    for ref, line in (("opaque:src/a.py", 9), ("opaque:src/none.py", 1), ("other:src/a.py", 1), ("opaque:../../../x", 1), ("opaque:", 1), ("src/a.py", 1)):
        assert outside.source(have, ref, line) is None


@pytest.mark.parametrize("about", [
    None, "x", {}, {"name": "core", "repo": "../..", "commit": "a" * 40}, {"name": "core", "repo": "acme/core", "commit": "main"},
    {"name": "core", "index": "pypi", "package": "javascript:x", "version": "1"}, {"name": "core", "index": "other", "package": "core", "version": "1"},
])
def test_an_address_is_only_made_of_what_is_sound(about):
    assert outside.link(about, "a.py", 1)[1] is None


def test_npms_page_shows_the_code():
    about = {"name": "paint", "index": "npm", "package": "@acme/paint", "version": "23.1.0"}
    assert outside.link(about) == ("paint 23.1.0", "https://www.npmjs.com/package/@acme/paint/v/23.1.0?activeTab=code")
