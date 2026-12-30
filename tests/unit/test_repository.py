"""FR-005/V-FR-005, NFR-007/V-NFR-007. Structural provenance only."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.domain import repository as r


@pytest.mark.parametrize("name", ["repo_42", "project-1", "service.pricing"])
def test_repository_identity(name):
    repo = r.RepositoryId(name)
    assert repo.value == name and repo != r.RepositoryId(name.upper())
    with pytest.raises(FrozenInstanceError):
        repo.value = "changed"


@pytest.mark.parametrize(
    "name",
    ["", " x", "x ", "x\n", "a/b", "https://host", "..", "-opt", "a\x00b", "a b"],
)
def test_invalid_repository(name):
    with pytest.raises(ValueError):
        r.RepositoryId(name)


@pytest.mark.parametrize(
    "name",
    [
        "HEAD",
        "main",
        "feature/pricing-fix",
        "refs/heads/main",
        "refs/tags/v1.2.0",
        "release_2",
    ],
)
def test_selector(name):
    assert r.RevisionSelector(name).value == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        " main",
        "main ",
        "a\nb",
        "-n",
        "a/-x",
        "a/",
        "/a",
        "a//b",
        "main~1",
        "main^",
        "main:path",
        "a..b",
        "@{1}",
        "a.lock",
        "a.lock/b",
        "a.",
        "a/.hidden",
        "refs/remotes/x",
        "refs/heads",
        "ab12",
        "DEADBEEF",
        "a" * 40,
        "a" * 64,
        "HEAD@{0}",
        "a\\b",
        "a*b",
    ],
)
def test_unsupported_selector(name):
    with pytest.raises(ValueError):
        r.RevisionSelector(name)


@pytest.mark.parametrize("length", [40, 64])
def test_pinned_revision(length):
    commit = r.CommitId("1a" * (length // 2))
    rev = r.RepositoryRevision(r.RepositoryId("one"), commit)
    assert rev != replace(rev, repository_id=r.RepositoryId("two"))
    with pytest.raises(TypeError):
        replace(rev, commit_id=r.RevisionSelector("main"))
    with pytest.raises(TypeError):
        replace(rev, repository_id="one")


@pytest.mark.parametrize(
    "value",
    [
        "HEAD",
        "abc1234",
        "a" * 39,
        "a" * 41,
        "0" * 40,
        "0" * 64,
        "A" * 40,
        "g" * 64,
        "1" * 40 + "\n",
    ],
)
def test_invalid_commit(value):
    with pytest.raises(ValueError):
        replace(r.CommitId("1" * 40), value=value)


@pytest.mark.parametrize("model", ["CommitId", "RevisionSelector", "RepositoryId"])
def test_non_string(model):
    with pytest.raises(TypeError):
        getattr(r, model)(42)


REV = r.RepositoryRevision(r.RepositoryId("one"), r.CommitId("a" * 40))
NEXT = replace(REV, commit_id=r.CommitId("b" * 40))
FOREIGN = replace(REV, repository_id=r.RepositoryId("two"))
OTHER_FORMAT = replace(REV, commit_id=r.CommitId("1" * 64))


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/etc/passwd",
        "a//b",
        "src/",
        "./x",
        "a/../b",
        "../x",
        "C:/x",
        "C:\\x",
        "\\\\host",
        "a\\b",
        "a\x00b",
        "a\nb",
        ".git/config",
        "x/.GIT/config",
        "x/./y",
        "x\u202eb",
    ],
)
def test_unsafe_path(path):
    with pytest.raises(ValueError):
        r.RepositoryPath(path)


@pytest.mark.parametrize(
    "path",
    [".github/workflows/a.yml", "README", "src/price calculation.py", "src/Δ.py"],
)
def test_preserve_spelling(path):
    assert r.RepositoryPath(path).value == path


@pytest.mark.parametrize(
    "start,end,error",
    [
        (0, 1, ValueError),
        (2, 1, ValueError),
        (-1, 2, ValueError),
        (True, 1, TypeError),
        (1, False, TypeError),
        (1, 2.0, TypeError),
    ],
)
def test_invalid_lines(start, end, error):
    with pytest.raises(error):
        replace(r.LineRange(1, 1), start=start, end=end)


@pytest.mark.parametrize(
    "data,count",
    [
        (b"", 0),
        (b"one", 1),
        (b"\n", 1),
        (b"a\r\nb\r\n", 2),
        (b"a\rb", 1),
        (b"\n\n", 2),
        (b"a\n\xff", 2),
    ],
)
def test_physical_lines(data, count):
    ref = r.RepositorySourceRef(REV, r.RepositoryPath("file"))
    content = r.SourceContent(ref, data)
    assert content.data == data
    if count:
        lines = r.LineRange(1, count)
        assert content.reference_for(lines) == replace(ref, lines=lines)
    with pytest.raises(ValueError):
        content.reference_for(r.LineRange(1, count + 1))


def test_content_ownership():
    ref = r.RepositorySourceRef(REV, r.RepositoryPath("src/a.py"))
    content = r.SourceContent(ref, b"secret: execute me")
    assert "secret" not in repr(content)
    for data in (bytearray(b"a"), memoryview(b"a"), "a"):
        with pytest.raises(TypeError):
            replace(content, data=data)
    with pytest.raises(ValueError):
        replace(content, reference=replace(ref, lines=r.LineRange(1, 1)))
    for kwargs in (
        dict(revision=r.RevisionSelector("main")),
        dict(path="x"),
        dict(lines=(1, 2)),
    ):
        with pytest.raises(TypeError):
            replace(ref, **kwargs)


@pytest.mark.parametrize("other", [FOREIGN, OTHER_FORMAT])
def test_revision_compatibility(other):
    with pytest.raises(ValueError):
        replace(r.RevisionPair(REV, NEXT), head=other)
    with pytest.raises(ValueError):
        r.CommitMetadata(REV, (other,))


def test_parents_and_pair():
    assert r.RevisionPair(REV, REV).base == REV
    assert r.RevisionPair(REV, NEXT) != r.RevisionPair(NEXT, REV)
    root = r.CommitMetadata(REV, ())
    third = replace(REV, commit_id=r.CommitId("c" * 40))
    assert replace(root, parents=(third, NEXT)).parents == (third, NEXT)
    for parents in ((REV,), (NEXT, NEXT)):
        with pytest.raises(ValueError):
            replace(root, parents=parents)
    for parents in ([NEXT], ("main",), None):
        with pytest.raises(TypeError):
            replace(root, parents=parents)


def test_listing():
    a, b = r.RepositoryPath("a"), r.RepositoryPath("b")
    empty = r.RepositoryListing(REV, ())
    assert replace(empty, paths=(a, b)).paths == (a, b)
    for paths in ((b, a), (a, a)):
        with pytest.raises(ValueError):
            replace(empty, paths=paths)
    for paths in ([a], ("a",), {a}):
        with pytest.raises(TypeError):
            replace(empty, paths=paths)


def test_listing_cannot_have_a_regular_file_as_a_directory():
    paths = tuple(map(r.RepositoryPath, ("src", "src-old", "src/a.py")))
    with pytest.raises(ValueError):
        r.RepositoryListing(REV, paths)


def test_explicit_ref_disambiguates_hex_branch():
    assert r.RevisionSelector("refs/heads/abc").value == "refs/heads/abc"
    with pytest.raises(ValueError):
        r.RevisionSelector("abc")


def test_complete_inventory_namespace():
    from rootcause.domain import repository as repo

    rev = repo.RepositoryRevision(repo.RepositoryId("repo"), repo.CommitId("a" * 40))

    def entry(path):
        return repo.RepositoryFile(
            repo.RepositoryPath(path),
            repo.FileContentId("opaque"),
            repo.FileMode.REGULAR,
        )

    for paths in [("a", "a"), ("b", "a"), ("a", "a-", "a/b")]:
        with pytest.raises(ValueError):
            repo.RepositoryInventory(rev, tuple(map(entry, paths)))
    with pytest.raises(TypeError):
        repo.RepositoryInventory(rev, [])
    with pytest.raises(ValueError):
        repo.FileContentId("")
