import os
import shutil
import subprocess
from pathlib import Path

import pytest

from rootcause.adapters.local_git import (
    GitReadLimits,
    LocalGitRepositoryReader,
    LocalRepositoryRegistration,
)
from rootcause.application import repository as a
from rootcause.domain import repository as r

GIT = Path("/Library/Developer/CommandLineTools/usr/bin/git")
if not GIT.exists():
    GIT = Path(shutil.which("git")).resolve()
ID = r.RepositoryId("fixture")


def git(path, *args):
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(path.parent),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_DATE="2000-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2000-01-01T00:00:00Z",
        GIT_ALLOW_PROTOCOL="",
    )
    return (
        subprocess.check_output(
            [
                GIT,
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgSign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=path,
            env=env,
        )
        .strip()
        .decode()
    )


def commit(p):
    git(p, "add", "-A")
    git(p, "commit", "--allow-empty", "-qm", "fixture")
    return r.CommitId(git(p, "rev-parse", "HEAD"))


@pytest.fixture
def repo(tmp_path):
    p = tmp_path.resolve() / "repo"
    p.mkdir()
    git(p, "init", "-q", "-b", "main", "--template=")
    root = commit(p)
    (p / "file").write_bytes(b"first")
    first = commit(p)
    git(p, "tag", "-a", "v1", "-m", "tag")
    git(p, "tag", "light")
    git(p, "tag", "main")
    return p, root, first


def reader(p, *ids, **limits):
    return LocalGitRepositoryReader(
        [LocalRepositoryRegistration(ID, p, frozenset(ids))],
        GIT,
        GitReadLimits(**limits),
    )


def request(name):
    return a.RevisionRequest(
        ID, r.RevisionSelector(name) if isinstance(name, str) else name
    )


def test_resolution(repo, monkeypatch):
    from rootcause.adapters.local_git.runner import Session

    p, root, first = repo
    rd = reader(p, first)
    rev = r.RepositoryRevision(ID, first)
    for name in (first, "HEAD", "refs/heads/main", "refs/tags/main", "light", "v1"):
        assert rd.resolve_revision(request(name)) == rev
    assert (
        rd.resolve_revision(request("main")).reason == a.AvailabilityReason.UNSUPPORTED
    )
    assert rd.resolve_revision(request("absent")).reason == a.AvailabilityReason.MISSING
    git(p, "branch", "denied", root.value)
    monkeypatch.setattr(
        Session, "read", lambda *args: pytest.fail("unauthorized content")
    )
    for name in ("denied", root):
        assert (
            rd.resolve_revision(request(name)).reason
            == a.AvailabilityReason.INACCESSIBLE
        )
    denied = r.RepositoryRevision(ID, root)
    for result in (
        rd.read_commit(denied),
        rd.list_files(denied),
        rd.read_source(r.RepositorySourceRef(denied, r.RepositoryPath("file"))),
    ):
        assert result.reason == a.AvailabilityReason.INACCESSIBLE


@pytest.mark.parametrize("pack", [False, True])
def test_walk(repo, pack):
    p, root, first = repo
    git(p, "checkout", "-qb", "side")
    (p / "side").write_bytes(b"x")
    side = commit(p)
    git(p, "checkout", "-q", "main")
    files = {
        "file": b"new\x00\xff\r\n",
        "space name": b"",
        "--help": b"option",
        "sub/雪": b"snow",
        "[x]*": b"glob",
    }
    for name, body in files.items():
        (p / name).parent.mkdir(exist_ok=True)
        (p / name).write_bytes(body)
    second = commit(p)
    git(p, "merge", "-qm", "merge", "side")
    merge = r.CommitId(git(p, "rev-parse", "HEAD"))
    if pack:
        git(p, "gc", "--prune=now")
        assert list((p / ".git/objects/pack").glob("*.pack"))
    rd = reader(p, root, first, merge)

    def rev(c):
        return r.RepositoryRevision(ID, c)

    assert rd.resolve_revision(request("v1")) == rev(first)
    assert rd.read_commit(rev(root)) == r.CommitMetadata(rev(root), ())
    assert rd.list_files(rev(root)) == r.RepositoryListing(rev(root), ())
    assert rd.read_commit(rev(merge)) == r.CommitMetadata(
        rev(merge), (rev(second), rev(side))
    )
    pinned = rd.resolve_revision(request("HEAD"))
    (p / "file").write_bytes(b"dirty")
    commit(p)
    (p / "file").write_bytes(b"dirtier")
    assert (
        rd.resolve_revision(request("HEAD")).reason == a.AvailabilityReason.INACCESSIBLE
    )
    files["side"] = b"x"
    assert rd.list_files(pinned) == r.RepositoryListing(
        rev(merge), tuple(map(r.RepositoryPath, sorted(files)))
    )
    for name, body in files.items():
        ref = r.RepositorySourceRef(pinned, r.RepositoryPath(name))
        assert rd.read_source(ref) == r.SourceContent(ref, body)
    assert (
        rd.read_source(r.RepositorySourceRef(rev(first), r.RepositoryPath("file"))).data
        == b"first"
    )


def snapshot(p):
    return {
        str(f.relative_to(p)): (
            f.lstat().st_mode,
            f.read_bytes() if f.is_file() else None,
        )
        for f in p.rglob("*")
    }


def test_isolation_and_unchanged(repo, monkeypatch):
    p, root, first = repo
    marker = p.parent / "marker"
    hook = p / ".git/hooks/post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
    hook.chmod(0o755)
    for key in (
        "core.fsmonitor",
        "diff.external",
        "filter.fake.smudge",
        "credential.helper",
    ):
        git(p, "config", key, str(hook))
    (p / ".gitattributes").write_text("* filter=fake diff=fake\n")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", "/invalid")
    monkeypatch.setenv("GIT_TRACE", str(marker))
    monkeypatch.setenv("TMPDIR", str(p))
    monkeypatch.setenv("GIT_ALTERNATE_OBJECT_DIRECTORIES", str(p))
    before = snapshot(p)
    rd = reader(p, first)
    rev = rd.resolve_revision(request("HEAD"))
    assert rd.read_commit(rev).parents == (r.RepositoryRevision(ID, root),)
    assert rd.list_files(rev).paths == (r.RepositoryPath("file"),)
    ref = r.RepositorySourceRef(rev, r.RepositoryPath("file"))
    assert rd.read_source(ref).data == b"first"
    assert (
        rd.read_source(r.RepositorySourceRef(rev, r.RepositoryPath("gone"))).reason
        == a.AvailabilityReason.MISSING
    )
    assert not marker.exists()
    assert snapshot(p) == before


@pytest.mark.parametrize(
    "path",
    [
        "objects/info/alternates",
        "objects/info/http-alternates",
        "objects/pack/bad.promisor",
        "commondir",
        "shallow",
        "refs/replace",
        "info/grafts",
    ],
)
def test_storage(repo, path):
    p, _, first = repo
    rd = reader(p, first)
    target = p / ".git" / path
    target.parent.mkdir(exist_ok=True)
    target.write_text("private-canary")
    result = rd.resolve_revision(request(first))
    assert result.reason == a.AvailabilityReason.UNSUPPORTED
    assert "private-canary" not in repr(result)
    with pytest.raises(ValueError):
        reader(p, first)


@pytest.mark.parametrize(
    "path", [".git/info", ".git/objects/info", ".git/refs/heads", ".git/objects"]
)
def test_link_escape(repo, path):
    p, _, first = repo
    rd = reader(p, first)
    target = p / path
    target.mkdir(exist_ok=True)
    other = p.parent / "other"
    target.rename(other)
    target.symlink_to(other)
    assert (
        rd.resolve_revision(request("HEAD")).reason == a.AvailabilityReason.INACCESSIBLE
    )


def test_identity_and_absence(repo):
    p, _, first = repo
    unknown = r.CommitId("2" * 40)
    rd = reader(p, first, unknown)
    assert rd.resolve_revision(request(unknown)) == a.RepositoryUnavailable(
        a.RepositoryResource.REVISION, request(unknown), a.AvailabilityReason.MISSING
    )
    rev = r.RepositoryRevision(ID, first)
    old = p.rename(p.parent / "old")
    assert rd.read_commit(rev) == a.RepositoryUnavailable(
        a.RepositoryResource.REPOSITORY, ID, a.AvailabilityReason.MISSING
    )
    shutil.copytree(old, p)
    assert rd.read_commit(rev).reason == a.AvailabilityReason.INACCESSIBLE
    with pytest.raises(ValueError):
        reader(p, first, process_seconds=0)


def test_repository_policy(repo):
    p, root, first = repo
    other = r.RepositoryId("other")
    dest = shutil.copytree(p, p.parent / "copy")
    reg = LocalRepositoryRegistration(ID, p, frozenset({first}))
    reg2 = LocalRepositoryRegistration(other, dest, frozenset({root}))
    rd = LocalGitRepositoryReader([reg, reg2], GIT)
    assert (
        rd.read_commit(r.RepositoryRevision(other, first)).reason
        == a.AvailabilityReason.INACCESSIBLE
    )
    assert (
        rd.read_commit(r.RepositoryRevision(r.RepositoryId("unknown"), root)).reason
        == a.AvailabilityReason.INACCESSIBLE
    )
    with pytest.raises(ValueError):
        LocalGitRepositoryReader([reg, reg], GIT)
    with pytest.raises(ValueError):
        LocalGitRepositoryReader(
            [reg, LocalRepositoryRegistration(other, p, frozenset({root}))], GIT
        )


@pytest.mark.parametrize("feature", ["link", "submodule", "unsupported"])
def test_listing_unsupported(repo, feature):
    p, root, first = repo
    if feature == "link":
        (p / "z").symlink_to("file")
    elif feature == "submodule":
        git(p, "update-index", "--add", "--cacheinfo", f"160000,{root.value},z")
    else:
        (p / "bad:name").write_bytes(b"bad")
    if feature == "submodule":
        git(p, "commit", "-qm", "gitlink")
        last = r.CommitId(git(p, "rev-parse", "HEAD"))
    else:
        last = commit(p)
    rd = reader(p, last)
    rev = r.RepositoryRevision(ID, last)
    assert rd.list_files(rev).reason == a.AvailabilityReason.UNSUPPORTED
    assert (
        rd.read_source(r.RepositorySourceRef(rev, r.RepositoryPath("file"))).data
        == b"first"
    )
    if feature != "unsupported":
        assert (
            rd.read_source(r.RepositorySourceRef(rev, r.RepositoryPath("z"))).reason
            == a.AvailabilityReason.UNSUPPORTED
        )


def test_no_blob_listing(repo):
    p, _, first = repo
    oid = git(p, "rev-parse", "HEAD:file")
    rd = reader(p, first)
    (p / ".git/objects" / oid[:2] / oid[2:]).rename(p.parent / "saved")
    rev = r.RepositoryRevision(ID, first)
    assert rd.list_files(rev).paths == (r.RepositoryPath("file"),)
    assert (
        rd.read_source(r.RepositorySourceRef(rev, r.RepositoryPath("file"))).reason
        == a.RepositoryFailureReason.INVALID_RESPONSE
    )


def test_budget_and_preflight(repo, monkeypatch):
    p, _, first = repo
    rev = r.RepositoryRevision(ID, first)
    ref = r.RepositorySourceRef(rev, r.RepositoryPath("file"))
    for limits in (
        dict(source=4),
        dict(processes=1),
        dict(objects=2),
        dict(stdout=60),
        dict(paths=3),
        dict(entries=1),
    ):
        assert (
            reader(p, first, **limits).read_source(ref).reason
            == a.RepositoryFailureReason.RESOURCE_LIMIT
        )
    rd = reader(p, first, source=5)
    assert rd.read_source(ref).data == b"first"
    monkeypatch.setattr(
        subprocess, "Popen", lambda *args, **kwargs: pytest.fail("dispatched")
    )
    with pytest.raises(ValueError):
        rd.read_source(r.RepositorySourceRef(rev, ref.path, r.LineRange(1, 1)))
    object.__setattr__(ref.path, "value", "../escape")
    with pytest.raises(ValueError):
        rd.read_source(ref)


def test_unsupported_executable(repo):
    p, _, first = repo
    reg = LocalRepositoryRegistration(ID, p, frozenset({first}))
    with pytest.raises(ValueError):
        LocalGitRepositoryReader([reg], Path("/usr/bin/false"))


def test_noncommit_and_tag_authority(repo, monkeypatch):
    from rootcause.adapters.local_git.runner import Session

    p, root, first = repo
    blob = r.CommitId(git(p, "rev-parse", "HEAD:file"))
    git(p, "tag", "noncommit", blob.value)
    git(p, "tag", "-a", "old", root.value, "-m", "old")
    rd = reader(p, first, blob)
    for name in (blob, "noncommit"):
        assert (
            rd.resolve_revision(request(name)).reason
            == a.AvailabilityReason.UNSUPPORTED
        )
    read = Session.read

    def tags_only(s, oid, expected, limit):
        assert expected == "tag"
        return read(s, oid, expected, limit)

    monkeypatch.setattr(Session, "read", tags_only)
    assert (
        rd.resolve_revision(request("old")).reason == a.AvailabilityReason.INACCESSIBLE
    )


def test_case_and_detached(repo):
    p, root, first = repo
    git(p, "checkout", "--detach", "-q", root.value)
    rd = reader(p, root, first)
    assert rd.resolve_revision(request("HEAD")) == r.RepositoryRevision(ID, root)
    assert (
        rd.resolve_revision(request("refs/heads/Main")).reason
        == a.AvailabilityReason.MISSING
    )
    assert (
        rd.resolve_revision(request(r.CommitId("a" * 64))).reason
        == a.AvailabilityReason.UNSUPPORTED
    )


def test_packed_replace_and_format(repo):
    p, root, first = repo
    rd = reader(p, first)
    (p / ".git/packed-refs").write_text(f"{root.value} refs/replace/{first.value}\n")
    assert rd.read_commit(r.RepositoryRevision(ID, first)).parents == (
        r.RepositoryRevision(ID, root),
    )
    git(p, "config", "remote.origin.promisor", "true")
    assert (
        rd.resolve_revision(request(first)).reason == a.AvailabilityReason.UNSUPPORTED
    )


def test_no_incomplete_listing(repo):
    p, _, _ = repo
    (p / "next").write_bytes(b"a")
    last = commit(p)
    rd = reader(p, last, files=1)
    rev = r.RepositoryRevision(ID, last)
    result = rd.list_files(rev)
    a.validate_listing(rev, result)
    assert result == a.RepositoryFailure(
        a.RepositoryResource.FILE_LISTING, rev, a.RepositoryFailureReason.RESOURCE_LIMIT
    )


def test_reconstructed_registration(repo):
    p, _, first = repo
    reg = LocalRepositoryRegistration(ID, p, frozenset({first}))
    object.__setattr__(reg, "authorized_commits", frozenset())
    with pytest.raises(ValueError):
        LocalGitRepositoryReader([reg], GIT)


def test_incomplete_packed_reference(repo):
    p, _, first = repo
    rd = reader(p, first)
    (p / ".git/packed-refs").write_bytes(
        first.value.encode() + b" refs/heads/truncated"
    )
    assert (
        rd.resolve_revision(request("truncated")).reason
        == a.RepositoryFailureReason.INVALID_RESPONSE
    )


@pytest.mark.parametrize(
    "invalid",
    [
        "^{id}\n",
        "# pack-refs with: nonsense\n",
        "# pack-refs with: sorted\n{id} refs/heads/zulu\n",
        "# pack-refs with: peeled\n^{id}\n",
        "{id} refs/tags/test\n^{id}\n^{id}\n",
        "{id} refs/tags/test\n# misplaced\n^{id}\n",
        "{id} refs/heads/other\n{id} refs/heads/other\n",
        "{id} refs/heads/../invalid\n",
        "{id} refs/heads/\n",
        "{id} refs/tags/test\n^bad\n",
    ],
)
def test_malformed_packed_records(repo, invalid):
    p, _, first = repo
    rd = reader(p, first)
    (p / ".git/packed-refs").write_text(
        invalid.format(id=first.value) + f"{first.value} refs/heads/selected\n"
    )
    q = request("selected")
    assert rd.resolve_revision(q) == a.RepositoryFailure(
        a.RepositoryResource.REVISION, q, a.RepositoryFailureReason.INVALID_RESPONSE
    )


def test_packed_hint_cannot_authorize_and_loose_wins(repo):
    p, root, first = repo
    tag = git(p, "rev-parse", "refs/tags/v1")
    git(p, "pack-refs", "--all")
    packed = p / ".git/packed-refs"
    assert f"{tag} refs/tags/v1\n^{first.value}\n" in packed.read_text()
    packed.write_text(packed.read_text().replace("^" + first.value, "^" + root.value))
    rd = reader(p, root)
    assert (
        rd.resolve_revision(request("v1")).reason == a.AvailabilityReason.INACCESSIBLE
    )
    (p / ".git/refs/heads/main").write_text(root.value + "\n")
    assert rd.resolve_revision(request("refs/heads/main")) == r.RepositoryRevision(
        ID, root
    )


def test_inventory_source_binding(repo):
    p, root, first = repo
    rd = reader(p, first)
    rev = r.RepositoryRevision(ID, first)
    assert (
        rd.read_inventory(r.RepositoryRevision(ID, root)).reason
        == a.AvailabilityReason.INACCESSIBLE
    )
    inventory = rd.read_inventory(rev)
    a.validate_inventory_read(rev, inventory)
    (entry,) = inventory.files
    assert entry.mode is r.FileMode.REGULAR
    ref = r.RepositorySourceRef(rev, entry.path)
    result = rd.read_inventory_source(ref, entry.content_id, 5)
    a.validate_inventory_source(ref, entry.content_id, result)
    assert result.source.data == b"first"
    assert (
        rd.read_inventory_source(ref, entry.content_id, 4).reason
        is a.RepositoryFailureReason.RESOURCE_LIMIT
    )
    wrong = r.FileContentId("other")
    assert (
        rd.read_inventory_source(ref, wrong, 5).reason
        is a.RepositoryFailureReason.INVALID_RESPONSE
    )
    with pytest.raises(a.CorrelationError):
        a.validate_inventory_source(ref, wrong, result)


def test_comparison_checks_size_before_blob_query(repo, monkeypatch):
    from rootcause.adapters.local_git.runner import Session

    p, _, first = repo
    rd = reader(p, first)
    rev = r.RepositoryRevision(ID, first)
    (entry,) = rd.read_inventory(rev).files
    original = Session.read

    def bounded(self, oid, kind, limit):
        assert kind != "blob"
        return original(self, oid, kind, limit)

    monkeypatch.setattr(Session, "read", bounded)
    result = rd.read_inventory_source(
        r.RepositorySourceRef(rev, entry.path), entry.content_id, 4
    )
    assert result.reason is a.RepositoryFailureReason.RESOURCE_LIMIT
