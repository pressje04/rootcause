"""Issue #18: structural contributions to FR-002/V-FR-002, FR-012/V-FR-012,
FR-013/V-FR-013 and NFR-004/V-NFR-004.
"""

from dataclasses import FrozenInstanceError, replace
from itertools import product

import pytest

from rootcause.domain import investigation as domain


def test_investigation_identity():
    identity = domain.InvestigationId("Inv-1")
    assert identity.value == "Inv-1"
    assert len({identity, domain.InvestigationId("Inv-1")}) == 1
    assert identity != domain.InvestigationId("inv-1")
    with pytest.raises(FrozenInstanceError):
        identity.value = "other"


@pytest.mark.parametrize("value", ["", "  ", " a", "a\n", None, 1])
def test_invalid_investigation_id(value):
    with pytest.raises(ValueError if isinstance(value, str) else TypeError):
        domain.InvestigationId(value)


def test_run_identity():
    run = domain.SyntheticRunRef("repo", "run", 1)
    assert len({run, domain.SyntheticRunRef("repo", "run", 1)}) == 1
    assert run != replace(run, repository_id="other")
    assert run != replace(run, run_id="other")
    assert run != replace(run, attempt=2)
    with pytest.raises(FrozenInstanceError):
        run.attempt = 2


@pytest.mark.parametrize("field", ["repository_id", "run_id"])
@pytest.mark.parametrize("value", ["", " ", " x", "x ", 1, None])
def test_invalid_run_id(field, value):
    run = domain.SyntheticRunRef("repo", "run", 1)
    with pytest.raises(ValueError if isinstance(value, str) else TypeError):
        replace(run, **{field: value})


@pytest.mark.parametrize("attempt", [0, -1, True, False, 1.0, "1", None])
def test_invalid_attempt(attempt):
    with pytest.raises(ValueError if type(attempt) is int else TypeError):
        domain.SyntheticRunRef("repo", "run", attempt)


def test_vocabulary():
    assert {item.value for item in domain.LifecycleState} == set(
        "queued running completed cancelled failed".split()
    )
    assert {item.value for item in domain.InvestigationPhase} == set(
        "collecting reproducing localizing hypothesizing planning executing assessing finalizing".split()
    )
    assert {item.value for item in domain.DiagnosticOutcome} == set(
        "supported partial inconclusive unsupported operational_error".split()
    )
    assert {item.value for item in domain.FindingStatus} == set(
        "not_evaluated supported contradicted inconclusive".split()
    )
    assert domain.FindingStatus.SUPPORTED != domain.DiagnosticOutcome.SUPPORTED


def snapshot(**fields):
    return domain.Investigation(
        investigation_id=domain.InvestigationId("inv"),
        run_ref=domain.SyntheticRunRef("repo", "run", 1),
        **fields,
    )


def test_default_snapshot():
    initial = snapshot()
    assert initial.investigation_id == domain.InvestigationId("inv")
    assert initial.run_ref == domain.SyntheticRunRef("repo", "run", 1)
    assert initial.lifecycle_state is domain.LifecycleState.QUEUED
    assert initial.phase is None
    assert initial.diagnostic_outcome is None
    assert initial.localization_status is domain.FindingStatus.NOT_EVALUATED
    assert initial.mechanism_status is domain.FindingStatus.NOT_EVALUATED
    assert initial.remediation_status is domain.FindingStatus.NOT_EVALUATED
    with pytest.raises(FrozenInstanceError):
        initial.lifecycle_state = domain.LifecycleState.RUNNING


def test_snapshot_equality_includes_state():
    initial = snapshot()
    cancelled = snapshot(lifecycle_state=domain.LifecycleState.CANCELLED)
    assert initial == snapshot()
    assert initial.investigation_id == cancelled.investigation_id
    assert initial != cancelled


State = domain.LifecycleState
Phase = domain.InvestigationPhase
Outcome = domain.DiagnosticOutcome
Status = domain.FindingStatus

# Explicit allowed rows from the approved matrix, independent of model validation.
VALID_ROWS = {
    (State.QUEUED, None, None),
    (State.CANCELLED, None, None),
    (State.FAILED, None, Outcome.OPERATIONAL_ERROR),
    (State.COMPLETED, None, Outcome.SUPPORTED),
    (State.COMPLETED, None, Outcome.PARTIAL),
    (State.COMPLETED, None, Outcome.INCONCLUSIVE),
    (State.COMPLETED, None, Outcome.UNSUPPORTED),
    *((State.RUNNING, phase, None) for phase in Phase),
}


@pytest.mark.parametrize(
    ("state", "phase", "outcome"),
    list(product(State, [None, *Phase], [None, *Outcome])),
)
def test_snapshot_matrix(state, phase, outcome):
    fields = dict(lifecycle_state=state, phase=phase, diagnostic_outcome=outcome)
    if (state, phase, outcome) in VALID_ROWS:
        result = snapshot(**fields)
        assert result.lifecycle_state is state
        assert result.phase is phase
        assert result.diagnostic_outcome is outcome
    else:
        with pytest.raises(ValueError):
            snapshot(**fields)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("investigation_id", "inv"),
        ("run_ref", "run"),
        ("lifecycle_state", "queued"),
        ("lifecycle_state", Phase.PLANNING),
        ("phase", State.RUNNING),
        ("phase", "planning"),
        ("diagnostic_outcome", "supported"),
        ("diagnostic_outcome", Status.SUPPORTED),
    ],
)
def test_invalid_snapshot_types(field, value):
    initial = snapshot()
    with pytest.raises(TypeError):
        replace(initial, **{field: value})


DIMENSIONS = ["localization_status", "mechanism_status", "remediation_status"]


@pytest.mark.parametrize("field", DIMENSIONS)
@pytest.mark.parametrize("value", ["supported", Outcome.SUPPORTED, None])
def test_invalid_finding_type(field, value):
    with pytest.raises(TypeError):
        snapshot(**{field: value})


@pytest.mark.parametrize("field", DIMENSIONS)
@pytest.mark.parametrize(
    "value", [Status.SUPPORTED, Status.CONTRADICTED, Status.INCONCLUSIVE]
)
def test_queued_findings_must_be_unevaluated(field, value):
    with pytest.raises(ValueError):
        snapshot(**{field: value})


@pytest.mark.parametrize(
    ("state", "phase", "outcome"),
    [
        (State.RUNNING, Phase.ASSESSING, None),
        (State.CANCELLED, None, None),
        (State.FAILED, None, Outcome.OPERATIONAL_ERROR),
        (State.COMPLETED, None, Outcome.PARTIAL),
    ],
)
@pytest.mark.parametrize("mechanism", [Status.INCONCLUSIVE, Status.CONTRADICTED])
def test_independent_findings(state, phase, outcome, mechanism):
    result = snapshot(
        lifecycle_state=state,
        phase=phase,
        diagnostic_outcome=outcome,
        localization_status=Status.SUPPORTED,
        mechanism_status=mechanism,
    )
    assert result.localization_status is Status.SUPPORTED
    assert result.mechanism_status is mechanism
    assert result.remediation_status is Status.NOT_EVALUATED
    assert result.diagnostic_outcome is outcome
    evaluated = replace(result, remediation_status=Status.INCONCLUSIVE)
    assert evaluated.remediation_status is Status.INCONCLUSIVE
    assert evaluated != result
