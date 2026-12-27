"""Investigation limits and accounting values. Measurements are never clamped."""

from dataclasses import dataclass, fields

from .identifiers import require_type


def require_count(value: int, minimum: int = 0) -> None:
    if type(value) is not int:
        raise TypeError("expected an integer")
    if value < minimum:
        raise ValueError(f"expected at least {minimum}")


@dataclass(frozen=True, slots=True)
class BudgetLimits:
    max_execution_attempts: int
    max_model_calls: int
    max_wall_time_ms: int
    max_execution_duration_ms: int
    max_model_input_tokens: int
    max_model_output_tokens: int

    def __post_init__(self) -> None:
        for field in fields(self):
            require_count(getattr(self, field.name))
        require_count(self.max_wall_time_ms, 1)
        require_count(self.max_execution_duration_ms, 1)


PILOT = BudgetLimits(20, 8, 600_000, 60_000, 12_000, 2_000)


@dataclass(frozen=True, slots=True)
class BudgetUsage:
    limits: BudgetLimits
    elapsed_ms: int
    executions: int = 0
    model_calls: int = 0
    reserved_executions: int = 0
    reserved_calls: int = 0

    def __post_init__(self) -> None:
        require_type(self.limits, BudgetLimits, "limits")
        for value in (
            self.elapsed_ms,
            self.executions,
            self.model_calls,
            self.reserved_executions,
            self.reserved_calls,
        ):
            require_count(value)
        if (
            self.reserved_calls + self.reserved_executions > 1
            or self.available_calls < 0
            or self.available_executions < 0
        ):
            raise ValueError("invalid capacity")

    @property
    def available_calls(self) -> int:
        return self.limits.max_model_calls - self.model_calls - self.reserved_calls

    @property
    def available_executions(self) -> int:
        return (
            self.limits.max_execution_attempts
            - self.executions
            - self.reserved_executions
        )

    @property
    def remaining_ms(self) -> int:
        return max(0, self.limits.max_wall_time_ms - self.elapsed_ms)

    @property
    def wall_overrun(self) -> bool:
        return self.elapsed_ms > self.limits.max_wall_time_ms


@dataclass(frozen=True, slots=True)
class ModelCall:
    input_tokens: int
    max_output_tokens: int

    def __post_init__(self) -> None:
        require_count(self.input_tokens)
        require_count(self.max_output_tokens, 1)


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """None means unreported, including on failed provider calls."""

    input_tokens: int | None = None
    output_tokens: int | None = None

    def __post_init__(self) -> None:
        for value in (self.input_tokens, self.output_tokens):
            if value is not None:
                require_count(value)

    def exceeds(self, call: ModelCall) -> bool:
        return (
            self.input_tokens is not None and self.input_tokens > call.input_tokens
        ) or (
            self.output_tokens is not None
            and self.output_tokens > call.max_output_tokens
        )
