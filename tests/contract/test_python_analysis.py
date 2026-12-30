"""Partial FR-005/V-FR-005 and NFR-010/V-NFR-010 contract evidence."""

from dataclasses import replace

import pytest

from rootcause.application import python_analysis as a
from rootcause.application.contracts import CorrelationError
from rootcause.domain import python_structure as d
from rootcause.domain import repository as r

ref = r.RepositorySourceRef(
    r.RepositoryRevision(r.RepositoryId("repo"), r.CommitId("a" * 40)),
    r.RepositoryPath("a.py"),
)
source = r.SourceContent(ref, b"class A:\n def f(self): return x\n")
request = a.PythonAnalysisRequest(source)


def test_reconstruction() -> None:
    one = d.SymbolId(ref, 1, 1)
    two = d.SymbolId(ref, 2, 2)
    cls = d.PythonSymbol(
        one,
        "A",
        d.SymbolKind.CLASS,
        False,
        None,
        "A",
        source.reference_for(r.LineRange(1, 2)),
    )
    method = d.PythonSymbol(
        two,
        "f",
        d.SymbolKind.METHOD,
        False,
        one,
        "A.f",
        source.reference_for(r.LineRange(2, 2)),
    )
    tree = d.PythonStructure(ref, (cls, method), (), ())
    result = a.AnalysisComplete(request, tree, 8, 6)
    assert replace(result) == result
    with pytest.raises(ValueError):
        replace(tree, symbols=(method, cls))
    with pytest.raises(ValueError):
        replace(tree, symbols=(cls, cls))
    with pytest.raises(ValueError):
        replace(tree, symbols=(cls, replace(method, qualified_name="B.f")))
    with pytest.raises(ValueError):
        replace(tree, symbols=(cls, replace(method, parent_id=two)))
    with pytest.raises(ValueError):
        replace(tree, symbols=(cls, replace(method, kind=d.SymbolKind.FUNCTION)))
    with pytest.raises(ValueError):
        replace(cls, is_async=True)
    with pytest.raises(ValueError):
        replace(result, request=replace(request, source=replace(source, data=b"x")))
    for limits in (
        a.PythonAnalysisLimits(symbols=1),
        a.PythonAnalysisLimits(records=1),
        a.PythonAnalysisLimits(named_depth=1),
        a.PythonAnalysisLimits(name_bytes=2),
        a.PythonAnalysisLimits(text_bytes=3),
    ):
        with pytest.raises(ValueError):
            replace(result, request=replace(request, limits=limits))


def test_all_variants_correlate() -> None:
    results: tuple[a.PythonAnalysisResult, ...] = (
        a.AnalysisComplete(request, d.PythonStructure(ref, (), (), ()), 8, 6),
        a.AnalysisUnavailable(request, a.UnavailableReason.SYNTAX),
        a.AnalysisIncomplete(request, a.StopReason.CANCELLED),
        a.AnalysisFailure(request, a.FailureReason.UNEXPECTED),
    )
    for result in results:
        a.validate_analysis(request, result)
        for other in (
            replace(request, source=replace(source, data=b"")),
            replace(request, limits=a.PythonAnalysisLimits(lines=1)),
            replace(
                request,
                source=replace(
                    source, reference=replace(ref, path=r.RepositoryPath("b.py"))
                ),
            ),
        ):
            with pytest.raises(CorrelationError):
                a.validate_analysis(other, result)


def test_standard_library_capability() -> None:
    from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer

    analyzer: a.PythonSourceAnalyzer = StandardLibraryPythonAnalyzer()
    result = analyzer.analyze(request)
    a.validate_analysis(request, result)
    assert isinstance(result, a.AnalysisComplete)
    assert (
        result.observation.references[0].owner == result.observation.symbols[1].identity
    )
    for bad in (
        replace(
            ref, revision=replace(ref.revision, repository_id=r.RepositoryId("other"))
        ),
        replace(ref, revision=replace(ref.revision, commit_id=r.CommitId("b" * 40))),
    ):
        foreign = replace(request, source=replace(source, reference=bad))
        with pytest.raises(CorrelationError):
            a.validate_analysis(foreign, result)
        with pytest.raises(ValueError):
            replace(result, request=foreign)
    for data in (b"\xff", b"# coding: latin1\npass", b"pass\r\npass\r"):
        with pytest.raises(ValueError):
            replace(result, request=replace(request, source=replace(source, data=data)))
    with pytest.raises(ValueError):
        replace(result, nodes=1)
    with pytest.raises(ValueError):
        replace(result, depth=1)
