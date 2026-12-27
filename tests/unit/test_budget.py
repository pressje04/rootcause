"""NFR-006/V-NFR-006. Limits and observed measurements."""

from dataclasses import fields, replace

import pytest

from rootcause.domain import budget as b


def test_pilot():
    assert b.PILOT == b.BudgetLimits(20, 8, 600000, 60000, 12000, 2000)


@pytest.mark.parametrize(
    "bad,error",
    [(True, TypeError), (1.5, TypeError), ("1", TypeError), (-1, ValueError)],
)
def test_all_limits(bad, error):
    for field in fields(b.PILOT):
        with pytest.raises(error):
            replace(b.PILOT, **{field.name: bad})


def test_zero_limits():
    assert b.BudgetLimits(0, 0, 1, 1, 0, 0)
    for key in ("max_wall_time_ms", "max_execution_duration_ms"):
        with pytest.raises(ValueError):
            replace(b.PILOT, **{key: 0})


@pytest.mark.parametrize(
    "elapsed,remaining,over", [(99, 1, False), (100, 0, False), (105, 0, True)]
)
def test_wall(elapsed, remaining, over):
    usage = b.BudgetUsage(b.BudgetLimits(1, 1, 100, 10, 2, 1), elapsed)
    assert usage.remaining_ms == remaining
    assert usage.wall_overrun is over
    assert usage.elapsed_ms == elapsed


@pytest.mark.parametrize(
    "counts", [(2, 0, 0, 0), (1, 0, 1, 0), (0, 1, 0, 1), (0, 0, 1, 1), (-1, 0, 0, 0)]
)
def test_invalid_capacity(counts):
    with pytest.raises(ValueError):
        b.BudgetUsage(b.BudgetLimits(1, 1, 10, 10, 1, 1), 0, *counts)


@pytest.mark.parametrize(
    "tokens,over",
    [((2, 1), False), ((3, 1), True), ((2, 2), True), ((None, None), False)],
)
def test_token_measurements(tokens, over):
    call = b.ModelCall(2, 1)
    measured = b.TokenUsage(*tokens)
    assert measured.exceeds(call) is over
    assert (measured.input_tokens, measured.output_tokens) == tokens
