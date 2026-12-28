"""NFR-009/V-NFR-009, FR-008/V-FR-008, NFR-006/V-NFR-006."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.adapters import scripted as s
from rootcause.application import execution as e
from rootcause.application import reasoning as r
from rootcause.application.contracts import CorrelationError
from rootcause.domain.budget import ModelCall, TokenUsage
from rootcause.domain.identifiers import ExperimentId, ExperimentRef
from rootcause.domain.investigation import InvestigationId
from rootcause.domain.records import InvestigationRecords

OWNER = InvestigationId("a")
REQ = r.ReasoningRequest(
    1,
    r.ReasoningPurpose.HYPOTHESIZE,
    InvestigationRecords(OWNER),
    ModelCall(2, 3),
    40,
    3,
    1,
)
RESP = r.ReasoningResponse(
    OWNER, 1, r.StopProposal(r.StopReason.NO_USEFUL_EXPERIMENT), TokenUsage(), 2
)
REF = ExperimentRef(OWNER, ExperimentId("e"))
EXEC = e.ExecutionRequest(REF, 1, 2, "r", "test", None, "env", 5)
FAIL = e.ExecutionResponse(
    REF, 1, 2, e.ExecutionFailure(e.ExecutionFailureReason.UNKNOWN_COMPLETION), 6
)


@pytest.mark.parametrize(
    "factory,step,request_value,reply,method",
    [
        (s.ScriptedReasoner, s.ReasoningStep, REQ, RESP, "reason"),
        (s.ScriptedExecutor, s.ExecutionStep, EXEC, FAIL, "execute"),
    ],
)
def test_consumption(factory, step, request_value, reply, method):
    second = replace(reply, duration_ms=107)
    steps = (step(request_value, reply), step(request_value, second))
    a, b = factory(steps), factory(steps)
    invoke = getattr(a, method)
    with pytest.raises(s.UnexpectedRequest):
        invoke(replace(request_value, sequence=44))
    assert a.remaining_steps == 2
    assert invoke(request_value) is reply
    prior = a.history
    assert invoke(request_value) is second
    assert a.remaining_steps == 0
    with pytest.raises(s.ScriptExhausted):
        invoke(request_value)
    assert [entry.disposition for entry in a.history] == [
        s.Disposition.UNEXPECTED,
        s.Disposition.MATCHED,
        s.Disposition.MATCHED,
        s.Disposition.EXHAUSTED,
    ]
    assert len(prior) == 2 and prior[1].response is reply and prior[0].response is None
    with pytest.raises(FrozenInstanceError):
        prior[0].request = request_value
    assert b.history == () and getattr(b, method)(request_value) is reply
    with pytest.raises(CorrelationError):
        replace(steps[0], response=replace(reply, sequence=42))
    with pytest.raises(TypeError):
        factory(list(steps))
    with pytest.raises(TypeError):
        invoke(None)
    assert len(a.history) == 4


@pytest.mark.parametrize(
    "usage",
    [
        TokenUsage(4, 8),
        TokenUsage(2, None),
        TokenUsage(None, 5),
        TokenUsage(),
        TokenUsage(0, 0),
    ],
)
@pytest.mark.parametrize("reason", list(r.ReasoningFailureReason))
def test_failed_call_still_consumes_step(usage, reason):
    response = replace(
        RESP, decision=r.ReasoningFailure(reason), usage=usage, duration_ms=103
    )
    adapter = s.ScriptedReasoner((s.ReasoningStep(REQ, response),))
    assert adapter.reason(REQ) == response
    assert adapter.history[0].response.usage is usage
    assert adapter.remaining_steps == 0


def test_request_equality_checks_more_than_sequence():
    adapter = s.ScriptedExecutor((s.ExecutionStep(EXEC, FAIL),))
    with pytest.raises(s.UnexpectedRequest):
        adapter.execute(replace(EXEC, environment="foreign"))
    assert adapter.execute(EXEC) == FAIL


def test_mixed_script_rejected():
    with pytest.raises(TypeError):
        s.ScriptedExecutor((s.ReasoningStep(REQ, RESP),))


@pytest.mark.parametrize("req,reply", [(REQ, RESP), (EXEC, FAIL)])
def test_reconstructed_history_cannot_reassign_a_reply(req, reply):
    entry = s.Invocation(1, req, s.Disposition.MATCHED, reply)
    with pytest.raises(CorrelationError):
        replace(entry, response=replace(reply, sequence=99))
    with pytest.raises(ValueError):
        replace(entry, disposition=s.Disposition.EXHAUSTED)
