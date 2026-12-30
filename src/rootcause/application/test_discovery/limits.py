"""Separate ceilings for enrichment and supplied-scope matching."""

from dataclasses import dataclass, fields

from rootcause.application.python_analysis.limits import admit
from rootcause.domain import test_structure as d


@dataclass(frozen=True, slots=True)
class _Limits:
    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            assert isinstance(f.default, int)
            if (
                type(value) is not int
                and not (f.name == "seconds" and type(value) is float)
            ) or not 0 < value <= 4 * f.default:
                raise ValueError("invalid ceiling")


@dataclass(frozen=True, slots=True)
class DiscoveryLimits(_Limits):
    tests: int = 1000
    assertions: int = 5000
    bindings: int = 10000
    uses: int = 20000
    records: int = 25000
    literal: int = 4096
    literals: int = 256 << 10
    text: int = 512 << 10


@dataclass(frozen=True, slots=True)
class MatchingLimits(_Limits):
    files: int = 256
    source: int = 16 << 20
    symbols: int = 25000
    bindings: int = 25000
    references: int = 20000
    links: int = 25000
    candidates: int = 64
    work: int = 250000
    seconds: float = 5


class Retained:
    def __init__(self, limits: DiscoveryLimits):
        self.limits = limits
        self.records = self.text = self.literals = 0

    def record(self, index: int, limit: int) -> None:
        self.records += 1
        admit(index < limit and self.records <= self.limits.records)

    def reference(self, index: int) -> None:
        # One context and its derived use share a per-use cap but each
        # consumes a separate slot in the combined record allowance.
        self.record(index, self.limits.uses)
        self.record(index, self.limits.uses)

    def binding(self, item: d.Binding) -> None:
        self.text += len(item.name.encode())
        admit(self.text <= self.limits.text)

    def literal(self, item: d.Literal) -> None:
        size = item.size()
        self.literals += size
        admit(size <= self.limits.literal and self.literals <= self.limits.literals)
