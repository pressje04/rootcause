"""NFR-010/V-NFR-010. Include this module in the focused strict Mypy run."""

import ast
from pathlib import Path

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application.ports import ExecutionPort, InvestigationStore, ReasoningPort


def test_application_ports() -> None:
    reasoner: ReasoningPort = ScriptedReasoner(())
    executor: ExecutionPort = ScriptedExecutor(())
    store: InvestigationStore = InMemoryInvestigationStore()
    assert callable(reasoner.reason) and callable(executor.execute)
    assert callable(store.load) and callable(store.save)


def test_dependency_direction() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "rootcause"
    for package in ("domain", "application"):
        forbidden = (
            {"adapters"} if package == "application" else {"adapters", "application"}
        )
        for source in (root / package).rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text())):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [a.name for a in node.names]
                    if isinstance(node, ast.ImportFrom) and node.module:
                        names.append(node.module)
                    for name in names:
                        assert forbidden.isdisjoint(name.split(".")), source
