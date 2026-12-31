"""FR-005/V-FR-005 and NFR-007/V-NFR-007 partial pinned selection."""

from dataclasses import replace

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import comparison as comp
from rootcause.application import context as ctx
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError

from .test_local_git import commit, reader
from .test_local_git import repo as repo
from .test_revision_comparison import compare


def test_pinned_context(repo):
    p, _, _ = repo
    (p / "deleted").write_bytes(b"removed")
    (p / "old").write_bytes(b"moved")
    (p / "lib.py").write_bytes(b"def f(): return 1\ndef g(): return 1\n")
    base = commit(p)
    (p / "deleted").unlink()
    (p / "old").rename(p / "new")
    (p / "binary").write_bytes(b"\x00")
    (p / "lib.py").write_bytes(b"def f(): return 2\ndef g(): return 2\n")
    (p / "test_lib.py").write_bytes(
        b"from lib import f\ndef test_f(): assert f()==1\nraise Exception()"
    )
    head = commit(p)
    rd = reader(p, base, head)
    comparison = compare(rd, base, head)
    changes = comparison.observation.changes

    def read(name):
        v = next(c.new for c in changes if c.new and c.new.reference.path.value == name)
        return rd.read_inventory_source(v.reference, v.content_id, 1000)

    test = read("test_lib.py")
    lib = read("lib.py")
    analyzer = StandardLibraryPythonAnalyzer()
    discovery = analyzer.analyze_tests(
        td.DiscoveryRequest(py.PythonAnalysisRequest(test.source))
    )
    scope = td.MatchingRequest(
        discovery, (analyzer.analyze(py.PythonAnalysisRequest(lib.source)),)
    )
    req = ctx.ContextRequest(
        comparison.request.pair,
        ctx.TestTarget(test.source.reference, "test_f"),
        (comparison.request, comparison),
        (discovery.request, discovery),
        (scope, td.match(scope)),
        (test, lib),
    )
    result = ctx.select(req)
    assert [i.tier for i in result.items] == [1, 2, 3, 5, 6, 6, 6, 6, 6]
    assert all(i.relevance is ctx.LineRelevance.OVERLAP for i in result.items[:4])
    files = result.items[4:]
    assert [i.reference.path.value for i in files] == [
        "test_lib.py",
        "lib.py",
        "binary",
        "new",
        "deleted",
    ]
    assert files[-1].reference.revision == req.pair.base
    assert files[2].relevance is ctx.LineRelevance.UNAVAILABLE
    assert changes[files[3].reasons[0].change - 1].old.reference.path.value == "old"
    assert result == ctx.select(req)
    independent = ctx.select(replace(req, attestations=(test,)))
    assert [i.tier for i in independent.items[:4]] == [1, 2, 3, 6]
    assert independent.items[2].relevance is ctx.LineRelevance.UNAVAILABLE


def test_real_comparison_at_source_and_matrix_limits(repo):
    p, _, _ = repo
    # The two replacements have unmatched dimensions 1 x 2 and 1 x 1.
    old = {
        "lib.py": b"\n",
        "test_x.py": b"# prefix\r\n\n# tail",
        "cut": b"a\nb\n",
        "grow": b"a\n",
    }
    new = {
        "lib.py": b"x=1\ny=2\n",
        "test_x.py": b"# prefix\r\ndef test_x(): pass\n# tail",
        "cut": b"b\n",
        "grow": b"a\nb\n",
    }
    for name, data in old.items():
        (p / name).write_bytes(data)
    base = commit(p)
    for name, data in new.items():
        (p / name).write_bytes(data)
    head = commit(p)
    rd = reader(p, base, head)
    sizes = [len(data) for data in (*old.values(), *new.values())]
    limits = dict(cells=8, total_cells=13, source=max(sizes), total_bytes=sum(sizes))
    result = compare(rd, base, head, **limits)
    assert isinstance(result, comp.ComparisonComplete)
    analyzer = StandardLibraryPythonAnalyzer()

    def read(name):
        version = next(
            x.new
            for x in result.observation.changes
            if x.new.reference.path.value == name
        )
        return rd.read_inventory_source(version.reference, version.content_id, 1000)

    test = read("test_x.py")
    lib = read("lib.py")
    discovery = analyzer.analyze_tests(
        td.DiscoveryRequest(py.PythonAnalysisRequest(test.source))
    )
    scope = td.MatchingRequest(
        discovery, (analyzer.analyze(py.PythonAnalysisRequest(lib.source)),)
    )
    req = ctx.ContextRequest(
        result.request.pair,
        ctx.TestTarget(test.source.reference, "test_x"),
        (result.request, result),
        (discovery.request, discovery),
        (scope, td.match(scope)),
        (test, lib),
    )
    assert isinstance(ctx.select(req), ctx.SelectedContext)
    for key in ("cells", "total_cells", "source", "total_bytes"):
        lower = {**limits, key: limits[key] - 1}
        assert isinstance(compare(rd, base, head, **lower), comp.ComparisonIncomplete)
        original = replace(result.request, limits=comp.ComparisonLimits(**lower))
        reduced = replace(req, comparison=(original, replace(result, request=original)))
        if key == "total_bytes":
            # The unobserved lengths of cut and grow cannot be recovered.
            assert isinstance(ctx.select(reduced), ctx.SelectedContext)
        else:
            with pytest.raises(CorrelationError):
                ctx.select(reduced)
