"""Allowlisted, source-free repository report fields. Indices remain one-based."""

from enum import Enum

from rootcause.application.context import Availability
from rootcause.application.repository_context import (
    RepositoryContextView,
    validate_records,
    validate_scope,
)
from rootcause.application.repository_context.translation import Declaration
from rootcause.application.repository_preparation import (
    COMPARISON,
    FILE_BYTES,
    SECONDS,
    TOTAL_BYTES,
    Failure,
    Summary,
)
from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain.python_structure import SymbolId
from rootcause.domain.repository import RepositorySourceRef

type Fields = dict[str, object]


def preparation(s: Summary) -> Fields:
    pair = s.scope.pair
    return dict(
        repository_id=pair.head.repository_id.value,
        base=pair.base.commit_id.value,
        head=pair.head.commit_id.value,
        test_file=s.scope.target.source.path.value,
        test_name=s.scope.target.qualified_name,
        elapsed_ms=s.elapsed_ms,
        limit_ms=SECONDS * 1000,
        comparison_source_attempts=s.comparison_attempts,
        comparison_source_failures=s.comparison_failures,
        comparison_known_bytes=s.comparison_bytes,
        comparison_byte_limit=COMPARISON.total_bytes,
        analysis_source_attempts=s.analysis_attempts,
        analysis_known_bytes=s.analysis_bytes,
        analysis_byte_limit=TOTAL_BYTES,
        file_byte_limit=FILE_BYTES,
        internal_bytes_processed=None,
        sources=[
            dict(
                path=x.path.value,
                role="implementation" if i else "test",
                acquisition=x.acquisition,
                analysis=x.analysis,
                reason=x.reason,
                known_bytes=x.size,
            )
            for i, x in enumerate(s.sources)
        ],
    )


def failure_document(failure: Failure) -> Fields:
    return dict(
        schema="rootcause.preparation-failure",
        schema_version=1,
        stage=failure.stage,
        reason=failure.reason,
        preparation=preparation(failure.summary),
    )


def _ref(ref: RepositorySourceRef | None) -> Fields | None:
    if ref is None:
        return None
    return dict(
        revision=dict(
            repository_id=ref.revision.repository_id.value,
            commit_id=ref.revision.commit_id.value,
        ),
        path=ref.path.value,
        lines=dict(start=ref.lines.start, end=ref.lines.end) if ref.lines else None,
    )


def _symbol(s: SymbolId | None) -> Fields | None:
    return dict(source=_ref(s.source), line=s.line, ordinal=s.ordinal) if s else None


def _declaration(d: Declaration) -> Fields:
    return dict(identity=_symbol(d.identity), reference=_ref(d.reference))


def _reason(reason: Enum | None) -> str | None:
    return reason.name.lower() if reason else None


def _selection(v: RepositoryContextView) -> Fields | None:
    s = v.selection
    if s is None:
        return None
    cov = s.coverage
    changes = {x.index: x for x in v.changes}
    assessments = {x.coverage.assessment for x in v.relationships}
    if (
        tuple(x.identity.ordinal for x in v.declarations) != s.target.declarations
        or tuple(x.coverage for x in v.relationships) != cov.relationships
        or any(i not in changes for i in cov.unattested)
        or any(
            not 1 <= i <= len(v.implementations)
            for i in (*cov.unavailable, *cov.excluded)
        )
    ):
        raise ValueError("unresolved repository coverage")
    items = []
    for e, x in zip(v.evidence, s.items, strict=True):
        if not e.source_ref or e.source_ref.reference != e.evidence_id.value:
            raise ValueError("unresolved evidence")
        for why in x.reasons:
            change = changes.get(why.change) if why.change else None
            if (
                (why.change and not change)
                or (why.edit and (not change or why.edit > len(change.edits)))
                or (why.assessment and why.assessment not in assessments)
            ):
                raise ValueError("unresolved selection reason")
        items.append(
            dict(
                evidence_id=e.evidence_id.value,
                tier=x.tier,
                reference=_ref(x.reference),
                symbol=_symbol(x.symbol),
                assertion=x.assertion,
                relevance=x.relevance.value,
                reasons=[
                    dict(
                        kind=y.kind.value,
                        assessment=y.assessment,
                        change=y.change,
                        edit=y.edit,
                    )
                    for y in x.reasons
                ],
            )
        )
    stages = {
        name: dict(availability=stage.value, reason=_reason(reason))
        for name, stage, reason in zip(
            ("comparison", "discovery", "matching"),
            (cov.comparison, cov.discovery, cov.matching),
            v.stage_reasons,
            strict=True,
        )
    }
    return dict(
        items=items,
        target=dict(
            status=s.target.status.value,
            declarations=list(s.target.declarations),
            uncertain=list(s.target.uncertain),
        ),
        stages=stages,
        coverage=dict(
            unavailable=list(cov.unavailable),
            excluded=list(cov.excluded),
            unattested=list(cov.unattested),
            excluded_symbols=cov.excluded_symbols,
        ),
        omissions=dict(
            target=s.omissions.target,
            assertions=s.omissions.assertions,
            symbols=s.omissions.symbols,
            changes=s.omissions.changes,
        ),
    )


def project(snapshot: InvestigationSnapshot, summary: Summary) -> Fields | None:
    summary.validate_success_duration()
    scope = summary.scope
    run = snapshot.lifecycle.investigation.run_ref
    validate_scope(scope.pair, scope.target, snapshot.verification_context)
    v = snapshot.repository_context
    validate_records(snapshot.admission.records, v)
    if run.repository_id != scope.pair.head.repository_id.value:
        raise ValueError("foreign repository")
    if v is None:
        return None
    if (v.run_ref, v.pair, v.target) != (run, scope.pair, scope.target):
        raise ValueError("unrelated preparation")
    if v.selection:
        coverage = v.selection.coverage
        test = summary.sources[0]
        expected = (
            test.analysis
            if test.acquisition == "acquired"
            else Availability.NOT_SUPPLIED.value
        )
        if coverage.discovery.value != expected or (
            test.acquisition == "acquired"
            and _reason(v.stage_reasons[1]) != test.reason
        ):
            raise ValueError("inconsistent discovery status")
        if coverage.matching is not Availability.NOT_SUPPLIED:
            observed = {x.source.path: _reason(x.reason) for x in v.implementations}
            requested = {
                x.path: x.reason
                for x in summary.sources[1:]
                if x.acquisition == "acquired"
            }
            if observed != requested:
                raise ValueError("unrelated implementation scope")
    return dict(
        policy=v.policy.value,
        stop=_reason(v.stop),
        selection=_selection(v),
        declarations=[_declaration(x) for x in v.declarations],
        assertions=[
            dict(
                test=_symbol(a.test),
                ordinal=a.ordinal,
                reference=_ref(a.reference),
                operators=[op.value for op in a.operators],
                equality_operand=a.equality_operand,
            )
            for a in v.assertions
        ],
        relationships=[
            dict(
                assessment=g.coverage.assessment,
                disposition=g.coverage.disposition.value,
                basis=g.coverage.basis.value,
                admission=g.coverage.admission.value,
                test=_symbol(g.test),
                reference=_ref(g.reference),
                context=g.context.value,
                assertion=g.assertion,
                assertion_reference=_ref(g.assertion_reference),
                occurrence=g.occurrence,
                bindings=[_ref(b) for b in g.bindings],
                candidates=[_declaration(d) for d in g.candidates],
            )
            for g in v.relationships
        ],
        changes=[
            dict(
                index=d.index,
                kind=d.kind.value,
                content=d.content.value,
                old=_ref(d.old),
                new=_ref(d.new),
                edits=[
                    dict(index=i, old=_ref(edit.old), new=_ref(edit.new))
                    for i, edit in enumerate(d.edits, 1)
                ],
            )
            for d in v.changes
        ],
        implementations=[
            dict(index=i, source=_ref(x.source), reason=_reason(x.reason))
            for i, x in enumerate(v.implementations, 1)
        ],
        roots=[p.value for p in v.roots],
        package=v.package,
    )
