import pytest

from rootcause.application.comparison.limits import (
    Budget,
    ComparisonLimits,
    Interrupted,
)
from rootcause.domain import comparison as c
from rootcause.domain import repository as r


def candidates(old, new, **limits):
    from rootcause.application.comparison.changes import classify

    def inventory(ch, items):
        rev = r.RepositoryRevision(r.RepositoryId("r"), r.CommitId(ch * 40))
        return r.RepositoryInventory(
            rev,
            tuple(
                r.RepositoryFile(
                    r.RepositoryPath(name),
                    r.FileContentId(identity),
                    r.FileMode.REGULAR,
                )
                for name, identity in items
            ),
        )

    return classify(
        inventory("a", old), inventory("b", new), Budget(ComparisonLimits(**limits))
    )


def test_unique_only():
    assert [
        x.kind
        for x in candidates(
            [("a", "1"), ("b", "2"), ("c", "2")], [("d", "1"), ("e", "2")]
        )
    ] == [
        c.ChangeKind.DELETED,
        c.ChangeKind.DELETED,
        c.ChangeKind.RENAMED,
        c.ChangeKind.ADDED,
    ]
    assert [x.kind for x in candidates([("a", "1")], [("a", "1"), ("b", "1")])] == [
        c.ChangeKind.ADDED
    ]
    assert len(candidates([("a", "1")], [("b", "1"), ("c", "1")])) == 3
    with pytest.raises(Interrupted):
        candidates([], [("a", "1"), ("b", "2")], changes=1)
