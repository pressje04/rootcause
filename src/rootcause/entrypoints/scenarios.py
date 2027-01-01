"""Trusted synthetic pricing fixtures and exact scripted requests."""

from dataclasses import dataclass

from rootcause.adapters.scripted import ExecutionStep, ReasoningStep
from rootcause.application import execution as e
from rootcause.application import reasoning as r
from rootcause.application.fixtures import InvestigationFixture, PermittedProbe
from rootcause.domain import identifiers as ids
from rootcause.domain.budget import BudgetLimits, ModelCall, TokenUsage
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import (
    Experiment,
    ExperimentKind,
    ExperimentResult,
    ObservedOutcome,
    PredictedOutcome,
)
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.records import InvestigationRecords
from rootcause.domain.verification import Expectation, Identity, VerificationContext

SCENARIOS = {
    "budget-exhausted": "Three execution slots for reproduction, baseline and rollback.",
    "inconclusive": "The reproduction fails with a different signature.",
    "operational-failure": "The scripted executor reports unavailability.",
    "supported": "Compare a regression rollback with a targeted conversion change.",
}


@dataclass(frozen=True, slots=True)
class Scenario:
    fixture: InvestigationFixture
    execution: tuple[ExecutionStep, ...]
    reasoning: tuple[ReasoningStep, ...] = ()


def _step(
    plan: Experiment,
    sequence: int,
    outcome: ObservedOutcome | e.ExecutionFailureReason,
    signature: str | None = None,
) -> ExecutionStep:
    owner = plan.investigation_id
    ref = ids.ExperimentRef(owner, plan.experiment_id)
    request = e.ExecutionRequest(
        ref,
        1,
        sequence,
        plan.revision,
        plan.test_target_id,
        plan.intervention_fingerprint,
        "linux",
        10,
    )
    observed: e.ExecutionObservation | e.ExecutionFailure
    if isinstance(outcome, e.ExecutionFailureReason):
        observed = e.ExecutionFailure(outcome)
    else:
        result = ExperimentResult(
            result_id=ids.ExperimentResultId(f"r{sequence}"),
            investigation_id=owner,
            experiment_ref=ref,
            attempt=1,
            observed_outcome=outcome,
            test_count=1,
            failure_signature=signature,
        )
        identity = Identity(
            ids.ExperimentResultRef(owner, result.result_id),
            plan.revision,
            plan.test_target_id,
            plan.intervention_fingerprint,
            "linux",
        )
        observed = e.ExecutionObservation(result, identity)
    return ExecutionStep(request, e.ExecutionResponse(ref, 1, sequence, observed, 2))


def _requests(
    fixture: InvestigationFixture,
    prefix: tuple[ExecutionStep, ...],
    plans: tuple[Experiment, ...],
    candidate: Hypothesis,
    probe: Experiment,
) -> tuple[ReasoningStep, ...]:
    """Describe the precise evidence visible at each scripted reasoning call."""
    owner = fixture.investigation_id
    records = InvestigationRecords(owner, evidence=fixture.initial_evidence)
    for step, plan in zip(prefix, plans, strict=True):
        response = step.response
        observation = response.observation
        if not isinstance(observation, e.ExecutionObservation):
            raise ValueError("missing scripted result")
        result = observation.result
        records = (
            records.add_experiment(plan)
            .record_result(result)
            .record_evidence(
                Evidence(
                    evidence_id=ids.EvidenceId(f"execution-{response.sequence}"),
                    investigation_id=owner,
                    kind=EvidenceKind.EXECUTION,
                    observation=result.observed_outcome.value,
                    result_ref=observation.identity.result,
                )
            )
        )
    return (
        ReasoningStep(
            r.ReasoningRequest(
                4, r.ReasoningPurpose.HYPOTHESIZE, records, fixture.model_call, 94, 3, 5
            ),
            r.ReasoningResponse(
                owner, 4, r.HypothesisProposal(candidate), TokenUsage(20, 3), 1
            ),
        ),
        ReasoningStep(
            r.ReasoningRequest(
                5,
                r.ReasoningPurpose.PLAN_EXPERIMENT,
                records.add_hypothesis(candidate),
                fixture.model_call,
                93,
                3,
                4,
                probe.hypothesis_ref,
            ),
            r.ReasoningResponse(
                owner, 5, r.ExperimentProposal(probe), TokenUsage(20, 4), 1
            ),
        ),
    )


def build(name: str) -> Scenario:
    if name not in SCENARIOS:
        raise ValueError("unknown scenario")
    owner = InvestigationId(f"pricing-{name}")

    def fact(
        key: str, summary: str, kind: EvidenceKind = EvidenceKind.SOURCE
    ) -> Evidence:
        return Evidence(
            evidence_id=ids.EvidenceId(key),
            investigation_id=owner,
            kind=kind,
            observation=summary,
            source_ref=SourceRef(owner, key),
        )

    ci = fact("ci", "rounding", EvidenceKind.CI)
    source = fact("price", "Price converted to integer")
    intent = fact("spec", "Preserve cents")
    candidate = Hypothesis(
        hypothesis_id=ids.HypothesisId("cast"),
        investigation_id=owner,
        claim="Price loses cents",
        proposed_mechanism="Integer conversion truncates cents",
        prediction="Pass without conversion",
        evidence_refs=(ids.EvidenceRef(owner, source.evidence_id),),
    )
    passing = PredictedOutcome.PASS
    failure = PredictedOutcome.TEST_FAILURE
    repro = Experiment(
        experiment_id=ids.ExperimentId("repro"),
        investigation_id=owner,
        kind=ExperimentKind.REPRODUCTION,
        revision="head",
        test_target_id="price",
        predicted_outcome=failure,
    )
    base = Experiment(
        experiment_id=ids.ExperimentId("base"),
        investigation_id=owner,
        kind=ExperimentKind.BASELINE,
        revision="base",
        test_target_id="price",
        predicted_outcome=passing,
    )
    revert = Experiment(
        experiment_id=ids.ExperimentId("revert"),
        investigation_id=owner,
        kind=ExperimentKind.LOCALIZATION,
        revision="head",
        test_target_id="price",
        predicted_outcome=passing,
        intervention_fingerprint="bundle",
    )
    probe = Experiment(
        experiment_id=ids.ExperimentId("probe"),
        investigation_id=owner,
        kind=ExperimentKind.HYPOTHESIS_TEST,
        revision="head",
        test_target_id="price",
        predicted_outcome=passing,
        hypothesis_ref=ids.HypothesisRef(owner, candidate.hypothesis_id),
        intervention_fingerprint="cast",
    )
    fixture = InvestigationFixture(
        investigation_id=owner,
        run_ref=SyntheticRunRef("pricing", name, 1),
        initial_evidence=(ci, source, intent),
        verification_context=VerificationContext(
            ids.EvidenceRef(owner, ci.evidence_id),
            "head",
            "base",
            "price",
            "rounding",
            "linux",
            "bundle",
        ),
        limits=BudgetLimits(3 if name == "budget-exhausted" else 6, 6, 100, 10, 50, 10),
        reproduction=repro,
        baseline=base,
        localization_plans=(revert,),
        model_call=ModelCall(30, 8),
        execution_duration_ms=10,
        permitted_probes=(PermittedProbe("head", "price", "cast"),),
        expectations=(
            Expectation(
                candidate, source, intent, "cast", passing, "bad input", failure
            ),
        ),
    )
    if name == "operational-failure":
        return Scenario(
            fixture, (_step(repro, 1, e.ExecutionFailureReason.UNAVAILABLE),)
        )
    if name == "inconclusive":
        return Scenario(
            fixture, (_step(repro, 1, ObservedOutcome.TEST_FAILURE, "other"),)
        )
    prefix = (
        _step(repro, 1, ObservedOutcome.TEST_FAILURE, "rounding"),
        _step(base, 2, ObservedOutcome.PASS),
        _step(revert, 3, ObservedOutcome.PASS),
    )
    if name == "budget-exhausted":
        return Scenario(fixture, prefix)
    return Scenario(
        fixture,
        (*prefix, _step(probe, 6, ObservedOutcome.PASS)),
        _requests(fixture, prefix, (repro, base, revert), candidate, probe),
    )
