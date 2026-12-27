"""Immutable records for one investigation."""

from dataclasses import dataclass, replace

from .evidence import Evidence
from .experiment import Experiment, ExperimentResult
from .hypothesis import Hypothesis
from .identifiers import (
    EvidenceRef,
    ExperimentRef,
    ExperimentResultRef,
    HypothesisRef,
    require_type,
)
from .investigation import InvestigationId


@dataclass(frozen=True, slots=True)
class InvestigationRecords:
    """Every append constructs a new snapshot and checks all links against owned records."""

    investigation_id: InvestigationId
    hypotheses: tuple[Hypothesis, ...] = ()
    experiments: tuple[Experiment, ...] = ()
    results: tuple[ExperimentResult, ...] = ()
    evidence: tuple[Evidence, ...] = ()

    def __post_init__(self) -> None:
        owner = self.investigation_id
        require_type(owner, InvestigationId, "investigation_id")
        for items, expected in (
            (self.hypotheses, Hypothesis),
            (self.experiments, Experiment),
            (self.results, ExperimentResult),
            (self.evidence, Evidence),
        ):
            require_type(items, tuple, "records")
            for item in items:
                require_type(item, expected, "record")
                if item.investigation_id != owner:
                    raise ValueError("record belongs to a different investigation")

        self._validate_references()

    def _validate_references(self) -> None:
        owner = self.investigation_id
        hypotheses = {HypothesisRef(owner, h.hypothesis_id) for h in self.hypotheses}
        experiments = {ExperimentRef(owner, e.experiment_id) for e in self.experiments}
        results = {ExperimentResultRef(owner, r.result_id) for r in self.results}
        evidence = {EvidenceRef(owner, v.evidence_id) for v in self.evidence}
        if len(hypotheses) != len(self.hypotheses):
            raise ValueError("duplicate hypothesis ID")
        if len(experiments) != len(self.experiments):
            raise ValueError("duplicate experiment ID")
        if len(results) != len(self.results):
            raise ValueError("duplicate result ID")
        if len(evidence) != len(self.evidence):
            raise ValueError("duplicate evidence ID")

        attempts = {(r.experiment_ref, r.attempt) for r in self.results}
        if len(attempts) != len(self.results):
            raise ValueError("duplicate experiment attempt")

        for proposal in self.hypotheses:
            if not evidence.issuperset(proposal.evidence_refs):
                raise ValueError("unknown evidence reference")
        for plan in self.experiments:
            if (
                plan.hypothesis_ref is not None
                and plan.hypothesis_ref not in hypotheses
            ):
                raise ValueError("unknown hypothesis reference")
        for result in self.results:
            if result.experiment_ref not in experiments:
                raise ValueError("unknown experiment reference")
        for observation in self.evidence:
            if (
                observation.result_ref is not None
                and observation.result_ref not in results
            ):
                raise ValueError("unknown result reference")

    def add_hypothesis(self, hypothesis: Hypothesis) -> "InvestigationRecords":
        return replace(self, hypotheses=(*self.hypotheses, hypothesis))

    def add_experiment(self, experiment: Experiment) -> "InvestigationRecords":
        return replace(self, experiments=(*self.experiments, experiment))

    def record_result(self, result: ExperimentResult) -> "InvestigationRecords":
        return replace(self, results=(*self.results, result))

    def record_evidence(self, evidence: Evidence) -> "InvestigationRecords":
        return replace(self, evidence=(*self.evidence, evidence))

    def get_evidence(self, ref: EvidenceRef) -> Evidence:
        require_type(ref, EvidenceRef, "ref")
        if ref.investigation_id != self.investigation_id:
            raise ValueError("foreign evidence reference")
        for item in self.evidence:
            if item.evidence_id == ref.evidence_id:
                return item
        raise KeyError(ref)
