"""Experiment predictions and independently recorded attempts."""

from dataclasses import dataclass
from enum import Enum

from .identifiers import (
    ExperimentId,
    ExperimentRef,
    ExperimentResultId,
    HypothesisRef,
    require_text,
    require_type,
)
from .investigation import InvestigationId, _validate_identifier


class ExperimentKind(Enum):
    BASELINE = "baseline"
    REPRODUCTION = "reproduction"
    LOCALIZATION = "localization"
    HYPOTHESIS_TEST = "hypothesis_test"


class PredictedOutcome(Enum):
    PASS = "pass"
    TEST_FAILURE = "test_failure"


@dataclass(frozen=True, slots=True, kw_only=True)
class Experiment:
    experiment_id: ExperimentId
    investigation_id: InvestigationId
    kind: ExperimentKind
    revision: str
    test_target_id: str
    predicted_outcome: PredictedOutcome
    hypothesis_ref: HypothesisRef | None = None
    intervention_fingerprint: str | None = None

    def __post_init__(self) -> None:
        require_type(self.experiment_id, ExperimentId, "experiment_id")
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.kind, ExperimentKind, "kind")
        require_type(self.predicted_outcome, PredictedOutcome, "predicted_outcome")
        _validate_identifier(self.revision, "revision")
        _validate_identifier(self.test_target_id, "test_target_id")
        if self.intervention_fingerprint is not None:
            _validate_identifier(
                self.intervention_fingerprint, "intervention_fingerprint"
            )
        if self.hypothesis_ref is not None:
            require_type(self.hypothesis_ref, HypothesisRef, "hypothesis_ref")
            if self.hypothesis_ref.investigation_id != self.investigation_id:
                raise ValueError("foreign hypothesis reference")
        elif self.kind is ExperimentKind.HYPOTHESIS_TEST:
            raise ValueError("hypothesis test requires a hypothesis reference")


class ObservedOutcome(Enum):
    PASS = "pass"
    TEST_FAILURE = "test_failure"
    SETUP_ERROR = "setup_error"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True, kw_only=True)
class ExperimentResult:
    """A missing failure signature leaves failure identity unknown."""

    result_id: ExperimentResultId
    investigation_id: InvestigationId
    experiment_ref: ExperimentRef
    attempt: int
    observed_outcome: ObservedOutcome
    test_count: int | None
    failure_signature: str | None = None

    def __post_init__(self) -> None:
        require_type(self.result_id, ExperimentResultId, "result_id")
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        require_type(self.experiment_ref, ExperimentRef, "experiment_ref")
        if self.experiment_ref.investigation_id != self.investigation_id:
            raise ValueError("foreign experiment reference")
        require_type(self.observed_outcome, ObservedOutcome, "observed_outcome")
        if type(self.attempt) is not int:
            raise TypeError("attempt must be an integer")
        if self.attempt < 1:
            raise ValueError("attempt must be positive")
        if self.test_count is not None:
            if type(self.test_count) is not int:
                raise TypeError("test_count must be an integer or None")
            if self.test_count < 0:
                raise ValueError("test_count cannot be negative")
        if (
            self.observed_outcome
            in (ObservedOutcome.PASS, ObservedOutcome.TEST_FAILURE)
            and not self.test_count
        ):
            raise ValueError("test outcomes require a positive test_count")
        if self.failure_signature is not None:
            require_text(self.failure_signature, "failure_signature")
            if self.observed_outcome is not ObservedOutcome.TEST_FAILURE:
                raise ValueError("only test failures can have a failure signature")
