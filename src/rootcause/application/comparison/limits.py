"""Trusted configuration and comparison-local work accounting."""

from collections.abc import Callable
from dataclasses import dataclass, fields
from enum import Enum
from time import monotonic


@dataclass(frozen=True, slots=True)
class ComparisonLimits:
    seconds: float = 30
    commits: int = 256
    edges: int = 2048
    files: int = 25000
    changes: int = 1000
    reads: int = 2000
    source: int = 1 << 20
    total_bytes: int = 16 << 20
    lines: int = 50000
    cells: int = 1000000
    total_cells: int = 4000000
    edits: int = 10000

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            assert isinstance(f.default, int)
            if (
                type(value) is not int
                and not (f.name == "seconds" and type(value) is float)
            ) or not 0 < value <= 4 * f.default:
                raise ValueError("invalid comparison limit")
        if self.commits < 2:
            raise ValueError("reserve both endpoints")


class StopReason(Enum):
    CANCELLED = "cancelled"
    DEADLINE = "deadline"
    LIMIT = "limit"
    READER_TIMEOUT = "reader_timeout"


class Interrupted(Exception):
    def __init__(self, reason: StopReason):
        self.reason = reason
        super().__init__(reason.value)


def admit(condition: bool) -> None:
    if not condition:
        raise Interrupted(StopReason.LIMIT)


class Budget:
    def __init__(
        self,
        limits: ComparisonLimits,
        cancelled: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = monotonic,
    ):
        self.limits = limits
        self.cancelled = cancelled
        self.clock = clock
        self.deadline = clock() + limits.seconds
        self.cells = self.edits = self.reads = self.acquired = 0

    def check(self) -> None:
        if self.cancelled():
            raise Interrupted(StopReason.CANCELLED)
        if self.clock() >= self.deadline:
            raise Interrupted(StopReason.DEADLINE)

    def source_allowance(self) -> int:
        self.check()
        admit(self.reads < self.limits.reads)
        self.reads += 1
        return min(self.limits.source, self.limits.total_bytes - self.acquired)

    def matrix(self, m: int, n: int) -> None:
        self.check()
        work = m * n + 2 * (n + 1)
        admit(
            work <= self.limits.cells and self.cells + work <= self.limits.total_cells
        )
        self.cells += work

    def edit(self) -> None:
        self.check()
        admit(self.edits < self.limits.edits)
        self.edits += 1
