"""Trusted limits and local cooperative accounting."""

from collections.abc import Callable
from dataclasses import dataclass, fields
from enum import Enum


@dataclass(frozen=True, slots=True)
class PythonAnalysisLimits:
    source: int = 1 << 20
    lines: int = 50000
    nodes: int = 100000
    depth: int = 128
    named_depth: int = 64
    symbols: int = 5000
    imports: int = 5000
    references: int = 20000
    records: int = 25000
    name_bytes: int = 4096
    text_bytes: int = 2 << 20
    seconds: float = 5

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            assert isinstance(f.default, int)
            if (
                type(value) is not int
                and not (f.name == "seconds" and type(value) is float)
            ) or not 0 < value <= 4 * f.default:
                raise ValueError("invalid analysis limit")


class StopReason(Enum):
    CANCELLED = "cancelled"
    DEADLINE = "deadline"
    SOURCE = "source"
    LINES = "lines"
    NODES = "nodes"
    DEPTH = "depth"
    NAMED_DEPTH = "named_depth"
    OUTPUT = "output"
    RESOURCE = "resource"


class Interrupted(Exception):
    def __init__(self, reason: StopReason):
        self.reason = reason
        super().__init__(reason.value)


def admit(ok: bool, reason: StopReason = StopReason.OUTPUT) -> None:
    if not ok:
        raise Interrupted(reason)


def extent(data: bytes, limits: PythonAnalysisLimits) -> int:
    admit(len(data) <= limits.source, StopReason.SOURCE)
    lines = data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))
    admit(lines <= limits.lines, StopReason.LINES)
    return lines


class Output:
    def __init__(self, limits: PythonAnalysisLimits):
        self.limits = limits
        self.remaining = limits.text_bytes
        self.records = 0

    def reserve(self, count: int, cap: int, *names: str | None) -> None:
        admit(count < cap and self.records < self.limits.records)
        self.records += 1
        for name in names:
            if name is not None:
                admit(len(name) <= self.limits.name_bytes)
                size = len(name.encode())
                admit(size <= min(self.limits.name_bytes, self.remaining))
                self.remaining -= size


class Budget:
    def __init__(
        self,
        limits: PythonAnalysisLimits,
        cancelled: Callable[[], bool],
        clock: Callable[[], float],
    ):
        self.limits = limits
        self.cancelled = cancelled
        self.clock = clock
        self.deadline = clock() + limits.seconds
        self.nodes = 0
        self.depth = 0
        self.output = Output(limits)

    def check(self) -> None:
        admit(not self.cancelled(), StopReason.CANCELLED)
        admit(self.clock() < self.deadline, StopReason.DEADLINE)

    def visit(self, depth: int) -> None:
        self.check()
        self.nodes += 1
        self.depth = max(self.depth, depth)
        admit(self.nodes <= self.limits.nodes, StopReason.NODES)
        admit(depth <= self.limits.depth, StopReason.DEPTH)
