"""Structural provenance only. Source existence, authenticity and sufficiency are external."""

from dataclasses import dataclass
from enum import Enum

from .identifiers import EvidenceId, ExperimentResultRef, require_text, require_type
from .investigation import InvestigationId, _validate_identifier


class EvidenceKind(Enum):
    SOURCE = "source"
    REPOSITORY_STATIC = "repository_static"
    CI = "ci"
    EXECUTION = "execution"


@dataclass(frozen=True, slots=True)
class SourceRef:
    investigation_id: InvestigationId
    reference: str

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        _validate_identifier(self.reference, "reference")


@dataclass(frozen=True, slots=True, kw_only=True)
class Evidence:
    evidence_id: EvidenceId
    investigation_id: InvestigationId
    kind: EvidenceKind
    observation: str
    source_ref: SourceRef | None = None
    result_ref: ExperimentResultRef | None = None

    def __post_init__(self) -> None:
        require_type(self.evidence_id, EvidenceId, "evidence_id")
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.kind, EvidenceKind, "kind")
        require_text(self.observation, "observation")
        if self.kind is EvidenceKind.EXECUTION:
            if self.result_ref is None or self.source_ref is not None:
                raise ValueError("execution evidence requires only a result reference")
            require_type(self.result_ref, ExperimentResultRef, "result_ref")
            owner = self.result_ref.investigation_id
        else:
            if self.source_ref is None or self.result_ref is not None:
                raise ValueError(
                    "source and CI evidence require only a source reference"
                )
            require_type(self.source_ref, SourceRef, "source_ref")
            owner = self.source_ref.investigation_id
        if owner != self.investigation_id:
            raise ValueError("foreign evidence provenance")
