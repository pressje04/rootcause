"""Reasoning sees a sanitized, reference-closed view selected by the caller.

A validated proposal still requires independent fixture authorization and
admission. Invalid output can be reported with its actual token usage.
"""

from dataclasses import dataclass
from enum import Enum, auto

from rootcause.domain.budget import ModelCall, TokenUsage, require_count
from rootcause.domain.experiment import Experiment, ExperimentKind
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.identifiers import HypothesisRef, require_type
from rootcause.domain.investigation import InvestigationId
from rootcause.domain.records import InvestigationRecords

from .contracts import CorrelationError, ObservationOrigin
from .repository_context import RepositoryContextView, validate_records


class ReasoningPurpose(Enum):
    HYPOTHESIZE = auto()
    PLAN_EXPERIMENT = auto()
    REVISE_HYPOTHESIS = auto()


class StopReason(Enum):
    NO_PLAUSIBLE_HYPOTHESIS = auto()
    NO_USEFUL_EXPERIMENT = auto()
    INSUFFICIENT_INFORMATION = auto()


class ReasoningFailureReason(Enum):
    UNAVAILABLE = auto()
    TIMEOUT = auto()
    INVALID_RESPONSE = auto()
    CANCELLED = auto()
    UNKNOWN_COMPLETION = auto()


@dataclass(frozen=True, slots=True)
class ReasoningRequest:
    sequence: int
    purpose: ReasoningPurpose
    records: InvestigationRecords
    call: ModelCall
    remaining_ms: int
    remaining_executions: int
    remaining_calls: int
    focus: HypothesisRef | None = None
    repository_context: RepositoryContextView | None = None

    @property
    def investigation_id(self) -> InvestigationId:
        return self.records.investigation_id

    def __post_init__(self) -> None:
        require_count(self.sequence, 1)
        require_type(self.purpose, ReasoningPurpose, "purpose")
        require_type(self.records, InvestigationRecords, "records")
        validate_records(self.records, self.repository_context)
        require_type(self.call, ModelCall, "call")
        for count in (
            self.remaining_ms,
            self.remaining_executions,
            self.remaining_calls,
        ):
            require_count(count)
        if self.focus is None:
            if self.purpose is not ReasoningPurpose.HYPOTHESIZE:
                raise ValueError("planning and revision need a focus")
        else:
            require_type(self.focus, HypothesisRef, "focus")
            if not any(
                self.focus == HypothesisRef(self.investigation_id, h.hypothesis_id)
                for h in self.records.hypotheses
            ):
                raise ValueError("unknown focus")


@dataclass(frozen=True, slots=True)
class HypothesisProposal:
    hypothesis: Hypothesis
    revises: HypothesisRef | None = None

    def __post_init__(self) -> None:
        require_type(self.hypothesis, Hypothesis, "hypothesis")
        if self.revises is not None:
            require_type(self.revises, HypothesisRef, "revises")
            if (
                self.revises.investigation_id != self.hypothesis.investigation_id
                or self.revises.hypothesis_id == self.hypothesis.hypothesis_id
            ):
                raise ValueError("revision requires a distinct prior hypothesis")


@dataclass(frozen=True, slots=True)
class ExperimentProposal:
    experiment: Experiment

    def __post_init__(self) -> None:
        require_type(self.experiment, Experiment, "experiment")
        if self.experiment.kind is not ExperimentKind.HYPOTHESIS_TEST:
            raise ValueError("reasoning can only propose hypothesis tests")


@dataclass(frozen=True, slots=True)
class StopProposal:
    reason: StopReason

    def __post_init__(self) -> None:
        require_type(self.reason, StopReason, "stop reason")


@dataclass(frozen=True, slots=True)
class ReasoningFailure:
    reason: ReasoningFailureReason

    def __post_init__(self) -> None:
        require_type(self.reason, ReasoningFailureReason, "failure reason")


type ReasoningDecision = (
    HypothesisProposal | ExperimentProposal | StopProposal | ReasoningFailure
)


@dataclass(frozen=True, slots=True)
class ReasoningResponse:
    investigation_id: InvestigationId
    sequence: int
    decision: ReasoningDecision
    usage: TokenUsage
    duration_ms: int
    origin: ObservationOrigin = ObservationOrigin.SCRIPTED

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "owner")
        require_count(self.sequence, 1)
        require_type(self.usage, TokenUsage, "usage")
        require_count(self.duration_ms)
        require_type(self.origin, ObservationOrigin, "origin")
        if isinstance(self.decision, HypothesisProposal):
            owner = self.decision.hypothesis.investigation_id
        elif isinstance(self.decision, ExperimentProposal):
            owner = self.decision.experiment.investigation_id
        elif isinstance(self.decision, (StopProposal, ReasoningFailure)):
            return
        else:
            raise TypeError("invalid reasoning decision")
        if owner != self.investigation_id:
            raise ValueError("foreign proposal")


def validate_reasoning_response(
    request: ReasoningRequest, response: ReasoningResponse
) -> None:
    """Check attribution before proposal shape. Neither check admits work.

    Catch CorrelationError first. An unrelated reply cannot establish usage
    for the pending call. For a typed, correlated reply, a subsequent ValueError
    rejects the proposal only. The caller must still settle duration and usage.
    An explicit ReasoningFailure is a valid response with its own usage.
    """
    require_type(request, ReasoningRequest, "request")
    require_type(response, ReasoningResponse, "response")
    if (request.investigation_id, request.sequence) != (
        response.investigation_id,
        response.sequence,
    ):
        raise CorrelationError("unrelated model call")
    decision = response.decision
    if isinstance(decision, HypothesisProposal):
        expected = (
            ReasoningPurpose.REVISE_HYPOTHESIS
            if decision.revises
            else ReasoningPurpose.HYPOTHESIZE
        )
        if request.purpose is not expected or (
            decision.revises and decision.revises != request.focus
        ):
            raise ValueError("unexpected hypothesis proposal")
        # Validate IDs and evidence against the selected view without recording it.
        request.records.add_hypothesis(decision.hypothesis)
    elif isinstance(decision, ExperimentProposal):
        if (
            request.purpose is not ReasoningPurpose.PLAN_EXPERIMENT
            or decision.experiment.hypothesis_ref != request.focus
        ):
            raise ValueError("unexpected experiment proposal")
        request.records.add_experiment(decision.experiment)
