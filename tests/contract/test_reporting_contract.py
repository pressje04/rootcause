"""FR-014/V-FR-014, NFR-010/V-NFR-010. Presentation dependencies and typed API."""

import ast
from collections.abc import Callable, Sequence
from importlib.metadata import distribution
from pathlib import Path

import rootcause
from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.entrypoints.cli import console, main
from rootcause.reporting.projection import InvestigationReport, ReportBuilder
from rootcause.reporting.render import render_json, render_text


def test_signatures() -> None:
    entry: Callable[[Sequence[str] | None], int] = main
    executable: Callable[[], int] = console
    project: Callable[[InvestigationSnapshot], InvestigationReport] = (
        ReportBuilder().build
    )
    formats: tuple[Callable[[InvestigationReport], str], ...] = (
        render_json,
        render_text,
    )
    assert callable(entry) and callable(project) and len(formats) == 2
    scripts = distribution("rootcause").entry_points.select(
        group="console_scripts", name="rootcause"
    )
    assert [s.load() for s in scripts] == [executable]


def test_dependency_direction() -> None:
    root = Path(rootcause.__file__).parent
    for package in ("domain", "application", "adapters", "reporting"):
        banned = (
            {"entrypoints", "reporting"}
            if package != "reporting"
            else {"entrypoints", "adapters"}
        )
        for path in (root / package).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    modules = [alias.name for alias in node.names]
                    if isinstance(node, ast.ImportFrom) and node.module:
                        modules.append(node.module)
                    for module in modules:
                        assert not banned.intersection(module.split(".")), path
