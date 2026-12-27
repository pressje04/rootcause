"""FR-009/V-FR-009, NFR-006/V-NFR-006 and FR-010/V-FR-010 (domain only)."""

from dataclasses import replace

import pytest

from rootcause.domain import admission as a
from rootcause.domain import identifiers as ids
from rootcause.domain.budget import BudgetLimits, ModelCall, TokenUsage
from rootcause.domain.experiment import Experiment, ExperimentResult
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.investigation import (
    Investigation,
    InvestigationId,
    SyntheticRunRef,
)
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.investigation import LifecycleState as State
from rootcause.domain.records import InvestigationRecords

OWNER = InvestigationId("a")
OTHER = InvestigationId("b")
LIMITS = BudgetLimits(3, 1, 100, 20, 5, 3)
QUEUED = Investigation(
    investigation_id=OWNER, run_ref=SyntheticRunRef("repo", "run", 1)
)
RUN = replace(QUEUED, lifecycle_state=State.RUNNING, phase=Phase.REPRODUCING)
PLAN = replace(RUN, phase=Phase.PLANNING)
EXEC = replace(RUN, phase=Phase.EXECUTING)
CANCEL = replace(QUEUED, lifecycle_state=State.CANCELLED)
H = Hypothesis(
    investigation_id=OWNER,
    hypothesis_id=ids.HypothesisId("h"),
    claim="claim",
    proposed_mechanism="mechanism",
    prediction="pass",
)
REF = ids.HypothesisRef(OWNER, H.hypothesis_id)
RECORDS = InvestigationRecords(
    OWNER, hypotheses=(H, replace(H, hypothesis_id=ids.HypothesisId("other")))
)
BASE = Experiment(
    investigation_id=OWNER,
    experiment_id=ids.ExperimentId("e"),
    kind=K.BASELINE,
    revision="base",
    test_target_id="test",
    predicted_outcome=P.PASS,
)
TEST = replace(BASE, kind=K.HYPOTHESIS_TEST, hypothesis_ref=REF)
E = ids.ExperimentRef(OWNER, BASE.experiment_id)


def initial():
    return a.Admission(RECORDS, LIMITS)


def ok(decision):
    assert isinstance(decision, a.Accepted), decision
    return decision.state


def reject(decision, reason):
    assert decision == a.Rejected(reason)


def result(n=1, outcome=O.PASS, ref=E):
    return ExperimentResult(
        investigation_id=ref.investigation_id,
        experiment_ref=ref,
        result_id=ids.ExperimentResultId(f"r{n}"),
        attempt=n,
        observed_outcome=outcome,
        test_count=1,
    )


@pytest.mark.parametrize("kind", list(K))
@pytest.mark.parametrize("phase", list(Phase))
def test_phase_matrix(kind, phase):
    inv = replace(RUN, phase=phase)
    plan = replace(TEST, kind=kind)
    decision = initial().propose(inv, plan, 0, 20)
    allowed = {
        K.BASELINE: Phase.REPRODUCING,
        K.REPRODUCTION: Phase.REPRODUCING,
        K.LOCALIZATION: Phase.LOCALIZING,
        K.HYPOTHESIS_TEST: Phase.PLANNING,
    }
    if phase == allowed[kind]:
        state = ok(decision)
        assert state.records.experiments == (plan,)
        assert state.usage.available_executions == 2
        assert state.usage.executions == 0
    else:
        reject(decision, a.Reason.PHASE)


def test_references():
    s = initial()
    reject(s.propose(RUN, "shell", 0, 1), a.Reason.UNSUPPORTED)
    reject(s.propose(RUN, replace(BASE, investigation_id=OTHER), 0, 1), a.Reason.OWNER)
    reject(
        s.propose(
            PLAN,
            replace(
                TEST,
                hypothesis_ref=ids.HypothesisRef(OWNER, ids.HypothesisId("missing")),
            ),
            0,
            1,
        ),
        a.Reason.UNKNOWN_HYPOTHESIS,
    )
    reject(s.propose(RUN, BASE, 0, 21), a.Reason.DURATION)
    reject(s.propose(RUN, BASE, 100, 1), a.Reason.DEADLINE)
    assert s == initial()


@pytest.mark.parametrize(
    "change",
    [
        {},
        dict(predicted_outcome=P.TEST_FAILURE),
        dict(hypothesis_ref=ids.HypothesisRef(OWNER, ids.HypothesisId("other"))),
        dict(kind=K.REPRODUCTION),
    ],
)
def test_metadata_is_not_novel(change):
    s = a.Admission(RECORDS.add_experiment(TEST), LIMITS)
    proposal = replace(TEST, experiment_id=ids.ExperimentId("new"), **change)
    reject(
        s.propose(RUN if proposal.kind == K.REPRODUCTION else PLAN, proposal, 0, 1),
        a.Reason.DUPLICATE,
    )
    assert s.records.experiments == (TEST,)
    assert s.usage.available_executions == 3


def reserved():
    return ok(initial().propose(PLAN, TEST, 0, 20))


def test_start_rechecks():
    s = reserved()
    ticket = s.pending
    reject(s.start(PLAN, ticket, 1), a.Reason.PHASE)
    reject(s.start(replace(EXEC, investigation_id=OTHER), ticket, 1), a.Reason.OWNER)
    reject(s.start(EXEC, ticket, 100), a.Reason.DEADLINE)
    reject(s.start(EXEC, ticket, 81), a.Reason.DURATION)
    reject(s.start(EXEC, replace(ticket, sequence=42), 1), a.Reason.STALE)
    running = ok(s.start(EXEC, ticket, 80))
    assert running.usage.executions == 1
    assert running.usage.reserved_executions == 0
    reject(running.start(EXEC, ticket, 80), a.Reason.INVALID_STATE)
    reject(running.release(EXEC, ticket, 80), a.Reason.INVALID_STATE)
    done = ok(running.settle(EXEC, ticket, 100, result()))
    assert not done.history[0].overrun
    assert not done.usage.wall_overrun
    reject(done.settle(EXEC, ticket, 100, result()), a.Reason.STALE)


def test_release_and_existing():
    s = reserved()
    reject(s.start(CANCEL, s.pending, 0), a.Reason.NOT_RUNNING)
    assert ok(s.release(CANCEL, s.pending, 0)).usage.executions == 0
    free = ok(s.release(PLAN, s.pending, 1))
    reject(free.release(PLAN, s.pending, 1), a.Reason.STALE)
    reject(free.retry(EXEC, E, 1, 20), a.Reason.INVALID_RETRY)
    again = ok(free.existing(PLAN, E, 1, 20))
    assert again.pending.work.attempt == 1
    assert again.records.experiments == (TEST,)
    reject(again.start(EXEC, s.pending, 1), a.Reason.STALE)
    assert ok(again.start(EXEC, again.pending, 1)).usage.executions == 1


@pytest.mark.parametrize("outcome", [O.SETUP_ERROR, O.TIMEOUT, O.UNRESOLVED, None])
def test_repeat(outcome):
    s = reserved()
    running = ok(s.start(EXEC, s.pending, 0))
    first = result(outcome=outcome) if outcome else None
    done = ok(running.settle(EXEC, s.pending, 1, first))
    assert done.records.results == ((first,) if first else ())
    reject(done.existing(PLAN, E, 1, 1), a.Reason.INVALID_RETRY)
    again = ok(done.retry(EXEC, E, 2, 1))
    assert again.pending.work.attempt == 2
    active = ok(again.start(EXEC, again.pending, 2))
    for bad in (
        result(),
        result(2, ref=ids.ExperimentRef(OWNER, ids.ExperimentId("wrong"))),
        result(2, ref=ids.ExperimentRef(OTHER, BASE.experiment_id)),
        TokenUsage(),
    ):
        reject(active.settle(EXEC, again.pending, 3, bad), a.Reason.RESULT_MISMATCH)
    if first:
        reject(
            active.settle(
                EXEC, again.pending, 3, replace(result(2), result_id=first.result_id)
            ),
            a.Reason.RESULT_MISMATCH,
        )
    final = ok(active.settle(EXEC, again.pending, 3, result(2, O.TEST_FAILURE)))
    assert final.records.results == (*done.records.results, result(2, O.TEST_FAILURE))
    assert final.usage.executions == 2
    reject(final.retry(EXEC, E, 3, 1), a.Reason.INVALID_RETRY)


def test_cancel_started_overrun():
    s = reserved()
    active = ok(s.start(EXEC, s.pending, 80))
    done = ok(active.settle(CANCEL, s.pending, 110, result(outcome=O.CANCELLED)))
    assert done.usage.elapsed_ms == 110
    assert done.history[0].overrun and done.usage.wall_overrun
    assert done.usage.executions == 1
    assert done.usage.remaining_ms == 0
    reject(done.retry(CANCEL, E, 110, 1), a.Reason.NOT_RUNNING)


def test_uncertain_dispatch():
    s = reserved()
    done = ok(s.abandon(EXEC, s.pending, 10))
    assert done.usage.executions == 1
    assert not done.records.results
    assert done.history[0].started_ms is None
    assert done.history[0].observation is None
    assert ok(done.retry(EXEC, E, 10, 1)).pending.work.attempt == 2


@pytest.mark.parametrize("phase", list(Phase))
def test_calls(phase):
    inv = replace(RUN, phase=phase)
    decision = initial().model_call(inv, ModelCall(5, 3), 0)
    if phase not in (Phase.PLANNING, Phase.HYPOTHESIZING):
        reject(decision, a.Reason.PHASE)
        return
    s = ok(decision)
    assert s.usage.available_calls == 0
    reject(s.model_call(inv, ModelCall(1, 1), 0), a.Reason.BUSY)
    active = ok(s.start(inv, s.pending, 0))
    reject(active.settle(inv, s.pending, 1, result()), a.Reason.RESULT_MISMATCH)
    done = ok(active.settle(inv, s.pending, 1, TokenUsage(7, 8)))
    assert done.history[0].observation == TokenUsage(7, 8)
    assert done.history[0].overrun
    reject(done.model_call(inv, ModelCall(1, 1), 1), a.Reason.CALLS_EXHAUSTED)
    assert ok(done.propose(PLAN, TEST, 1, 20)).usage.available_executions == 2


def test_foreign_or_inconsistent_snapshot():
    s = reserved()
    for change in (
        dict(records=InvestigationRecords(OTHER)),
        dict(records=RECORDS),
        dict(pending=replace(s.pending, investigation_id=OTHER)),
        dict(started_ms=-1),
    ):
        with pytest.raises((TypeError, ValueError)):
            replace(s, **change)


def test_complete_investigation_budget():
    from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef

    evidence = Evidence(
        investigation_id=OWNER,
        evidence_id=ids.EvidenceId("source"),
        kind=EvidenceKind.SOURCE,
        source_ref=SourceRef(OWNER, "snapshot"),
        observation="source",
    )
    records = RECORDS.record_evidence(evidence)
    state = a.Admission(records, LIMITS)
    for index, (kind, phase) in enumerate(
        [
            (K.BASELINE, Phase.REPRODUCING),
            (K.REPRODUCTION, Phase.REPRODUCING),
            (K.LOCALIZATION, Phase.LOCALIZING),
        ],
        1,
    ):
        inv = replace(RUN, phase=phase)
        plan = replace(
            BASE,
            kind=kind,
            experiment_id=ids.ExperimentId(str(index)),
            revision=str(index),
        )
        held = ok(state.propose(inv, plan, index, 1))
        active = ok(held.start(inv, held.pending, index))
        observed = replace(
            result(ref=held.pending.work.ref),
            result_id=ids.ExperimentResultId(str(index)),
        )
        state = ok(active.settle(inv, held.pending, index + 1, observed))
        assert state.usage.executions == index
        assert state.usage.available_executions == 3 - index
        assert state.records.results == (*active.records.results, observed)
    before = replace(state)
    reject(state.propose(PLAN, TEST, 4, 1), a.Reason.EXECUTIONS_EXHAUSTED)
    assert state == before
    assert state.records.evidence == (evidence,)
    assert state.records.hypotheses == RECORDS.hypotheses
    assert ok(state.model_call(PLAN, ModelCall(1, 1), 4)).usage.reserved_calls == 1


@pytest.mark.parametrize(
    "change",
    [
        dict(revision="new"),
        dict(test_target_id="other"),
        dict(intervention_fingerprint="diff"),
    ],
)
def test_novel(change):
    s = a.Admission(RECORDS.add_experiment(BASE), LIMITS)
    reject(s.propose(RUN, BASE, 0, 1), a.Reason.DUPLICATE_ID)
    ok(
        s.propose(
            RUN, replace(BASE, experiment_id=ids.ExperimentId("new"), **change), 0, 1
        )
    )


def test_terminal():
    from rootcause.domain.investigation import DiagnosticOutcome as D

    for inv in (
        QUEUED,
        CANCEL,
        replace(
            QUEUED, lifecycle_state=State.FAILED, diagnostic_outcome=D.OPERATIONAL_ERROR
        ),
        replace(
            QUEUED, lifecycle_state=State.COMPLETED, diagnostic_outcome=D.INCONCLUSIVE
        ),
    ):
        reject(initial().propose(inv, BASE, 0, 1), a.Reason.NOT_RUNNING)
        reject(initial().model_call(inv, ModelCall(1, 1), 0), a.Reason.NOT_RUNNING)
        s = reserved()
        reject(s.start(inv, s.pending, 0), a.Reason.NOT_RUNNING)


def test_model_failure_and_retry():
    s = a.Admission(RECORDS, replace(LIMITS, max_model_calls=2))
    reject(s.model_call(PLAN, ModelCall(6, 3), 0), a.Reason.INPUT_LIMIT)
    reject(s.model_call(PLAN, ModelCall(5, 4), 0), a.Reason.OUTPUT_LIMIT)
    for count in (1, 2):
        held = ok(s.model_call(PLAN, ModelCall(5, 3), count))
        reject(held.start(EXEC, held.pending, count), a.Reason.PHASE)
        active = ok(held.start(PLAN, held.pending, count))
        reject(active.propose(PLAN, TEST, count, 1), a.Reason.BUSY)
        s = ok(active.settle(PLAN, held.pending, count, None))
        assert s.usage.model_calls == count
        assert s.history[-1].observation is None
    reject(s.model_call(PLAN, ModelCall(1, 1), 3), a.Reason.CALLS_EXHAUSTED)


def test_failed_retry_exhaustion():
    s = a.Admission(RECORDS, replace(LIMITS, max_execution_attempts=2))
    for n in (1, 2):
        held = ok(s.propose(RUN, BASE, 0, 1) if n == 1 else s.retry(RUN, E, 1, 1))
        active = ok(held.start(RUN, held.pending, n))
        reject(active.retry(RUN, E, n, 1), a.Reason.BUSY)
        s = ok(active.settle(RUN, held.pending, n, result(n, O.TIMEOUT)))
    assert len(s.records.experiments) == 1 and len(s.records.results) == 2
    reject(s.retry(RUN, E, 2, 1), a.Reason.EXECUTIONS_EXHAUSTED)


def test_time_and_ownership():
    s = ok(initial().propose(RUN, BASE, 10, 5))
    reject(s.settle(RUN, s.pending, 10, None), a.Reason.INVALID_STATE)
    for bad in (-1, 9, True, 10.5):
        reject(s.start(RUN, s.pending, bad), a.Reason.INVALID_TIME)
    reject(initial().existing(RUN, E, 0, 1), a.Reason.UNKNOWN_EXPERIMENT)
    reject(
        initial().retry(RUN, replace(E, investigation_id=OTHER), 0, 1), a.Reason.OWNER
    )
    active = ok(s.start(RUN, s.pending, 10))
    done = ok(active.settle(RUN, s.pending, 16, result()))
    assert done.history[0].overrun and not done.usage.wall_overrun
    reject(done.retry(RUN, E, 16, 1), a.Reason.INVALID_RETRY)


def test_release_after_phase_change():
    s = reserved()
    free = ok(s.release(EXEC, s.pending, 5))
    held = ok(free.existing(EXEC, E, 5, 20))
    assert held.pending.work.attempt == 1
    assert ok(held.start(EXEC, held.pending, 5)).usage.executions == 1


def test_elapsed_outside_work():
    s = initial().observe_elapsed(101)
    assert s.usage.wall_overrun and s.usage.elapsed_ms == 101
    reject(s.propose(RUN, BASE, 101, 1), a.Reason.DEADLINE)
    with pytest.raises(ValueError):
        s.observe_elapsed(100)


def test_no_constructed_start_beyond_deadline():
    with pytest.raises(ValueError):
        replace(reserved(), started_ms=81, elapsed_ms=81)


def test_real_lifecycle_handoff():
    from rootcause.domain.lifecycle import InvestigationLifecycle

    why = dict(actor="test", reason="fixture")
    lifecycle = InvestigationLifecycle(QUEUED).start(**why)
    for phase in (Phase.REPRODUCING, Phase.HYPOTHESIZING, Phase.PLANNING):
        lifecycle = lifecycle.advance(phase, **why)
    s = ok(initial().propose(lifecycle.investigation, TEST, 0, 10))
    lifecycle = lifecycle.advance(Phase.EXECUTING, **why)
    active = ok(s.start(lifecycle.investigation, s.pending, 1))
    lifecycle = lifecycle.cancel(**why)
    done = ok(active.settle(lifecycle.investigation, s.pending, 2, None))
    assert done.usage.executions == 1 and not done.records.results
    reject(done.retry(lifecycle.investigation, E, 2, 1), a.Reason.NOT_RUNNING)
    assert lifecycle.investigation.diagnostic_outcome is None


def test_zero_capacity_and_unchanged_rejection():
    state = a.Admission(RECORDS, BudgetLimits(0, 0, 10, 10, 0, 0))
    reject(state.propose(RUN, BASE, 1, 1), a.Reason.EXECUTIONS_EXHAUSTED)
    reject(state.model_call(PLAN, ModelCall(1, 1), 1), a.Reason.CALLS_EXHAUSTED)
    assert state.elapsed_ms == 0 and state.records is RECORDS
    assert state.pending is None and not state.history


@pytest.mark.parametrize("outcome", [O.PASS, O.TEST_FAILURE, O.CANCELLED])
@pytest.mark.parametrize("settled", [False, True])
def test_reconstructed_retry(outcome, settled):
    held = ok(initial().propose(RUN, BASE, 0, 1))
    active = ok(held.start(RUN, held.pending, 0))
    first = ok(active.settle(RUN, held.pending, 1, result(outcome=O.TIMEOUT)))
    retry = ok(first.retry(RUN, E, 1, 1))
    if settled:
        retry = ok(retry.abandon(RUN, retry.pending, 2))

    # Keep results and history consistent while changing only retry eligibility.
    observed = result(outcome=outcome)
    records = replace(retry.records, results=(observed,))
    history = (replace(first.history[0], observation=observed), *retry.history[1:])
    with pytest.raises(ValueError, match="retry"):
        replace(retry, records=records, history=history)


def test_impossible_reservation_after_overrun():
    held = ok(initial().propose(RUN, BASE, 80, 20))
    active = ok(held.start(RUN, held.pending, 80))
    done = ok(active.settle(RUN, held.pending, 105, result(outcome=O.TIMEOUT)))
    later = replace(
        held.pending, sequence=2, work=replace(held.pending.work, attempt=2)
    )
    with pytest.raises(ValueError):
        replace(done, pending=later, _sequence=2)


@pytest.mark.parametrize("time", [-1, True, 81, 100])
def test_reconstructed_reservation_time(time):
    held = ok(initial().propose(RUN, BASE, 80, 20)).observe_elapsed(110)
    assert held.pending.reserved_ms == 80
    with pytest.raises((TypeError, ValueError)):
        replace(held, pending=replace(held.pending, reserved_ms=time))


def test_expired_ticket_cleanup():
    held = ok(initial().propose(RUN, BASE, 80, 20)).observe_elapsed(110)
    reject(held.start(RUN, held.pending, 110), a.Reason.DEADLINE)
    assert ok(held.release(CANCEL, held.pending, 110)).usage.executions == 0
    lost = ok(held.abandon(CANCEL, held.pending, 110))
    assert lost.usage.executions == 1 and lost.usage.wall_overrun
    assert lost.history[0].reservation.reserved_ms == 80
    assert lost.history[0].started_ms is None


def test_reservation_order():
    call = ok(initial().model_call(PLAN, ModelCall(1, 1), 10))
    assert call.pending.reserved_ms == 10
    with pytest.raises(ValueError):
        replace(call, elapsed_ms=9)
    with pytest.raises(ValueError):
        replace(
            call.observe_elapsed(100), pending=replace(call.pending, reserved_ms=100)
        )
    done = ok(call.abandon(PLAN, call.pending, 15))
    with pytest.raises(ValueError):
        replace(done, history=(replace(done.history[0], elapsed_ms=9),))
    held = ok(done.propose(RUN, BASE, 16, 5))
    with pytest.raises(ValueError):
        replace(held, pending=replace(held.pending, reserved_ms=14))
    active = ok(held.start(RUN, held.pending, 16))
    closed = ok(active.settle(RUN, held.pending, 19, result()))
    with pytest.raises(ValueError):
        replace(
            closed, history=(*done.history, replace(closed.history[-1], started_ms=15))
        )
