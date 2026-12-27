"""FR-009 / V-FR-009 and FR-010 / V-FR-010 — predictions and observations."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.domain import experiment as ex
from rootcause.domain.identifiers import ExperimentId, HypothesisId, HypothesisRef
from rootcause.domain.investigation import InvestigationId

OWNER = InvestigationId("a")


def experiment():
    return ex.Experiment(
        experiment_id=ExperimentId("e"),
        investigation_id=OWNER,
        kind=ex.ExperimentKind.BASELINE,
        revision="green",
        test_target_id="pricing",
        predicted_outcome=ex.PredictedOutcome.PASS,
    )


@pytest.mark.parametrize("kind", ["BASELINE", "REPRODUCTION", "LOCALIZATION"])
def test_optional_hypothesis(kind):
    plan = replace(experiment(), kind=ex.ExperimentKind[kind])
    assert plan.hypothesis_ref is None
    assert plan.predicted_outcome is ex.PredictedOutcome.PASS
    with pytest.raises(FrozenInstanceError):
        plan.revision = "other"


def test_hypothesis_test_requires_reference():
    with pytest.raises(ValueError):
        replace(experiment(), kind=ex.ExperimentKind.HYPOTHESIS_TEST)
    ref = HypothesisRef(OWNER, HypothesisId("h"))
    plan = replace(
        experiment(), kind=ex.ExperimentKind.HYPOTHESIS_TEST, hypothesis_ref=ref
    )
    assert plan.hypothesis_ref == ref
    with pytest.raises(TypeError):
        replace(plan, hypothesis_ref=ref.hypothesis_id)


@pytest.mark.parametrize(
    "field", ["revision", "test_target_id", "intervention_fingerprint"]
)
def test_invalid_metadata(field):
    with pytest.raises(ValueError):
        replace(experiment(), **{field: " "})


def test_raw_prediction_rejected():
    plan = experiment()
    with pytest.raises(TypeError):
        replace(plan, predicted_outcome="pass")


def result():
    from rootcause.domain.identifiers import ExperimentRef, ExperimentResultId

    return ex.ExperimentResult(
        result_id=ExperimentResultId("r"),
        investigation_id=OWNER,
        experiment_ref=ExperimentRef(OWNER, ExperimentId("e")),
        attempt=1,
        observed_outcome=ex.ObservedOutcome.TEST_FAILURE,
        test_count=1,
    )


@pytest.mark.parametrize(
    "outcome",
    ["PASS", "TEST_FAILURE", "SETUP_ERROR", "TIMEOUT", "CANCELLED", "UNRESOLVED"],
)
@pytest.mark.parametrize("count", [None, 0, 2])
def test_count_and_signature(outcome, count):
    original = result()
    fields = dict(observed_outcome=ex.ObservedOutcome[outcome], test_count=count)
    if outcome in ("PASS", "TEST_FAILURE") and not count:
        with pytest.raises(ValueError):
            replace(original, **fields)
        return
    observation = replace(original, **fields)
    assert observation.test_count == count
    assert observation.observed_outcome.name == outcome
    assert observation.failure_signature is None
    if outcome == "TEST_FAILURE":
        assert (
            replace(observation, failure_signature="pricing").failure_signature
            == "pricing"
        )
        with pytest.raises(ValueError):
            replace(observation, failure_signature=" ")
    else:
        with pytest.raises(ValueError):
            replace(observation, failure_signature="pricing")


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("attempt", 0, ValueError),
        ("attempt", -1, ValueError),
        ("attempt", True, TypeError),
        ("attempt", 1.0, TypeError),
        ("test_count", -1, ValueError),
        ("test_count", True, TypeError),
        ("test_count", "1", TypeError),
    ],
)
def test_invalid_numbers(field, value, error):
    original = result()
    with pytest.raises(error):
        replace(original, **{field: value})


def test_distinct_outcome_types():
    observation = result()
    with pytest.raises(TypeError):
        replace(observation, observed_outcome=ex.PredictedOutcome.PASS)
    with pytest.raises(TypeError):
        replace(experiment(), predicted_outcome=ex.ObservedOutcome.PASS)
    with pytest.raises(FrozenInstanceError):
        observation.observed_outcome = ex.ObservedOutcome.PASS
