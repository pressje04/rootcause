"""Proposed explanations, separate from recorded observations."""

from dataclasses import dataclass

from .identifiers import EvidenceRef, HypothesisId, require_text, require_type
from .investigation import InvestigationId


@dataclass(frozen=True, slots=True, kw_only=True)
class Hypothesis:
    hypothesis_id: HypothesisId
    investigation_id: InvestigationId
    claim: str
    proposed_mechanism: str
    prediction: str
    evidence_refs: tuple[EvidenceRef, ...] = ()

    def __post_init__(self) -> None:
        require_type(self.hypothesis_id, HypothesisId, "hypothesis_id")
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_text(self.claim, "claim")
        require_text(self.proposed_mechanism, "proposed_mechanism")
        require_text(self.prediction, "prediction")
        require_type(self.evidence_refs, tuple, "evidence_refs")
        for ref in self.evidence_refs:
            require_type(ref, EvidenceRef, "evidence_refs item")
            if ref.investigation_id != self.investigation_id:
                raise ValueError("foreign evidence reference")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("duplicate evidence reference")
