"""Structural investigation snapshots. Evidence verification belongs to policy (#22)."""

from dataclasses import dataclass
from enum import Enum


def _validate_identifier(value: str, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value or value.strip() != value:
        raise ValueError(f"{field} must be nonempty without surrounding whitespace")


@dataclass(frozen=True, slots=True)
class InvestigationId:
    value: str

    def __post_init__(self) -> None:
        _validate_identifier(self.value, "value")


@dataclass(frozen=True, slots=True)
class SyntheticRunRef:
    repository_id: str
    run_id: str
    attempt: int

    def __post_init__(self) -> None:
        _validate_identifier(self.repository_id, "repository_id")
        _validate_identifier(self.run_id, "run_id")
        if type(self.attempt) is not int:
            raise TypeError("attempt must be an integer")
        if self.attempt < 1:
            raise ValueError("attempt must be positive")


class LifecycleState(Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class InvestigationPhase(Enum):
    COLLECTING = "collecting"
    REPRODUCING = "reproducing"
    LOCALIZING = "localizing"
    HYPOTHESIZING = "hypothesizing"
    PLANNING = "planning"
    EXECUTING = "executing"
    ASSESSING = "assessing"
    FINALIZING = "finalizing"


class DiagnosticOutcome(Enum):
    SUPPORTED = "supported"
    PARTIAL = "partial"
    INCONCLUSIVE = "inconclusive"
    UNSUPPORTED = "unsupported"
    OPERATIONAL_ERROR = "operational_error"


class FindingStatus(Enum):
    NOT_EVALUATED = "not_evaluated"
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True, slots=True, kw_only=True)
class Investigation:
    """Equality compares the entire snapshot. Use investigation_id for identity."""

    investigation_id: InvestigationId
    run_ref: SyntheticRunRef
    lifecycle_state: LifecycleState = LifecycleState.QUEUED
    phase: InvestigationPhase | None = None
    diagnostic_outcome: DiagnosticOutcome | None = None
    localization_status: FindingStatus = FindingStatus.NOT_EVALUATED
    mechanism_status: FindingStatus = FindingStatus.NOT_EVALUATED
    remediation_status: FindingStatus = FindingStatus.NOT_EVALUATED

    def __post_init__(self) -> None:
        if not isinstance(self.investigation_id, InvestigationId):
            raise TypeError("investigation_id must be an InvestigationId")
        if not isinstance(self.run_ref, SyntheticRunRef):
            raise TypeError("run_ref must be a SyntheticRunRef")
        if not isinstance(self.lifecycle_state, LifecycleState):
            raise TypeError("lifecycle_state must be a LifecycleState")
        if self.phase is not None and not isinstance(self.phase, InvestigationPhase):
            raise TypeError("phase must be an InvestigationPhase or None")
        self._validate_lifecycle()
        self._validate_findings()

    def _validate_lifecycle(self) -> None:
        outcome = self.diagnostic_outcome
        if outcome is not None and not isinstance(outcome, DiagnosticOutcome):
            raise TypeError("diagnostic_outcome must be a DiagnosticOutcome or None")

        running = self.lifecycle_state is LifecycleState.RUNNING
        if running != (self.phase is not None):
            raise ValueError("phase is required exactly when running")

        if self.lifecycle_state is LifecycleState.COMPLETED:
            if outcome is None or outcome is DiagnosticOutcome.OPERATIONAL_ERROR:
                raise ValueError("completed investigations require a diagnostic result")
        elif self.lifecycle_state is LifecycleState.FAILED:
            if outcome is not DiagnosticOutcome.OPERATIONAL_ERROR:
                raise ValueError("failed investigations require an operational error")
        elif outcome is not None:
            raise ValueError("only completed or failed investigations have outcomes")

    def _validate_findings(self) -> None:
        for field, status in (
            ("localization_status", self.localization_status),
            ("mechanism_status", self.mechanism_status),
            ("remediation_status", self.remediation_status),
        ):
            if not isinstance(status, FindingStatus):
                raise TypeError(f"{field} must be a FindingStatus")
            if (
                self.lifecycle_state is LifecycleState.QUEUED
                and status is not FindingStatus.NOT_EVALUATED
            ):
                raise ValueError(f"{field} must be unevaluated while queued")
