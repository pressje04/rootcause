"""NFR-006/V-NFR-006 admission rejection classification."""

import pytest

from rootcause.application.operations import Stop, accepted
from rootcause.domain.admission import Reason, Rejected


@pytest.mark.parametrize(
    "reason",
    [
        Reason.DEADLINE,
        Reason.DURATION,
        Reason.INPUT_LIMIT,
        Reason.OUTPUT_LIMIT,
        Reason.EXECUTIONS_EXHAUSTED,
        Reason.CALLS_EXHAUSTED,
    ],
)
def test_capacity_is_an_ordinary_stop(reason):
    with pytest.raises(Stop) as error:
        accepted(Rejected(reason))
    assert not error.value.failed
    assert error.value.reason == reason.name.lower()


@pytest.mark.parametrize(
    "reason", [Reason.BUSY, Reason.STALE, Reason.PHASE, Reason.INVALID_RETRY]
)
def test_internal_inconsistency_is_not_budget_exhaustion(reason):
    with pytest.raises(RuntimeError):
        accepted(Rejected(reason))
