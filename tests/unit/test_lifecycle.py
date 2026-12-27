"""FR-002/V-FR-002, FR-013/V-FR-013, NFR-006/V-NFR-006, NFR-008/V-NFR-008."""

from dataclasses import FrozenInstanceError, replace
from itertools import product

import pytest

from rootcause.domain import lifecycle
from rootcause.domain.investigation import DiagnosticOutcome as Outcome
from rootcause.domain.investigation import (
    FindingStatus,
    Investigation,
    InvestigationId,
    SyntheticRunRef,
)
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.investigation import LifecycleState as State

INITIAL = Investigation(
    investigation_id=InvestigationId("inv"), run_ref=SyntheticRunRef("repo", "run", 1)
)
WHY = dict(actor="worker-1", reason="accepted")


def new():
    return lifecycle.InvestigationLifecycle(INITIAL)


def test_start():
    original = new()
    started = original.start(**WHY)
    assert original.history == ()
    assert original.investigation == INITIAL
    assert started.investigation == replace(
        INITIAL, lifecycle_state=State.RUNNING, phase=Phase.COLLECTING
    )
    (event,) = started.history
    assert event.investigation_id == INITIAL.investigation_id
    assert event.sequence == 1
    assert (event.previous_state, event.previous_phase) == (State.QUEUED, None)
    assert (event.resulting_state, event.resulting_phase) == (
        State.RUNNING,
        Phase.COLLECTING,
    )
    assert event.diagnostic_outcome is None
    assert (event.actor, event.reason) == ("worker-1", "accepted")
    with pytest.raises(FrozenInstanceError):
        event.actor = "other"
    with pytest.raises(FrozenInstanceError):
        started.history = ()
    with pytest.raises(ValueError):
        started.start(**WHY)


@pytest.mark.parametrize("field", ["actor", "reason"])
@pytest.mark.parametrize(
    ("value", "error"),
    [("", ValueError), (" \t", ValueError), (None, TypeError), (1, TypeError)],
)
def test_attribution(field, value, error):
    original = new()
    with pytest.raises(error):
        original.start(**{**WHY, field: value})
    assert original.history == ()
    event = original.start(**WHY).history[0]
    with pytest.raises(error):
        replace(event, **{field: value})


def running(phase):
    snapshot = replace(
        INITIAL,
        lifecycle_state=State.RUNNING,
        phase=phase,
        localization_status=FindingStatus.SUPPORTED,
        mechanism_status=FindingStatus.INCONCLUSIVE,
        remediation_status=FindingStatus.CONTRADICTED,
    )
    return lifecycle.InvestigationLifecycle(snapshot, partial_history=True)


# Explicitly enumerate the approved edges independently of the implementation.
EDGES = {
    (Phase.COLLECTING, Phase.REPRODUCING),
    (Phase.COLLECTING, Phase.FINALIZING),
    (Phase.REPRODUCING, Phase.LOCALIZING),
    (Phase.REPRODUCING, Phase.HYPOTHESIZING),
    (Phase.REPRODUCING, Phase.FINALIZING),
    (Phase.LOCALIZING, Phase.HYPOTHESIZING),
    (Phase.LOCALIZING, Phase.FINALIZING),
    (Phase.HYPOTHESIZING, Phase.PLANNING),
    (Phase.HYPOTHESIZING, Phase.FINALIZING),
    (Phase.PLANNING, Phase.EXECUTING),
    (Phase.PLANNING, Phase.FINALIZING),
    (Phase.EXECUTING, Phase.ASSESSING),
    (Phase.ASSESSING, Phase.HYPOTHESIZING),
    (Phase.ASSESSING, Phase.FINALIZING),
}


@pytest.mark.parametrize(("source", "target"), list(product(Phase, repeat=2)))
def test_phase_matrix(source, target):
    current = running(source)
    before = current.investigation
    if (source, target) in EDGES:
        after = current.advance(target, **WHY)
        assert after.investigation == replace(before, phase=target)
        assert after.partial_history
        assert after.history[0].previous_phase is source
    else:
        with pytest.raises(ValueError):
            current.advance(target, **WHY)
    assert current.investigation is before
    assert current.history == ()


def test_advance_requires_running_and_typed_phase():
    with pytest.raises(ValueError):
        new().advance(Phase.COLLECTING, **WHY)
    started = new().start(**WHY)
    with pytest.raises(TypeError):
        started.advance("reproducing", **WHY)


@pytest.mark.parametrize(("phase", "outcome"), list(product(Phase, Outcome)))
def test_completion(phase, outcome):
    current = running(phase)
    if phase is Phase.FINALIZING and outcome in {
        Outcome.SUPPORTED,
        Outcome.PARTIAL,
        Outcome.INCONCLUSIVE,
        Outcome.UNSUPPORTED,
    }:
        done = current.complete(outcome, **WHY)
        assert done.investigation == replace(
            current.investigation,
            lifecycle_state=State.COMPLETED,
            phase=None,
            diagnostic_outcome=outcome,
        )
        assert done.history[-1].diagnostic_outcome is outcome
    else:
        with pytest.raises(ValueError):
            current.complete(outcome, **WHY)
        assert current.history == ()


@pytest.mark.parametrize("invalid", [None, "supported", FindingStatus.SUPPORTED])
def test_outcome_required(invalid):
    with pytest.raises(TypeError):
        running(Phase.FINALIZING).complete(invalid, **WHY)


@pytest.mark.parametrize("phase", [None, *Phase])
@pytest.mark.parametrize(
    ("operation", "state", "outcome"),
    [
        ("cancel", State.CANCELLED, None),
        ("fail", State.FAILED, Outcome.OPERATIONAL_ERROR),
    ],
)
def test_interrupt(phase, operation, state, outcome):
    current = new() if phase is None else running(phase)
    final = getattr(current, operation)(**WHY)
    assert final.investigation == replace(
        current.investigation,
        lifecycle_state=state,
        phase=None,
        diagnostic_outcome=outcome,
    )
    assert final.history[-1].diagnostic_outcome is outcome
    assert final.history[-1].previous_phase is phase


@pytest.mark.parametrize("state", [State.COMPLETED, State.CANCELLED, State.FAILED])
def test_all_terminal_operations(state):
    current = running(Phase.FINALIZING)
    terminal = {
        State.COMPLETED: current.complete(Outcome.PARTIAL, **WHY),
        State.FAILED: current.fail(**WHY),
        State.CANCELLED: current.cancel(**WHY),
    }[state]
    history = terminal.history
    snapshot = terminal.investigation
    for operation in (terminal.start, terminal.cancel, terminal.fail):
        with pytest.raises(ValueError):
            operation(**WHY)
    for phase in Phase:
        with pytest.raises(ValueError):
            terminal.advance(phase, **WHY)
    for outcome in Outcome:
        with pytest.raises(ValueError):
            terminal.complete(outcome, **WHY)
    assert terminal.history is history
    assert terminal.investigation is snapshot


def test_rejection_is_atomic_and_keeps_attribution():
    current = new().start(**WHY)
    snapshot = current.investigation
    history = current.history
    with pytest.raises(ValueError):
        current.advance(Phase.EXECUTING, **WHY)
    with pytest.raises(ValueError):
        current.cancel(actor=" ", reason="requested")
    assert current.history is history
    assert current.investigation is snapshot
    next_step = current.advance(Phase.REPRODUCING, actor="worker-2", reason="collected")
    assert next_step.history[:-1] == history
    assert [(e.sequence, e.actor, e.reason) for e in next_step.history] == [
        (1, "worker-1", "accepted"),
        (2, "worker-2", "collected"),
    ]
    assert next_step.investigation.investigation_id == INITIAL.investigation_id
    assert next_step.investigation.run_ref == INITIAL.run_ref


LIFECYCLE_EDGES = {
    (State.QUEUED, State.RUNNING),
    (State.QUEUED, State.CANCELLED),
    (State.QUEUED, State.FAILED),
    (State.RUNNING, State.RUNNING),
    (State.RUNNING, State.COMPLETED),
    (State.RUNNING, State.CANCELLED),
    (State.RUNNING, State.FAILED),
}


@pytest.mark.parametrize(("source", "target"), list(product(State, repeat=2)))
def test_historical_lifecycle_matrix(source, target):
    first = new().start(**WHY).history[0]
    previous_phase = None
    if source is State.RUNNING:
        previous_phase = (
            Phase.FINALIZING if target is State.COMPLETED else Phase.COLLECTING
        )
    phase = None
    if target is State.RUNNING:
        phase = Phase.REPRODUCING if source is State.RUNNING else Phase.COLLECTING
    fields = dict(
        previous_state=source,
        previous_phase=previous_phase,
        resulting_state=target,
        resulting_phase=phase,
        diagnostic_outcome={
            State.COMPLETED: Outcome.PARTIAL,
            State.FAILED: Outcome.OPERATIONAL_ERROR,
        }.get(target),
    )
    if (source, target) in LIFECYCLE_EDGES:
        assert replace(first, **fields).resulting_state is target
    else:
        with pytest.raises(ValueError):
            replace(first, **fields)


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        (dict(sequence=0), ValueError),
        (dict(sequence=True), TypeError),
        (dict(investigation_id="inv"), TypeError),
        (dict(previous_state="queued"), TypeError),
        (dict(previous_phase="collecting"), TypeError),
        (dict(resulting_phase="collecting"), TypeError),
        (dict(resulting_state="running"), TypeError),
        (dict(diagnostic_outcome="partial"), TypeError),
        (dict(previous_phase=Phase.COLLECTING), ValueError),
        (
            dict(
                previous_state=State.RUNNING,
                resulting_state=State.CANCELLED,
                resulting_phase=None,
            ),
            ValueError,
        ),
        (
            dict(
                previous_state=State.RUNNING,
                previous_phase=Phase.PLANNING,
                resulting_phase=Phase.ASSESSING,
            ),
            ValueError,
        ),
        (dict(resulting_phase=None), ValueError),
        (dict(resulting_state=State.CANCELLED), ValueError),
        (dict(diagnostic_outcome=Outcome.SUPPORTED), ValueError),
        (dict(resulting_state=State.FAILED, resulting_phase=None), ValueError),
        (
            dict(
                resulting_state=State.CANCELLED,
                resulting_phase=None,
                diagnostic_outcome=Outcome.PARTIAL,
            ),
            ValueError,
        ),
        (
            dict(
                previous_state=State.RUNNING,
                previous_phase=Phase.FINALIZING,
                resulting_state=State.COMPLETED,
                resulting_phase=None,
            ),
            ValueError,
        ),
    ],
)
def test_invalid_event(fields, error):
    first = new().start(**WHY).history[0]
    with pytest.raises(error):
        replace(first, **fields)


def test_complete_history_and_continuity():
    started = new().start(**WHY)
    current = started.advance(Phase.REPRODUCING, **WHY)
    first, second = current.history
    assert (
        lifecycle.InvestigationLifecycle(current.investigation, current.history)
        == current
    )
    assert not current.partial_history
    for bad in (
        (replace(first, investigation_id=InvestigationId("other")), second),
        (first, replace(second, sequence=1)),
        (first, replace(second, sequence=3)),
        (
            first,
            replace(
                second, previous_phase=Phase.ASSESSING, resulting_phase=Phase.FINALIZING
            ),
        ),
        (new().cancel(**WHY).history[0], second),
        (first,),
        (second,),
    ):
        with pytest.raises(ValueError):
            replace(current, history=bad)
    for history in ([first], ("invalid",)):
        with pytest.raises(TypeError):
            replace(current, history=history)
    with pytest.raises(TypeError):
        replace(current, investigation="invalid")
    with pytest.raises(TypeError):
        replace(current, partial_history=1)
    with pytest.raises(ValueError):
        replace(
            current,
            history=(
                first,
                replace(
                    second,
                    previous_state=State.QUEUED,
                    previous_phase=None,
                    resulting_phase=Phase.COLLECTING,
                ),
            ),
            investigation=started.investigation,
        )


def test_partial_history_is_explicit_and_stays_partial():
    for snapshot in (
        running(Phase.ASSESSING).investigation,
        new().cancel(**WHY).investigation,
        new().fail(**WHY).investigation,
    ):
        with pytest.raises(ValueError):
            lifecycle.InvestigationLifecycle(snapshot)
        partial = lifecycle.InvestigationLifecycle(snapshot, partial_history=True)
        assert partial.history == ()
    with pytest.raises(ValueError):
        lifecycle.InvestigationLifecycle(INITIAL, partial_history=True)
    done = (
        running(Phase.ASSESSING)
        .advance(Phase.FINALIZING, **WHY)
        .complete(Outcome.PARTIAL, **WHY)
    )
    assert done.partial_history
    assert [e.sequence for e in done.history] == [1, 2]
    with pytest.raises(ValueError):
        replace(done, partial_history=False)
    with pytest.raises(ValueError):
        replace(
            done,
            investigation=replace(
                done.investigation, diagnostic_outcome=Outcome.UNSUPPORTED
            ),
        )
    with pytest.raises(ValueError):
        replace(done, history=(done.history[0], replace(done.history[1], sequence=3)))


@pytest.mark.parametrize(
    ("route", "outcome"),
    [
        ("FINALIZING", Outcome.UNSUPPORTED),
        ("REPRODUCING FINALIZING", Outcome.INCONCLUSIVE),
        ("REPRODUCING HYPOTHESIZING PLANNING FINALIZING", Outcome.INCONCLUSIVE),
        (
            "REPRODUCING LOCALIZING HYPOTHESIZING PLANNING EXECUTING ASSESSING "
            "HYPOTHESIZING PLANNING EXECUTING ASSESSING FINALIZING",
            Outcome.SUPPORTED,
        ),
    ],
)
def test_complete_routes(route, outcome):
    current = new().start(**WHY)
    phases = [Phase[name] for name in route.split()]
    for phase in phases:
        current = current.advance(phase, actor="worker-2", reason=phase.value)
    final = current.complete(
        outcome, actor="worker-3", reason="diagnostic outcome supplied"
    )
    assert final.investigation == replace(
        INITIAL, lifecycle_state=State.COMPLETED, diagnostic_outcome=outcome
    )
    assert [e.resulting_phase for e in final.history] == [
        Phase.COLLECTING,
        *phases,
        None,
    ]
    assert [e.previous_phase for e in final.history] == [
        None,
        Phase.COLLECTING,
        *phases,
    ]
    assert [e.sequence for e in final.history] == list(range(1, len(phases) + 3))
    assert [e.actor for e in final.history] == [
        "worker-1",
        *(["worker-2"] * len(phases)),
        "worker-3",
    ]
    assert lifecycle.InvestigationLifecycle(final.investigation, final.history) == final


def test_phase_gap_rejected_even_when_endpoint_matches():
    started = new().start(**WHY)
    done = started.advance(Phase.FINALIZING, **WHY)
    first, last = done.history
    disconnected = replace(last, previous_phase=Phase.PLANNING)
    with pytest.raises(ValueError):
        replace(done, history=(first, disconnected))


def test_only_queued_can_start_and_queued_cannot_complete():
    with pytest.raises(ValueError):
        new().complete(Outcome.PARTIAL, **WHY)
    for phase in Phase:
        with pytest.raises(ValueError):
            running(phase).start(**WHY)
