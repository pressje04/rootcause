"""FR-005/V-FR-005, NFR-007/V-NFR-007 partial pinned integration."""

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as api
from rootcause.application.repository import validate_source_read
from rootcause.domain import repository as r
from rootcause.domain import test_structure as d

from .test_local_git import ID, commit, reader
from .test_local_git import repo as repo


def test_pinned_discovery(repo):
    p, _, _ = repo
    (p / "src").mkdir()
    (p / "src" / "calc.py").write_bytes(b"def add(x,y): return x+y\n")
    (p / "test_calc.py").write_bytes(
        b"from calc import add as combine\ndef test_add(): assert combine(1,2)==3\nraise RuntimeError()"
    )
    revision = r.RepositoryRevision(ID, commit(p))
    rd = reader(p, revision.commit_id)
    analyzer = StandardLibraryPythonAnalyzer()

    def read(path):
        ref = r.RepositorySourceRef(revision, r.RepositoryPath(path))
        content = rd.read_source(ref)
        validate_source_read(ref, content)
        assert isinstance(content, r.SourceContent)
        return py.PythonAnalysisRequest(content)

    def inspect():
        tests = analyzer.analyze_tests(api.DiscoveryRequest(read("test_calc.py")))
        impl = analyzer.analyze(read("src/calc.py"))
        return api.match(
            api.MatchingRequest(tests, (impl,), roots=(r.RepositoryPath("src"),))
        )

    result = inspect()
    (p / "test_calc.py").write_bytes(b"pass")
    (p / "src" / "calc.py").write_bytes(b"uncommitted")
    assert inspect() == result
    (item,) = result.assessments
    assert item.disposition is d.Disposition.UNIQUE
    assert item.use.reference.revision == revision
    assert item.candidates[0].reference == r.RepositorySourceRef(
        revision, r.RepositoryPath("src/calc.py"), r.LineRange(1, 1)
    )
    assert (p / "test_calc.py").read_bytes() == b"pass"
