import pytest


def test_limits():
    from rootcause.application.comparison.limits import (
        Budget,
        ComparisonLimits,
        Interrupted,
        StopReason,
    )

    for v in (True, 0, -1, 1.5, 10**20):
        with pytest.raises(ValueError):
            ComparisonLimits(cells=v)
    ticks = [0]
    b = Budget(
        ComparisonLimits(seconds=1, cells=10, total_cells=15),
        lambda: False,
        lambda: ticks[0],
    )
    b.matrix(2, 2)  # 4 directions plus two score rows of length 3
    with pytest.raises(Interrupted) as hit:
        b.matrix(1, 2)
    assert hit.value.reason is StopReason.LIMIT
    ticks[0] = 1
    with pytest.raises(Interrupted) as hit:
        b.check()
    assert hit.value.reason is StopReason.DEADLINE
