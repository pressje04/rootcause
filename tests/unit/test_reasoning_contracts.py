"""FR-008/V-FR-008, NFR-003/V-NFR-003."""

from dataclasses import replace

import pytest

from rootcause.application import reasoning as r
from rootcause.application.contracts import CorrelationError
from rootcause.domain.budget import ModelCall, TokenUsage
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.identifiers import (
    EvidenceId,
    EvidenceRef,
    HypothesisId,
    HypothesisRef,
)
from rootcause.domain.investigation import DiagnosticOutcome, InvestigationId
from rootcause.domain.records import InvestigationRecords
from rootcause.domain.verification import remediation

OWNER = InvestigationId("a")
OTHER = InvestigationId("b")
H = Hypothesis(
    investigation_id=OWNER,
    hypothesis_id=HypothesisId("h"),
    claim="supported",
    proposed_mechanism="cast",
    prediction="pass",
)
REF = HypothesisRef(OWNER, H.hypothesis_id)
REQUEST = r.ReasoningRequest(
    1,
    r.ReasoningPurpose.HYPOTHESIZE,
    InvestigationRecords(OWNER),
    ModelCall(10, 10),
    50,
    2,
    1,
)
REPLY = r.ReasoningResponse(OWNER, 1, r.HypothesisProposal(H), TokenUsage(10, 12), 2)


def test_proposal_is_not_a_record():
    r.validate_reasoning_response(REQUEST, REPLY)
    assert not REQUEST.records.hypotheses
    assert REPLY.usage.output_tokens == 12


@pytest.mark.parametrize(
    "decision",
    [
        DiagnosticOutcome.SUPPORTED,
        remediation(),
        H,
        REQUEST.records,
        TokenUsage(),
        {"supported": True},
    ],
)
def test_wrong_response_category(decision):
    with pytest.raises(TypeError):
        replace(REPLY, decision=decision)


@pytest.mark.parametrize(
    "change",
    [
        dict(duration_ms=True),
        dict(sequence=0),
        dict(usage=None),
        dict(origin="live"),
        dict(duration_ms=-1),
    ],
)
def test_reconstruction(change):
    with pytest.raises((TypeError, ValueError)):
        replace(REPLY, **change)


@pytest.mark.parametrize(
    "change",
    [
        dict(sequence=2),
        dict(
            investigation_id=OTHER,
            decision=r.StopProposal(r.StopReason.INSUFFICIENT_INFORMATION),
        ),
    ],
)
def test_stale_or_foreign(change):
    response = replace(REPLY, **change)
    with pytest.raises(CorrelationError):
        r.validate_reasoning_response(REQUEST, response)


def test_revision_is_new_and_focus_is_known():
    records = REQUEST.records.add_hypothesis(H)
    req = replace(
        REQUEST,
        records=records,
        purpose=r.ReasoningPurpose.REVISE_HYPOTHESIS,
        focus=REF,
    )
    new = replace(H, hypothesis_id=HypothesisId("new"))
    r.validate_reasoning_response(
        req, replace(REPLY, decision=r.HypothesisProposal(new, REF))
    )
    assert records.hypotheses == (H,)
    with pytest.raises(ValueError):
        replace(req, records=REQUEST.records)
    with pytest.raises(ValueError):
        r.HypothesisProposal(H, REF)


def test_missing_reference_and_duplicate_are_invalid_output():
    bad = replace(H, evidence_refs=(EvidenceRef(OWNER, EvidenceId("unknown")),))
    with pytest.raises(ValueError):
        r.validate_reasoning_response(
            REQUEST, replace(REPLY, decision=r.HypothesisProposal(bad))
        )
    with pytest.raises(ValueError):
        r.validate_reasoning_response(
            replace(REQUEST, records=REQUEST.records.add_hypothesis(H)), REPLY
        )


def test_foreign_proposal():
    with pytest.raises(ValueError):
        replace(REPLY, investigation_id=OTHER)
