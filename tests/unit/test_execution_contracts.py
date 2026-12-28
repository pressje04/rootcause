"""FR-010/V-FR-010 and NFR-007/V-NFR-007."""

from dataclasses import replace

import pytest

from rootcause.application import execution as e
from rootcause.application.contracts import CorrelationError
from rootcause.application.reasoning import ExperimentProposal, ReasoningResponse
from rootcause.domain.budget import TokenUsage
from rootcause.domain.experiment import (
    Experiment,
    ExperimentKind,
    ExperimentResult,
    ObservedOutcome,
    PredictedOutcome,
)
from rootcause.domain.identifiers import (
    ExperimentId,
    ExperimentRef,
    ExperimentResultId,
    ExperimentResultRef,
)
from rootcause.domain.investigation import InvestigationId
from rootcause.domain.verification import Identity

OWNER = InvestigationId("a")
REF = ExperimentRef(OWNER, ExperimentId("x"))
RESULT = ExperimentResult(
    investigation_id=OWNER,
    experiment_ref=REF,
    result_id=ExperimentResultId("run"),
    attempt=1,
    observed_outcome=ObservedOutcome.PASS,
    test_count=1,
)
IDENTITY = Identity(
    ExperimentResultRef(OWNER, RESULT.result_id), "head", "test", "change", "env"
)
REQ = e.ExecutionRequest(REF, 1, 3, "head", "test", "change", "env", 5)
REPLY = e.ExecutionResponse(REF, 1, 3, e.ExecutionObservation(RESULT, IDENTITY), 8)


@pytest.mark.parametrize(
    "changes",
    [
        dict(sequence=2),
        dict(attempt=2),
        dict(experiment_ref=ExperimentRef(OWNER, ExperimentId("y"))),
        dict(experiment_ref=ExperimentRef(InvestigationId("b"), REF.experiment_id)),
    ],
)
def test_unrelated_reply(changes):
    with pytest.raises(CorrelationError):
        e.validate_execution_response(replace(REQ, **changes), REPLY)


@pytest.mark.parametrize(
    "changes",
    [
        dict(revision="other"),
        dict(target="other"),
        dict(environment="other"),
        dict(intervention=None),
    ],
)
def test_comparison_mismatch_is_attributable(changes):
    actual = replace(IDENTITY, **changes)
    response = replace(REPLY, observation=e.ExecutionObservation(RESULT, actual))
    e.validate_execution_response(REQ, response)
    assert response.observation.identity == actual != IDENTITY
    assert response.duration_ms == 8


@pytest.mark.parametrize(
    "changes",
    [
        dict(sequence=True),
        dict(attempt=0),
        dict(duration_limit_ms=0),
        dict(environment=" "),
        dict(intervention=""),
        dict(revision=None),
    ],
)
def test_bad_request(changes):
    with pytest.raises((TypeError, ValueError)):
        replace(REQ, **changes)


@pytest.mark.parametrize(
    "changes",
    [
        dict(attempt=2),
        dict(observation=RESULT),
        dict(sequence=0),
        dict(duration_ms=-1),
        dict(origin=None),
    ],
)
def test_bad_reply(changes):
    with pytest.raises((TypeError, ValueError)):
        replace(REPLY, **changes)


def test_wrong_result_ref():
    with pytest.raises(ValueError):
        replace(
            REPLY.observation,
            result=replace(RESULT, result_id=ExperimentResultId("another")),
        )


def test_capability_confusion():
    for item in (RESULT, IDENTITY, REPLY.observation):
        with pytest.raises(TypeError):
            ReasoningResponse(OWNER, 1, item, TokenUsage(), 0)
    with pytest.raises(ValueError):
        ExperimentProposal(
            Experiment(
                investigation_id=OWNER,
                experiment_id=REF.experiment_id,
                kind=ExperimentKind.BASELINE,
                revision="base",
                test_target_id="test",
                predicted_outcome=PredictedOutcome.PASS,
            )
        )


def test_stale_failure_is_unrelated_even_without_a_result():
    failure = replace(
        REPLY,
        sequence=1,
        observation=e.ExecutionFailure(e.ExecutionFailureReason.UNAVAILABLE),
    )
    with pytest.raises(CorrelationError):
        e.validate_execution_response(REQ, failure)
