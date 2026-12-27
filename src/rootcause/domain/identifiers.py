"""Typed record identities and investigation-qualified references."""

from dataclasses import dataclass

from .investigation import InvestigationId, _validate_identifier


def require_type(value: object, expected: type, field: str) -> None:
    if not isinstance(value, expected):
        raise TypeError(f"{field} must be a {expected.__name__}")


def require_text(value: str, field: str) -> None:
    require_type(value, str, field)
    if not value.strip():
        raise ValueError(f"{field} must not be blank")


@dataclass(frozen=True, slots=True)
class _RecordId:
    value: str

    def __post_init__(self) -> None:
        _validate_identifier(self.value, "value")


@dataclass(frozen=True, slots=True)
class HypothesisId(_RecordId):
    """Local identity of a Hypothesis record."""


@dataclass(frozen=True, slots=True)
class ExperimentId(_RecordId):
    """Local identity of an Experiment record."""


@dataclass(frozen=True, slots=True)
class ExperimentResultId(_RecordId):
    """Local identity of an ExperimentResult record."""


@dataclass(frozen=True, slots=True)
class EvidenceId(_RecordId):
    """Local identity of an Evidence record."""


@dataclass(frozen=True, slots=True)
class HypothesisRef:
    investigation_id: InvestigationId
    hypothesis_id: HypothesisId

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.hypothesis_id, HypothesisId, "hypothesis_id")


@dataclass(frozen=True, slots=True)
class ExperimentRef:
    investigation_id: InvestigationId
    experiment_id: ExperimentId

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.experiment_id, ExperimentId, "experiment_id")


@dataclass(frozen=True, slots=True)
class ExperimentResultRef:
    investigation_id: InvestigationId
    result_id: ExperimentResultId

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.result_id, ExperimentResultId, "result_id")


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    investigation_id: InvestigationId
    evidence_id: EvidenceId

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.evidence_id, EvidenceId, "evidence_id")
