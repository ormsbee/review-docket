"""Stand-ins for the places that code from outside a pull request's repository comes from: GitHub, PyPI, and npm."""

import base64
import hashlib
import io
import json
import tarfile
import zipfile

import httpx

from review_docket.outside import Repository

from .guide_case import git, write_files


def wheel(files):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return packed.getvalue()


def tarball(files, links=()):
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as archive:
        for name, text in files.items():
            about = tarfile.TarInfo(name)
            about.size = len(text.encode())
            archive.addfile(about, io.BytesIO(text.encode()))
        for name, to in links:
            about = tarfile.TarInfo(name)
            about.type, about.linkname = tarfile.SYMTYPE, to
            archive.addfile(about)
    return packed.getvalue()


class Elsewhere:
    """What there is outside the repository, and what was asked of it. Nothing here reaches the network."""

    def __init__(self, folder):
        self.folder = folder
        self.repos = {}                # by name in lowercase: what GitHub says of each
        self.pages = {}                # by address
        self.asked = []                # what was asked of GitHub, PyPI, and npm, in order

    @property
    def clone_url(self):
        return f"file://{self.folder}/{{repo}}.git"

    def repository(self, full, files, *, tag="", public=True, branch="main", links=()):
        """Another commit on a repository's default branch, which is made if there is none."""
        served, work = self.folder / f"{full}.git", self.folder / "work" / full
        if not work.exists():
            work.mkdir(parents=True)
            git(work, "init", "--quiet", f"--initial-branch={branch}")
            served.parent.mkdir(parents=True, exist_ok=True)
            git(work, "init", "--quiet", "--bare", str(served))
            git(served, "config", "uploadpack.allowFilter", "true")
            git(served, "config", "uploadpack.allowAnySHA1InWant", "true")
        write_files(work, files)
        for name, to in links:
            (work / name).symlink_to(to)
        git(work, "add", ".")
        git(work, "commit", "--quiet", "-m", tag or "More")
        if tag:
            git(work, "tag", "-a", tag, "-m", tag)
        git(work, "push", "--quiet", "--tags", str(served), branch)
        self.repos[full.lower()] = Repository(full, branch, public)
        return git(work, "rev-parse", "HEAD")

    def look_up(self, full):
        self.asked.append(full)
        return self.repos.get(full.lower())

    def on_pypi(self, name, version, files, *, home="", kind="wheel", sha256=""):
        packed = wheel(files) if kind == "wheel" else tarball(files)
        filename = f"{name}-{version}-py3-none-any.whl" if kind == "wheel" else f"{name}-{version}.tar.gz"
        address = f"https://files.pythonhosted.org/packages/{filename}"
        self.pages[address] = packed
        self.pages[f"https://pypi.org/pypi/{name}/{version}/json"] = {
            "info": {"name": name, "version": version, "project_urls": {"Homepage": home} if home else None},
            "urls": [{"filename": filename, "url": address, "size": len(packed), "packagetype": "bdist_wheel" if kind == "wheel" else "sdist",
                      "digests": {"sha256": sha256 or hashlib.sha256(packed).hexdigest()}}],
        }

    def on_npm(self, name, version, files, *, home=""):
        packed = tarball({f"package/{path}": text for path, text in files.items()})
        address = f"https://registry.npmjs.org/{name}/-/it-{version}.tgz"
        self.pages[address] = packed
        self.pages[f"https://registry.npmjs.org/{name}/{version}"] = {
            "name": name, "version": version, "repository": {"type": "git", "url": f"git+{home}.git"} if home else None,
            "dist": {"tarball": address, "integrity": "sha512-" + base64.b64encode(hashlib.sha512(packed).digest()).decode()},
        }

    @property
    def transport(self):
        def answer(request):
            address = str(request.url).replace("%2F", "/")
            self.asked.append(address)
            found = self.pages.get(address)
            if found is None:
                return httpx.Response(404)
            return httpx.Response(200, content=found if isinstance(found, bytes) else json.dumps(found).encode())
        return httpx.MockTransport(answer)
