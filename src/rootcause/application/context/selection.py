"""Canonical deterministic selection."""

from collections.abc import Callable
from dataclasses import dataclass, field, fields, is_dataclass, replace
from functools import partial
from time import monotonic

from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.domain.identifiers import require_type
from rootcause.domain.python_structure import PythonSymbol, SymbolId
from rootcause.domain.repository import RepositoryRevision
from rootcause.domain.test_structure import Context

from . import contracts as c
from .changes import Changes
from .inputs import Inputs
from .limits import Budget, Interrupted, StopReason


def resolve(
    req: c.ContextRequest, d: td.Discovered | None
) -> tuple[c.TargetResolution, tuple[PythonSymbol, ...]]:
    target = req.target
    symbols: tuple[PythonSymbol, ...] = ()
    uncertain: tuple[int, ...] = ()
    status = c.TargetStatus
    if d is None:
        outcome = status.UNAVAILABLE if req.discovery else status.NOT_SUPPLIED
    elif not d.conventional_file:
        outcome = status.EXCLUDED
    else:
        symbols = tuple(
            s
            for s in d.tests
            if s.qualified_name == target.qualified_name
            and (target.identity is None or target.identity == s.identity)
        )
        if (
            target.identity
            and not symbols
            and any(
                s.identity == target.identity for s in d.analysis.observation.symbols
            )
        ):
            raise CorrelationError("inconsistent target identity")
        outcome = (
            status.MISSING
            if not symbols
            else status.RESOLVED
            if len(symbols) == 1
            else status.AMBIGUOUS
        )
        marked = set(d.uncertain)
        uncertain = tuple(s.identity.ordinal for s in symbols if s.identity in marked)
    return c.TargetResolution(
        outcome, tuple(s.identity.ordinal for s in symbols), uncertain
    ), symbols


type Key = tuple[SymbolId | None, int | None, int | None]


def order(
    head: RepositoryRevision, item: c.ContextItem
) -> tuple[int, int, bool, str, int, int, int, int]:
    ref = item.reference
    lines = ref.lines
    rank = (
        0
        if item.relevance is c.LineRelevance.OVERLAP
        else 1
        if any(reason.change for reason in item.reasons)
        else 2
    )
    if item.tier == 6:
        kinds = {reason.kind for reason in item.reasons}
        rank = (
            0
            if c.Reason.TARGET_FILE in kinds
            else 1
            if c.Reason.CANDIDATE_FILE in kinds
            else 2
        )
    return (
        item.tier,
        rank,
        ref.revision != head,
        ref.path.value,
        lines.start if lines else 0,
        lines.end if lines else 0,
        item.symbol.ordinal if item.symbol else 0,
        item.assertion or 0,
    )


class Output:
    def __init__(self, b: Budget):
        self.b = b
        self.items: dict[Key, c.ContextItem] = {}
        self.reasons = 0
        self.text = 0

    def group(self, items: tuple[c.ContextItem, ...]) -> bool:
        """Commit the whole contribution or leave every existing reason intact."""
        pending = {}
        reasons = text = count = 0
        limits = self.b.limits
        for item in items:
            self.b.charge(len(item.reasons) + 1)
            key = (
                item.symbol,
                item.assertion,
                None if item.symbol else item.reasons[0].change,
            )
            previous = self.items.get(key)
            if previous:
                self.b.charge(len(previous.reasons))
                seen = set(previous.reasons)
                extra = tuple(r for r in item.reasons if r not in seen)
                reasons += len(extra)
                item = replace(previous, reasons=previous.reasons + extra)
            else:
                count += 1
                reasons += len(item.reasons)
                ref = item.reference
                if len(ref.path.value) > limits.text_bytes:
                    return False
                self.b.charge(len(ref.path.value) // 256)
                text += (
                    len(ref.path.value.encode())
                    + len(ref.revision.repository_id.value)
                    + len(ref.revision.commit_id.value)
                )
            if (
                len(self.items) + count > limits.items
                or self.reasons + reasons > limits.reasons
                or self.text + text > limits.text_bytes
            ):
                return False
            pending[key] = item
        self.items.update(pending)
        self.reasons += reasons
        self.text += text
        return True


def canonical(req: c.ContextRequest, b: Budget) -> c.Selection:
    inputs = Inputs(req, b)
    d = inputs.discovery
    target, tests = resolve(req, d)
    ids = {s.identity for s in tests}
    out = Output(b)
    changes = Changes(req, inputs, b)
    item = changes.item
    key = partial(order, req.pair.head)
    admitted = out.group(
        tuple(
            item(1, s.reference, s.identity, c.SelectionReason(c.Reason.TARGET))
            for s in tests
        )
    )
    missed = 0
    if d:
        assertions = [
            item(
                2, a.reference, a.test, c.SelectionReason(c.Reason.ASSERTION), a.ordinal
            )
            for a in d.assertions
            if a.test in ids
        ]
        for assertion in sorted(assertions, key=key):
            b.charge()
            if not admitted or not out.group((assertion,)):
                missed += 1
    relationships: dict[int, c.RelationshipCoverage] = {}
    groups = []
    if inputs.match:
        for index, a in enumerate(inputs.match.assessments, 1):
            b.charge()
            if a.use.test not in ids:
                continue
            condition = a.use.context is Context.CONDITION
            reason = c.SelectionReason(
                c.Reason.CONDITION if condition else c.Reason.BODY, index
            )
            group = tuple(
                item(3 if condition else 4, s.reference, s.identity, reason)
                for s in a.candidates
            )
            relationships[index] = c.RelationshipCoverage(
                index, a.disposition, a.reason, len(group), c.Admission.NO_CANDIDATES
            )
            if group:
                groups.append((min(map(key, group)), index, group))
    for _, index, group in sorted(groups):
        b.charge()
        state = (
            c.Admission.DEPENDENCY
            if not admitted
            else c.Admission.INCLUDED
            if out.group(group)
            else c.Admission.BUDGET
        )
        relationships[index] = replace(relationships[index], admission=state)
    candidates = {x.reference.path for x in out.items.values() if x.tier in (3, 4)}
    others = []
    excluded = 0
    for impl in inputs.implementations:
        for symbol in impl.observation.symbols:
            b.charge()
            if (symbol.identity, None, None) in out.items:
                continue
            if not changes.bound.get(symbol.reference.path):
                excluded += 1
                continue
            candidate = item(
                5,
                symbol.reference,
                symbol.identity,
                c.SelectionReason(
                    c.Reason.CHANGE, change=changes.bound[symbol.reference.path]
                ),
            )
            if candidate.relevance is c.LineRelevance.OVERLAP:
                others.append(candidate)
            else:
                excluded += 1
    omitted_symbols = sum(not out.group((x,)) for x in sorted(others, key=key))
    files = changes.file_items(
        req.target.source.path if admitted and tests else None, candidates
    )

    omitted_changes = sum(not out.group((x,)) for x in sorted(files, key=key))
    coverage = replace(
        inputs.coverage,
        relationships=tuple(relationships.values()),
        excluded_symbols=excluded,
    )
    omissions = c.SelectionOmissions(
        not admitted, missed, omitted_symbols, omitted_changes
    )
    b.record(
        len(relationships)
        + len(target.declarations)
        + len(target.uncertain)
        + len(coverage.unavailable)
        + len(coverage.excluded)
        + len(coverage.unattested)
    )

    return c.Selection(
        target,
        tuple(sorted(out.items.values(), key=key)),
        coverage,
        omissions,
        out.text,
    )


def identical(expected: object, provided: object) -> bool:
    """Follow the bounded canonical shape, including exact numeric types."""
    if type(expected) is not type(provided):
        return False
    if isinstance(expected, tuple) and isinstance(provided, tuple):
        return len(expected) == len(provided) and all(
            identical(x, y) for x, y in zip(expected, provided, strict=True)
        )
    if is_dataclass(expected) and not isinstance(expected, type):
        return all(
            identical(getattr(expected, f.name), getattr(provided, f.name))
            for f in fields(expected)
        )
    return expected == provided


@dataclass(frozen=True, slots=True, init=False)
class SelectedContext:
    request: c.ContextRequest = field(repr=False)
    selection: c.Selection

    def __init__(
        self,
        request: c.ContextRequest,
        selection: c.Selection | None = None,
        *,
        cancelled: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = monotonic,
    ):
        require_type(request, c.ContextRequest, "request")
        b = Budget(request.limits, cancelled, clock)
        result = canonical(request, b)
        if selection is not None and not identical(result, selection):
            raise ValueError("inconsistent context")
        object.__setattr__(self, "request", request)
        object.__setattr__(self, "selection", result)
        b.charge(0)

    @property
    def items(self) -> tuple[c.ContextItem, ...]:
        return self.selection.items

    @property
    def target(self) -> c.TargetResolution:
        return self.selection.target


@dataclass(frozen=True, slots=True)
class SelectionStopped:
    request: c.ContextRequest = field(repr=False)
    reason: StopReason

    def __post_init__(self) -> None:
        require_type(self.request, c.ContextRequest, "request")
        require_type(self.reason, StopReason, "reason")


type SelectionResult = SelectedContext | SelectionStopped


def select(
    request: c.ContextRequest,
    *,
    cancelled: Callable[[], bool] = lambda: False,
    clock: Callable[[], float] = monotonic,
) -> SelectionResult:
    try:
        return SelectedContext(request, cancelled=cancelled, clock=clock)
    except Interrupted as e:
        return SelectionStopped(request, e.reason)
    except (ValueError, TypeError):
        raise
    except (MemoryError, RecursionError):
        return SelectionStopped(request, StopReason.RESOURCE)
    except Exception:
        return SelectionStopped(request, StopReason.UNEXPECTED)


def validate_selection(request: c.ContextRequest, result: SelectionResult) -> None:
    require_type(request, c.ContextRequest, "request")
    if (
        not isinstance(result, SelectedContext | SelectionStopped)
        or request != result.request
    ):
        raise CorrelationError("unexpected selection response")
