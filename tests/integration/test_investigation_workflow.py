"""M1 synthetic use case. FR-006/V-FR-006, FR-007/V-FR-007, FR-008/V-FR-008,
FR-009/V-FR-009, FR-010/V-FR-010, FR-011/V-FR-011, FR-012/V-FR-012,
FR-013/V-FR-013, NFR-006/V-NFR-006 and NFR-008/V-NFR-008.
"""

from dataclasses import replace

import pytest

from rootcause.adapters.scripted import (
    ExecutionStep,
    ReasoningStep,
    ScriptedExecutor,
    ScriptedReasoner,
    ScriptExhausted,
)
from rootcause.application import execution as e
from rootcause.application import reasoning as r
from rootcause.application.events import Decision
from rootcause.application.fixtures import (
    InvestigationFixture,
    PermittedProbe,
    RetryPolicy,
)
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.domain import identifiers as ids
from rootcause.domain import verification as v
from rootcause.domain.budget import BudgetLimits, ModelCall, TokenUsage
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import Experiment, ExperimentResult
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.investigation import DiagnosticOutcome as D
from rootcause.domain.investigation import FindingStatus as F
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.investigation import LifecycleState as State
from rootcause.domain.records import InvestigationRecords

OWNER = InvestigationId("prices")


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


CI = fact("ci", "rounding", EvidenceKind.CI)
SRC = fact("price", "int(amount)")
SPEC = fact("spec", "keep cents")
CTX = v.VerificationContext(
    link("ci"), "head", "base", "price", "rounding", "linux", "bundle"
)
H = Hypothesis(
    investigation_id=OWNER,
    hypothesis_id=ids.HypothesisId("cast"),
    claim="loses cents",
    proposed_mechanism="truncation",
    prediction="passes without cast",
    evidence_refs=(link("price"),),
)
HR = ids.HypothesisRef(OWNER, H.hypothesis_id)
REPRO = Experiment(
    investigation_id=OWNER,
    experiment_id=ids.ExperimentId("repro"),
    kind=K.REPRODUCTION,
    revision="head",
    test_target_id="price",
    predicted_outcome=P.TEST_FAILURE,
)
BASE = replace(
    REPRO,
    experiment_id=ids.ExperimentId("base"),
    revision="base",
    kind=K.BASELINE,
    predicted_outcome=P.PASS,
)
REVERT = replace(
    BASE,
    experiment_id=ids.ExperimentId("revert"),
    revision="head",
    kind=K.LOCALIZATION,
    intervention_fingerprint="bundle",
)
PROBE = replace(
    REVERT,
    experiment_id=ids.ExperimentId("probe"),
    kind=K.HYPOTHESIS_TEST,
    intervention_fingerprint="cast",
    hypothesis_ref=HR,
)
RULE = v.Expectation(H, SRC, SPEC, "cast", P.PASS, "bad input", P.TEST_FAILURE)
FIX = InvestigationFixture(
    investigation_id=OWNER,
    run_ref=SyntheticRunRef("repo", "ci", 1),
    initial_evidence=(CI, SRC, SPEC),
    verification_context=CTX,
    limits=BudgetLimits(6, 6, 100, 10, 50, 10),
    reproduction=REPRO,
    baseline=BASE,
    localization_plans=(REVERT,),
    model_call=ModelCall(30, 8),
    execution_duration_ms=10,
    permitted_probes=(PermittedProbe("head", "price", "cast"),),
    expectations=(RULE,),
)


class RecordingStore:
    def __init__(self):
        self.history = []

    def load(self, investigation_id):
        assert investigation_id == OWNER
        return self.history[-1] if self.history else None

    def save(self, snapshot):
        assert replace(snapshot) == snapshot
        a = snapshot.admission
        if self.history:
            prev = self.history[-1]
            b = prev.admission
            assert b.elapsed_ms <= a.elapsed_ms
            for earlier, later in (
                (prev.lifecycle.history, snapshot.lifecycle.history),
                (prev.events, snapshot.events),
                (prev.assessments, snapshot.assessments),
                (b.history, a.history),
                (b.records.evidence, a.records.evidence),
                (b.records.results, a.records.results),
                (b.records.hypotheses, a.records.hypotheses),
                (b.records.experiments, a.records.experiments),
            ):
                assert later[: len(earlier)] == earlier
            if b.pending:
                if a.pending:
                    assert a.pending is b.pending
                elif len(a.history) > len(b.history):
                    assert a.history[-1].reservation is b.pending
                else:
                    assert b.started_ms is None
        for d in snapshot.verification_context.declarations:
            assert d.ticket is a.pending or any(
                d.ticket is s.reservation for s in a.history
            )
        if snapshot.lifecycle.investigation.lifecycle_state is not State.RUNNING:
            assert a.pending is None
        assert all(
            any(
                ev.result_ref == ids.ExperimentResultRef(OWNER, result.result_id)
                for ev in a.records.evidence
            )
            for result in a.records.results
        )
        self.history.append(snapshot)


def step(
    plan, seq, outcome, attempt=1, duration=2, signature="rounding", environment="linux"
):
    ref = ids.ExperimentRef(OWNER, plan.experiment_id)
    request = e.ExecutionRequest(
        ref,
        attempt,
        seq,
        plan.revision,
        "price",
        plan.intervention_fingerprint,
        "linux",
        10,
    )
    if isinstance(outcome, e.ExecutionFailureReason):
        observed = e.ExecutionFailure(outcome)
    else:
        result = ExperimentResult(
            investigation_id=OWNER,
            experiment_ref=ref,
            result_id=ids.ExperimentResultId(f"r{seq}"),
            attempt=attempt,
            observed_outcome=outcome,
            test_count=1 if outcome in (O.PASS, O.TEST_FAILURE) else None,
            failure_signature=signature if outcome is O.TEST_FAILURE else None,
        )
        identity = v.Identity(
            ids.ExperimentResultRef(OWNER, result.result_id),
            plan.revision,
            "price",
            plan.intervention_fingerprint,
            environment,
        )
        observed = e.ExecutionObservation(result, identity)
    return ExecutionStep(
        request, e.ExecutionResponse(ref, attempt, seq, observed, duration)
    )


FIRST = step(REPRO, 1, O.TEST_FAILURE)
GREEN = step(BASE, 2, O.PASS)
LOCAL = step(REVERT, 3, O.PASS)
PREFIX = (FIRST, GREEN, LOCAL)


def run(
    steps=(), fixture=FIX, reasoner=None, store=None, cancelled=None, executor=None
):
    executor = executor or ScriptedExecutor(steps)
    store = store or RecordingStore()
    reasoner = reasoner or ScriptedReasoner(())
    service = InvestigationOrchestrator(
        reasoning=reasoner, execution=executor, store=store
    )
    result = service.run(fixture, cancelled=cancelled)
    assert result is store.load(OWNER)
    if isinstance(executor, ScriptedExecutor):
        assert executor.remaining_steps == 0
    if isinstance(reasoner, ScriptedReasoner):
        assert reasoner.remaining_steps == 0
    inv = result.lifecycle.investigation
    assert inv.lifecycle_state in (State.COMPLETED, State.CANCELLED, State.FAILED)
    if inv.diagnostic_outcome in (D.SUPPORTED, D.PARTIAL, D.INCONCLUSIVE):
        final = v.verify(result.admission, result.verification_context)
        assert result.assessments[-1] == final
        assert inv.diagnostic_outcome is final.diagnostic_outcome
        assert (
            inv.localization_status,
            inv.mechanism_status,
            inv.remediation_status,
        ) == (final.localization.status, final.mechanism.status, F.NOT_EVALUATED)
    return result


def test_initial_and_duplicate():
    store = RecordingStore()
    result = run(fixture=replace(FIX, supported_environments=()), store=store)
    assert store.history[0].lifecycle.investigation.lifecycle_state is State.QUEUED
    assert result.lifecycle.investigation.diagnostic_outcome is D.UNSUPPORTED
    with pytest.raises(ValueError):
        run(store=store)
    assert store.load(OWNER) is result


@pytest.mark.parametrize(
    "outcome,signature,environment",
    [
        (O.PASS, None, "linux"),
        (O.TEST_FAILURE, "other", "linux"),
        (O.TEST_FAILURE, "rounding", "other"),
        (O.SETUP_ERROR, None, "linux"),
    ],
)
def test_nonreproduction(outcome, signature, environment):
    result = run(
        (step(REPRO, 1, outcome, signature=signature, environment=environment),)
    )
    assert result.lifecycle.investigation.diagnostic_outcome is D.INCONCLUSIVE
    assert result.admission.usage.executions == 1
    assert result.admission.records.results[0].failure_signature == signature


def test_execution_budget_retains_localization():
    result = run(
        PREFIX, replace(FIX, limits=replace(FIX.limits, max_execution_attempts=3))
    )
    assert result.lifecycle.investigation.diagnostic_outcome is D.PARTIAL
    assert result.admission.usage.model_calls == 0
    assert result.lifecycle.history[-1].reason == "executions_exhausted"


def reasoning_script(decision=None):
    records = InvestigationRecords(OWNER, evidence=FIX.initial_evidence)
    for plan, execution in zip((REPRO, BASE, REVERT), PREFIX, strict=True):
        observed = execution.response.observation
        records = (
            records.add_experiment(plan)
            .record_result(observed.result)
            .record_evidence(
                Evidence(
                    investigation_id=OWNER,
                    evidence_id=ids.EvidenceId(
                        f"execution-{execution.response.sequence}"
                    ),
                    kind=EvidenceKind.EXECUTION,
                    observation=observed.result.observed_outcome.value,
                    result_ref=observed.identity.result,
                )
            )
        )
    req = r.ReasoningRequest(
        4, r.ReasoningPurpose.HYPOTHESIZE, records, FIX.model_call, 94, 3, 5
    )
    first = ReasoningStep(
        req,
        r.ReasoningResponse(
            OWNER, 4, decision or r.HypothesisProposal(H), TokenUsage(20, 3), 1
        ),
    )
    if decision:
        return ScriptedReasoner((first,))
    plan = r.ReasoningRequest(
        5,
        r.ReasoningPurpose.PLAN_EXPERIMENT,
        records.add_hypothesis(H),
        FIX.model_call,
        93,
        3,
        4,
        HR,
    )
    return ScriptedReasoner(
        (
            first,
            ReasoningStep(
                plan,
                r.ReasoningResponse(
                    OWNER, 5, r.ExperimentProposal(PROBE), TokenUsage(20, 4), 1
                ),
            ),
        )
    )


def test_supported():
    store = RecordingStore()
    result = run(
        (*PREFIX, step(PROBE, 6, O.PASS)), reasoner=reasoning_script(), store=store
    )
    assert result.lifecycle.investigation.diagnostic_outcome is D.SUPPORTED
    assert (
        result.admission.usage.executions == 4
        and result.admission.usage.model_calls == 2
    )
    assert result.admission.elapsed_ms == 10
    assert (
        result.verification_context.declarations[0].ticket
        is result.admission.history[-1].reservation
    )
    assert [s.resulting_phase for s in result.lifecycle.history] == [
        Phase.COLLECTING,
        Phase.REPRODUCING,
        Phase.LOCALIZING,
        Phase.HYPOTHESIZING,
        Phase.PLANNING,
        Phase.EXECUTING,
        Phase.ASSESSING,
        Phase.FINALIZING,
        None,
    ]


def test_abstain():
    result = run(
        PREFIX,
        reasoner=reasoning_script(
            r.StopProposal(r.StopReason.INSUFFICIENT_INFORMATION)
        ),
    )
    assert result.lifecycle.investigation.diagnostic_outcome is D.PARTIAL
    assert result.lifecycle.history[-1].reason == "insufficient_information"


class Replies:
    """Test-only port, including responses a strict script cannot represent."""

    def __init__(self, *decisions, duration=0, usage=None, stale=False):
        self.requests = []
        self.decisions = decisions
        self.duration = duration
        self.usage = TokenUsage() if usage is None else usage
        self.stale = stale

    def reason(self, request):
        self.requests.append(request)
        assert len(self.requests) <= len(self.decisions)
        return r.ReasoningResponse(
            OWNER,
            request.sequence + int(self.stale),
            self.decisions[len(self.requests) - 1],
            self.usage,
            self.duration,
        )


@pytest.mark.parametrize(
    "mode", ["invalid", "unauthorized", "duplicate", "unknown_evidence"]
)
def test_zero_time_rejections(mode):
    first = r.HypothesisProposal(H)
    bad = r.ExperimentProposal(replace(PROBE, intervention_fingerprint="untrusted"))
    if mode == "unknown_evidence":
        decisions = [
            r.HypothesisProposal(replace(H, evidence_refs=(link("missing"),)))
        ] * 6
    elif mode == "invalid":
        decisions = [bad] * 6
    elif mode == "duplicate":
        decisions = [first] + [
            r.ExperimentProposal(replace(PROBE, experiment_id=REPRO.experiment_id))
        ] * 5
    else:
        decisions = [first] + [bad] * 5
    port = Replies(*decisions, usage=TokenUsage(7, None))
    saved = run(PREFIX, reasoner=port)
    assert len(port.requests) == saved.admission.usage.model_calls == 6
    assert saved.admission.elapsed_ms == 6
    assert saved.admission.usage.executions == 3
    assert saved.admission.history[-1].observation == TokenUsage(7, None)
    assert saved.lifecycle.history[-1].reason == "calls_exhausted"
    assert saved.events[-1].decision is (
        Decision.UNAUTHORIZED if mode == "unauthorized" else Decision.INVALID_PROPOSAL
    )


def test_unknown_expectation_cannot_certify():
    saved = run(
        (*PREFIX, step(PROBE, 6, O.PASS)),
        replace(FIX, expectations=()),
        reasoner=reasoning_script(),
    )
    assert saved.lifecycle.investigation.mechanism_status is F.INCONCLUSIVE
    assert not saved.verification_context.declarations


def test_missing_baseline():
    fixture = replace(
        FIX,
        baseline=None,
        localization_plans=(),
        verification_context=replace(CTX, baseline=None),
    )
    saved = run(
        (FIRST, step(PROBE, 4, O.PASS)),
        fixture,
        Replies(r.HypothesisProposal(H), r.ExperimentProposal(PROBE)),
    )
    assert saved.lifecycle.investigation.mechanism_status is F.SUPPORTED
    assert saved.lifecycle.investigation.localization_status is F.INCONCLUSIVE


def test_script_error_propagates():
    store = RecordingStore()
    with pytest.raises(ScriptExhausted):
        run(PREFIX, store=store)
    assert store.history[-1].admission.pending is None


def candidates(count):
    candidates = []
    probes = []
    rules = []
    decisions = []
    prior = None
    for i in range(count):
        name = f"idea-{i}"
        hypothesis = replace(
            H, hypothesis_id=ids.HypothesisId(name), proposed_mechanism=name
        )
        ref = ids.HypothesisRef(OWNER, hypothesis.hypothesis_id)
        probe = replace(
            PROBE,
            experiment_id=ids.ExperimentId(name),
            hypothesis_ref=ref,
            intervention_fingerprint=name,
        )
        candidates.append(hypothesis)
        probes.append(probe)
        rules.append(replace(RULE, candidate=hypothesis, intervention=name))
        decisions.extend(
            (r.HypothesisProposal(hypothesis, prior), r.ExperimentProposal(probe))
        )
        prior = ref
    fixture = replace(
        FIX,
        expectations=tuple(rules),
        permitted_probes=tuple(
            PermittedProbe("head", "price", p.intervention_fingerprint) for p in probes
        ),
    )
    return fixture, probes, decisions


def test_revision_after_contradiction():
    fixture, probes, decisions = candidates(2)
    reasoner = Replies(*decisions)
    saved = run(
        (*PREFIX, step(probes[0], 6, O.TEST_FAILURE), step(probes[1], 9, O.PASS)),
        fixture,
        reasoner,
    )
    assert saved.lifecycle.investigation.diagnostic_outcome is D.SUPPORTED
    assert reasoner.requests[2].purpose is r.ReasoningPurpose.REVISE_HYPOTHESIS
    assert reasoner.requests[2].records.results[-1].observed_outcome is O.TEST_FAILURE
    assert saved.events[-1].decision is Decision.REVISED
    assert saved.events[-1].previous == probes[0].hypothesis_ref
    assert any(
        report.mechanism.status is F.CONTRADICTED for report in saved.assessments[:-1]
    )
    assert saved.assessments[-1].hypotheses[0].status is F.CONTRADICTED
    assert len(saved.admission.records.hypotheses) == 2
    for change in (
        dict(sequence=2),
        dict(reservation_sequence=6),
        dict(previous=probes[1].hypothesis_ref, revision=probes[0].hypothesis_ref),
    ):
        with pytest.raises(ValueError):
            replace(saved, events=(replace(saved.events[0], **change),))


def test_exhaust_revision_with_zero_durations():
    fixture, probes, decisions = candidates(4)
    fixture = replace(fixture, limits=replace(fixture.limits, max_execution_attempts=9))
    steps = tuple(
        replace(s, response=replace(s.response, duration_ms=0)) for s in PREFIX
    )
    steps += tuple(
        step(probe, 6 + 3 * i, O.TEST_FAILURE, duration=0)
        for i, probe in enumerate(probes[:3])
    )
    port = Replies(*decisions)
    saved = run(steps, fixture, port)
    assert len(port.requests) == 6
    assert saved.admission.elapsed_ms == 0
    assert saved.admission.usage.executions == 6
    assert saved.lifecycle.history[-1].reason == "calls_exhausted"


def test_repeated_physical_duplicates_never_dispatch():
    fixture, probes, decisions = candidates(3)
    dup = replace(
        probes[1], intervention_fingerprint=probes[0].intervention_fingerprint
    )
    reasoner = Replies(*decisions[:3], *([r.ExperimentProposal(dup)] * 3))
    saved = run((*PREFIX, step(probes[0], 6, O.TEST_FAILURE)), fixture, reasoner)
    assert len(reasoner.requests) == 6 and saved.admission.usage.executions == 4
    assert [ev.decision for ev in saved.events] == [Decision.REVISED] + [
        Decision.DUPLICATE
    ] * 3


UNKNOWN = e.ExecutionFailureReason.UNKNOWN_COMPLETION


@pytest.mark.parametrize("outcome", [O.TIMEOUT, O.SETUP_ERROR, O.UNRESOLVED, UNKNOWN])
def test_retry_binding(outcome):
    fixture = replace(
        FIX, retry_policy=RetryPolicy(1, (O.TIMEOUT, O.SETUP_ERROR, O.UNRESOLVED), True)
    )
    saved = run(
        (*PREFIX, step(PROBE, 6, outcome), step(PROBE, 7, O.PASS, 2)),
        fixture,
        reasoning_script(),
    )
    assert saved.lifecycle.investigation.diagnostic_outcome is D.SUPPORTED
    first, last = saved.verification_context.declarations
    assert first.ticket is saved.admission.history[-2].reservation
    assert last.ticket is saved.admission.history[-1].reservation
    assert saved.admission.usage.executions == 5
    assert saved.events[-1].decision is Decision.RETRY_REQUESTED
    assert len(saved.admission.records.results) == (4 if outcome is UNKNOWN else 5)


@pytest.mark.parametrize("outcome", [O.TIMEOUT, UNKNOWN])
def test_retry_exhaustion(outcome):
    steps = tuple(step(REPRO, i, outcome, i, duration=0) for i in range(1, 4))
    result = run(steps, replace(FIX, retry_policy=RetryPolicy(2, (O.TIMEOUT,), True)))
    assert result.admission.usage.executions == 3
    assert result.admission.elapsed_ms == 0
    assert result.lifecycle.investigation.diagnostic_outcome is (
        D.OPERATIONAL_ERROR if outcome is UNKNOWN else D.INCONCLUSIVE
    )


def test_unknown_not_safe_to_repeat():
    saved = run(
        (step(REPRO, 1, UNKNOWN),),
        replace(FIX, retry_policy=RetryPolicy(2, (O.TIMEOUT,))),
    )
    assert saved.lifecycle.investigation.lifecycle_state is State.FAILED
    assert (
        saved.admission.usage.executions == 1
        and saved.admission.history[0].observation is None
    )


@pytest.mark.parametrize("kind", list(r.ReasoningFailureReason))
def test_reasoning_failure(kind):
    port = Replies(r.ReasoningFailure(kind), duration=4, usage=TokenUsage(10, None))
    saved = run(PREFIX, reasoner=port)
    assert saved.admission.elapsed_ms == 10 and saved.admission.history[
        -1
    ].observation == TokenUsage(10, None)
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.lifecycle.investigation.localization_status is F.SUPPORTED


def test_foreign_model_response():
    saved = run(
        PREFIX,
        reasoner=Replies(
            r.HypothesisProposal(H), duration=25, usage=TokenUsage(12, 5), stale=True
        ),
    )
    assert saved.admission.history[-1].observation is None
    assert saved.admission.elapsed_ms == 6 and saved.admission.usage.model_calls == 1
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR


@pytest.mark.parametrize("attempt,seq", [(2, 1), (1, 42)])
def test_stale_execution(attempt, seq):
    class Faulty:
        def execute(self, request):
            return step(REPRO, seq, O.PASS, attempt=attempt, duration=47).response

    saved = run(executor=Faulty())
    assert saved.admission.elapsed_ms == 0 and saved.admission.usage.executions == 1
    assert saved.admission.history[0].observation is None
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR


@pytest.mark.parametrize("mode", ["duration", "tokens", "wall"])
def test_overrun_preserves_stronger_outcome(mode):
    if mode == "duration":
        saved = run(
            (*PREFIX, step(PROBE, 6, O.PASS, duration=11)), reasoner=reasoning_script()
        )
        assert saved.lifecycle.investigation.diagnostic_outcome is D.SUPPORTED
        assert saved.admission.elapsed_ms == 19
    else:
        port = Replies(
            r.HypothesisProposal(H),
            duration=99 if mode == "wall" else 0,
            usage=TokenUsage(None, 9 if mode == "tokens" else 2),
        )
        saved = run(PREFIX, reasoner=port)
        assert saved.lifecycle.investigation.diagnostic_outcome is D.PARTIAL
        assert not saved.admission.records.hypotheses
    assert saved.lifecycle.history[-1].reason == "resource_overrun"


@pytest.mark.parametrize(
    "limits,steps,reason",
    [
        (dict(max_execution_attempts=0), (), "executions_exhausted"),
        (dict(max_model_calls=0), PREFIX, "calls_exhausted"),
        (dict(max_wall_time_ms=9), (), "duration"),
        (
            dict(max_wall_time_ms=10),
            (step(REPRO, 1, O.TEST_FAILURE, duration=10),),
            "deadline",
        ),
        (dict(max_wall_time_ms=11), (FIRST,), "duration"),
        (dict(max_model_input_tokens=5), PREFIX, "input_limit"),
    ],
)
def test_budget_stop(limits, steps, reason):
    saved = run(steps, replace(FIX, limits=replace(FIX.limits, **limits)))
    assert saved.lifecycle.history[-1].reason == reason
    assert saved.admission.usage.executions == len(steps)


@pytest.mark.parametrize(
    "point", ["before", "reserved", "started", "settled", "finalizing"]
)
def test_cancel_at_checkpoint(point):
    store = RecordingStore()

    def cancel():
        snap = store.history[-1]
        state = snap.admission
        if point == "before":
            return True
        if point == "reserved":
            return state.pending is not None and state.pending.sequence == 6
        if point == "started":
            return state.started_ms is not None and state.pending.sequence == 6
        if point == "settled":
            return len(state.history) == 6
        return snap.lifecycle.investigation.phase is Phase.FINALIZING

    completed = point in ("settled", "finalizing")
    steps = (
        ()
        if point == "before"
        else (*PREFIX, step(PROBE, 6, O.PASS))
        if completed
        else PREFIX
    )
    saved = run(
        steps,
        store=store,
        cancelled=cancel,
        reasoner=None if point == "before" else reasoning_script(),
    )
    assert saved.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert saved.lifecycle.investigation.diagnostic_outcome is None
    if point == "reserved":
        assert (
            not saved.verification_context.declarations
            and saved.admission.usage.executions == 3
        )
    if point == "started":
        assert (
            saved.admission.history[-1].observation is None
            and saved.admission.usage.executions == 4
        )
    if completed:
        assert (
            saved.admission.usage.executions == 4
            and saved.lifecycle.investigation.mechanism_status is F.SUPPORTED
        )


@pytest.mark.parametrize("outcome", [UNKNOWN, O.TEST_FAILURE])
def test_cancellation_during_execution(outcome):
    class Cancel:
        requested = False

        def execute(self, request):
            self.requested = True
            return step(REPRO, 1, outcome).response

    executor = Cancel()
    saved = run(executor=executor, cancelled=lambda: executor.requested)
    assert saved.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert saved.admission.usage.executions == 1 and saved.admission.elapsed_ms == 2
    assert len(saved.admission.records.results) == (0 if outcome is UNKNOWN else 1)


def test_execution_unavailable():
    saved = run((step(REPRO, 1, e.ExecutionFailureReason.UNAVAILABLE),))
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.lifecycle.history[-1].reason == "executor_unavailable"
    assert saved.admission.elapsed_ms == 2 and not saved.admission.records.results


def test_duplicate_result_keeps_timing_and_first_observation():
    other = GREEN.response.observation
    original = FIRST.response.observation
    repeated = e.ExecutionObservation(
        replace(other.result, result_id=original.result.result_id),
        replace(other.identity, result=original.identity.result),
    )
    saved = run(
        (FIRST, replace(GREEN, response=replace(GREEN.response, observation=repeated)))
    )
    assert saved.admission.records.results == (original.result,)
    assert saved.admission.history[-1].observation is None
    assert saved.admission.elapsed_ms == 4
    assert saved.lifecycle.history[-1].reason == "invalid_execution_result"


def test_cancel_correlated_reasoning_after_dispatch():
    port = Replies(r.HypothesisProposal(H), duration=3, usage=TokenUsage(7, None))
    saved = run(PREFIX, reasoner=port, cancelled=lambda: bool(port.requests))
    assert saved.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert saved.admission.history[-1].observation == TokenUsage(7, None)
    assert saved.admission.usage.model_calls == 1 and saved.admission.elapsed_ms == 9
    assert not saved.admission.records.hypotheses


def test_two_controlled_directions_are_preserved():
    intro = replace(
        REVERT,
        experiment_id=ids.ExperimentId("add"),
        revision="base",
        predicted_outcome=P.TEST_FAILURE,
    )
    fixture = replace(
        FIX, localization_plans=(REVERT, intro), permitted_probes=(), expectations=()
    )
    saved = run((*PREFIX, step(intro, 4, O.PASS)), fixture)
    assert saved.lifecycle.investigation.localization_status is F.INCONCLUSIVE
    assert saved.assessments[-2].localization.status is F.SUPPORTED
    assert v.Reason.CONFLICT in saved.assessments[-1].localization.reasons


def test_failed_baseline_skips_localization():
    saved = run(
        (FIRST, step(BASE, 2, O.TEST_FAILURE), step(PROBE, 5, O.PASS)),
        reasoner=Replies(r.HypothesisProposal(H), r.ExperimentProposal(PROBE)),
    )
    assert saved.lifecycle.investigation.diagnostic_outcome is D.PARTIAL
    assert all(
        event.resulting_phase is not Phase.LOCALIZING
        for event in saved.lifecycle.history
    )


@pytest.mark.parametrize("which", ["model", "executor"])
def test_foreign_response_cannot_claim_consumption(which):
    foreign = InvestigationId("other")

    class Faulty:
        def reason(self, request):
            return r.ReasoningResponse(
                foreign,
                request.sequence,
                r.StopProposal(r.StopReason.NO_USEFUL_EXPERIMENT),
                TokenUsage(80, 40),
                50,
            )

        def execute(self, request):
            return e.ExecutionResponse(
                replace(request.experiment_ref, investigation_id=foreign),
                request.attempt,
                request.sequence,
                e.ExecutionFailure(UNKNOWN),
                70,
            )

    saved = (
        run(PREFIX, reasoner=Faulty()) if which == "model" else run(executor=Faulty())
    )
    assert saved.lifecycle.investigation.lifecycle_state is State.FAILED
    assert saved.admission.elapsed_ms == (6 if which == "model" else 0)
    assert saved.admission.history[-1].observation is None


def test_execution_script_error_closes_ticket():
    store = RecordingStore()
    with pytest.raises(ScriptExhausted):
        run(store=store)
    assert store.history[-1].admission.pending is None
    assert store.history[-1].admission.usage.executions == 1


def test_budget_during_retry_after_unknown():
    fixture = replace(
        FIX,
        limits=replace(FIX.limits, max_execution_attempts=1),
        retry_policy=RetryPolicy(1, (), True),
    )
    saved = run((step(REPRO, 1, UNKNOWN),), fixture)
    assert saved.admission.usage.executions == 1
    assert saved.lifecycle.history[-1].reason == "executions_exhausted"


def test_ambiguous_behavioral_contract():
    with pytest.raises(ValueError):
        replace(FIX, expectations=(RULE, RULE))
    with pytest.raises(ValueError):
        replace(FIX, expectations=(replace(RULE, source=CI),))


def test_invalid_port_return_closes_started_attempt():
    class Broken:
        def reason(self, request):
            return object()

    store = RecordingStore()
    with pytest.raises(TypeError):
        run(PREFIX, reasoner=Broken(), store=store)
    assert store.history[-1].admission.pending is None


def test_cancel_on_reserved_planning_checkpoint():
    store = RecordingStore()

    def cancelled():
        snapshot = store.history[-1]
        return snapshot.lifecycle.investigation.phase is Phase.PLANNING and bool(
            snapshot.verification_context.declarations
        )

    result = run(PREFIX, reasoner=reasoning_script(), store=store, cancelled=cancelled)
    assert result.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert not result.verification_context.declarations
    assert result.admission.usage.executions == 3


@pytest.mark.parametrize(
    "outcome,reason",
    [
        (O.SETUP_ERROR, "reproduction_setup_error"),
        (O.TIMEOUT, "reproduction_timeout"),
        (O.CANCELLED, "reproduction_cancelled"),
        (O.UNRESOLVED, "reproduction_unresolved"),
    ],
)
def test_observed_failure_distinct_from_nonreproduction(outcome, reason):
    result = run((step(REPRO, 1, outcome),))
    assert result.lifecycle.history[-1].reason == reason
    assert result.lifecycle.investigation.diagnostic_outcome is D.INCONCLUSIVE


def test_rejected_history_cannot_refer_to_execution_or_be_reordered():
    port = Replies(*([r.ExperimentProposal(PROBE)] * 6))
    result = run(PREFIX, reasoner=port)
    first, second, *_ = result.events
    for invalid in (
        (replace(first, reservation_sequence=1),),
        (replace(first, reservation_sequence=999),),
        (first, replace(second, reservation_sequence=first.reservation_sequence)),
        (replace(first, investigation_id=InvestigationId("other")),),
    ):
        with pytest.raises(ValueError):
            replace(result, events=invalid)
    with pytest.raises(TypeError):
        replace(result, events=list(result.events))


@pytest.mark.parametrize("capability", ["reason", "execute"])
@pytest.mark.parametrize("malformed", [False, True])
def test_unexpected_adapter_failure_is_retained_and_propagated(capability, malformed):
    store = RecordingStore()
    original = RuntimeError("adapter private detail")

    class Broken:
        def invoke(self, request):
            if malformed:
                return object()
            raise original

        reason = execute = invoke

    with pytest.raises(TypeError if malformed else RuntimeError) as error:
        if capability == "reason":
            run(PREFIX, reasoner=Broken(), store=store)
        else:
            run(executor=Broken(), store=store)
    if not malformed:
        assert error.value is original
    saved = store.load(OWNER)
    assert saved.lifecycle.investigation.lifecycle_state is State.FAILED
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.lifecycle.history[-1].reason == "unexpected_error"
    assert saved.admission.pending is None
    assert saved.admission.history[-1].observation is None
    assert saved.admission.usage.executions == (3 if capability == "reason" else 1)
    assert saved.admission.usage.model_calls == (1 if capability == "reason" else 0)
    if capability == "reason":
        assert saved.lifecycle.investigation.localization_status is F.SUPPORTED
        assert len(saved.admission.records.results) == 3


@pytest.mark.parametrize("during_finalization", [False, True])
def test_unexpected_error_after_settlement_preserves_observations(during_finalization):
    store = RecordingStore()
    original = LookupError("broken callback")

    def check():
        snap = store.history[-1]
        if len(snap.admission.history) == 6 and (
            not during_finalization
            or snap.lifecycle.investigation.phase is Phase.FINALIZING
        ):
            raise original
        return False

    with pytest.raises(LookupError) as error:
        run(
            (*PREFIX, step(PROBE, 6, O.PASS)),
            reasoner=reasoning_script(),
            store=store,
            cancelled=check,
        )
    assert error.value is original
    saved = store.load(OWNER)
    assert saved.lifecycle.investigation.lifecycle_state is State.FAILED
    assert saved.admission.elapsed_ms == 10
    assert len(saved.admission.records.results) == 4
    assert saved.assessments[-1].diagnostic_outcome is D.SUPPORTED


def test_secondary_cleanup_failure_does_not_replace_adapter_error():
    original = RuntimeError("primary")

    class Store(RecordingStore):
        def save(self, snapshot):
            if snapshot.admission.history:
                raise OSError("store unavailable")
            super().save(snapshot)

    class Broken:
        def execute(self, request):
            raise original

    with pytest.raises(RuntimeError) as error:
        run(store=Store(), executor=Broken())
    assert error.value is original


@pytest.mark.parametrize(
    "failure,reason",
    [
        (e.ExecutionFailureReason.UNAVAILABLE, "executor_unavailable"),
        (UNKNOWN, "unknown_completion"),
    ],
)
def test_execution_failure_precedes_overrun(failure, reason):
    saved = run(
        (*PREFIX, step(PROBE, 6, failure, duration=11)),
        replace(FIX, retry_policy=RetryPolicy(1, (), True)),
        reasoning_script(),
    )
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.lifecycle.history[-1].reason == reason
    assert saved.admission.elapsed_ms == 19 and saved.admission.history[-1].overrun
    assert saved.lifecycle.investigation.localization_status is F.SUPPORTED
    assert saved.admission.history[-1].observation is None


@pytest.mark.parametrize(
    "duration,usage", [(1, TokenUsage(31, None)), (95, TokenUsage(None, 2))]
)
def test_reasoning_failure_precedes_overrun(duration, usage):
    port = Replies(
        r.ReasoningFailure(r.ReasoningFailureReason.INVALID_RESPONSE),
        duration=duration,
        usage=usage,
    )
    saved = run(PREFIX, reasoner=port)
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.lifecycle.history[-1].reason == "reasoning_invalid_response"
    assert saved.admission.elapsed_ms == 6 + duration
    assert saved.admission.history[-1].observation == usage
    assert saved.lifecycle.investigation.localization_status is F.SUPPORTED


@pytest.mark.parametrize(
    "limit,reason",
    [
        (dict(max_execution_attempts=1), "executions_exhausted"),
        (dict(max_wall_time_ms=10), "duration"),
    ],
)
def test_retry_budget_cannot_turn_unknown_into_diagnosis(limit, reason):
    fixture = replace(
        FIX, limits=replace(FIX.limits, **limit), retry_policy=RetryPolicy(1, (), True)
    )
    saved = run((step(REPRO, 1, UNKNOWN),), fixture)
    assert saved.lifecycle.history[-1].reason == reason
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.admission.history[-1].observation is None
    assert saved.admission.usage.executions == 1


def test_cancel_and_correlated_failure_preserve_overrun():
    port = Replies(
        r.ReasoningFailure(r.ReasoningFailureReason.UNAVAILABLE),
        duration=101,
        usage=TokenUsage(50, 20),
    )
    saved = run(PREFIX, reasoner=port, cancelled=lambda: bool(port.requests))
    assert saved.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert saved.admission.elapsed_ms == 107
    assert saved.admission.history[-1].observation == TokenUsage(50, 20)
    assert saved.admission.history[-1].overrun
    assert saved.lifecycle.investigation.localization_status is F.SUPPORTED


@pytest.fixture
def revised_twice():
    fixture, probes, decisions = candidates(3)
    steps = (
        *PREFIX,
        step(probes[0], 6, O.TEST_FAILURE),
        step(probes[1], 9, O.TEST_FAILURE),
        step(probes[2], 12, O.PASS),
    )
    store = RecordingStore()
    saved = run(steps, fixture, Replies(*decisions), store)
    assert [ev.reservation_sequence for ev in saved.events] == [7, 10]
    assert all(s.events == saved.events[: len(s.events)] for s in store.history)
    return saved


@pytest.mark.parametrize("unrelated", [4, 5, 8])
def test_revision_cannot_move_to_another_call(revised_twice, unrelated):
    first, second = revised_twice.events
    with pytest.raises(ValueError):
        replace(
            revised_twice,
            events=(replace(first, reservation_sequence=unrelated), second),
        )


def test_revision_edges_must_follow_tested_candidates(revised_twice):
    first, second = revised_twice.events
    for wrong in (
        (replace(first, revision=second.revision), second),
        (first, replace(second, previous=first.previous)),
        (
            replace(first, previous=second.previous, revision=second.revision),
            replace(second, previous=first.previous, revision=first.revision),
        ),
    ):
        with pytest.raises(ValueError):
            replace(revised_twice, events=wrong)


@pytest.mark.parametrize("planning", [False, True])
def test_rejection_phase_respects_prior_reasoning_calls(planning):
    bad = r.ExperimentProposal(replace(PROBE, intervention_fingerprint="invalid"))
    decisions = (
        [r.HypothesisProposal(H), r.HypothesisProposal(H)] if planning else [bad]
    )
    saved = run(
        PREFIX,
        reasoner=Replies(
            *decisions, r.StopProposal(r.StopReason.INSUFFICIENT_INFORMATION)
        ),
    )
    (event,) = saved.events
    assert event.decision is Decision.INVALID_PROPOSAL
    with pytest.raises(ValueError):
        replace(
            saved,
            events=(
                replace(
                    event, phase=Phase.HYPOTHESIZING if planning else Phase.PLANNING
                ),
            ),
        )


def test_revision_after_invalid_request_keeps_its_own_call():
    fixture, probes, decisions = candidates(2)
    steps = (*PREFIX, step(probes[0], 6, O.TEST_FAILURE), step(probes[1], 10, O.PASS))
    saved = run(steps, fixture, Replies(*decisions[:2], decisions[1], *decisions[2:]))
    assert [ev.decision for ev in saved.events] == [
        Decision.INVALID_PROPOSAL,
        Decision.REVISED,
    ]
    assert [ev.reservation_sequence for ev in saved.events] == [7, 8]
    assert replace(saved) == saved


def test_broken_final_verifier_preserves_last_consistent_checkpoint(monkeypatch):
    from rootcause.application import orchestrator

    original = RuntimeError("verification unavailable")

    def broken(*args):
        raise original

    monkeypatch.setattr(orchestrator, "verify", broken)
    store = RecordingStore()
    with pytest.raises(RuntimeError) as error:
        run((*PREFIX, step(PROBE, 6, O.PASS)), reasoner=reasoning_script(), store=store)
    assert error.value is original
    saved = store.load(OWNER)
    assert saved.lifecycle.investigation.lifecycle_state is State.FAILED
    assert saved.admission.pending is None
    assert saved.assessments == store.history[-2].assessments
    assert saved.admission.usage.executions == 4


def test_unknown_at_deadline_cannot_complete_normally():
    fixture = replace(
        FIX,
        limits=replace(FIX.limits, max_wall_time_ms=10),
        retry_policy=RetryPolicy(1, (), True),
    )
    saved = run((step(REPRO, 1, UNKNOWN, duration=10),), fixture)
    assert saved.lifecycle.investigation.diagnostic_outcome is D.OPERATIONAL_ERROR
    assert saved.lifecycle.history[-1].reason == "deadline"
    assert saved.admission.elapsed_ms == 10


def test_cancel_and_executor_unavailable_preserve_attempt():
    class Cancel:
        requested = False

        def execute(self, request):
            self.requested = True
            return step(
                REPRO, 1, e.ExecutionFailureReason.UNAVAILABLE, duration=11
            ).response

    executor = Cancel()
    saved = run(executor=executor, cancelled=lambda: executor.requested)
    assert saved.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert saved.admission.elapsed_ms == 11
    assert saved.admission.history[-1].observation is None
    assert saved.admission.history[-1].overrun


def test_planning_rejection_cannot_move_past_accepted_plan():
    denied = r.ExperimentProposal(replace(PROBE, intervention_fingerprint="forbidden"))
    saved = run(
        (*PREFIX, step(PROBE, 7, O.PASS)),
        reasoner=Replies(r.HypothesisProposal(H), denied, r.ExperimentProposal(PROBE)),
    )
    (event,) = saved.events
    assert event.reservation_sequence == 5
    with pytest.raises(ValueError):
        replace(saved, events=(replace(event, reservation_sequence=6),))


def test_revision_report_preserves_both_counterexamples(revised_twice):
    """FR-011/V-FR-011 and FR-014/V-FR-014."""
    from rootcause.reporting.projection import ReportBuilder
    from rootcause.reporting.render import render_text

    report = ReportBuilder().build(revised_twice)
    history = report["history"]
    assert [
        (e["sequence"], e["reservation_sequence"], e["previous"], e["revision"])
        for e in history["coordination"]
    ] == [(1, 7, "idea-0", "idea-1"), (2, 10, "idea-1", "idea-2")]
    observations = history["assessments"][-1]["observations"]
    assert [o["result_ref"] for o in observations[-3:]] == ["r6", "r9", "r12"]
    assert [o["comparison"] for o in observations[-3:]] == [
        "contradicted",
        "contradicted",
        "matched",
    ]
    assert "contradicted" in render_text(report)
