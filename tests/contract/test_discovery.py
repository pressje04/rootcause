"""Partial NFR-010/V-NFR-010, FR-005/V-FR-005 contract checks."""

from dataclasses import replace

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as api
from rootcause.application.contracts import CorrelationError
from rootcause.domain import repository as r
from rootcause.domain import test_structure as d

revision = r.RepositoryRevision(r.RepositoryId("one"), r.CommitId("a" * 40))


def source(path: str, text: bytes) -> py.PythonAnalysisRequest:
    return py.PythonAnalysisRequest(
        r.SourceContent(r.RepositorySourceRef(revision, r.RepositoryPath(path)), text)
    )


def test_pinned_contract() -> None:
    service: api.PythonTestAnalyzer = StandardLibraryPythonAnalyzer()
    req = api.DiscoveryRequest(
        source("test_x.py", b"from lib import f\ndef test_f(): assert f()==1")
    )
    complete = service.analyze_tests(req)
    stopped = service.analyze_tests(req, cancelled=lambda: True)
    assert isinstance(complete, api.Discovered)
    assert isinstance(stopped, api.DiscoveryStopped)
    for response in (complete, stopped):
        api.validate_discovery(req, response)
        with pytest.raises(CorrelationError):
            api.validate_discovery(
                replace(req, python=source("test_x.py", b"")), response
            )
    with pytest.raises(ValueError):
        replace(complete, uses=())
    with pytest.raises(ValueError):
        replace(complete, bindings=())
    with pytest.raises(ValueError):
        replace(complete, assertions=())
    with pytest.raises(ValueError):
        replace(complete, uses=(replace(complete.uses[0], assertion=2),))
    impl = StandardLibraryPythonAnalyzer().analyze(source("lib.py", b"def f(): pass"))
    assert isinstance(impl, py.AnalysisComplete)
    for foreign in (
        replace(revision, repository_id=r.RepositoryId("two")),
        replace(revision, commit_id=r.CommitId("b" * 40)),
    ):
        other = replace(impl.request.source.reference, revision=foreign)
        result = StandardLibraryPythonAnalyzer().analyze(
            py.PythonAnalysisRequest(r.SourceContent(other, b"def f(): pass"))
        )
        with pytest.raises(ValueError):
            api.MatchingRequest(complete, (result,))
    with pytest.raises(ValueError):
        api.MatchingRequest(complete, (impl, impl))
    scope = api.MatchingRequest(complete, (impl,))
    matched = api.match(scope)
    assert isinstance(matched, api.Matched)
    assert replace(matched) == matched
    for outcome in (matched, api.match(scope, cancelled=lambda: True)):
        api.validate_match(scope, outcome)
        with pytest.raises(CorrelationError):
            api.validate_match(replace(scope, implementations=()), outcome)
    with pytest.raises(ValueError):
        replace(matched, request=replace(scope, implementations=()))
    (item,) = matched.assessments
    with pytest.raises(ValueError):
        replace(matched, assessments=(replace(item, evidence=()),))
    with pytest.raises(ValueError):
        replace(matched, assessments=(replace(item, candidates=complete.tests),))


def test_cannot_promote_header() -> None:
    service = StandardLibraryPythonAnalyzer()
    obs = service.analyze_tests(
        api.DiscoveryRequest(
            source("test_x.py", b"from lib import f\n@f()\ndef test_x(): pass")
        )
    )
    assert isinstance(obs, api.Discovered)
    impl = service.analyze(source("lib.py", b"def f(): pass"))
    assert isinstance(impl, py.AnalysisComplete)
    result = api.match(api.MatchingRequest(obs, (impl,)))
    assert isinstance(result, api.Matched)
    (item,) = result.assessments
    assert item.disposition is d.Disposition.UNSUPPORTED
    with pytest.raises(ValueError):
        replace(
            result,
            assessments=(
                replace(
                    item,
                    disposition=d.Disposition.UNIQUE,
                    candidates=impl.observation.symbols,
                ),
            ),
        )
    with pytest.raises(ValueError):
        replace(obs, uses=(replace(item.use, context=d.Context.BODY),))


def test_parser_context_contract() -> None:
    service = StandardLibraryPythonAnalyzer()
    req = api.DiscoveryRequest(
        source("test_x.py", b"module_value\ndef test_x(x=f()): f(); assert f(), f()")
    )
    obs = service.analyze_tests(req)
    assert isinstance(obs, api.Discovered)
    assert [c.ordinal for c in obs.contexts] == [2, 3, 4, 5]
    assert obs.analysis == service.analyze(req.python)
    header, body, condition, message = obs.uses
    with pytest.raises(ValueError):
        replace(
            obs,
            uses=(replace(header, context=d.Context.BODY), body, condition, message),
        )
    with pytest.raises(ValueError):
        replace(
            obs,
            uses=(
                header,
                body,
                condition,
                replace(message, context=d.Context.CONDITION),
            ),
        )
    with pytest.raises(ValueError):
        replace(obs, contexts=obs.contexts[1:], uses=obs.uses[1:])
    with pytest.raises(ValueError):
        replace(
            obs, contexts=(obs.contexts[0], *obs.contexts), uses=(header, *obs.uses)
        )
    other = service.analyze_tests(
        api.DiscoveryRequest(source("test_y.py", req.python.source.data))
    )
    assert isinstance(other, api.Discovered)
    with pytest.raises(ValueError):
        replace(obs, contexts=other.contexts)
    with pytest.raises(ValueError):
        replace(obs.contexts[2], assertion=None)
    with pytest.raises(ValueError):
        replace(obs.contexts[1], assertion=1)
