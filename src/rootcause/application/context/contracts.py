"""Reference-only selection views. All ordinals into retained inputs are one-based."""

from dataclasses import dataclass
from enum import Enum

from rootcause.application import comparison as comp
from rootcause.application import test_discovery as td
from rootcause.application.repository import InventorySource
from rootcause.domain import repository as r
from rootcause.domain.identifiers import require_type
from rootcause.domain.python_structure import SymbolId
from rootcause.domain.test_structure import Basis, Disposition

from .limits import ContextLimits


class ContextPolicy(Enum):
    V1 = "pinned-context-v1"


@dataclass(frozen=True, slots=True)
class TestTarget:
    source: r.RepositorySourceRef
    qualified_name: str
    identity: SymbolId | None = None

    def __post_init__(self) -> None:
        require_type(self.source, r.RepositorySourceRef, "source")
        if (
            self.source.lines
            or type(self.qualified_name) is not str
            or not all(p.isidentifier() for p in self.qualified_name.split("."))
        ):
            raise ValueError("invalid static test target")
        if self.identity is not None:
            require_type(self.identity, SymbolId, "identity")
            if self.identity.source != self.source:
                raise ValueError("foreign target")


@dataclass(frozen=True, slots=True, repr=False)
class ContextRequest:
    pair: r.RevisionPair
    target: TestTarget
    comparison: tuple[comp.ComparisonRequest, comp.ComparisonResult] | None = None
    discovery: tuple[td.DiscoveryRequest, td.DiscoveryResult] | None = None
    matching: tuple[td.MatchingRequest, td.MatchingResult] | None = None
    attestations: tuple[InventorySource, ...] = ()
    limits: ContextLimits = ContextLimits()
    policy: ContextPolicy = ContextPolicy.V1

    def __post_init__(self) -> None:
        require_type(self.pair, r.RevisionPair, "pair")
        require_type(self.target, TestTarget, "target")
        require_type(self.limits, ContextLimits, "limits")
        require_type(self.policy, ContextPolicy, "policy")
        if self.target.source.revision != self.pair.head:
            raise ValueError("target must belong to head")
        for stage in (self.comparison, self.discovery, self.matching):
            if stage is not None and (type(stage) is not tuple or len(stage) != 2):
                raise TypeError("expected immutable request and response")
        if type(self.attestations) is not tuple:
            raise TypeError("expected immutable attestations")


class TargetStatus(Enum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"
    EXCLUDED = "excluded"
    UNAVAILABLE = "unavailable"
    NOT_SUPPLIED = "not_supplied"


@dataclass(frozen=True, slots=True)
class TargetResolution:
    status: TargetStatus
    declarations: tuple[int, ...]
    uncertain: tuple[int, ...]


class Reason(Enum):
    TARGET = "target_declaration"
    ASSERTION = "target_assertion"
    CONDITION = "assertion_candidate"
    BODY = "body_candidate"
    OVERLAP = "changed_range_overlap"
    CHANGE = "changed_file"
    TARGET_FILE = "target_file"
    CANDIDATE_FILE = "candidate_file"


class LineRelevance(Enum):
    OVERLAP = "overlap"
    DISJOINT = "disjoint"
    UNAVAILABLE = "unavailable"
    UNASSESSED = "unassessed"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class SelectionReason:
    kind: Reason
    assessment: int | None = None
    change: int | None = None
    edit: int | None = None

    def __post_init__(self) -> None:
        require_type(self.kind, Reason, "reason")
        for i in (self.assessment, self.change, self.edit):
            if i is not None and (type(i) is not int or i < 1):
                raise ValueError("invalid provenance index")


@dataclass(frozen=True, slots=True)
class ContextItem:
    tier: int
    reference: r.RepositorySourceRef
    symbol: SymbolId | None
    assertion: int | None
    reasons: tuple[SelectionReason, ...]
    relevance: LineRelevance

    def __post_init__(self) -> None:
        if (
            type(self.tier) is not int
            or not 1 <= self.tier <= 6
            or (
                self.assertion is not None
                and (type(self.assertion) is not int or self.assertion < 1)
            )
        ):
            raise ValueError("invalid context position")
        require_type(self.reference, r.RepositorySourceRef, "reference")
        require_type(self.relevance, LineRelevance, "relevance")
        if self.symbol is not None:
            require_type(self.symbol, SymbolId, "symbol")
        if type(self.reasons) is not tuple or not self.reasons:
            raise ValueError("missing selection reasons")
        for reason in self.reasons:
            require_type(reason, SelectionReason, "reason")


class Admission(Enum):
    INCLUDED = "included"
    BUDGET = "budget"
    DEPENDENCY = "target_omitted"
    NO_CANDIDATES = "no_candidates"


@dataclass(frozen=True, slots=True)
class RelationshipCoverage:
    assessment: int
    disposition: Disposition
    basis: Basis
    candidates: int
    admission: Admission


class Availability(Enum):
    COMPLETE = "complete"
    NOT_SUPPLIED = "not_supplied"
    UNAVAILABLE = "unavailable"
    INCOMPLETE = "incomplete"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ContextCoverage:
    comparison: Availability
    discovery: Availability
    matching: Availability
    unavailable: tuple[int, ...] = ()
    excluded: tuple[int, ...] = ()
    unattested: tuple[int, ...] = ()
    relationships: tuple[RelationshipCoverage, ...] = ()
    excluded_symbols: int = 0


@dataclass(frozen=True, slots=True)
class SelectionOmissions:
    target: bool = False
    assertions: int = 0
    symbols: int = 0
    changes: int = 0


@dataclass(frozen=True, slots=True)
class Selection:
    target: TargetResolution
    items: tuple[ContextItem, ...]
    coverage: ContextCoverage
    omissions: SelectionOmissions
    text_bytes: int
