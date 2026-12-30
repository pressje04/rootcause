from dataclasses import replace

import pytest

from rootcause.domain import repository as r


def test_change_reconstruction_and_path_ownership():
    from rootcause.domain import comparison as c

    def rev(ch):
        return r.RepositoryRevision(r.RepositoryId("test"), r.CommitId(ch * 40))

    pair = r.RevisionPair(rev("a"), rev("b"))

    def version(endpoint, name, identity):
        return c.FileVersion(
            r.RepositorySourceRef(endpoint, r.RepositoryPath(name)),
            r.FileContentId(identity),
            r.FileMode.REGULAR,
        )

    old = version(pair.base, "a", "1")
    new = version(pair.head, "a", "2")
    line = c.LineChange(
        replace(old.reference, lines=r.LineRange(1, 1)),
        replace(new.reference, lines=r.LineRange(1, 1)),
    )
    change = c.FileChange(c.ChangeKind.MODIFIED, old, new, c.ContentKind.TEXT, (line,))
    history = c.AncestryAssessment(pair, c.AncestryRelationship.BASE_ANCESTOR)
    observation = c.RevisionComparison(pair, history, (change,))
    for fields in [
        dict(old=None),
        dict(new=old),
        dict(new=replace(new, content_id=old.content_id)),
        dict(line_changes=(line, line)),
        dict(content_kind=c.ContentKind.BINARY),
        dict(kind=c.ChangeKind.RENAMED),
    ]:
        with pytest.raises(ValueError):
            replace(change, **fields)
    with pytest.raises(ValueError):
        replace(line, old=None, new=None)
    with pytest.raises(ValueError):
        replace(history, relationship=c.AncestryRelationship.UNKNOWN)
    with pytest.raises(TypeError):
        replace(observation, changes=[change])
    for endpoint in [pair.base, pair.head]:
        other = version(endpoint, "a/b", "3")
        extra = (
            c.FileChange(c.ChangeKind.ADDED, None, other, c.ContentKind.BINARY, ())
            if endpoint == pair.head
            else c.FileChange(
                c.ChangeKind.DELETED, other, None, c.ContentKind.BINARY, ()
            )
        )
        with pytest.raises(ValueError):
            replace(observation, changes=(change, extra))
    with pytest.raises(ValueError):
        replace(observation, changes=(change, change))


def test_reconstructed_ambiguous_rename():
    from rootcause.domain import comparison as c

    def side(ch, name):
        rev = r.RepositoryRevision(r.RepositoryId("repo"), r.CommitId(ch * 40))
        return c.FileVersion(
            r.RepositorySourceRef(rev, r.RepositoryPath(name)),
            r.FileContentId("same"),
            r.FileMode.REGULAR,
        )

    a, b = side("a", "a"), side("b", "b")
    pair = r.RevisionPair(a.reference.revision, b.reference.revision)
    history = c.AncestryAssessment(pair, c.AncestryRelationship.UNRELATED)
    move = c.FileChange(c.ChangeKind.RENAMED, a, b, c.ContentKind.TEXT, ())
    duplicate = c.FileChange(
        c.ChangeKind.ADDED, None, side("b", "c"), c.ContentKind.TEXT, ()
    )
    with pytest.raises(ValueError):
        c.RevisionComparison(pair, history, (move, duplicate))
    with pytest.raises(ValueError):
        c.RevisionComparison(
            pair, history, (move, replace(duplicate, new=side("b", "a")))
        )
