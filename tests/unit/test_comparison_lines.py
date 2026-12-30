from itertools import combinations, product

import pytest

from rootcause.application.comparison.limits import (
    Budget,
    ComparisonLimits,
    Interrupted,
)
from rootcause.domain import repository as r


def source(data, ch):
    return r.SourceContent(
        r.RepositorySourceRef(
            r.RepositoryRevision(r.RepositoryId("test"), r.CommitId(ch * 40)),
            r.RepositoryPath("f"),
        ),
        data,
    )


def diff(old, new, budget=None):
    from rootcause.application.comparison.lines import text_edits

    return text_edits(
        source(old, "a") if old is not None else None,
        source(new, "b") if new is not None else None,
        budget or Budget(ComparisonLimits()),
    )


def subsequences(seq):
    return {s for n in range(len(seq) + 1) for s in combinations(seq, n)}


def test_exhaustive_reconstruction_and_optimality():
    sequences = [s for n in range(5) for s in product((b"a\n", b"b\n"), repeat=n)]
    oracle = {s: subsequences(s) for s in sequences}
    for a, b in product(sequences, repeat=2):
        old, new = b"".join(a), b"".join(b)
        edits = diff(old, new)
        assert edits == diff(old, new)
        output = []
        cost = i = j = 0
        for edit in edits:
            x = edit.old.lines if edit.old else None
            y = edit.new.lines if edit.new else None
            assert x or y
            gap = x.start - 1 - i if x else y.start - 1 - j
            assert gap >= 0
            output.extend(a[i : i + gap])
            i += gap
            j += gap
            if x:
                assert i + 1 == x.start <= x.end <= len(a)
                cost += x.end - i
                i = x.end
            if y:
                assert j + 1 == y.start <= y.end <= len(b)
                cost += y.end - j
                output.extend(b[j : y.end])
                j = y.end
        assert tuple(output) + a[i:] == b
        assert cost == len(a) + len(b) - 2 * max(map(len, oracle[a] & oracle[b]))


def test_tie_and_empty_sides():
    first, second = diff(b"a\nb\n", b"b\na\n")
    assert first.new is None and first.old.lines == r.LineRange(1, 1)
    assert second.old is None and second.new.lines == r.LineRange(2, 2)
    assert not diff(b"", None)
    assert diff(None, b"a\rb\r\n")[0].new.lines == r.LineRange(1, 1)
    assert diff(b"a\n", b"a\r\n")
    assert diff(b"a", b"a\n")


def test_admission_before_allocation(monkeypatch):
    from rootcause.application.comparison import lines

    calls = []

    def allocate(n):
        calls.append(n)
        return bytearray(n)

    monkeypatch.setattr(lines, "bytearray", allocate, raising=False)
    b = Budget(ComparisonLimits(cells=10, total_cells=19))
    diff(b"a\nb\n", b"x\ny\n", b)
    assert b.cells == 10
    with pytest.raises(Interrupted):
        diff(b"a\nb\n", b"x\ny\n", b)
    assert calls == [4]


@pytest.mark.parametrize("limits", [dict(lines=1), dict(cells=9), dict(edits=1)])
def test_limit(limits):
    with pytest.raises(Interrupted):
        diff(b"a\nb\n", b"b\na\n", Budget(ComparisonLimits(**limits)))


def test_cancellation_during_matrix():
    from rootcause.application.comparison.limits import StopReason

    budget = Budget(ComparisonLimits(), cancelled=lambda: budget.cells > 0)
    with pytest.raises(Interrupted) as hit:
        diff(b"x\n" * 100, b"y\n" * 100, budget)
    assert hit.value.reason is StopReason.CANCELLED
