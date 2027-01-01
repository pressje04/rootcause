"""Bounded acquisition before investigation-owned selection. No source in summaries."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from math import ceil
from time import monotonic
from typing import Protocol

from rootcause.domain import repository as r

from . import comparison as comp
from . import context as c
from . import python_analysis as py
from . import repository as a
from . import test_discovery as td
from .comparison.contracts import FailureReason as ComparisonFailureReason
from .comparison.contracts import StopReason as ComparisonStop
from .ports import ComparisonReader
from .repository_context import target_id

COMPARISON = comp.ComparisonLimits(
    seconds=15, files=2000, changes=100, reads=200, total_bytes=4 << 20
)
FILE_BYTES = 256 << 10
TOTAL_BYTES = 1 << 20
SECONDS = 30


class Analyzer(py.PythonSourceAnalyzer, td.PythonTestAnalyzer, Protocol): ...


@dataclass(frozen=True, slots=True)
class Scope:
    pair: r.RevisionPair
    target: c.TestTarget
    implementations: tuple[r.RepositoryPath, ...]

    @property
    def paths(self) -> tuple[r.RepositoryPath, ...]:
        return (self.target.source.path, *self.implementations)

    def __post_init__(self) -> None:
        if (
            type(self.implementations) is not tuple
            or len(self.implementations) > 8
            or self.target.source.revision != self.pair.head
            or self.target.identity is not None
            or len(self.pair.head.commit_id.value) != 40
            or len(set(self.paths)) != len(self.paths)
            or any(
                not p.value.endswith(".py") or len(p.value.encode()) > 4096
                for p in self.paths
            )
        ):
            raise ValueError("invalid scope")
        target_id(self.target)


@dataclass(frozen=True, slots=True)
class SourceStatus:
    path: r.RepositoryPath
    acquisition: str = "not_attempted"
    analysis: str = "not_attempted"
    reason: str | None = None
    size: int | None = None

    def __post_init__(self) -> None:
        if self.acquisition == "acquired":
            if type(self.size) is not int or not 0 <= self.size <= FILE_BYTES:
                raise ValueError("missing source size")
            analysis_reasons: dict[str, set[str | None]] = {
                "not_attempted": {None},
                "complete": {None},
                "incomplete": {x.value for x in py.StopReason},
                "failed": {x.value for x in py.FailureReason},
                "unavailable": {x.value for x in py.UnavailableReason},
            }
            allowed = analysis_reasons.get(self.analysis, set())
        else:
            if self.size is not None or self.analysis != "not_attempted":
                raise ValueError("analysis without acquisition")
            acquisition_reasons: dict[str, set[str | None]] = {
                "not_attempted": {None, "aggregate_limit"},
                "unavailable": {"missing"},
                "failed": {
                    None,
                    *(x.value for x in a.RepositoryFailureReason),
                    *(x.value for x in a.AvailabilityReason),
                },
            }
            allowed = acquisition_reasons.get(self.acquisition, set())
        if self.reason not in allowed:
            raise ValueError("invalid source status")


@dataclass(frozen=True, slots=True)
class Summary:
    scope: Scope
    sources: tuple[SourceStatus, ...]
    elapsed_ms: int
    comparison_attempts: int
    comparison_bytes: int
    analysis_attempts: int
    analysis_bytes: int
    comparison_failures: int

    def __post_init__(self) -> None:
        if (
            type(self.sources) is not tuple
            or any(type(x) is not SourceStatus for x in self.sources)
            or any(
                type(n) is not int
                for n in (
                    self.elapsed_ms,
                    self.comparison_attempts,
                    self.comparison_failures,
                    self.comparison_bytes,
                    self.analysis_attempts,
                    self.analysis_bytes,
                )
            )
            or tuple(s.path for s in self.sources) != self.scope.paths
            or self.analysis_bytes != sum(s.size or 0 for s in self.sources)
            or self.analysis_attempts
            != sum(s.acquisition in ("acquired", "failed") for s in self.sources)
            or not 0 <= self.analysis_bytes <= TOTAL_BYTES
            or not 0 <= self.comparison_bytes <= COMPARISON.total_bytes
            or not 0
            <= self.comparison_failures
            <= self.comparison_attempts
            <= COMPARISON.reads
            or self.elapsed_ms < 0
        ):
            raise ValueError("inconsistent preparation")

    def validate_success_duration(self) -> None:
        # Rounding up can put an on-time completion exactly at the limit.
        if self.elapsed_ms > SECONDS * 1000:
            raise ValueError("successful preparation exceeds deadline")


@dataclass(frozen=True, slots=True, repr=False)
class Prepared:
    summary: Summary
    context: c.ContextRequest

    def __post_init__(self) -> None:
        self.summary.validate_success_duration()
        scope = self.summary.scope
        if (
            (self.context.pair, self.context.target) != (scope.pair, scope.target)
            or not self.context.comparison
            or self.context.comparison[0]
            != comp.ComparisonRequest(scope.pair, COMPARISON)
        ):
            raise ValueError("inconsistent preparation")
        discovered = self.context.discovery
        matching = self.context.matching
        if bool(discovered) != (
            self.summary.sources[0].acquisition == "acquired"
        ) or bool(matching) != bool(
            discovered and isinstance(discovered[1], td.Discovered)
        ):
            raise ValueError("inconsistent analysis stages")
        if matching and {
            x.request.source.reference.path for x in matching[0].implementations
        } != {s.path for s in self.summary.sources[1:] if s.acquisition == "acquired"}:
            raise ValueError("inconsistent matching scope")


@dataclass(frozen=True, slots=True)
class Failure:
    summary: Summary
    stage: str
    reason: str

    def __post_init__(self) -> None:
        allowed = {
            "cancelled",
            "deadline",
            "registration_failed",
            *(
                r.value
                for group in (
                    a.AvailabilityReason,
                    a.RepositoryFailureReason,
                    ComparisonStop,
                    ComparisonFailureReason,
                    py.FailureReason,
                )
                for r in group
            ),
        }
        if (
            self.stage
            not in (
                "registration",
                "resolution",
                "comparison",
                "acquisition",
                "discovery",
                "analysis",
                "matching",
            )
            or self.reason not in allowed
        ):
            raise ValueError("invalid preparation failure")


class _Stop(Exception):
    def __init__(self, reason: str):
        self.reason = reason


class _Window:
    def __init__(
        self, scope: Scope, clock: Callable[[], float], cancelled: Callable[[], bool]
    ):
        self.clock = clock
        self.start = clock()
        self.cancelled = cancelled
        self.scope = scope
        self.stage = "registration"
        self.sources = [SourceStatus(p) for p in scope.paths]
        self.attempts = self.acquired = self.failed = self.reads = self.used = 0
        self.stop: str | None = None
        self.active_analysis: int | None = None

    def expired(self) -> bool:
        if self.cancelled():
            self.stop = "cancelled"
        elif self.clock() - self.start >= SECONDS and not self.stop:
            self.stop = "deadline"
        return self.stop is not None

    def check(self) -> None:
        if self.expired():
            raise _Stop(self.stop or "deadline")

    def call[T](self, operation: Callable[[], T]) -> T:
        self.check()
        try:
            return operation()
        finally:
            self.check()

    def summary(self) -> Summary:
        return Summary(
            self.scope,
            tuple(self.sources),
            ceil((self.clock() - self.start) * 1000),
            self.attempts,
            self.acquired,
            self.reads,
            self.used,
            self.failed,
        )


class _MeteredReader:
    """Observe attempts inside comparison and retain the validated head inventory."""

    def __init__(self, reader: ComparisonReader, w: _Window):
        self.reader = reader
        self.w = w
        self.inventory: r.RepositoryInventory | None = None
        self.resolve_revision = reader.resolve_revision
        self.list_files = reader.list_files
        self.read_source = reader.read_source

    def read_commit(self, revision: r.RepositoryRevision) -> a.CommitReadResult:
        return self.w.call(lambda: self.reader.read_commit(revision))

    def read_inventory(self, revision: r.RepositoryRevision) -> a.InventoryResult:
        result = self.w.call(lambda: self.reader.read_inventory(revision))
        if revision == self.w.scope.pair.head and isinstance(
            result, r.RepositoryInventory
        ):
            self.inventory = result
        return result

    def read_inventory_source(
        self,
        reference: r.RepositorySourceRef,
        expected: r.FileContentId,
        max_bytes: int,
    ) -> a.InventorySourceResult:
        w = self.w
        w.check()
        w.attempts += 1
        w.failed += 1
        try:
            result = self.reader.read_inventory_source(reference, expected, max_bytes)
            if isinstance(result, a.InventorySource):
                w.acquired += len(result.source.data)
                w.failed -= 1
            return result
        finally:
            w.check()


def _acquire(
    w: _Window,
    reader: ComparisonReader,
    index: int,
    files: dict[r.RepositoryPath, r.FileContentId],
) -> a.InventorySource | None:
    status = w.sources[index]
    identity = files.get(status.path)
    if identity is None:
        w.sources[index] = replace(status, acquisition="unavailable", reason="missing")
        return None
    allowance = min(FILE_BYTES, TOTAL_BYTES - w.used)
    if not allowance:
        w.sources[index] = replace(status, reason="aggregate_limit")
        return None
    ref = r.RepositorySourceRef(w.scope.pair.head, status.path)
    w.check()
    w.reads += 1
    w.sources[index] = replace(status, acquisition="failed")
    try:
        result = reader.read_inventory_source(ref, identity, allowance)
        a.validate_inventory_source(ref, identity, result)
        if isinstance(result, a.InventorySource):
            size = len(result.source.data)
            if size > allowance:
                raise ValueError("invalid acquisition size")
            w.used += size
            w.sources[index] = replace(status, acquisition="acquired", size=size)
            return result
        w.sources[index] = replace(
            status, acquisition="failed", reason=result.reason.value
        )
        if (
            result.resource is a.RepositoryResource.SOURCE
            and result.reason is a.AvailabilityReason.MISSING
        ):
            # As in revision comparison, this contradicts the pinned inventory.
            raise _Stop(a.RepositoryFailureReason.INVALID_RESPONSE.value)
        if (
            result.resource is not a.RepositoryResource.SOURCE
            or result.reason is a.AvailabilityReason.INACCESSIBLE
            or (
                isinstance(result, a.RepositoryFailure)
                and result.reason is not a.RepositoryFailureReason.RESOURCE_LIMIT
            )
        ):
            raise _Stop(result.reason.value)
        return None
    finally:
        w.check()


def _prepare(
    w: _Window, register: Callable[[], ComparisonReader], analyzer: Analyzer
) -> c.ContextRequest:
    scope = w.scope
    try:
        reader = w.call(register)
    except (ValueError, OSError):
        raise _Stop("registration_failed") from None
    w.stage = "resolution"
    for rev in dict.fromkeys((scope.pair.base, scope.pair.head)):
        request = a.RevisionRequest(rev.repository_id, rev.commit_id)
        resolved = w.call(partial(reader.resolve_revision, request))
        a.validate_resolution(request, resolved)
        if not isinstance(resolved, r.RepositoryRevision):
            raise _Stop(resolved.reason.value)
    w.stage = "comparison"
    meter = _MeteredReader(reader, w)
    service = comp.RevisionComparisonService(meter, cancelled=w.expired, clock=w.clock)
    comparison = comp.ComparisonRequest(scope.pair, COMPARISON)
    compared = w.call(lambda: service.compare(comparison))
    comp.validate_comparison(comparison, compared)
    if not isinstance(compared, comp.ComparisonComplete):
        raise _Stop(compared.reason.value)
    if meter.inventory is None:
        raise ValueError("missing head inventory")
    files = {f.path: f.content_id for f in meter.inventory.files}
    changed = {d.new.reference.path for d in compared.observation.changes if d.new}
    proofs = []
    implementations = []
    discovery = None
    matching = None
    for index, path in enumerate(scope.paths):
        w.stage = "acquisition"
        w.check()
        proof = _acquire(w, reader, index, files)
        if proof is None:
            continue
        analysis = py.PythonAnalysisRequest(
            proof.source, py.PythonAnalysisLimits(source=FILE_BYTES)
        )
        outcome: py.PythonAnalysisResult
        w.check()
        w.active_analysis = index
        if index == 0:
            w.stage = "discovery"
            test = td.DiscoveryRequest(analysis)
            found = w.call(partial(analyzer.analyze_tests, test, cancelled=w.expired))
            td.validate_discovery(test, found)
            discovery = (test, found)
            outcome = (
                found.analysis if isinstance(found, td.Discovered) else found.outcome
            )
        else:
            w.stage = "analysis"
            outcome = w.call(partial(analyzer.analyze, analysis, cancelled=w.expired))
            py.validate_analysis(analysis, outcome)
            implementations.append(outcome)
        w.active_analysis = None
        if path in changed and (
            index == 0 or (discovery and isinstance(discovery[1], td.Discovered))
        ):
            proofs.append(proof)
        status = w.sources[index]
        if isinstance(outcome, py.AnalysisComplete):
            w.sources[index] = replace(status, analysis="complete", reason=None)
        else:
            kind = (
                "failed"
                if isinstance(outcome, py.AnalysisFailure)
                else "incomplete"
                if isinstance(outcome, py.AnalysisIncomplete)
                else "unavailable"
            )
            w.sources[index] = replace(
                status, analysis=kind, reason=outcome.reason.value
            )
            if isinstance(outcome, py.AnalysisFailure):
                raise _Stop(outcome.reason.value)
    if discovery and isinstance(discovery[1], td.Discovered):
        w.stage = "matching"
        supplied = td.MatchingRequest(discovery[1], tuple(implementations))
        matched = w.call(lambda: td.match(supplied, cancelled=w.expired, clock=w.clock))
        td.validate_match(supplied, matched)
        if isinstance(matched, td.MatchingStopped) and isinstance(
            matched.reason, py.FailureReason
        ):
            raise _Stop(matched.reason.value)
        matching = (supplied, matched)
    return c.ContextRequest(
        scope.pair,
        scope.target,
        (comparison, compared),
        discovery,
        matching,
        tuple(proofs),
    )


def prepare(
    scope: Scope,
    register: Callable[[], ComparisonReader],
    analyzer: Analyzer,
    *,
    clock: Callable[[], float] = monotonic,
    cancelled: Callable[[], bool] = lambda: False,
) -> Prepared | Failure:
    w = _Window(scope, clock, cancelled)
    try:
        context = _prepare(w, register, analyzer)
        summary = w.summary()
        w.check()
        result = Prepared(summary, context)
        w.check()
        return result
    except _Stop as stop:
        if w.active_analysis is not None and stop.reason in ("cancelled", "deadline"):
            i = w.active_analysis
            w.sources[i] = replace(
                w.sources[i], analysis="incomplete", reason=stop.reason
            )
        return Failure(w.summary(), w.stage, stop.reason)
