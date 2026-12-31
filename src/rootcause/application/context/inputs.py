"""Validate correlated inputs before combining independently produced observations."""

from rootcause.application import comparison as comp
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.application.repository import InventorySource
from rootcause.domain import repository as r
from rootcause.domain.identifiers import require_type

from . import contracts as c
from .limits import Budget, admit


def measure_analysis(result: py.PythonAnalysisResult, b: Budget) -> None:
    src = result.request.source
    b.retain(src.data)
    b.charge(1 + len(src.reference.path.value) // 256)
    if isinstance(result, py.AnalysisComplete):
        tree = result.observation
        b.record(len(tree.symbols) + len(tree.imports) + len(tree.references))


def measure(req: c.ContextRequest, b: Budget) -> None:
    """Admit logical scope once, independently of Python object sharing."""
    b.charge(
        1
        + len(req.target.qualified_name) // 256
        + len(req.pair.head.repository_id.value) // 256
    )
    admit(len(req.attestations) <= b.limits.files)
    b.record(len(req.attestations))
    for proof in req.attestations:
        require_type(proof, InventorySource, "attestation")
        b.retain(proof.source.data)
        b.charge(
            1
            + (len(proof.content_id.value) + len(proof.source.reference.path.value))
            // 256
        )
    if req.comparison:
        original, comparison = req.comparison
        comp.validate_comparison(original, comparison)
        if original.pair != req.pair:
            raise CorrelationError("unexpected ordered endpoints")
        if isinstance(comparison, comp.ComparisonComplete):
            changes = comparison.observation.changes
            admit(len(changes) <= b.limits.changes)
            b.record(len(changes))
            edits = 0
            for change in changes:
                edits += len(change.line_changes)
                admit(edits <= b.limits.edits)
                b.record(len(change.line_changes))
                for side in (change.old, change.new):
                    if side:
                        b.charge(
                            1
                            + (
                                len(side.reference.path.value)
                                + len(side.content_id.value)
                            )
                            // 256
                        )
    if req.discovery:
        disc, result = req.discovery
        td.validate_discovery(disc, result)
        measure_analysis(
            result.analysis if isinstance(result, td.Discovered) else result.outcome, b
        )
        if isinstance(result, td.Discovered):
            b.record(
                len(result.assertions)
                + len(result.contexts)
                + len(result.uses)
                + len(result.bindings)
                + len(result.uncertain)
            )
            for assertion in result.assertions:
                b.record(len(assertion.operators) + len(assertion.operands))
    if req.matching:
        scope, matched = req.matching
        require_type(scope, td.MatchingRequest, "scope")
        admit(len(scope.implementations) < b.limits.files)
        b.record(len(scope.implementations) + len(scope.roots))
        for root in scope.roots:
            b.charge(1 + len(root.value) // 256)
        for analysis in scope.implementations:
            if not isinstance(
                analysis,
                py.AnalysisComplete
                | py.AnalysisIncomplete
                | py.AnalysisUnavailable
                | py.AnalysisFailure,
            ):
                raise TypeError("invalid implementation")
            measure_analysis(analysis, b)
        if isinstance(matched, td.Matched):
            b.record(len(matched.assessments))
            for assessment in matched.assessments:
                n = len(assessment.candidates)
                b.links -= n
                admit(b.links >= 0)
                b.record(n + len(assessment.evidence))


def availability(x: object) -> c.Availability:
    a = c.Availability
    if x is None:
        return a.NOT_SUPPLIED
    if isinstance(x, td.DiscoveryStopped):
        return availability(x.outcome)
    if isinstance(x, td.MatchingStopped):
        return a.INCOMPLETE if isinstance(x.reason, py.StopReason) else a.FAILED
    if isinstance(x, comp.ComparisonIncomplete | py.AnalysisIncomplete):
        return a.INCOMPLETE
    if isinstance(x, comp.ComparisonUnavailable | py.AnalysisUnavailable):
        return a.UNAVAILABLE
    if isinstance(x, comp.ComparisonFailure | py.AnalysisFailure):
        return a.FAILED
    return a.COMPLETE


class Inputs:
    def __init__(self, req: c.ContextRequest, b: Budget):
        measure(req, b)
        self.discovery: td.Discovered | None = None
        self.match: td.Matched | None = None
        self.sources: dict[r.RepositorySourceRef, r.SourceContent] = {}
        self.implementations: list[py.AnalysisComplete] = []
        excluded: list[int] = []
        unavailable: list[int] = []
        if req.discovery:
            original, result = req.discovery
            if original.python.source.reference != req.target.source:
                raise CorrelationError("wrong discovery file")
            self.sources[req.target.source] = original.python.source
            if isinstance(result, td.Discovered):
                self.discovery = result
        if req.matching:
            scope, matched = req.matching
            td.validate_match(scope, matched)
            if self.discovery is None or scope.discovery != self.discovery:
                raise CorrelationError("wrong discovery scope")
            paths: set[r.RepositoryPath] = set()
            if isinstance(matched, td.Matched):
                self.match = matched
                b.charge(len(scope.implementations) * len(scope.roots))
                paths = set(matched.excluded)
            for i, analysis in enumerate(scope.implementations, 1):
                b.charge()
                src = analysis.request.source
                ref = src.reference
                if ref.revision != req.pair.head or ref in self.sources:
                    raise CorrelationError("invalid implementation ownership")
                self.sources[ref] = src
                if ref.path in paths:
                    excluded.append(i)
                if isinstance(analysis, py.AnalysisComplete):
                    self.implementations.append(analysis)
                else:
                    unavailable.append(i)
        self.coverage = c.ContextCoverage(
            availability(req.comparison[1] if req.comparison else None),
            availability(req.discovery[1] if req.discovery else None),
            availability(req.matching[1] if req.matching else None),
            tuple(unavailable),
            tuple(excluded),
        )
