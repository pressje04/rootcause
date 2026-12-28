"""NFR-008/V-NFR-008 coordination decisions."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.application.events import CoordinationEvent, Decision
from rootcause.domain.identifiers import HypothesisId, HypothesisRef
from rootcause.domain.investigation import InvestigationId
from rootcause.domain.investigation import InvestigationPhase as Phase

OWNER = InvestigationId("a")
A = HypothesisRef(OWNER, HypothesisId("a"))
B = HypothesisRef(OWNER, HypothesisId("b"))


def event():
    return CoordinationEvent(OWNER, 1, Phase.HYPOTHESIZING, 2, Decision.REVISED, A, B)


@pytest.mark.parametrize(
    "change",
    [
        dict(sequence=True),
        dict(sequence=0),
        dict(reservation_sequence=0),
        dict(decision="ok"),
        dict(revision=A),
        dict(revision=None),
        dict(previous=None),
        dict(investigation_id=InvestigationId("b")),
        dict(phase=Phase.PLANNING),
        dict(decision=Decision.INVALID_PROPOSAL),
    ],
)
def test_bad_revision(change):
    with pytest.raises((ValueError, TypeError)):
        replace(event(), **change)


def test_immutable_event():
    with pytest.raises(FrozenInstanceError):
        event().sequence = 10
