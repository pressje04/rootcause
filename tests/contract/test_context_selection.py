"""Partial FR-005/V-FR-005 and NFR-008/V-NFR-008 composition checks."""

from dataclasses import replace

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import context as ctx
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.domain import repository as r

revision = r.RepositoryRevision(r.RepositoryId("demo"), r.CommitId("a" * 40))


def example(
    data: bytes = b"def test_f(): assert f() == 'private_literal'",
) -> ctx.ContextRequest:
    service = StandardLibraryPythonAnalyzer()
    original = td.DiscoveryRequest(
        py.PythonAnalysisRequest(
            r.SourceContent(
                r.RepositorySourceRef(revision, r.RepositoryPath("test_f.py")), data
            )
        )
    )
    discovered = service.analyze_tests(original)
    assert isinstance(discovered, td.Discovered)
    scope = td.MatchingRequest(discovered)
    pair = r.RevisionPair(replace(revision, commit_id=r.CommitId("b" * 40)), revision)
    return ctx.ContextRequest(
        pair,
        ctx.TestTarget(original.python.source.reference, "test_f"),
        discovery=(original, discovered),
        matching=(scope, td.match(scope)),
    )


def test_reconstruction() -> None:
    req = example()
    result = ctx.select(req)
    assert isinstance(result, ctx.SelectedContext)
    ctx.validate_selection(req, result)
    assert "private_literal" not in repr(result) + repr(req)
    payload = result.selection
    first, second = payload.items
    assert replace(result) == result
    for altered in (
        replace(payload, items=(second, first)),
        replace(payload, items=(first, first, second)),
        replace(payload, items=(replace(first, tier=5), second)),
        replace(payload, items=(first, replace(second, reasons=first.reasons))),
        replace(payload, omissions=replace(payload.omissions, changes=2)),
        replace(payload, coverage=replace(payload.coverage, relationships=())),
        replace(payload, text_bytes=0),
    ):
        with pytest.raises(ValueError):
            replace(result, selection=altered)
    with pytest.raises(CorrelationError):
        ctx.validate_selection(replace(req, limits=ctx.ContextLimits(items=1)), result)
    with pytest.raises(ValueError):
        replace(result, request=replace(req, limits=ctx.ContextLimits(items=1)))


def test_foreign_observations() -> None:
    req = example()
    other = example(b"def test_f(): assert f() == 'another_literal'")
    assert req.matching and other.matching and req.discovery and other.discovery
    for mismatch in (
        replace(req, matching=other.matching),
        replace(req, matching=(req.matching[0], other.matching[1])),
        replace(req, discovery=(req.discovery[0], other.discovery[1])),
        replace(req, discovery=None),
    ):
        with pytest.raises(CorrelationError):
            ctx.select(mismatch)
    for rev in (
        req.pair.base,
        replace(revision, repository_id=r.RepositoryId("other")),
    ):
        with pytest.raises(ValueError):
            replace(
                req,
                target=replace(
                    req.target, source=replace(req.target.source, revision=rev)
                ),
            )


def test_boolean_accounting_is_not_a_count() -> None:
    req = example()
    result = ctx.select(req)
    assert isinstance(result, ctx.SelectedContext)
    with pytest.raises(ValueError):
        replace(
            result,
            selection=replace(
                result.selection, omissions=ctx.SelectionOmissions(changes=False)
            ),
        )
