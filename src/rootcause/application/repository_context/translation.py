"""Project only pinned references, typed syntax and bounded coverage into M1."""

from collections.abc import Callable
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum

from rootcause.application import comparison as comp
from rootcause.application import context as c
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.domain import repository as r
from rootcause.domain import test_structure as syntax
from rootcause.domain.comparison import ChangeKind, ContentKind, LineChange
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import ExperimentKind
from rootcause.domain.identifiers import EvidenceId, require_type
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.python_structure import SymbolId
from rootcause.domain.records import InvestigationRecords

from .contracts import (
    PREFIX,
    RepositoryContextRequest,
    RepositoryContextResponse,
    target_id,
)


class CollectionStop(Enum):
    PROJECTION_LIMIT = "projection_limit"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DEADLINE = "deadline"


@dataclass(frozen=True, slots=True)
class Declaration:
    identity: SymbolId
    reference: r.RepositorySourceRef


@dataclass(frozen=True, slots=True)
class Assertion:
    test: SymbolId
    ordinal: int
    reference: r.RepositorySourceRef
    operators: tuple[syntax.Operator, ...]
    equality_operand: int | None


@dataclass(frozen=True, slots=True)
class Relationship:
    coverage: c.RelationshipCoverage
    test: SymbolId
    reference: r.RepositorySourceRef
    context: syntax.Context
    assertion: int | None
    assertion_reference: r.RepositorySourceRef | None
    occurrence: int | None
    bindings: tuple[r.RepositorySourceRef, ...]
    candidates: tuple[Declaration, ...]


@dataclass(frozen=True, slots=True)
class Change:
    index: int
    kind: ChangeKind
    content: ContentKind
    old: r.RepositorySourceRef | None
    new: r.RepositorySourceRef | None
    edits: tuple[LineChange, ...]


@dataclass(frozen=True, slots=True)
class Implementation:
    source: r.RepositorySourceRef
    reason: Enum | None


class ProjectionLimit(Exception):
    """No partial projection may escape."""


class _Projection:
    def __init__(self, limits: c.ContextLimits, check: Callable[[], None]):
        self.check = check
        self.records = limits.records
        self.text = limits.text_bytes
        self.work = limits.work

    def account(self, value: object) -> None:
        """Count the reference-only output tree, including repeated identifiers."""
        self.work -= 1
        if self.work < 0:
            raise ProjectionLimit
        if isinstance(value, tuple):
            self.records -= len(value)
            if self.records < 0:
                raise ProjectionLimit
            for child in value:
                self.check()
                self.account(child)
        elif isinstance(value, str):
            if len(value) > self.text:
                raise ProjectionLimit
            self.text -= len(value.encode())
            if self.text < 0:
                raise ProjectionLimit
        elif is_dataclass(value) and not isinstance(value, type):
            for f in fields(value):
                self.account(getattr(value, f.name))
        elif value is not None and not isinstance(value, (Enum, int)):
            raise TypeError("unexpected projection data")


_FACTS = (
    "Static test declaration",
    "Static assertion syntax",
    "Assertion candidate in supplied scope",
    "Body candidate in supplied scope",
    "Changed declaration",
    "Endpoint file change",
)


def _fact(owner: InvestigationId, index: int, item: c.ContextItem) -> Evidence:
    name = f"{PREFIX}{index:04d}"
    return Evidence(
        investigation_id=owner,
        evidence_id=EvidenceId(name),
        kind=EvidenceKind.REPOSITORY_STATIC,
        source_ref=SourceRef(owner, name),
        observation=_FACTS[item.tier - 1],
    )


@dataclass(frozen=True, slots=True, init=False)
class RepositoryContextView:
    """Only constructed from correlated results. No source-bearing back pointer."""

    investigation_id: InvestigationId
    run_ref: SyntheticRunRef
    pair: r.RevisionPair
    target: c.TestTarget
    policy: c.ContextPolicy
    stop: CollectionStop | c.StopReason | None
    selection: c.Selection | None
    evidence: tuple[Evidence, ...]
    declarations: tuple[Declaration, ...]
    assertions: tuple[Assertion, ...]
    relationships: tuple[Relationship, ...]
    changes: tuple[Change, ...]
    implementations: tuple[Implementation, ...]
    roots: tuple[r.RepositoryPath, ...]
    package: str | None
    stage_reasons: tuple[Enum | None, ...]

    def __init__(
        self,
        response: RepositoryContextResponse | RepositoryContextRequest,
        *,
        check: Callable[[], None] = lambda: None,
        interruption: CollectionStop | None = None,
    ):
        if isinstance(response, RepositoryContextRequest):
            if interruption is None:
                raise ValueError("missing collection outcome")
            req = response
        else:
            require_type(response, RepositoryContextResponse, "context response")
            req = response.request
        context = req.context
        object.__setattr__(self, "investigation_id", req.investigation_id)
        object.__setattr__(self, "run_ref", req.run_ref)
        object.__setattr__(self, "pair", context.pair)
        object.__setattr__(self, "target", context.target)
        object.__setattr__(self, "policy", context.policy)
        result = (
            response.result if isinstance(response, RepositoryContextResponse) else None
        )
        if interruption is not None:
            require_type(interruption, CollectionStop, "interruption")
        stop = interruption or (
            result.reason if isinstance(result, c.SelectionStopped) else None
        )
        object.__setattr__(self, "stop", stop)
        object.__setattr__(self, "selection", None)
        object.__setattr__(self, "package", None)
        for name in (
            "evidence",
            "declarations",
            "assertions",
            "relationships",
            "changes",
            "implementations",
            "stage_reasons",
            "roots",
        ):
            object.__setattr__(self, name, ())
        if stop is not None:
            return
        assert isinstance(result, c.SelectedContext)
        p = _Projection(context.limits, check)

        def attach(name: str, value: object) -> None:
            p.account(value)
            object.__setattr__(self, name, value)

        selection = result.selection
        attach("selection", selection)
        attach(
            "evidence",
            tuple(
                _fact(req.investigation_id, i, item)
                for i, item in enumerate(selection.items, 1)
            ),
        )
        discovery = context.discovery[1] if context.discovery else None
        match = context.matching[1] if context.matching else None
        comparison = context.comparison[1] if context.comparison else None
        attach(
            "stage_reasons",
            (
                comparison.reason
                if isinstance(
                    comparison,
                    comp.ComparisonUnavailable
                    | comp.ComparisonIncomplete
                    | comp.ComparisonFailure,
                )
                else None,
                discovery.outcome.reason
                if isinstance(discovery, td.DiscoveryStopped)
                else None,
                match.reason if isinstance(match, td.MatchingStopped) else None,
            ),
        )
        assertion_refs: dict[tuple[SymbolId, int], r.RepositorySourceRef] = {}
        if isinstance(discovery, td.Discovered):
            symbols = discovery.analysis.observation.symbols
            attach(
                "declarations",
                tuple(
                    Declaration(symbols[i - 1].identity, symbols[i - 1].reference)
                    for i in selection.target.declarations
                ),
            )
            selected = {
                (item.symbol, item.assertion)
                for item in selection.items
                if item.assertion
            }
            assertions = []
            for a in discovery.assertions:
                check()
                assertion_refs[a.test, a.ordinal] = a.reference
                if (a.test, a.ordinal) in selected:
                    assertions.append(
                        Assertion(
                            a.test,
                            a.ordinal,
                            a.reference,
                            a.operators,
                            a.equality_operand,
                        )
                    )
            attach("assertions", tuple(assertions))
        if context.matching:
            attach("roots", context.matching[0].roots)
            attach("package", context.matching[0].package)
            attach(
                "implementations",
                tuple(
                    Implementation(
                        x.request.source.reference,
                        None if isinstance(x, py.AnalysisComplete) else x.reason,
                    )
                    for x in context.matching[0].implementations
                ),
            )
        if isinstance(match, td.Matched):
            groups = []
            for coverage in selection.coverage.relationships:
                check()
                assessment = match.assessments[coverage.assessment - 1]
                use = assessment.use
                group = Relationship(
                    coverage,
                    use.test,
                    use.reference,
                    use.context,
                    use.assertion,
                    assertion_refs[use.test, use.assertion]
                    if use.assertion is not None
                    else None,
                    use.occurrence.ordinal if use.occurrence else None,
                    tuple(x.reference for x in assessment.evidence),
                    tuple(
                        Declaration(s.identity, s.reference)
                        for s in assessment.candidates
                    ),
                )
                p.account((group,))
                groups.append(group)
            object.__setattr__(self, "relationships", tuple(groups))
        if isinstance(comparison, comp.ComparisonComplete):
            needed = set(selection.coverage.unattested)
            needed.update(
                reason.change
                for item in selection.items
                for reason in item.reasons
                if reason.change
            )
            changes = []
            for i in sorted(needed):
                check()
                delta = comparison.observation.changes[i - 1]
                changes.append(
                    Change(
                        i,
                        delta.kind,
                        delta.content_kind,
                        delta.old.reference if delta.old else None,
                        delta.new.reference if delta.new else None,
                        delta.line_changes,
                    )
                )
            attach("changes", tuple(changes))
        check()


def validate_records(
    records: InvestigationRecords, view: RepositoryContextView | None
) -> None:
    imported = tuple(
        e for e in records.evidence if e.kind is EvidenceKind.REPOSITORY_STATIC
    )
    if view is None:
        if imported:
            raise CorrelationError("unattached static evidence")
        return
    require_type(view, RepositoryContextView, "repository context")
    if (
        view.investigation_id != records.investigation_id
        or len(imported) != len(view.evidence)
        or any(a is not b for a, b in zip(imported, view.evidence, strict=True))
    ):
        raise CorrelationError("inconsistent repository evidence")

    if any(
        e.kind is not EvidenceKind.REPOSITORY_STATIC
        and (
            e.evidence_id.value.startswith(PREFIX)
            or (e.source_ref and e.source_ref.reference.startswith(PREFIX))
        )
        for e in records.evidence
    ):
        raise CorrelationError("conflicting repository evidence namespace")
    target = target_id(view.target)
    head = view.pair.head.commit_id.value
    base = view.pair.base.commit_id.value
    allowed: tuple[str, ...]
    for plan in records.experiments:
        if plan.kind is ExperimentKind.LOCALIZATION:
            allowed = (head, base)
        elif plan.kind is ExperimentKind.BASELINE:
            allowed = (base,)
        else:
            allowed = (head,)
        if plan.test_target_id != target or plan.revision not in allowed:
            raise CorrelationError("experiment outside repository scope")
