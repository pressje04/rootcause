import pytest

from rootcause.application import repository as a
from rootcause.application.comparison.limits import Budget, ComparisonLimits
from rootcause.domain import comparison as c
from rootcause.domain import repository as r


def revision(n):
    return r.RepositoryRevision(r.RepositoryId("r"), r.CommitId(f"{n:040x}"))


def assess(graph, **limits):
    from rootcause.application.comparison.ancestry import assess_ancestry

    def read(v):
        n = int(v.commit_id.value, 16)
        if n not in graph:
            return a.RepositoryUnavailable(
                a.RepositoryResource.REVISION, v, a.AvailabilityReason.INACCESSIBLE
            )
        parents = graph[n]
        if isinstance(parents, int):
            return r.CommitMetadata(revision(parents), ())
        return r.CommitMetadata(v, tuple(map(revision, parents)))

    pair = r.RevisionPair(revision(1), revision(2))
    return assess_ancestry(
        pair,
        {v: read(v) for v in (pair.base, pair.head)},
        read,
        Budget(ComparisonLimits(**limits)),
    )


@pytest.mark.parametrize(
    ("graph", "relation"),
    [
        ({1: [], 2: [3, 1]}, "BASE_ANCESTOR"),
        ({1: [3], 2: [], 3: [2]}, "HEAD_ANCESTOR"),
        ({1: [3, 4], 2: [5], 3: [6], 4: [6], 5: [6], 6: []}, "DIVERGED"),
        ({1: [], 2: []}, "UNRELATED"),
        ({1: [], 2: [3]}, "UNKNOWN"),
        ({1: [3, 4], 2: [], 4: [2]}, "HEAD_ANCESTOR"),
    ],
)
def test_graph(graph, relation):
    assert assess(graph).relationship.name == relation


@pytest.mark.parametrize(
    "graph", [{1: [2], 2: [1]}, {1: [3], 2: [], 3: [1]}, {1: [3], 2: [], 3: 4}]
)
def test_invalid_graph(graph):
    with pytest.raises(a.CorrelationError):
        assess(graph)


def test_history_limits():
    assert assess({1: [], 2: [3], 3: [1]}, commits=2).reason is c.HistoryReason.LIMIT
    assert assess({1: [3], 2: [4]}, edges=1).reason is c.HistoryReason.LIMIT


def test_reserve_observed_edges_before_proof():
    assert assess({1: [2], 2: [3]}, edges=1).reason is c.HistoryReason.LIMIT


@pytest.mark.parametrize(
    ("graph", "edges", "relationship"),
    [
        ({1: [2], 2: [3], 3: []}, 2, "HEAD_ANCESTOR"),
        ({1: [3], 2: [], 3: [5, 4], 4: [], 5: []}, 3, "UNRELATED"),
        ({1: [3], 2: [4], 3: [4, 5], 4: [], 5: []}, 4, "DIVERGED"),
        ({1: [3], 2: [3], 3: []}, 2, "DIVERGED"),
    ],
)
def test_acyclic_edge_boundary(graph, edges, relationship):
    limited = assess(graph, edges=edges - 1)
    assert limited.relationship is c.AncestryRelationship.UNKNOWN
    assert limited.reason is c.HistoryReason.LIMIT
    assert assess(graph, edges=edges).relationship.name == relationship


def test_parent_index_rebuilt_on_replacement():
    from dataclasses import replace

    metadata = r.CommitMetadata(revision(1), (revision(2),))
    changed = replace(metadata, parents=(revision(3),))
    assert metadata.has_parent(revision(2))
    assert not changed.has_parent(revision(2))
    assert changed.has_parent(revision(3))
