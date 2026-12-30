"""Bounded syntactic matching within an explicitly supplied, pinned scope."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from time import monotonic

from rootcause.application import python_analysis as py
from rootcause.application.contracts import CorrelationError
from rootcause.application.python_analysis.limits import Interrupted, admit
from rootcause.domain import test_structure as d
from rootcause.domain.identifiers import require_type
from rootcause.domain.python_structure import (
    ImportKind,
    PythonImport,
    PythonSymbol,
    SymbolId,
    SymbolKind,
)
from rootcause.domain.repository import RepositoryPath

from .contracts import Discovered
from .limits import MatchingLimits


class MatchingPolicy(Enum):
    V1 = "supplied-python-scope-v1"


def _module(path: RepositoryPath, roots: tuple[RepositoryPath, ...]) -> str | None:
    name = path.value
    if roots:
        root = next((r.value for r in roots if name.startswith(r.value + "/")), None)
        if root is None:
            return None
        name = name[len(root) + 1 :]
    if not name.endswith(".py"):
        return None
    parts = name[:-3].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts and all(x.isidentifier() for x in parts) else None


@dataclass(frozen=True, slots=True)
class MatchingRequest:
    discovery: Discovered
    implementations: tuple[py.PythonAnalysisResult, ...] = ()
    roots: tuple[RepositoryPath, ...] = ()
    package: str | None = None
    limits: MatchingLimits = MatchingLimits()
    policy: MatchingPolicy = MatchingPolicy.V1

    def __post_init__(self) -> None:
        require_type(self.discovery, Discovered, "discovery")
        require_type(self.limits, MatchingLimits, "limits")
        require_type(self.policy, MatchingPolicy, "policy")
        if type(self.implementations) is not tuple or type(self.roots) is not tuple:
            raise TypeError("immutable scope required")
        if len(self.roots) > self.limits.files:
            raise ValueError("too many import roots")
        for root in self.roots:
            require_type(root, RepositoryPath, "root")
        roots = tuple(sorted(self.roots, key=lambda r: r.value + "/"))
        for left, right in zip(roots, roots[1:], strict=False):
            if (right.value + "/").startswith(left.value + "/"):
                raise ValueError("overlapping roots")
        object.__setattr__(self, "roots", roots)
        source = self.discovery.analysis.observation.source
        if self.package is not None:
            module = _module(source.path, roots)
            if (
                type(self.package) is not str
                or not self.package
                or not module
                or module.rpartition(".")[0] != self.package
            ):
                raise ValueError("package does not match source layout")
        # Oversized scopes are rejected at admission before indexing or sorting.
        if len(self.implementations) >= self.limits.files:
            return
        paths = {source.path}
        for result in self.implementations:
            if not isinstance(
                result,
                py.AnalysisComplete
                | py.AnalysisIncomplete
                | py.AnalysisUnavailable
                | py.AnalysisFailure,
            ):
                raise TypeError("invalid analysis")
            ref = result.request.source.reference
            if ref.revision != source.revision or ref.path in paths:
                raise ValueError("incompatible source scope")
            paths.add(ref.path)
        object.__setattr__(
            self,
            "implementations",
            tuple(
                sorted(
                    self.implementations,
                    key=lambda x: x.request.source.reference.path.value,
                )
            ),
        )


def _eligible(item: PythonSymbol, symbols: tuple[PythonSymbol, ...]) -> bool:
    return item.parent_id is None or (
        item.kind is SymbolKind.METHOD
        and symbols[item.parent_id.ordinal - 1].parent_id is None
    )


class _Matcher:
    def __init__(
        self,
        request: MatchingRequest,
        cancelled: Callable[[], bool],
        clock: Callable[[], float],
    ):
        self.request = request
        self.limits = request.limits
        self.clock = clock
        self.deadline = clock() + self.limits.seconds
        self.cancelled = cancelled
        self.links = self.work = 0
        self.modules: dict[str, int] = defaultdict(int)
        self.missing: set[str] = set()
        self.index: dict[tuple[str, str], list[PythonSymbol]] = defaultdict(list)
        self.bindings: dict[tuple[SymbolId | None, str], list[d.Binding]] = defaultdict(
            list
        )

    def charge(self, count: int = 1) -> None:
        admit(not self.cancelled(), py.StopReason.CANCELLED)
        admit(self.clock() < self.deadline, py.StopReason.DEADLINE)
        self.work += count
        admit(self.work <= self.limits.work)

    def run(self) -> tuple[d.Assessment, ...]:
        req = self.request
        lim = self.limits
        self.charge()
        admit(len(req.implementations) < lim.files)
        discovery = req.discovery
        test_ids = {s.identity for s in discovery.tests}
        total = symbols = refs = 0
        bindings = len(discovery.bindings)
        admit(bindings <= lim.bindings and len(discovery.uses) <= lim.references)
        for result in (discovery.analysis, *req.implementations):
            self.charge(len(req.roots) + 1)
            source = result.request.source
            total += len(source.data)
            admit(total <= lim.source, py.StopReason.SOURCE)
            module = _module(source.reference.path, req.roots)
            if module:
                self.modules[module] += 1
            if not isinstance(result, py.AnalysisComplete):
                if module:
                    self.missing.add(module)
                continue
            tree = result.observation
            symbols += len(tree.symbols)
            refs += len(tree.references)
            bindings += len(tree.imports)
            admit(
                symbols <= lim.symbols
                and refs <= lim.references
                and bindings <= lim.bindings
            )
            for item in tree.symbols:
                self.charge()
                if item.identity not in test_ids and _eligible(item, tree.symbols):
                    if result is discovery.analysis:
                        self.index["", item.qualified_name].append(item)
                    if module:
                        self.index[module, item.qualified_name].append(item)
        for binding in discovery.bindings:
            self.charge()
            self.bindings[binding.owner, binding.name.partition(".")[0]].append(binding)
        results = tuple(self.assess(use) for use in discovery.uses)
        self.charge()
        return results

    def imported(self, imp: PythonImport, name: str) -> tuple[str, str] | None:
        if imp.kind is ImportKind.DIRECT:
            prefix = imp.alias or imp.name
            if not name.startswith(prefix + "."):
                return None
            return imp.name, name[len(prefix) + 1 :]
        module = imp.module or ""
        if imp.level:
            package = self.request.package
            if not package or imp.level > len(package.split(".")):
                return None
            base = package.split(".")[: len(package.split(".")) - imp.level + 1]
            module = ".".join(base + ([module] if module else []))
        return module, imp.name + name[len(imp.alias or imp.name) :]

    def assess(self, use: d.Use) -> d.Assessment:
        self.charge()
        status = d.Disposition
        basis = d.Basis
        if (
            use.context not in (d.Context.BODY, d.Context.CONDITION)
            or use.occurrence is None
        ):
            return d.Assessment(use, status.UNSUPPORTED, basis.CONTEXT, (), ())
        name = use.occurrence.name
        root = name.split(".")[0]
        evidence: list[d.Binding] = []
        for scope in (use.test, None):
            for binding_name in (root, "*"):
                items = self.bindings.get((scope, binding_name), [])
                self.charge(len(items))
                # Preserve exact paths and mutations of a receiver prefix.
                # Writing lib.foo must not taint lib.foobar or lib itself.
                for binding in items:
                    if (
                        "." not in binding.name
                        or name == binding.name
                        or name.startswith(binding.name + ".")
                    ):
                        evidence.append(binding)
        facts = tuple(evidence)
        if not facts:
            return d.Assessment(use, status.UNRESOLVED, basis.NO_BINDING, (), ())
        if any("." in x.name for x in facts):
            return d.Assessment(use, status.UNRESOLVED, basis.MUTATION, facts, ())
        if any(x.name == "*" for x in facts):
            return d.Assessment(use, status.UNSUPPORTED, basis.WILDCARD, facts, ())
        if any(
            x.imported is None and (x.declaration is None or x.owner is not None)
            for x in facts
        ):
            return d.Assessment(use, status.UNRESOLVED, basis.SHADOW, facts, ())
        candidates: dict[SymbolId, PythonSymbol] = {}
        ambiguous = len(facts) > 1
        reason = basis.SAME_MODULE
        unavailable = False
        keys: set[tuple[str, str]] = set()
        for fact in facts:
            self.charge()
            if fact.conditional or (
                fact.owner
                and fact.reference.lines
                and use.reference.lines
                and fact.reference.lines.end >= use.reference.lines.start
            ):
                return d.Assessment(
                    use, status.UNSUPPORTED, basis.CONDITIONAL, facts, ()
                )
            if fact.imported is None:
                keys.add(("", name))
                continue
            imp = fact.imported
            reason = basis.IMPORT
            target = self.imported(imp, name)
            if target is None:
                return d.Assessment(
                    use,
                    status.UNSUPPORTED,
                    basis.PACKAGE if imp.level else basis.RECEIVER,
                    facts,
                    (),
                )
            module, suffix = target
            keys.add(target)
            if imp.kind is ImportKind.FROM:
                child = module + "." + imp.name
                if child in self.modules:
                    if suffix.startswith(imp.name + "."):
                        keys.add((child, suffix[len(imp.name) + 1 :]))
                    if module in self.modules:
                        ambiguous = True
                    unavailable |= child in self.missing
        for key in sorted(keys):
            self.charge()
            module, suffix = key
            ambiguous |= self.modules.get(module, 0) > 1
            unavailable |= module in self.missing
            if "." in suffix:
                parents = self.index.get((module, suffix.split(".")[0]), [])
                ambiguous |= len(parents) > 1
            for item in self.index.get(key, []):
                self.charge()
                if item.identity in candidates:
                    continue
                admit(
                    len(candidates) < self.limits.candidates
                    and self.links < self.limits.links
                )
                self.links += 1
                candidates[item.identity] = item
        ordered = tuple(
            sorted(
                candidates.values(),
                key=lambda x: (x.identity.source.path.value, x.identity.ordinal),
            )
        )
        if ambiguous or len(ordered) > 1:
            return d.Assessment(use, status.AMBIGUOUS, basis.MULTIPLE, facts, ordered)
        if unavailable:
            return d.Assessment(use, status.UNRESOLVED, basis.UNAVAILABLE, facts, ())
        if not ordered:
            return d.Assessment(use, status.UNRESOLVED, basis.MISSING, facts, ())
        return d.Assessment(use, status.UNIQUE, reason, facts, ordered)


@dataclass(frozen=True, slots=True, init=False)
class Matched:
    """Recompute on construction and replacement, including competing evidence."""

    request: MatchingRequest
    assessments: tuple[d.Assessment, ...]

    def __init__(
        self,
        request: MatchingRequest,
        assessments: tuple[d.Assessment, ...] | None = None,
        *,
        cancelled: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = monotonic,
    ):
        require_type(request, MatchingRequest, "request")
        matcher = _Matcher(request, cancelled, clock)
        canonical = matcher.run()
        if assessments is not None and (
            type(assessments) is not tuple or canonical != assessments
        ):
            raise ValueError("inconsistent supplied-scope assessments")
        object.__setattr__(self, "request", request)
        object.__setattr__(self, "assessments", canonical)
        matcher.charge(0)

    @property
    def excluded(self) -> tuple[RepositoryPath, ...]:
        """Supplied implementation paths outside the selected module layout."""
        return tuple(
            item.request.source.reference.path
            for item in self.request.implementations
            if _module(item.request.source.reference.path, self.request.roots) is None
        )

    @property
    def unavailable(
        self,
    ) -> tuple[
        py.AnalysisUnavailable | py.AnalysisIncomplete | py.AnalysisFailure, ...
    ]:
        return tuple(
            x
            for x in self.request.implementations
            if not isinstance(x, py.AnalysisComplete)
        )


@dataclass(frozen=True, slots=True)
class MatchingStopped:
    request: MatchingRequest
    reason: py.StopReason | py.FailureReason

    def __post_init__(self) -> None:
        require_type(self.request, MatchingRequest, "request")
        if not isinstance(self.reason, py.StopReason | py.FailureReason):
            raise TypeError("invalid stop reason")


type MatchingResult = Matched | MatchingStopped


def match(
    request: MatchingRequest,
    *,
    cancelled: Callable[[], bool] = lambda: False,
    clock: Callable[[], float] = monotonic,
) -> MatchingResult:
    require_type(request, MatchingRequest, "request")
    try:
        return Matched(request, cancelled=cancelled, clock=clock)
    except Interrupted as error:
        return MatchingStopped(request, error.reason)
    except (MemoryError, RecursionError):
        return MatchingStopped(request, py.StopReason.RESOURCE)
    except Exception:
        return MatchingStopped(request, py.FailureReason.UNEXPECTED)


def validate_match(request: MatchingRequest, result: MatchingResult) -> None:
    require_type(request, MatchingRequest, "request")
    if not isinstance(result, Matched | MatchingStopped) or request != result.request:
        raise CorrelationError("unexpected match response")
