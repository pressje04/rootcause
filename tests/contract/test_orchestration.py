"""NFR-010/V-NFR-010. Concrete capabilities only at the composition root."""

from collections.abc import Callable

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application.fixtures import InvestigationFixture
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.application.snapshots import InvestigationSnapshot


def test_run_contract() -> None:
    service = InvestigationOrchestrator(
        reasoning=ScriptedReasoner(()),
        execution=ScriptedExecutor(()),
        store=InMemoryInvestigationStore(),
    )
    start: Callable[[InvestigationFixture], InvestigationSnapshot] = service.run
    assert callable(start)
