"""Additive static discovery. Collection eligibility is always unverified."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from rootcause.application import python_analysis as py
from rootcause.application.contracts import CorrelationError
from rootcause.application.python_analysis.limits import Interrupted, extent
from rootcause.domain import test_structure as d
from rootcause.domain.identifiers import require_type
from rootcause.domain.python_structure import PythonSymbol, SymbolId

from .discovery import conventional, eligible, marked
from .limits import DiscoveryLimits, Retained


class Policy(Enum):
    V1 = "static-test-discovery-v1"


@dataclass(frozen=True, slots=True)
class DiscoveryRequest:
    python: py.PythonAnalysisRequest
    limits: DiscoveryLimits = DiscoveryLimits()
    policy: Policy = Policy.V1

    def __post_init__(self) -> None:
        require_type(self.python, py.PythonAnalysisRequest, "python")
        require_type(self.limits, DiscoveryLimits, "limits")
        require_type(self.policy, Policy, "policy")


@dataclass(frozen=True, slots=True)
class Discovered:
    request: DiscoveryRequest
    analysis: py.AnalysisComplete
    assertions: tuple[d.Assertion, ...]
    contexts: tuple[d.ReferenceContext, ...]
    uses: tuple[d.Use, ...]
    bindings: tuple[d.Binding, ...]
    uncertain: tuple[SymbolId, ...]

    @property
    def conventional_file(self) -> bool:
        return conventional(self.analysis.observation.source.path)

    @property
    def tests(self) -> tuple[PythonSymbol, ...]:
        if not self.conventional_file:
            return ()
        symbols = self.analysis.observation.symbols
        return tuple(
            s
            for s in symbols
            if eligible(s, symbols[s.parent_id.ordinal - 1] if s.parent_id else None)
        )

    def __post_init__(self) -> None:
        require_type(self.request, DiscoveryRequest, "request")
        require_type(self.analysis, py.AnalysisComplete, "analysis")
        py.validate_analysis(self.request.python, self.analysis)
        try:
            self._validate()
        except Interrupted as error:
            raise ValueError("discovery ceilings exceeded") from error

    def _validate(self) -> None:
        limits = self.request.limits
        cost = Retained(limits)
        tree = self.analysis.observation
        tests = {s.identity: s for s in self.tests}
        if type(self.uncertain) is not tuple or len(self.uncertain) > len(tests):
            raise ValueError("invalid collection uncertainty")
        uncertain = set(self.uncertain)
        if self.uncertain != tuple(key for key in tests if key in uncertain):
            raise ValueError("invalid collection uncertainty")
        for i in range(len(tests)):
            cost.record(i, limits.tests)
        if any(
            type(items) is not tuple
            for items in (self.assertions, self.contexts, self.uses, self.bindings)
        ):
            raise TypeError("immutable observations required")
        assertions: dict[tuple[SymbolId, int], d.Assertion] = {}
        last = 0
        for i, item in enumerate(self.assertions):
            cost.record(i, limits.assertions)
            require_type(item, d.Assertion, "assertion")
            span = item.reference.lines
            if (
                item.test not in tests
                or not d.contains(tests[item.test].reference, item.reference)
                or span is None
                or span.start < max(last, item.test.line)
                or (item.test, item.ordinal) in assertions
                or (
                    item.ordinal > 1 and (item.test, item.ordinal - 1) not in assertions
                )
            ):
                raise ValueError("invalid assertion ownership or order")
            last = span.start
            assertions[item.test, item.ordinal] = item
            for operand in item.operands:
                if operand is not None:
                    cost.literal(operand)
        refs = iter(ref for ref in tree.references if ref.owner in tests)
        last = 0
        if len(self.contexts) != len(self.uses):
            raise ValueError("missing or extra context")
        for i, (context, use) in enumerate(zip(self.contexts, self.uses, strict=True)):
            cost.reference(i)
            require_type(context, d.ReferenceContext, "context")
            require_type(use, d.Use, "use")
            # Consume exactly one applicable V1 occurrence, in canonical
            # order, except for dynamic receivers which have no V1 identity.
            occurrence = next(refs, None) if context.ordinal is not None else None
            if context.use(occurrence) != use:
                raise ValueError("use disagrees with observed reference context")
            span = use.reference.lines
            if (
                use.test not in tests
                or not d.contains(tests[use.test].reference, use.reference)
                or span is None
                or span.start < last
            ):
                raise ValueError("invalid reference ownership or order")
            if span.start < use.test.line and use.context not in (
                d.Context.HEADER,
                d.Context.DYNAMIC,
            ):
                raise ValueError("decorator cannot be a body reference")
            last = span.start
            if use.assertion is not None:
                assertion = assertions.get((use.test, use.assertion))
                if assertion is None or not d.contains(
                    assertion.reference, use.reference
                ):
                    raise ValueError("unrelated assertion")
        if next(refs, None) is not None:
            raise ValueError("missing reference")
        lines = extent(self.request.python.source.data, self.request.python.limits)
        imports = iter(
            imp for imp in tree.imports if imp.owner is None or imp.owner in tests
        )
        declarations = iter(
            s for s in tree.symbols if s.parent_id is None or s.parent_id in tests
        )
        for i, binding in enumerate(self.bindings):
            cost.record(i, limits.bindings)
            require_type(binding, d.Binding, "binding")
            cost.binding(binding)
            if binding.reference.lines is None or binding.reference.lines.end > lines:
                raise ValueError("binding outside source")
            owner = binding.owner
            if owner is not None and owner not in tests:
                raise ValueError("unrelated owner")
            if not d.contains(
                tests[owner].reference if owner else tree.source, binding.reference
            ):
                raise ValueError("unrelated binding")
            if binding.imported and binding.imported != next(imports, None):
                raise ValueError("missing or unrelated import")
            if binding.declaration:
                symbol = next(declarations, None)
                if (
                    symbol is None
                    or binding.declaration != symbol.identity
                    or binding.name != symbol.name
                    or binding.owner != symbol.parent_id
                    or binding.reference != symbol.reference
                ):
                    raise ValueError("unrelated declaration")
        if next(imports, None) or next(declarations, None):
            raise ValueError("missing binding")
        if not marked(tests.values(), self.bindings) <= uncertain:
            raise ValueError("missing explicit collection uncertainty")


@dataclass(frozen=True, slots=True)
class DiscoveryStopped:
    request: DiscoveryRequest
    outcome: py.AnalysisUnavailable | py.AnalysisIncomplete | py.AnalysisFailure

    def __post_init__(self) -> None:
        require_type(self.request, DiscoveryRequest, "request")
        if not isinstance(
            self.outcome,
            py.AnalysisUnavailable | py.AnalysisIncomplete | py.AnalysisFailure,
        ):
            raise TypeError("unsuccessful analysis required")
        py.validate_analysis(self.request.python, self.outcome)


type DiscoveryResult = Discovered | DiscoveryStopped


def validate_discovery(request: DiscoveryRequest, result: DiscoveryResult) -> None:
    require_type(request, DiscoveryRequest, "request")
    if (
        not isinstance(result, Discovered | DiscoveryStopped)
        or result.request != request
    ):
        raise CorrelationError("unexpected discovery response")


class PythonTestAnalyzer(Protocol):
    def analyze_tests(
        self, request: DiscoveryRequest, *, cancelled: Callable[[], bool] = ...
    ) -> DiscoveryResult: ...
