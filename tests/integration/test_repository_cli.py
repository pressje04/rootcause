"""FR-005/V-FR-005, FR-014/V-FR-014, NFR-009/V-NFR-009, NFR-012/V-NFR-012."""

import json

import pytest

from .test_investigation_cli import invoke
from .test_local_git import commit, git


@pytest.fixture
def demo(tmp_path):
    p = tmp_path.resolve() / "fixture"
    p.mkdir()
    git(p, "init", "-q", "-b", "main", "--template=")
    lib = p / "pricing.py"
    lib.write_text("def price(x): return x\n")
    (p / "test_price.py").write_text(
        "from pricing import price\ndef test_price(): assert price(2) == 'SECRET_LITERAL'\nraise Exception('NEVER_IMPORT')\n"
    )
    (p / "bad.py").write_text("def bad(:")
    base = commit(p)
    lib.write_text("def price(x): return int(x)\n")
    head = commit(p)
    lib.write_text("DIRTY_SECRET")
    (p / "untracked").write_text("untracked")
    return p, [
        "investigate-repository",
        "--repository-id",
        "fixture",
        "--repository",
        str(p),
        "--base",
        base.value,
        "--head",
        head.value,
        "--test-file",
        "test_price.py",
        "--test-name",
        "test_price",
        "--implementation",
        "pricing.py",
    ]


def state(p):
    return {
        f.relative_to(p): f.read_bytes() if f.is_file() else None for f in p.rglob("*")
    }


def test_installed_repository(demo):
    p, args = demo
    before = state(p)
    docs = []
    for fmt in ("text", "json", "json"):
        result = invoke(p.parent, *args, "--format", fmt)
        assert result.returncode == 0 and not result.stderr, result
        assert state(p) == before
        for secret in (
            "SECRET_LITERAL",
            "NEVER_IMPORT",
            "DIRTY_SECRET",
            str(p),
            "return int",
        ):
            assert secret not in result.stdout
        assert "repository-static-v1-0001" in result.stdout
        if fmt == "text":
            assert "pricing.py" in result.stdout and "scripted" in result.stdout
            continue
        d = json.loads(result.stdout)
        assert (
            d["schema_version"] == 2
            and d["investigation"]["diagnostic_outcome"] == "inconclusive"
        )
        assert d["resources"]["model_calls"] == 0
        c = d["repository_context"]
        assert c["changes"][0]["old"]["revision"]["commit_id"] == args[6]
        assert c["changes"][0]["new"]["revision"]["commit_id"] == args[8]
        assert (
            c["relationships"][0]["candidates"][0]["reference"]["path"] == "pricing.py"
        )
        items = c["selection"]["items"]
        assert [i["evidence_id"] for i in items] == [
            e["source_ref"] for e in d["evidence"] if e["kind"] == "repository_static"
        ]
        assert all(i["reasons"] and i["reference"] for i in items)
        docs.append(c)
    assert docs[0] == docs[1]


def test_incomplete_scope(demo):
    p, args = demo
    result = invoke(
        p.parent,
        *args,
        "--implementation",
        "missing.py",
        "--implementation",
        "bad.py",
        "--format",
        "json",
    )
    assert result.returncode == 0
    scope = json.loads(result.stdout)["preparation"]["sources"]
    assert [s["path"] for s in scope] == [
        "test_price.py",
        "pricing.py",
        "missing.py",
        "bad.py",
    ]
    assert scope[2]["reason"] == "missing" and scope[3]["analysis"] == "unavailable"


def test_missing_revision(demo):
    p, args = demo
    before = state(p)
    args[8] = "a" * 40
    result = invoke(p.parent, *args, "--format", "json")
    assert result.returncode == 1 and state(p) == before
    doc = json.loads(result.stdout)
    assert (
        doc["schema"] == "rootcause.preparation-failure" and doc["reason"] == "missing"
    )
    assert "investigation" not in doc


def test_missing_attachment_stays_v2(demo):
    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.projection import ReportBuilder

    _, args = demo
    prepared = repository.acquire(*repository.parse(cli._parser().parse_args(args)))
    snapshot = repository.investigate(prepared, cancelled=lambda: True)
    assert snapshot.repository_context is None
    doc = ReportBuilder().build(snapshot, preparation=prepared.summary)
    assert doc["schema_version"] == 2 and doc["repository_context"] is None
    assert doc["investigation"]["lifecycle_state"] == "cancelled"


@pytest.mark.parametrize(
    "target,status", [("test_absent", "missing"), ("test_price", "ambiguous")]
)
def test_target_resolution(demo, target, status):
    p, args = demo
    (p / "test_price.py").write_text("def test_price(): pass\n" * 2)
    args[8] = commit(p).value
    args[12] = target
    result = invoke(p.parent, *args, "--format", "json")
    assert result.returncode == 0
    resolution = json.loads(result.stdout)["repository_context"]["selection"]["target"]
    assert resolution["status"] == status
    assert len(resolution["declarations"]) == (2 if status == "ambiguous" else 0)


def test_missing_source(demo):
    p, args = demo
    args[10] = "test_missing.py"
    result = invoke(p.parent, *args, "--format", "json")
    doc = json.loads(result.stdout)
    assert doc["preparation"]["sources"][0]["reason"] == "missing"
    assert (
        doc["repository_context"]["selection"]["stages"]["discovery"]["availability"]
        == "not_supplied"
    )
    assert doc["repository_context"]["implementations"] == []


def test_omissions(demo):
    p, args = demo
    (p / "test_price.py").write_text("def test_price():\n" + "    assert True\n" * 105)
    args[8] = commit(p).value
    result = invoke(p.parent, *args, "--format", "json")
    selection = json.loads(result.stdout)["repository_context"]["selection"]
    assert selection["omissions"]["assertions"] == 6
    assert selection["stages"]["discovery"]["availability"] == "complete"
    assert len(selection["items"]) == 100


def test_equal_endpoints_and_independent_projections(demo):
    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.projection import ReportBuilder

    _, args = demo
    args[6] = args[8]
    prepared = repository.acquire(*repository.parse(cli._parser().parse_args(args)))
    snapshot = repository.investigate(prepared)
    report = ReportBuilder().build(snapshot, preparation=prepared.summary)
    assert report["repository_context"]["changes"] == []
    assert (
        report["repository_context"]["selection"]["stages"]["comparison"][
            "availability"
        ]
        == "complete"
    )
    report["repository_context"]["selection"]["items"].clear()
    assert ReportBuilder().build(snapshot, preparation=prepared.summary)[
        "repository_context"
    ]["selection"]["items"]


def test_oversized_and_failed_reads(demo):
    p, args = demo
    (p / "large.py").write_bytes(b"#" * (256 * 1024 + 1))
    args[6] = args[8] = commit(p).value
    result = invoke(p.parent, *args, "--implementation", "large.py", "--format", "json")
    assert result.returncode == 0
    s = json.loads(result.stdout)["preparation"]
    assert s["analysis_source_attempts"] == 3
    assert s["sources"][-1]["acquisition"] == "failed"
    assert s["sources"][-1]["known_bytes"] is None
    assert s["sources"][-1]["reason"] == "resource_limit"
    assert s["analysis_known_bytes"] == sum(x["known_bytes"] for x in s["sources"][:2])


def test_denied_symlink(demo):
    p, args = demo
    alias = p.parent / "alias"
    alias.symlink_to(p, target_is_directory=True)
    args[4] = str(alias)
    before = state(p)
    result = invoke(p.parent, *args, "--format", "json")
    assert result.returncode == 1 and state(p) == before
    assert json.loads(result.stdout)["stage"] == "registration"
    assert str(alias) not in result.stdout


def test_preparation_replacement_and_fixed_clock(demo):
    from dataclasses import replace

    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.projection import ReportBuilder

    _, args = demo
    prepared = repository.acquire(*repository.parse(cli._parser().parse_args(args)))

    def project():
        snapshot = repository.investigate(prepared, clock_ns=lambda: 0)
        return ReportBuilder().build(snapshot, preparation=prepared.summary)

    assert project() == project()
    snapshot = repository.investigate(prepared)
    with pytest.raises(ValueError):
        replace(prepared.summary, sources=prepared.summary.sources[::-1])
    with pytest.raises(ValueError):
        replace(prepared.summary.sources[0], reason="sensitive-raw-diagnostic")
    with pytest.raises(ValueError):
        ReportBuilder().build(
            snapshot,
            preparation=replace(
                prepared.summary,
                scope=replace(
                    prepared.summary.scope,
                    target=replace(
                        prepared.context.target, qualified_name="test_other"
                    ),
                ),
            ),
        )


def test_aggregate_source_limit(demo):
    p, args = demo
    args = args[:-2]
    for i in range(5):
        name = f"m{i}.py"
        (p / name).write_bytes(b"#" * (256 * 1024))
        if i:
            args.extend(["--implementation", name])
    args[6] = args[8] = commit(p).value
    args[10] = "m0.py"
    result = invoke(p.parent, *args, "--format", "json")
    summary = json.loads(result.stdout)["preparation"]
    assert summary["analysis_known_bytes"] == 1 << 20
    assert summary["analysis_source_attempts"] == 4
    assert summary["sources"][-1]["reason"] == "aggregate_limit"


@pytest.mark.parametrize("late", [True, False])
def test_acquisition_window_and_accounting(demo, late):
    from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
    from rootcause.application import repository as a
    from rootcause.application.repository_preparation import prepare
    from rootcause.entrypoints import cli, repository

    from .test_local_git import reader

    p, args = demo
    scope, _ = repository.parse(cli._parser().parse_args(args))
    rd = reader(p, scope.pair.base.commit_id, scope.pair.head.commit_id)
    now = 0

    class Controlled:
        def __getattr__(self, name):
            return getattr(rd, name)

        def read_inventory_source(self, ref, identity, limit):
            nonlocal now
            if ref.path == scope.target.source.path:
                if not late:
                    return a.RepositoryFailure(
                        a.RepositoryResource.SOURCE,
                        ref,
                        a.RepositoryFailureReason.IO_ERROR,
                    )
                now = 31
            return rd.read_inventory_source(ref, identity, limit)

    outcome = prepare(
        scope, Controlled, StandardLibraryPythonAnalyzer(), clock=lambda: now
    )
    assert outcome.reason == ("deadline" if late else "io_error")
    assert outcome.stage == "acquisition"
    assert outcome.summary.comparison_attempts == 2
    assert outcome.summary.analysis_attempts == 1
    assert outcome.summary.analysis_bytes == (
        (p / "test_price.py").stat().st_size if late else 0
    )
    assert outcome.summary.sources[-1].acquisition == "not_attempted"


def test_collection_failure_and_sanitization(demo, monkeypatch):
    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.projection import ReportBuilder
    from rootcause.reporting.render import render_json

    _, args = demo
    prepared = repository.acquire(*repository.parse(cli._parser().parse_args(args)))

    def fail(*args, **kwargs):
        raise OSError("PRIVATE_ERROR")

    monkeypatch.setattr(repository.SelectionProvider, "collect", fail)
    snapshot = repository.investigate(prepared)
    report = ReportBuilder().build(snapshot, preparation=prepared.summary)
    assert report["schema_version"] == 2
    assert report["repository_context"]["stop"] == "failed"
    assert report["investigation"]["lifecycle_state"] == "failed"
    assert report["repository_context"]["selection"] is None
    assert "PRIVATE_ERROR" not in render_json(report)


def test_summary_cannot_contradict_analysis(demo):
    from dataclasses import replace

    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.projection import ReportBuilder

    _, args = demo
    prepared = repository.acquire(*repository.parse(cli._parser().parse_args(args)))
    snapshot = repository.investigate(prepared)
    for index in (0, 1):
        sources = list(prepared.summary.sources)
        sources[index] = replace(
            sources[index], analysis="unavailable", reason="syntax"
        )
        with pytest.raises(ValueError):
            ReportBuilder().build(
                snapshot, preparation=replace(prepared.summary, sources=tuple(sources))
            )


def test_repository_access_loss_stops_preparation(demo, monkeypatch):
    from rootcause.application import repository as a
    from rootcause.entrypoints import cli, repository

    _, args = demo
    scope, root = repository.parse(cli._parser().parse_args(args))
    original = repository.LocalGitRepositoryReader.read_inventory_source

    def read(self, ref, identity, limit):
        if ref == scope.target.source:
            return a.RepositoryUnavailable(
                a.RepositoryResource.REPOSITORY,
                scope.pair.head.repository_id,
                a.AvailabilityReason.INACCESSIBLE,
            )
        return original(self, ref, identity, limit)

    monkeypatch.setattr(
        repository.LocalGitRepositoryReader, "read_inventory_source", read
    )
    result = repository.acquire(scope, root)
    assert isinstance(result, repository.Failure)
    assert result.reason == "inaccessible" and result.summary.analysis_attempts == 1


def test_late_discovery_is_incomplete(demo):
    from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
    from rootcause.application.repository_preparation import prepare
    from rootcause.entrypoints import cli, repository

    from .test_local_git import reader

    p, args = demo
    scope, _ = repository.parse(cli._parser().parse_args(args))
    now = 0

    class SlowAnalyzer(StandardLibraryPythonAnalyzer):
        def analyze_tests(self, *args, **kwargs):
            nonlocal now
            found = super().analyze_tests(*args, **kwargs)
            now = 31
            return found

    result = prepare(
        scope,
        lambda: reader(p, scope.pair.base.commit_id, scope.pair.head.commit_id),
        SlowAnalyzer(),
        clock=lambda: now,
    )
    assert result.reason == "deadline"
    assert result.summary.sources[0].analysis == "incomplete"
    assert result.summary.sources[1].acquisition == "not_attempted"


@pytest.mark.parametrize(
    "case, expected, attempts",
    [
        ("absent", "missing", 0),
        ("vanished", "invalid_response", 1),
        ("limited", "resource_limit", 1),
        ("denied", "inaccessible", 1),
        ("valid", None, 1),
    ],
)
def test_pinned_source_outcomes(demo, monkeypatch, case, expected, attempts):
    from rootcause.application import repository as a
    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.repository import failure_document

    _, args = demo
    # The test file is unchanged, so only analysis reads its contents.
    if case == "absent":
        args[10] = "test_absent.py"
    scope, root = repository.parse(cli._parser().parse_args(args[:-2]))
    original = repository.LocalGitRepositoryReader.read_inventory_source
    calls = []

    def read(self, ref, identity, limit):
        if ref == scope.target.source:
            calls.append(ref)
            if case == "limited":
                return a.RepositoryFailure(
                    a.RepositoryResource.SOURCE,
                    ref,
                    a.RepositoryFailureReason.RESOURCE_LIMIT,
                )
            if case in ("vanished", "denied"):
                reason = (
                    a.AvailabilityReason.MISSING
                    if case == "vanished"
                    else a.AvailabilityReason.INACCESSIBLE
                )
                return a.RepositoryUnavailable(a.RepositoryResource.SOURCE, ref, reason)
        return original(self, ref, identity, limit)

    monkeypatch.setattr(
        repository.LocalGitRepositoryReader, "read_inventory_source", read
    )
    result = repository.acquire(scope, root)
    assert result.summary.analysis_attempts == len(calls) == attempts
    (source,) = result.summary.sources
    if case in ("vanished", "denied"):
        assert isinstance(result, repository.Failure)
        assert result.stage == "acquisition" and result.reason == expected
        assert failure_document(result)["reason"] == expected
    else:
        assert isinstance(result, repository.Prepared)
        assert source.reason == expected
        assert (result.context.discovery is not None) == (case == "valid")
    if case == "valid":
        assert source.analysis == "complete" and source.size > 0
    else:
        assert source.size is None and result.summary.analysis_bytes == 0
        assert source.analysis == "not_attempted"


@pytest.mark.parametrize("boundary", ["prepared", "report", "cancelled_report"])
def test_successful_preparation_duration(demo, boundary):
    from dataclasses import replace

    from rootcause.application.repository_preparation import SECONDS
    from rootcause.entrypoints import cli, repository
    from rootcause.reporting.projection import ReportBuilder

    _, args = demo
    prepared = repository.acquire(*repository.parse(cli._parser().parse_args(args)))
    snapshot = repository.investigate(
        prepared, cancelled=lambda: boundary == "cancelled_report"
    )

    def reconstruct(ms):
        summary = replace(prepared.summary, elapsed_ms=ms)
        if boundary == "prepared":
            return replace(prepared, summary=summary).summary.elapsed_ms
        report = ReportBuilder().build(snapshot, preparation=summary)
        assert report["schema_version"] == 2
        return report["preparation"]["elapsed_ms"]

    limit = SECONDS * 1000
    for elapsed in (0, limit - 1, limit):
        assert reconstruct(elapsed) == elapsed
    with pytest.raises(ValueError):
        reconstruct(limit + 1)


@pytest.mark.parametrize("offset", [-0.0005, 0, 0.0005])
def test_final_preparation_sample(demo, monkeypatch, offset):
    from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
    from rootcause.application import repository_preparation as prep
    from rootcause.entrypoints import cli, repository

    from .test_local_git import reader

    p, args = demo
    scope, _ = repository.parse(cli._parser().parse_args(args))
    now = 0.0
    original = prep._prepare

    def finish(*args):
        nonlocal now
        context = original(*args)
        now = prep.SECONDS + offset
        return context

    monkeypatch.setattr(prep, "_prepare", finish)
    outcome = prep.prepare(
        scope,
        lambda: reader(p, scope.pair.base.commit_id, scope.pair.head.commit_id),
        StandardLibraryPythonAnalyzer(),
        clock=lambda: now,
    )
    assert outcome.summary.elapsed_ms == prep.SECONDS * 1000 + int(offset > 0)
    if offset < 0:
        assert isinstance(outcome, prep.Prepared)
    else:
        assert isinstance(outcome, prep.Failure) and outcome.reason == "deadline"
