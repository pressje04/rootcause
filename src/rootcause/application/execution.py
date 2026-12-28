"""One synthetic attempt. The started-work projection is not authorization."""

from dataclasses import dataclass
from enum import Enum, auto

from rootcause.domain.admission import Admission, Execution
from rootcause.domain.budget import require_count
from rootcause.domain.experiment import ExperimentResult
from rootcause.domain.identifiers import (
    ExperimentRef,
    ExperimentResultRef,
    require_text,
    require_type,
)
from rootcause.domain.verification import Identity

from .contracts import CorrelationError, ObservationOrigin


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    experiment_ref: ExperimentRef
    attempt: int
    sequence: int
    revision: str
    test_target_id: str
    intervention_fingerprint: str | None
    environment: str
    duration_limit_ms: int

    def __post_init__(self) -> None:
        require_type(self.experiment_ref, ExperimentRef, "experiment")
        for count in (self.attempt, self.sequence, self.duration_limit_ms):
            require_count(count, 1)
        for value in (self.revision, self.test_target_id, self.environment):
            require_text(value, "execution identifier")
        if self.intervention_fingerprint is not None:
            require_text(self.intervention_fingerprint, "intervention")

    @classmethod
    def from_started(cls, state: Admission, environment: str) -> "ExecutionRequest":
        """Use the latest state and a trusted fixture environment. Omit predictions."""
        require_type(state, Admission, "state")
        ticket = state.pending
        if (
            ticket is None
            or state.started_ms is None
            or not isinstance(ticket.work, Execution)
        ):
            raise ValueError("expected started execution")
        work = ticket.work
        plan = work.plan
        return cls(
            work.ref,
            work.attempt,
            ticket.sequence,
            plan.revision,
            plan.test_target_id,
            plan.intervention_fingerprint,
            environment,
            work.duration_ms,
        )


@dataclass(frozen=True, slots=True)
class ExecutionObservation:
    result: ExperimentResult
    identity: Identity

    def __post_init__(self) -> None:
        require_type(self.result, ExperimentResult, "result")
        require_type(self.identity, Identity, "identity")
        if self.identity.result != ExperimentResultRef(
            self.result.investigation_id, self.result.result_id
        ):
            raise ValueError("identity belongs to another result")


class ExecutionFailureReason(Enum):
    UNAVAILABLE = auto()
    UNKNOWN_COMPLETION = auto()


@dataclass(frozen=True, slots=True)
class ExecutionFailure:
    """No attributable result. A reported UNRESOLVED result is an observation."""

    reason: ExecutionFailureReason

    def __post_init__(self) -> None:
        require_type(self.reason, ExecutionFailureReason, "failure reason")


@dataclass(frozen=True, slots=True)
class ExecutionResponse:
    experiment_ref: ExperimentRef
    attempt: int
    sequence: int
    observation: ExecutionObservation | ExecutionFailure
    duration_ms: int
    origin: ObservationOrigin = ObservationOrigin.SCRIPTED

    def __post_init__(self) -> None:
        require_type(self.experiment_ref, ExperimentRef, "experiment")
        require_count(self.attempt, 1)
        require_count(self.sequence, 1)
        require_count(self.duration_ms)
        require_type(self.origin, ObservationOrigin, "origin")
        if isinstance(self.observation, ExecutionObservation):
            result = self.observation.result
            if (
                result.experiment_ref != self.experiment_ref
                or result.attempt != self.attempt
            ):
                raise ValueError("result does not match response")
        else:
            require_type(self.observation, ExecutionFailure, "failure")


def validate_execution_response(
    request: ExecutionRequest, response: ExecutionResponse
) -> None:
    """Compare request identity only. Verification needs actual metadata unchanged."""
    require_type(request, ExecutionRequest, "request")
    require_type(response, ExecutionResponse, "response")
    if (request.experiment_ref, request.attempt, request.sequence) != (
        response.experiment_ref,
        response.attempt,
        response.sequence,
    ):
        raise CorrelationError("unrelated execution attempt")
