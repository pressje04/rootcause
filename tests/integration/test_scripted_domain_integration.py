"""Synthetic integration only. FR-009/V-FR-009, FR-010/V-FR-010, FR-011/V-FR-011,
FR-012/V-FR-012, NFR-006/V-NFR-006, NFR-008/V-NFR-008.
"""

from dataclasses import replace

import pytest

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.scripted import (
    Disposition,
    ExecutionStep,
    Invocation,
    ReasoningStep,
    ScriptedExecutor,
    ScriptedReasoner,
)
from rootcause.application import execution as e
from rootcause.application import reasoning as r
from rootcause.application.contracts import CorrelationError, ObservationOrigin
from rootcause.application.ports import ReasoningPort
from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain import identifiers as ids
from rootcause.domain import verification as v
from rootcause.domain.admission import Accepted, Admission
from rootcause.domain.budget import BudgetLimits, ModelCall, TokenUsage
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import Experiment, ExperimentResult
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.investigation import (
    DiagnosticOutcome,
    Investigation,
    InvestigationId,
    SyntheticRunRef,
)
from rootcause.domain.investigation import FindingStatus as F
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.lifecycle import InvestigationLifecycle
from rootcause.domain.records import InvestigationRecords

OWNER = InvestigationId("pricing")
EVENT = dict(actor="test", reason="fixture")
LIFE = (
    InvestigationLifecycle(
        Investigation(
            investigation_id=OWNER, run_ref=SyntheticRunRef("fixture", "pricing", 1)
        )
    )
    .start(**EVENT)
    .advance(Phase.REPRODUCING, **EVENT)
)


def link(name):
    return ids.EvidenceRef(OWNER, ids.EvidenceId(name))


def fact(name, text, kind=EvidenceKind.SOURCE):
    return Evidence(
        investigation_id=OWNER,
        evidence_id=link(name).evidence_id,
        kind=kind,
        source_ref=SourceRef(OWNER, name),
        observation=text,
    )


CI = fact("ci", "cents missing", EvidenceKind.CI)
SOURCE = fact("price", "return int(amount)")
SPEC = fact("spec", "keep cents")
INITIAL = Admission(
    InvestigationRecords(OWNER, evidence=(CI, SOURCE, SPEC)),
    BudgetLimits(4, 3, 100, 20, 50, 10),
)
CONTEXT = v.VerificationContext(
    link("ci"), "head", None, "test_price", "cents", "linux", None
)
CANDIDATE = Hypothesis(
    investigation_id=OWNER,
    hypothesis_id=ids.HypothesisId("floor"),
    claim="lost cents",
    proposed_mechanism="integer cast",
    prediction="pass after removing cast",
    evidence_refs=(link("price"),),
)
HR = ids.HypothesisRef(OWNER, CANDIDATE.hypothesis_id)
REPRO = Experiment(
    investigation_id=OWNER,
    experiment_id=ids.ExperimentId("reproduce"),
    kind=K.REPRODUCTION,
    revision="head",
    test_target_id="test_price",
    predicted_outcome=P.TEST_FAILURE,
)
PROBE = replace(
    REPRO,
    experiment_id=ids.ExperimentId("probe"),
    kind=K.HYPOTHESIS_TEST,
    hypothesis_ref=HR,
    predicted_outcome=P.PASS,
    intervention_fingerprint="remove-cast",
)
# Fixed independently of the scripted reasoning response.
EXPECTED = v.Expectation(
    CANDIDATE,
    SOURCE,
    SPEC,
    "remove-cast",
    P.PASS,
    "already rounded input",
    P.TEST_FAILURE,
)
CALL = ModelCall(30, 8)


def ok(decision):
    assert isinstance(decision, Accepted), decision
    return decision.state


def scripted_result(plan, sequence, outcome, environment="linux", signature="cents"):
    ref = ids.ExperimentRef(OWNER, plan.experiment_id)
    request = e.ExecutionRequest(
        ref,
        1,
        sequence,
        "head",
        "test_price",
        plan.intervention_fingerprint,
        "linux",
        10,
    )
    if outcome is None:
        observed = e.ExecutionFailure(e.ExecutionFailureReason.UNKNOWN_COMPLETION)
    else:
        result = ExperimentResult(
            investigation_id=OWNER,
            experiment_ref=ref,
            result_id=ids.ExperimentResultId(plan.experiment_id.value),
            attempt=1,
            observed_outcome=outcome,
            test_count=1 if outcome in (O.PASS, O.TEST_FAILURE) else None,
            failure_signature=signature if outcome is O.TEST_FAILURE else None,
        )
        identity = v.Identity(
            ids.ExperimentResultRef(OWNER, result.result_id),
            "head",
            "test_price",
            plan.intervention_fingerprint,
            environment,
        )
        observed = e.ExecutionObservation(result, identity)
    return ExecutionStep(request, e.ExecutionResponse(ref, 1, sequence, observed, 4))


def record(state, response, life, context):
    observation = response.observation
    result = (
        observation.result if isinstance(observation, e.ExecutionObservation) else None
    )
    state = ok(
        state.settle(
            life.investigation,
            state.pending,
            state.elapsed_ms + response.duration_ms,
            result,
        )
    )
    if result:
        evidence = Evidence(
            investigation_id=OWNER,
            evidence_id=ids.EvidenceId(result.result_id.value),
            kind=EvidenceKind.EXECUTION,
            observation=result.observed_outcome.value,
            result_ref=observation.identity.result,
        )
        state = replace(state, records=state.records.record_evidence(evidence))
        context = replace(
            context, executions=(*context.executions, observation.identity)
        )
    return state, context


@pytest.fixture
def reproduced():
    inv = LIFE.investigation
    reserved = ok(INITIAL.propose(inv, REPRO, 0, 10))
    for snapshot in (INITIAL, reserved):
        with pytest.raises(ValueError):
            e.ExecutionRequest.from_started(snapshot, "linux")
    started = ok(reserved.start(inv, reserved.pending, 0))
    executor = ScriptedExecutor((scripted_result(REPRO, 1, O.TEST_FAILURE),))
    request = e.ExecutionRequest.from_started(started, "linux")
    assert not hasattr(request, "predicted_outcome")
    reply = executor.execute(request)
    e.validate_execution_response(request, reply)
    return record(started, reply, LIFE, CONTEXT)


def model_request(state, life, purpose, focus=None):
    inv = life.investigation
    held = ok(state.model_call(inv, CALL, state.elapsed_ms))
    started = ok(held.start(inv, held.pending, held.elapsed_ms))
    budget = started.usage
    request = r.ReasoningRequest(
        started.pending.sequence,
        purpose,
        started.records,
        CALL,
        budget.remaining_ms,
        budget.available_executions,
        budget.available_calls,
        focus,
    )
    return started, request


@pytest.mark.parametrize(
    "usage",
    [TokenUsage(48, 13), TokenUsage(48, None), TokenUsage(None, 13), TokenUsage()],
)
def test_malformed_output_is_charged(reproduced, usage):
    state, _ = reproduced
    life = LIFE.advance(Phase.HYPOTHESIZING, **EVENT)
    started, request = model_request(state, life, r.ReasoningPurpose.HYPOTHESIZE)
    with pytest.raises(ValueError):
        e.ExecutionRequest.from_started(started, "linux")
    failed = r.ReasoningFailure(r.ReasoningFailureReason.INVALID_RESPONSE)
    response = r.ReasoningResponse(OWNER, 2, failed, usage, 101)
    reasoner = ScriptedReasoner((ReasoningStep(request, response),))
    reply = reasoner.reason(request)
    r.validate_reasoning_response(request, reply)
    settled = ok(
        started.settle(
            life.investigation,
            started.pending,
            started.elapsed_ms + reply.duration_ms,
            reply.usage,
        )
    )
    assert settled.history[-1].observation == usage
    assert settled.history[-1].overrun is (usage != TokenUsage())
    assert (
        settled.usage.model_calls == 1
        and settled.elapsed_ms == 105
        and settled.usage.wall_overrun
    )
    assert settled.records == state.records and not state.records.hypotheses
    assert len(reasoner.history) == 1


@pytest.fixture
def planned(reproduced):
    state, context = reproduced
    life = LIFE.advance(Phase.HYPOTHESIZING, **EVENT)
    started, request = model_request(state, life, r.ReasoningPurpose.HYPOTHESIZE)
    proposal = r.HypothesisProposal(replace(CANDIDATE))
    first = r.ReasoningResponse(OWNER, 2, proposal, TokenUsage(30, 5), 2)
    records = state.records.add_hypothesis(CANDIDATE)
    planning = r.ReasoningRequest(
        3, r.ReasoningPurpose.PLAN_EXPERIMENT, records, CALL, 94, 3, 1, HR
    )
    second = r.ReasoningResponse(
        OWNER, 3, r.ExperimentProposal(PROBE), TokenUsage(20, 4), 3
    )
    adapter = ScriptedReasoner(
        (ReasoningStep(request, first), ReasoningStep(planning, second))
    )
    reply = adapter.reason(request)
    r.validate_reasoning_response(request, reply)
    state = ok(
        started.settle(
            life.investigation,
            started.pending,
            started.elapsed_ms + reply.duration_ms,
            reply.usage,
        )
    )
    state = replace(
        state, records=state.records.add_hypothesis(reply.decision.hypothesis)
    )
    life = life.advance(Phase.PLANNING, **EVENT)
    started, request = model_request(
        state, life, r.ReasoningPurpose.PLAN_EXPERIMENT, HR
    )
    reply = adapter.reason(request)
    r.validate_reasoning_response(request, reply)
    state = ok(
        started.settle(
            life.investigation,
            started.pending,
            started.elapsed_ms + reply.duration_ms,
            reply.usage,
        )
    )
    assert state.elapsed_ms == 9 and adapter.remaining_steps == 0
    before = v.verify(state, context)
    reserved = ok(
        state.propose(
            life.investigation, reply.decision.experiment, state.elapsed_ms, 10
        )
    )
    return InvestigationSnapshot(life, reserved, context, (before,))


def run_probe(planned, outcome, environment="linux", signature="cents", bind=True):
    ctx = planned.verification_context
    if bind:
        ctx = replace(ctx, declarations=(v.declare(planned.admission, EXPECTED),))
    store = InMemoryInvestigationStore()
    store.save(replace(planned, verification_context=ctx))
    saved = store.load(OWNER)
    ticket = planned.admission.pending
    assert saved.admission.pending is ticket
    if bind:
        assert saved.verification_context.declarations[0] is ctx.declarations[0]
        assert ctx.declarations[0].ticket is ticket
    life = saved.lifecycle.advance(Phase.EXECUTING, **EVENT)
    started = ok(saved.admission.start(life.investigation, ticket, 9))
    executor = ScriptedExecutor(
        (scripted_result(PROBE, 4, outcome, environment, signature),)
    )
    request = e.ExecutionRequest.from_started(started, "linux")
    reply = executor.execute(request)
    assert reply.origin is ObservationOrigin.SCRIPTED
    e.validate_execution_response(request, reply)
    state, ctx = record(started, reply, life, ctx)
    report = v.verify(state, ctx)
    store.save(
        InvestigationSnapshot(
            life.advance(Phase.ASSESSING, **EVENT),
            state,
            ctx,
            (*saved.assessments, report),
        )
    )
    current = store.load(OWNER)
    assert isinstance(current.lifecycle.investigation.run_ref, SyntheticRunRef)
    assert current.admission.history[-1].reservation is ticket
    assert (
        current.admission.usage.executions == 2
        and current.admission.usage.model_calls == 2
    )
    assert current.admission.elapsed_ms == 13
    assert current.assessments[0] is saved.assessments[0]
    assert saved.assessments[0].mechanism.status is F.NOT_EVALUATED
    assert len(saved.admission.records.results) == 1
    return current


@pytest.mark.parametrize(
    "outcome,options,expected",
    [
        (O.PASS, {}, F.SUPPORTED),
        (O.PASS, dict(bind=False), F.INCONCLUSIVE),
        (O.TEST_FAILURE, {}, F.CONTRADICTED),
        (O.TEST_FAILURE, dict(signature="other"), F.INCONCLUSIVE),
        (O.PASS, dict(environment="different"), F.INCONCLUSIVE),
        (O.TIMEOUT, {}, F.INCONCLUSIVE),
        (O.SETUP_ERROR, {}, F.INCONCLUSIVE),
        (O.CANCELLED, {}, F.INCONCLUSIVE),
        (O.UNRESOLVED, {}, F.INCONCLUSIVE),
        (None, {}, F.INCONCLUSIVE),
    ],
)
def test_verification_after_storage(planned, outcome, options, expected):
    saved = run_probe(planned, outcome, **options)
    report = saved.assessments[-1]
    assert report.mechanism.status is expected
    assert v.verify(saved.admission, saved.verification_context) == report
    if outcome is None:
        assert saved.admission.history[-1].observation is None
        assert len(saved.admission.records.results) == 1
    else:
        assert (
            saved.admission.records.get_evidence(link("probe")).result_ref
            == report.observations[-1].result
        )
    if outcome is O.TEST_FAILURE and not options:
        life = saved.lifecycle.advance(Phase.HYPOTHESIZING, **EVENT)
        _, req = model_request(
            saved.admission, life, r.ReasoningPurpose.REVISE_HYPOTHESIS, HR
        )
        assert req.records.results[-1].observed_outcome is O.TEST_FAILURE


def test_same_owner_other_timeline(planned):
    other = replace(planned.admission, pending=replace(planned.admission.pending))
    foreign = v.declare(other, EXPECTED)
    assert (
        foreign.ticket == planned.admission.pending
        and foreign.ticket is not planned.admission.pending
    )
    with pytest.raises(ValueError):
        replace(
            planned,
            verification_context=replace(
                planned.verification_context, declarations=(foreign,)
            ),
        )
    success = run_probe(planned, O.PASS)
    failure = run_probe(planned, O.TEST_FAILURE)
    with pytest.raises(ValueError):
        replace(success, assessments=failure.assessments)
    with pytest.raises(ValueError):
        replace(success, assessments=success.assessments[::-1])
    with pytest.raises(ValueError):
        replace(
            success,
            verification_context=replace(success.verification_context, declarations=()),
        )
    with pytest.raises(ValueError):
        replace(planned, assessments=success.assessments)


def test_matched_assessment_requires_original_comparison_metadata(planned):
    saved = run_probe(planned, O.PASS)
    ctx = saved.verification_context
    first, second = ctx.executions
    with pytest.raises(ValueError):
        replace(
            saved,
            verification_context=replace(
                ctx, executions=(first, replace(second, environment="other"))
            ),
        )
    with pytest.raises(ValueError):
        replace(
            saved, verification_context=replace(ctx, declarations=ctx.declarations * 2)
        )


def test_history_cannot_certify_current_state(planned):
    saved = run_probe(planned, O.PASS)
    life = saved.lifecycle
    claimed = replace(
        life, investigation=replace(life.investigation, mechanism_status=F.SUPPORTED)
    )
    assert replace(saved, lifecycle=claimed).assessments == saved.assessments
    # New rival has no experiment. Earlier support is still legitimate history.
    rival = replace(
        CANDIDATE,
        hypothesis_id=ids.HypothesisId("rival"),
        proposed_mechanism="rounded input",
    )
    later = replace(
        saved.admission, records=saved.admission.records.add_hypothesis(rival)
    )
    assert replace(saved, admission=later).assessments == saved.assessments
    with pytest.raises(ValueError):
        replace(saved, admission=later, lifecycle=claimed)


def test_reasoning_cannot_return_trusted_expectation_or_declaration(planned):
    for value in (
        EXPECTED,
        v.declare(planned.admission, EXPECTED),
        planned.assessments[0],
    ):
        with pytest.raises(TypeError):
            r.ReasoningResponse(OWNER, 1, value, TokenUsage(), 1)


def test_execution_overrun_reaches_settlement():
    inv = LIFE.investigation
    reserved = ok(INITIAL.propose(inv, REPRO, 0, 10))
    started = ok(reserved.start(inv, reserved.pending, 0))
    step = scripted_result(REPRO, 1, O.TIMEOUT)
    executor = ScriptedExecutor(
        (replace(step, response=replace(step.response, duration_ms=15)),)
    )
    reply = executor.execute(e.ExecutionRequest.from_started(started, "linux"))
    settled, _ = record(started, reply, LIFE, CONTEXT)
    assert settled.history[-1].overrun and settled.elapsed_ms == 15
    assert settled.records.results[0].observed_outcome is O.TIMEOUT
    assert executor.remaining_steps == 0 and len(executor.history) == 1


def test_terminal_snapshot_uses_verification_outcome(planned):
    saved = run_probe(planned, O.PASS)
    report = saved.assessments[-1]
    inv = replace(
        saved.lifecycle.investigation,
        localization_status=report.localization.status,
        mechanism_status=report.mechanism.status,
    )
    finalizing = replace(saved.lifecycle, investigation=inv).advance(
        Phase.FINALIZING, **EVENT
    )
    complete = finalizing.complete(report.diagnostic_outcome, **EVENT)
    assert replace(saved, lifecycle=complete).admission is saved.admission
    with pytest.raises(ValueError):
        replace(
            saved,
            lifecycle=finalizing.complete(
                saved.assessments[0].diagnostic_outcome, **EVENT
            ),
        )


def completed_checkpoint(saved):
    report = saved.assessments[-1]
    inv = replace(
        saved.lifecycle.investigation,
        localization_status=report.localization.status,
        mechanism_status=report.mechanism.status,
        remediation_status=report.remediation.status,
    )
    finalizing = replace(saved.lifecycle, investigation=inv).advance(
        Phase.FINALIZING, **EVENT
    )
    return replace(
        saved, lifecycle=finalizing.complete(report.diagnostic_outcome, **EVENT)
    )


@pytest.mark.parametrize("outcome", [O.PASS, O.TEST_FAILURE, O.TIMEOUT])
@pytest.mark.parametrize("field", ["localization_status", "mechanism_status"])
def test_completed_cannot_omit_evaluated_dimension(planned, outcome, field):
    checkpoint = completed_checkpoint(run_probe(planned, outcome))
    inv = checkpoint.lifecycle.investigation
    assert getattr(inv, field) is not F.NOT_EVALUATED
    omitted = replace(inv, **{field: F.NOT_EVALUATED})
    with pytest.raises(ValueError):
        replace(
            checkpoint, lifecycle=replace(checkpoint.lifecycle, investigation=omitted)
        )


@pytest.mark.parametrize(
    "change",
    [
        dict(localization_status=F.CONTRADICTED),
        dict(mechanism_status=F.INCONCLUSIVE),
        dict(remediation_status=F.SUPPORTED),
    ],
)
def test_completed_cannot_misstate_dimension(planned, change):
    checkpoint = completed_checkpoint(run_probe(planned, O.PASS))
    wrong = replace(checkpoint.lifecycle.investigation, **change)
    with pytest.raises(ValueError):
        replace(
            checkpoint, lifecycle=replace(checkpoint.lifecycle, investigation=wrong)
        )


def test_non_diagnostic_checkpoints_need_no_final_report(planned):
    saved = run_probe(planned, O.PASS)
    life = saved.lifecycle
    finalizing = life.advance(Phase.FINALIZING, **EVENT)
    for checkpoint in (
        life,
        finalizing,
        life.cancel(**EVENT),
        life.fail(**EVENT),
        finalizing.complete(DiagnosticOutcome.UNSUPPORTED, **EVENT),
    ):
        assert replace(saved, lifecycle=checkpoint, assessments=()).assessments == ()


@pytest.mark.parametrize("outcome", [O.PASS, O.TIMEOUT])
def test_completed_requires_retained_final_report(planned, outcome):
    saved = completed_checkpoint(run_probe(planned, outcome))
    with pytest.raises(ValueError):
        replace(saved, assessments=())


def test_completed_rejects_stale_history_with_same_outcome(planned):
    saved = completed_checkpoint(run_probe(planned, O.TIMEOUT))
    prior, current = saved.assessments
    assert prior.diagnostic_outcome is current.diagnostic_outcome
    with pytest.raises(ValueError):
        replace(saved, assessments=(prior,))


def test_final_report_must_retain_current_evidence_even_if_statuses_match(planned):
    saved = completed_checkpoint(run_probe(planned, O.PASS))
    records = saved.admission.records
    extra = replace(
        records.get_evidence(link("probe")), evidence_id=ids.EvidenceId("additional")
    )
    later = replace(saved.admission, records=records.record_evidence(extra))
    report = v.verify(later, saved.verification_context)
    prior = saved.assessments[-1]
    assert report.mechanism.status is prior.mechanism.status
    assert report.diagnostic_outcome is prior.diagnostic_outcome
    assert link("additional") in report.mechanism.evidence
    with pytest.raises(ValueError):
        replace(saved, admission=later)
    updated = replace(saved, admission=later, assessments=(*saved.assessments, report))
    assert updated.assessments[:-1] == saved.assessments


class FaultyReasoner:
    """Exercise #24's caller-side proposal checks without relaxing scripted steps."""

    def __init__(self, decision: r.ReasoningDecision, usage: TokenUsage) -> None:
        self.decision = decision
        self.usage = usage

    def reason(self, request: r.ReasoningRequest) -> r.ReasoningResponse:
        return r.ReasoningResponse(
            request.investigation_id, request.sequence, self.decision, self.usage, 7
        )


@pytest.mark.parametrize(
    "proposal,error,usage",
    [
        (
            r.HypothesisProposal(
                replace(
                    CANDIDATE,
                    hypothesis_id=ids.HypothesisId("new"),
                    evidence_refs=(link("missing"),),
                )
            ),
            "unknown evidence reference",
            TokenUsage(20, 4),
        ),
        (
            r.HypothesisProposal(CANDIDATE),
            "duplicate hypothesis ID",
            TokenUsage(31, None),
        ),
        (
            r.ExperimentProposal(PROBE),
            "unexpected experiment proposal",
            TokenUsage(None, 9),
        ),
    ],
)
def test_correlated_invalid_proposal_still_costs_a_call(
    reproduced, proposal, error, usage
):
    state, _ = reproduced
    state = replace(state, records=state.records.add_hypothesis(CANDIDATE))
    life = LIFE.advance(Phase.HYPOTHESIZING, **EVENT)
    started, request = model_request(state, life, r.ReasoningPurpose.HYPOTHESIZE)
    port: ReasoningPort = FaultyReasoner(proposal, usage)
    response = port.reason(request)
    assert response.decision is proposal
    with pytest.raises(ValueError, match=error):
        ReasoningStep(request, response)
    with pytest.raises(ValueError, match=error):
        Invocation(1, request, Disposition.MATCHED, response)
    with pytest.raises(ValueError, match=error) as rejected:
        r.validate_reasoning_response(request, response)
    assert not isinstance(rejected.value, CorrelationError)
    # Attribution succeeded. Reject the proposal but settle the consumed call.
    settled = ok(
        started.settle(
            life.investigation,
            started.pending,
            started.elapsed_ms + response.duration_ms,
            response.usage,
        )
    )
    assert settled.history[-1].reservation is started.pending
    assert settled.history[-1].observation == usage
    assert settled.elapsed_ms == state.elapsed_ms + 7
    assert settled.usage.model_calls == 1 and settled.pending is None
    assert settled.records == state.records
    assert settled.usage.executions == state.usage.executions
    with pytest.raises(CorrelationError):
        r.validate_reasoning_response(
            request, replace(response, sequence=response.sequence + 1)
        )


def test_completed_can_retain_genuinely_unevaluated_dimensions():
    report = v.verify(INITIAL, CONTEXT)
    assert report.localization.status is report.mechanism.status is F.NOT_EVALUATED
    life = LIFE.advance(Phase.FINALIZING, **EVENT).complete(
        DiagnosticOutcome.INCONCLUSIVE, **EVENT
    )
    assert InvestigationSnapshot(life, INITIAL, CONTEXT, (report,)).assessments == (
        report,
    )
