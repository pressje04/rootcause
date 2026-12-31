"""FR-005/V-FR-005, NFR-008/V-NFR-008. Static observations stay attributable."""

from dataclasses import replace

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import context as c
from rootcause.application import python_analysis as py
from rootcause.application import repository_context as rc
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.domain import repository as r
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.test_structure import Disposition

head = r.RepositoryRevision(r.RepositoryId("repo"), r.CommitId("1" * 40))
pair = r.RevisionPair(replace(head, commit_id=r.CommitId("2" * 40)), head)
run = SyntheticRunRef("repo", "ci", 1)
owner = InvestigationId("case")


def prepared(**limits):
    def source(name, data):
        return py.PythonAnalysisRequest(
            r.SourceContent(r.RepositorySourceRef(head, r.RepositoryPath(name)), data)
        )

    service = StandardLibraryPythonAnalyzer()
    tests = service.analyze_tests(
        td.DiscoveryRequest(
            source(
                "test_a.py",
                b"from lib import f\ndef test_f(): assert f()=='private-literal'",
            )
        )
    )
    lib = service.analyze(source("lib.py", b"def f(): pass\ndef f(): pass"))
    scope = td.MatchingRequest(tests, (lib,))
    target = c.TestTarget(tests.request.python.source.reference, "test_f")
    context = c.ContextRequest(
        pair,
        target,
        discovery=(tests.request, tests),
        matching=(scope, td.match(scope)),
        limits=c.ContextLimits(**limits),
    )
    return rc.RepositoryContextRequest(owner, run, context)


def response(req):
    return rc.SelectionProvider().collect(
        req, cancelled=lambda: False, clock=lambda: 0.0
    )


@pytest.mark.parametrize(
    "items,admission", [(3, c.Admission.BUDGET), (4, c.Admission.INCLUDED)]
)
def test_projection_preserves_competitors(items, admission):
    req = prepared(items=items)
    view = rc.RepositoryContextView(response(req))
    assert len(view.evidence) == (2 if items == 3 else 4)
    (group,) = view.relationships
    assert group.coverage.disposition is Disposition.AMBIGUOUS
    assert group.coverage.admission is admission
    assert [x.identity.ordinal for x in group.candidates] == [1, 2]
    assert group.assertion == 1 and group.test == view.selection.items[0].symbol
    assert view.assertions[0].ordinal == 1
    assert "private-literal" not in repr(view) + repr(req)
    assert all(
        e.investigation_id == owner and e.result_ref is None for e in view.evidence
    )
    with pytest.raises((ValueError, TypeError)):
        replace(view, relationships=())


def test_target_and_owner():
    req = prepared()
    target = req.context.target
    decl = req.context.discovery[1].tests[0]
    other = replace(target, identity=decl.identity)
    assert rc.target_id(target) != rc.target_id(other)
    assert rc.target_id(target) != rc.target_id(
        replace(
            target, source=replace(target.source, path=r.RepositoryPath("a/test_a.py"))
        )
    )
    with pytest.raises(CorrelationError):
        replace(req, run_ref=replace(run, repository_id="another"))
    with pytest.raises(CorrelationError):
        rc.validate_response(
            replace(req, investigation_id=InvestigationId("other")), response(req)
        )
    with pytest.raises(CorrelationError):
        replace(response(req), result=response(prepared(items=1)).result)


def test_limited_assertion_still_resolves_relationship_origin():
    req = prepared(items=1)
    view = rc.RepositoryContextView(response(req))
    assert view.selection.omissions.assertions == 1
    assert not view.assertions
    assert (
        view.relationships[0].assertion_reference
        == req.context.discovery[1].assertions[0].reference
    )


def test_projection_is_reference_only():
    import ast
    from dataclasses import fields, is_dataclass

    from rootcause.domain.test_structure import Literal

    def inspect(value):
        assert not isinstance(
            value,
            (bytes, Literal, ast.AST, c.ContextRequest, rc.RepositoryContextRequest),
        )
        if is_dataclass(value):
            for f in fields(value):
                inspect(getattr(value, f.name))
        elif isinstance(value, tuple):
            for child in value:
                inspect(child)
        elif isinstance(value, str):
            assert "private-literal" not in value

    inspect(rc.RepositoryContextView(response(prepared())))


def test_static_only_verification():
    from rootcause.domain import verification as v
    from rootcause.domain.admission import Admission
    from rootcause.domain.budget import PILOT
    from rootcause.domain.identifiers import EvidenceRef
    from rootcause.domain.investigation import FindingStatus
    from rootcause.domain.records import InvestigationRecords

    view = rc.RepositoryContextView(response(prepared()))
    state = Admission(InvestigationRecords(owner, evidence=view.evidence), PILOT)
    context = v.VerificationContext(
        EvidenceRef(owner, view.evidence[0].evidence_id),
        head.commit_id.value,
        pair.base.commit_id.value,
        rc.target_id(view.target),
        "failure",
        "env",
        None,
    )
    result = v.verify(state, context)
    assert not result.observations
    assert all(
        f.status is not FindingStatus.SUPPORTED
        for f in (result.localization, result.mechanism, result.remediation)
    )


def test_independent_change_does_not_upgrade_omitted_group():
    from rootcause.application import comparison as comp
    from rootcause.application.repository import InventorySource
    from rootcause.domain import comparison as diff

    req = prepared(items=3)
    lib = req.context.matching[0].implementations[0].request.source
    old = diff.FileVersion(
        replace(lib.reference, revision=pair.base),
        r.FileContentId("old"),
        r.FileMode.REGULAR,
    )
    new = diff.FileVersion(lib.reference, r.FileContentId("new"), old.mode)
    span = r.LineRange(1, 1)
    edit = diff.LineChange(
        replace(old.reference, lines=span), replace(new.reference, lines=span)
    )
    change = diff.FileChange(
        diff.ChangeKind.MODIFIED, old, new, diff.ContentKind.TEXT, (edit,)
    )
    history = diff.AncestryAssessment(pair, diff.AncestryRelationship.BASE_ANCESTOR)
    original = comp.ComparisonRequest(pair)
    result = comp.ComparisonComplete(
        original, diff.RevisionComparison(pair, history, (change,))
    )
    context = replace(
        req.context,
        comparison=(original, result),
        attestations=(InventorySource(lib, new.content_id),),
    )
    view = rc.RepositoryContextView(response(replace(req, context=context)))
    (group,) = view.relationships
    selected = view.selection.items[-1]
    assert selected.tier == 5 and selected.symbol == group.candidates[0].identity
    assert group.coverage.admission is c.Admission.BUDGET
    assert group.coverage.disposition is Disposition.AMBIGUOUS
    assert len(group.candidates) == 2 and all(
        reason.assessment is None for reason in selected.reasons
    )
    assert view.changes[0].edits == (edit,)


def test_unavailable_scope_and_exclusions_remain_resolvable():
    req = prepared()
    scope = req.context.matching[0]
    source = scope.implementations[0].request.source
    bad = replace(source, data=b"invalid !")
    excluded = replace(
        source, reference=replace(source.reference, path=r.RepositoryPath("not-python"))
    )
    analyzer = StandardLibraryPythonAnalyzer()
    scope = replace(
        scope,
        implementations=tuple(
            analyzer.analyze(py.PythonAnalysisRequest(s)) for s in (bad, excluded)
        ),
    )
    prepared_context = replace(req.context, matching=(scope, td.match(scope)))
    view = rc.RepositoryContextView(response(replace(req, context=prepared_context)))
    coverage = view.selection.coverage
    assert coverage.unavailable == (1,) and coverage.excluded == (2,)
    assert view.implementations[0].reason is not None
    assert view.implementations[1].source == excluded.reference
    assert view.relationships[0].coverage.disposition is Disposition.UNRESOLVED
    stopped = replace(
        prepared_context, matching=(scope, td.match(scope, cancelled=lambda: True))
    )
    view = rc.RepositoryContextView(response(replace(req, context=stopped)))
    assert view.selection.coverage.matching is c.Availability.INCOMPLETE
    assert view.stage_reasons[2] is py.StopReason.CANCELLED
    assert not view.relationships


def test_binding_identifier_limits_and_exact_spelling():
    target = prepared().context.target

    def at(path):
        return replace(
            target, source=replace(target.source, path=r.RepositoryPath(path))
        )

    assert rc.target_id(at("é/test_x.py")) != rc.target_id(at("e\u0301/test_x.py"))
    with pytest.raises(ValueError):
        rc.target_id(at("x" * 16385))
