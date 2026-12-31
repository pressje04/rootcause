"""Trusted configuration and cooperative selection accounting."""

from collections.abc import Callable
from dataclasses import dataclass, fields
from enum import Enum


@dataclass(frozen=True, slots=True)
class ContextLimits:
    files: int = 256
    source: int = 16 << 20
    changes: int = 1000
    edits: int = 10000
    records: int = 100000
    links: int = 25000
    work: int = 250000
    items: int = 100
    reasons: int = 500
    text_bytes: int = 64 << 10
    seconds: float = 5

    def __post_init__(self) -> None:
        for f in fields(self):
            n = getattr(self, f.name)
            assert isinstance(f.default, int)
            if (
                type(n) is not int and not (f.name == "seconds" and type(n) is float)
            ) or not 0 < n <= 4 * f.default:
                raise ValueError("invalid context limit")


class StopReason(Enum):
    CANCELLED = "cancelled"
    DEADLINE = "deadline"
    RESOURCE = "resource"
    UNEXPECTED = "unexpected"


class Interrupted(Exception):
    def __init__(self, reason: StopReason):
        self.reason = reason
        super().__init__(reason.value)


def admit(ok: bool) -> None:
    if not ok:
        raise Interrupted(StopReason.RESOURCE)


class Budget:
    def __init__(
        self,
        limits: ContextLimits,
        cancelled: Callable[[], bool],
        clock: Callable[[], float],
    ):
        self.limits = limits
        self.cancelled = cancelled
        self.clock = clock
        try:
            self.deadline = clock() + limits.seconds
        except Exception:
            raise Interrupted(StopReason.UNEXPECTED) from None
        self.work = limits.work
        self.records = limits.records
        self.source = limits.source
        self.links = limits.links

    def charge(self, n: int = 1) -> None:
        try:
            if self.cancelled():
                raise Interrupted(StopReason.CANCELLED)
            if self.clock() >= self.deadline:
                raise Interrupted(StopReason.DEADLINE)
        except Interrupted:
            raise
        except Exception:
            raise Interrupted(StopReason.UNEXPECTED) from None
        self.work -= n
        admit(self.work >= 0)

    def record(self, n: int) -> None:
        self.charge(n)
        self.records -= n
        admit(self.records >= 0)

    def retain(self, data: bytes) -> None:
        self.source -= len(data)
        admit(self.source >= 0)
        self.charge(1 + len(data) // 1024)
