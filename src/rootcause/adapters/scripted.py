"""Exact ordered synthetic scripts. A matched failure consumes one step.
Unexpected and exhausted requests are scenario errors, recorded without advancing.
"""

from dataclasses import dataclass
from enum import Enum, auto

from rootcause.application.execution import (
    ExecutionRequest,
    ExecutionResponse,
    validate_execution_response,
)
from rootcause.application.reasoning import (
    ReasoningRequest,
    ReasoningResponse,
    validate_reasoning_response,
)
from rootcause.domain.budget import require_count
from rootcause.domain.identifiers import require_type


class UnexpectedRequest(ValueError):
    """The next step expected a different request."""


class ScriptExhausted(RuntimeError):
    """No remaining steps."""


class Disposition(Enum):
    MATCHED = auto()
    UNEXPECTED = auto()
    EXHAUSTED = auto()


@dataclass(frozen=True, slots=True)
class ReasoningStep:
    expected: ReasoningRequest
    response: ReasoningResponse

    def __post_init__(self) -> None:
        validate_reasoning_response(self.expected, self.response)


@dataclass(frozen=True, slots=True)
class ExecutionStep:
    expected: ExecutionRequest
    response: ExecutionResponse

    def __post_init__(self) -> None:
        validate_execution_response(self.expected, self.response)


@dataclass(frozen=True, slots=True)
class Invocation[Q, R]:
    sequence: int
    request: Q
    disposition: Disposition
    response: R | None

    def __post_init__(self) -> None:
        require_count(self.sequence, 1)
        require_type(self.disposition, Disposition, "disposition")
        if (self.response is not None) != (self.disposition is Disposition.MATCHED):
            raise ValueError("only matches return responses")
        if isinstance(self.request, ReasoningRequest):
            if self.response is not None:
                if not isinstance(self.response, ReasoningResponse):
                    raise TypeError("expected reasoning response")
                validate_reasoning_response(self.request, self.response)
        elif isinstance(self.request, ExecutionRequest):
            if self.response is not None:
                if not isinstance(self.response, ExecutionResponse):
                    raise TypeError("expected execution response")
                validate_execution_response(self.request, self.response)
        else:
            raise TypeError("invalid request")


class _Script[Q, R]:
    def __init__(self, steps: tuple[tuple[Q, R], ...]) -> None:
        self._steps = steps
        self._cursor = 0
        self._history: list[Invocation[Q, R]] = []

    @property
    def history(self) -> tuple[Invocation[Q, R], ...]:
        return tuple(self._history)

    @property
    def remaining_steps(self) -> int:
        return len(self._steps) - self._cursor

    def _invoke(self, request: Q) -> R:
        sequence = len(self._history) + 1
        if not self.remaining_steps:
            self._history.append(
                Invocation(sequence, request, Disposition.EXHAUSTED, None)
            )
            raise ScriptExhausted("script exhausted")
        expected, response = self._steps[self._cursor]
        if request != expected:
            self._history.append(
                Invocation(sequence, request, Disposition.UNEXPECTED, None)
            )
            raise UnexpectedRequest("request does not match next scripted step")
        self._history.append(
            Invocation(sequence, request, Disposition.MATCHED, response)
        )
        self._cursor += 1
        return response


class ScriptedReasoner(_Script[ReasoningRequest, ReasoningResponse]):
    def __init__(self, steps: tuple[ReasoningStep, ...]) -> None:
        require_type(steps, tuple, "steps")
        for step in steps:
            require_type(step, ReasoningStep, "step")
        super().__init__(tuple((step.expected, step.response) for step in steps))

    def reason(self, request: ReasoningRequest) -> ReasoningResponse:
        require_type(request, ReasoningRequest, "request")
        return self._invoke(request)


class ScriptedExecutor(_Script[ExecutionRequest, ExecutionResponse]):
    def __init__(self, steps: tuple[ExecutionStep, ...]) -> None:
        require_type(steps, tuple, "steps")
        for step in steps:
            require_type(step, ExecutionStep, "step")
        super().__init__(tuple((step.expected, step.response) for step in steps))

    def execute(self, request: ExecutionRequest) -> ExecutionResponse:
        require_type(request, ExecutionRequest, "request")
        return self._invoke(request)
