"""Only a complete observation has a change collection."""

from dataclasses import dataclass
from enum import Enum
from typing import ClassVar

from rootcause.domain.comparison import ContentKind, RevisionComparison
from rootcause.domain.identifiers import require_type
from rootcause.domain.repository import RevisionPair

from ..contracts import CorrelationError
from ..repository import AvailabilityReason
from .limits import ComparisonLimits
from .limits import StopReason as StopReason


class ComparisonPolicy(Enum):
    V1 = "revision-comparison-v1"


class EndpointCompatibility(Enum):
    COMPATIBLE = "compatible"
    UNAVAILABLE = "unavailable"


class BaselineComparability(Enum):
    NOT_ASSESSED = "not_assessed"


class FailureReason(Enum):
    INVALID_RESPONSE = "invalid_response"
    IO_ERROR = "io_error"
    UNEXPECTED = "unexpected"


@dataclass(frozen=True, slots=True)
class ComparisonRequest:
    pair: RevisionPair
    limits: ComparisonLimits = ComparisonLimits()
    policy: ComparisonPolicy = ComparisonPolicy.V1

    def __post_init__(self) -> None:
        require_type(self.pair, RevisionPair, "pair")
        require_type(self.limits, ComparisonLimits, "limits")
        require_type(self.policy, ComparisonPolicy, "policy")


@dataclass(frozen=True, slots=True)
class _Response:
    request: ComparisonRequest
    baseline: ClassVar[BaselineComparability] = BaselineComparability.NOT_ASSESSED
    compatibility: ClassVar[EndpointCompatibility] = EndpointCompatibility.UNAVAILABLE

    def __post_init__(self) -> None:
        require_type(self.request, ComparisonRequest, "request")


@dataclass(frozen=True, slots=True)
class ComparisonComplete(_Response):
    observation: RevisionComparison
    compatibility: ClassVar[EndpointCompatibility] = EndpointCompatibility.COMPATIBLE

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.observation, RevisionComparison, "observation")
        if self.observation.pair != self.request.pair:
            raise ValueError("unrelated comparison")
        limits = self.request.limits
        changes = self.observation.changes
        reads = edits = old_files = new_files = 0
        for change in changes:
            old_files += int(change.old is not None)
            new_files += int(change.new is not None)
            if change.content_kind is not ContentKind.UNASSESSED:
                reads += int(change.old is not None) + int(change.new is not None)
            edits += len(change.line_changes)
            if max(change.minimum_line_extents()) > limits.lines:
                raise ValueError("minimum source extent exceeds requested line limit")
        if (
            len(changes) > limits.changes
            or edits > limits.edits
            or reads > limits.reads
            or max(old_files, new_files) > limits.files
        ):
            raise ValueError("observation exceeds requested limits")


@dataclass(frozen=True, slots=True)
class ComparisonUnavailable(_Response):
    reason: AvailabilityReason

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.reason, AvailabilityReason, "reason")


@dataclass(frozen=True, slots=True)
class ComparisonIncomplete(_Response):
    reason: StopReason

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.reason, StopReason, "reason")


@dataclass(frozen=True, slots=True)
class ComparisonFailure(_Response):
    reason: FailureReason

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.reason, FailureReason, "reason")


type ComparisonResult = (
    ComparisonComplete
    | ComparisonUnavailable
    | ComparisonIncomplete
    | ComparisonFailure
)


def validate_comparison(request: ComparisonRequest, result: ComparisonResult) -> None:
    require_type(request, ComparisonRequest, "request")
    if (
        not isinstance(
            result,
            ComparisonComplete
            | ComparisonUnavailable
            | ComparisonIncomplete
            | ComparisonFailure,
        )
        or result.request != request
    ):
        raise CorrelationError("unexpected comparison response")
