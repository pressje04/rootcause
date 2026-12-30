"""Partial FR-004/V-FR-004, FR-005/V-FR-005, NFR-007/V-NFR-007."""

import pytest

from rootcause.application import comparison as api
from rootcause.application import repository as a
from rootcause.domain import comparison as c
from rootcause.domain import repository as r

from .test_local_git import ID, commit, git, reader
from .test_local_git import repo as repo


def compare(rd, base, head, **limits):
    pair = r.RevisionPair(
        r.RepositoryRevision(ID, base), r.RepositoryRevision(ID, head)
    )
    request = api.ComparisonRequest(pair, api.ComparisonLimits(**limits))
    result = api.RevisionComparisonService(rd).compare(request)
    api.validate_comparison(request, result)
    return result


@pytest.mark.parametrize("packed", [False, True])
def test_committed_trees(repo, packed):
    p, root, first = repo
    (p / "old").write_bytes(b"rename")
    (p / "mode").write_bytes(b"stable")
    (p / "deleted").write_bytes(b"one\ntwo")
    base = commit(p)
    (p / "file").write_bytes(b"first\r\nmore\n")
    (p / "old").rename(p / "new")
    (p / "mode").chmod(0o755)
    (p / "deleted").unlink()
    (p / "empty").write_bytes(b"")
    (p / "binary").write_bytes(b"\x00")
    (p / "encoding").write_bytes(b"\xff")
    head = commit(p)
    if packed:
        git(p, "gc", "--quiet")
    (p / "file").write_bytes(b"staged")
    git(p, "add", "file")
    (p / "file").write_bytes(b"uncommitted")
    rd = reader(p, base, head)
    result = compare(rd, base, head)
    assert isinstance(result, api.ComparisonComplete)
    assert result == compare(rd, base, head)
    obs = result.observation
    assert obs.ancestry.relationship is c.AncestryRelationship.BASE_ANCESTOR
    binary, deleted, empty, encoding, modified, mode, rename = obs.changes
    assert binary.content_kind is encoding.content_kind is c.ContentKind.BINARY
    assert deleted.line_changes[0].new is None
    assert deleted.line_changes[0].old.lines == r.LineRange(1, 2)
    assert not empty.line_changes and empty.kind is c.ChangeKind.ADDED
    assert modified.line_changes[0].old.lines == r.LineRange(1, 1)
    assert modified.line_changes[0].new.lines == r.LineRange(1, 2)
    assert mode.old.mode != mode.new.mode and not mode.line_changes
    assert rename.kind is c.ChangeKind.RENAMED
    assert (
        rename.old.reference.path.value == "old"
        and rename.new.reference.path.value == "new"
    )
    assert (p / "file").read_bytes() == b"uncommitted"
    assert git(p, "show", ":file") == "staged"


def test_history_and_endpoint_authorization(repo):
    p, root, first = repo
    head = commit(p)
    rd = reader(p, root, head)
    assert (
        compare(rd, root, head).observation.ancestry.reason
        is c.HistoryReason.INACCESSIBLE
    )
    for base, end in [(first, first), (first, head), (head, first)]:
        assert compare(rd, base, end).reason is a.AvailabilityReason.INACCESSIBLE
    assert compare(rd, head, head).observation.changes == ()
    assert (
        compare(reader(p, first, head), head, first).observation.ancestry.relationship
        is c.AncestryRelationship.HEAD_ANCESTOR
    )
    assert isinstance(compare(rd, root, head, source=4), api.ComparisonIncomplete)
    missing = r.CommitId("f" * 40)
    assert (
        compare(reader(p, root, missing), root, missing).reason
        is a.AvailabilityReason.MISSING
    )
    (p / "link").symlink_to("file")
    other = commit(p)
    assert (
        compare(reader(p, head, other), head, other).reason
        is a.AvailabilityReason.UNSUPPORTED
    )


def test_merge_and_disjoint_history(repo):
    p, root, first = repo
    tree = git(p, "rev-parse", "HEAD^{tree}")

    def node(*parents):
        return r.CommitId(
            git(
                p,
                "commit-tree",
                tree,
                "-m",
                "node",
                *(part for parent in parents for part in ("-p", parent.value)),
            )
        )

    side = node(root)
    merge = node(first, side)
    unrelated = node()
    rd = reader(p, root, first, side, merge, unrelated)
    assert (
        compare(rd, side, merge).observation.ancestry.relationship
        is c.AncestryRelationship.BASE_ANCESTOR
    )
    assert (
        compare(rd, side, first).observation.ancestry.relationship
        is c.AncestryRelationship.DIVERGED
    )
    assert (
        compare(rd, root, unrelated).observation.ancestry.relationship
        is c.AncestryRelationship.UNRELATED
    )


def test_missing_inventoried_blob(repo):
    p, root, first = repo
    blob = git(p, "rev-parse", "HEAD:file")
    (p / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    result = compare(reader(p, root, first), root, first)
    assert isinstance(result, api.ComparisonFailure)


def test_mode_only_does_not_read_large_body(repo):
    p, _, first = repo
    (p / "file").chmod(0o755)
    head = commit(p)
    observation = compare(reader(p, first, head), first, head, source=1).observation
    (change,) = observation.changes
    assert change.content_kind is c.ContentKind.UNASSESSED
    assert change.kind is c.ChangeKind.MODIFIED
