"""FR-008 / V-FR-008, FR-010 / V-FR-010, FR-012 / V-FR-012 — record integrity."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.domain import identifiers as ids
from rootcause.domain import records
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import (
    Experiment,
    ExperimentKind,
    ExperimentResult,
    ObservedOutcome,
    PredictedOutcome,
)
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.investigation import InvestigationId

A = InvestigationId("a")
B = InvestigationId("b")


def chain(owner):
    source = Evidence(
        investigation_id=owner,
        evidence_id=ids.EvidenceId("v"),
        kind=EvidenceKind.SOURCE,
        source_ref=SourceRef(owner, "snapshot"),
        observation="two calls",
    )
    proposal = Hypothesis(
        investigation_id=owner,
        hypothesis_id=ids.HypothesisId("h"),
        claim="duplicate charge",
        proposed_mechanism="two calls",
        prediction="revert restores total",
        evidence_refs=(ids.EvidenceRef(owner, source.evidence_id),),
    )
    plan = Experiment(
        investigation_id=owner,
        experiment_id=ids.ExperimentId("e"),
        kind=ExperimentKind.HYPOTHESIS_TEST,
        hypothesis_ref=ids.HypothesisRef(owner, proposal.hypothesis_id),
        revision="red",
        test_target_id="pricing",
        predicted_outcome=PredictedOutcome.PASS,
    )
    result = ExperimentResult(
        investigation_id=owner,
        result_id=ids.ExperimentResultId("r"),
        experiment_ref=ids.ExperimentRef(owner, plan.experiment_id),
        attempt=1,
        observed_outcome=ObservedOutcome.TEST_FAILURE,
        test_count=1,
    )
    observed = Evidence(
        investigation_id=owner,
        evidence_id=ids.EvidenceId("execution"),
        kind=EvidenceKind.EXECUTION,
        result_ref=ids.ExperimentResultRef(owner, result.result_id),
        observation="test failed",
    )
    return source, proposal, plan, result, observed


def populated(owner=A):
    source, proposal, plan, result, observed = chain(owner)
    return records.InvestigationRecords(
        owner,
        hypotheses=(proposal,),
        experiments=(plan,),
        results=(result,),
        evidence=(source, observed),
    )


CASES = [
    ("evidence", "record_evidence", 0),
    ("hypotheses", "add_hypothesis", 1),
    ("experiments", "add_experiment", 2),
    ("results", "record_result", 3),
]


@pytest.mark.parametrize(("field", "method", "index"), CASES)
def test_both_entry_points(field, method, index):
    full = populated()
    empty = records.InvestigationRecords(A)
    local = chain(A)[index]
    foreign = chain(B)[index]
    with pytest.raises(ValueError):
        replace(full, **{field: getattr(full, field) + (local,)})
    with pytest.raises(ValueError):
        getattr(full, method)(local)
    with pytest.raises(ValueError):
        replace(empty, **{field: (foreign,)})
    with pytest.raises(ValueError):
        getattr(empty, method)(foreign)
    for invalid in ([local], ("invalid",)):
        with pytest.raises(TypeError):
            replace(full, **{field: invalid})
    with pytest.raises(TypeError):
        getattr(full, method)("invalid")


@pytest.mark.parametrize(
    ("field", "method", "index"), CASES[1:] + [("evidence", "record_evidence", 4)]
)
def test_unresolved_local_references(field, method, index):
    empty = records.InvestigationRecords(A)
    item = chain(A)[index]
    with pytest.raises(ValueError):
        replace(empty, **{field: (item,)})
    with pytest.raises(ValueError):
        getattr(empty, method)(item)


@pytest.mark.parametrize(
    ("index", "field"),
    list(
        enumerate(
            [
                "source_ref",
                "evidence_refs",
                "hypothesis_ref",
                "experiment_ref",
                "result_ref",
            ]
        )
    ),
)
def test_foreign_reference_with_colliding_local_id(index, field):
    populated(A)
    populated(B)
    local = chain(A)[index]
    foreign = chain(B)[index]
    with pytest.raises(ValueError):
        replace(local, **{field: getattr(foreign, field)})


def test_lookup_is_qualified():
    local = populated()
    key = ids.EvidenceId("v")
    assert local.get_evidence(ids.EvidenceRef(A, key)) == chain(A)[0]
    with pytest.raises(ValueError):
        local.get_evidence(ids.EvidenceRef(B, key))
    with pytest.raises(KeyError):
        local.get_evidence(ids.EvidenceRef(A, ids.EvidenceId("missing")))
    with pytest.raises(TypeError):
        local.get_evidence(key)
    with pytest.raises(TypeError):
        records.InvestigationRecords("a")


@pytest.mark.parametrize("preloaded", [True, False])
def test_same_attempt_with_new_result_identity_rejected(preloaded):
    full = populated()
    conflict = replace(
        full.results[0],
        result_id=ids.ExperimentResultId("new"),
        observed_outcome=ObservedOutcome.PASS,
    )
    with pytest.raises(ValueError):
        if preloaded:
            replace(full, results=(*full.results, conflict))
        else:
            full.record_result(conflict)


def test_append_preserves_predictions_and_observations():
    source, proposal, plan, result, observed = chain(A)
    initial = records.InvestigationRecords(A).record_evidence(source)
    proposed = initial.add_hypothesis(proposal).add_experiment(plan)
    assert proposed.results == ()
    with pytest.raises(TypeError):
        proposed.record_evidence(proposal)
    with pytest.raises(TypeError):
        proposed.record_evidence(plan.predicted_outcome)
    attempted = proposed.record_result(result)
    assert attempted.evidence == (source,)
    assert attempted.experiments[0].predicted_outcome is PredictedOutcome.PASS
    assert attempted.results[0].observed_outcome is ObservedOutcome.TEST_FAILURE
    full = attempted.record_evidence(observed)
    assert full == populated()
    retry = replace(
        result,
        result_id=ids.ExperimentResultId("retry"),
        attempt=2,
        observed_outcome=ObservedOutcome.SETUP_ERROR,
        test_count=None,
    )
    later = full.record_result(retry)
    assert full.results == (result,)
    assert later.results == (result, retry)
    assert later.evidence == (source, observed)
    assert later.hypotheses == (proposal,)
    with pytest.raises(FrozenInstanceError):
        later.results = ()
    with pytest.raises(ValueError):
        later.record_evidence(replace(source, observation="changed"))


def test_baseline_needs_no_proposal_and_has_its_own_attempt_numbers():
    full = populated()
    baseline = replace(
        full.experiments[0],
        experiment_id=ids.ExperimentId("base"),
        kind=ExperimentKind.BASELINE,
        hypothesis_ref=None,
    )
    result = replace(
        full.results[0],
        experiment_ref=ids.ExperimentRef(A, baseline.experiment_id),
        result_id=ids.ExperimentResultId("base"),
        observed_outcome=ObservedOutcome.PASS,
    )
    assert records.InvestigationRecords(A).add_experiment(baseline).record_result(
        result
    ).results == (result,)
    assert len(full.add_experiment(baseline).record_result(result).results) == 2
