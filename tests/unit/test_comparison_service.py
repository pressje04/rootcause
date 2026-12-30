import pytest

from rootcause.application import repository as a
from rootcause.domain import comparison as c
from rootcause.domain import repository as r


def rev(n):
    return r.RepositoryRevision(r.RepositoryId("r"), r.CommitId(str(n) * 40))


pair = r.RevisionPair(rev(1), rev(2))


class Reader:
    def __init__(self):
        self.calls = []
        self.data = {1: b"a\n", 2: b"b\n"}

    def read_commit(self, v):
        self.calls.append(v)
        return r.CommitMetadata(v, (rev(3),) if v == pair.head else ())

    def read_inventory(self, v):
        n = int(v.commit_id.value[0])
        return r.RepositoryInventory(
            v,
            (
                r.RepositoryFile(
                    r.RepositoryPath("f"), r.FileContentId(str(n)), r.FileMode.REGULAR
                ),
                r.RepositoryFile(
                    r.RepositoryPath("same"), r.FileContentId("s"), r.FileMode.REGULAR
                ),
            ),
        )

    def read_inventory_source(self, ref, expected, max_bytes):
        self.calls.append(ref.path.value)
        return a.InventorySource(
            r.SourceContent(ref, self.data[int(expected.value)]), expected
        )


def run(reader, *, cancelled=lambda: False, clock=lambda: 0, **limits):
    from rootcause.application.comparison import (
        ComparisonLimits,
        ComparisonRequest,
        RevisionComparisonService,
    )

    return RevisionComparisonService(reader, clock=clock, cancelled=cancelled).compare(
        ComparisonRequest(pair, ComparisonLimits(**limits))
    )


def test_file_first():
    rd = Reader()
    result = run(rd)
    assert rd.calls == [pair.base, pair.head, "f", "f", rev(3)]
    assert len(result.observation.changes) == 1
    assert result.observation.ancestry.relationship is c.AncestryRelationship.UNRELATED
    assert run(Reader(), commits=2).observation.ancestry.reason is c.HistoryReason.LIMIT


@pytest.mark.parametrize(
    "kind",
    [
        "metadata",
        "cycle",
        "inventory",
        "source",
        "identity",
        "same_bytes",
        "invalid",
        "exception",
    ],
)
def test_failure(kind):
    from rootcause.application.comparison import ComparisonFailure

    rd = Reader()
    original = rd.read_commit
    if kind == "inventory":
        rd.read_inventory = lambda v: r.RepositoryInventory(rev(3), ())
    elif kind == "source":
        rd.read_inventory_source = lambda ref, expected, max_bytes: a.InventorySource(
            r.SourceContent(r.RepositorySourceRef(rev(3), ref.path), b"x"), expected
        )
    elif kind == "identity":
        rd.read_inventory_source = lambda ref, expected, max_bytes: a.InventorySource(
            r.SourceContent(ref, b"x"), r.FileContentId("wrong")
        )
    elif kind == "same_bytes":
        rd.data[1] = rd.data[2]
    else:

        def read(v):
            if v != rev(3):
                return original(v)
            if kind == "metadata":
                return r.CommitMetadata(rev(4), ())
            if kind == "cycle":
                return r.CommitMetadata(v, (pair.head,))
            if kind == "invalid":
                return a.RepositoryFailure(
                    a.RepositoryResource.COMMIT_METADATA,
                    v,
                    a.RepositoryFailureReason.INVALID_RESPONSE,
                )
            raise RuntimeError("private diagnostic")

        rd.read_commit = read
    result = run(rd)
    assert isinstance(result, ComparisonFailure)
    assert "private" not in repr(result)


def test_deadline_and_cancellation():
    from rootcause.application.comparison import ComparisonIncomplete

    for mode in ("clock", "cancelled"):
        rd = Reader()
        result = run(rd, **{mode: lambda rd=rd: 50 if rev(3) in rd.calls else 0})
        assert isinstance(result, ComparisonIncomplete)
    for limits in [dict(reads=1), dict(files=1)]:
        assert isinstance(run(Reader(), **limits), ComparisonIncomplete)


@pytest.mark.parametrize("reason", list(a.RepositoryFailureReason))
def test_required_vs_optional_failure(reason):
    from rootcause.application.comparison import (
        ComparisonComplete,
        ComparisonFailure,
        ComparisonIncomplete,
    )

    rd = Reader()
    original = rd.read_commit

    def failure(v):
        return a.RepositoryFailure(a.RepositoryResource.COMMIT_METADATA, v, reason)

    rd.read_commit = lambda v: failure(v) if v == rev(3) else original(v)
    optional = run(rd)
    if reason is a.RepositoryFailureReason.INVALID_RESPONSE:
        assert isinstance(optional, ComparisonFailure)
    else:
        assert isinstance(optional, ComparisonComplete)
        assert (
            optional.observation.ancestry.relationship is c.AncestryRelationship.UNKNOWN
        )
    rd.read_commit = failure
    required = run(rd)
    if reason in (
        a.RepositoryFailureReason.RESOURCE_LIMIT,
        a.RepositoryFailureReason.TIMEOUT,
    ):
        assert isinstance(required, ComparisonIncomplete)
    else:
        assert isinstance(required, ComparisonFailure)
    assert not hasattr(required, "observation")


def test_residual_bytes_and_empty_success():
    from rootcause.application.comparison import (
        ComparisonComplete,
        ComparisonIncomplete,
    )

    rd = Reader()
    original = rd.read_inventory_source
    allowances = []

    def bounded(ref, expected, max_bytes):
        allowances.append(max_bytes)
        if max_bytes < 2:
            return a.RepositoryFailure(
                a.RepositoryResource.SOURCE,
                ref,
                a.RepositoryFailureReason.RESOURCE_LIMIT,
            )
        return original(ref, expected, max_bytes)

    rd.read_inventory_source = bounded
    assert isinstance(run(rd, total_bytes=3), ComparisonIncomplete)
    assert allowances == [3, 1]
    assert rev(3) not in rd.calls
    assert isinstance(run(rd, total_bytes=4), ComparisonComplete)
    rd.read_inventory = lambda v: r.RepositoryInventory(v, ())
    assert run(rd).observation.changes == ()


def test_rename_requires_equal_bytes():
    from rootcause.application.comparison import ComparisonFailure

    rd = Reader()
    rd.read_inventory = lambda v: r.RepositoryInventory(
        v,
        (
            r.RepositoryFile(
                r.RepositoryPath(v.commit_id.value),
                r.FileContentId("same"),
                r.FileMode.REGULAR,
            ),
        ),
    )
    rd.read_inventory_source = lambda ref, expected, max_bytes: a.InventorySource(
        r.SourceContent(ref, ref.path.value.encode()), expected
    )
    assert isinstance(run(rd), ComparisonFailure)


@pytest.mark.parametrize(
    ("graph", "limit", "expected_reads"),
    [
        ({1: [2], 2: [1]}, 1, [1, 2]),
        ({1: [3], 2: [], 3: [1, 4], 4: []}, 2, [1, 2, 3]),
        ({1: [3], 2: [], 3: [4], 4: [5, 1], 5: []}, 3, [1, 2, 3, 4]),
    ],
)
@pytest.mark.parametrize("extra", [0, 1])
def test_observed_cycle_at_edge_boundary(graph, limit, expected_reads, extra):
    from rootcause.application.comparison.contracts import (
        ComparisonFailure,
        FailureReason,
    )

    rd = Reader()
    reads = []

    def read(v):
        n = int(v.commit_id.value[0])
        reads.append(n)
        return r.CommitMetadata(v, tuple(map(rev, graph[n])))

    rd.read_commit = read
    result = run(rd, edges=limit + extra)
    assert reads == (list(graph) if extra else expected_reads)
    assert isinstance(result, ComparisonFailure)
    assert result.reason is FailureReason.INVALID_RESPONSE


def test_cancelled_overflow_validation_prevents_completion():
    from rootcause.application.comparison.contracts import (
        ComparisonIncomplete,
        StopReason,
    )

    rd = Reader()
    original = rd.read_commit

    def read(v):
        if v == rev(3):
            rd.calls.append(v)
            return r.CommitMetadata(v, (rev(4), rev(5)))
        return original(v)

    rd.read_commit = read
    result = run(rd, edges=2, cancelled=lambda: rev(3) in rd.calls)
    assert isinstance(result, ComparisonIncomplete)
    assert result.reason is StopReason.CANCELLED
