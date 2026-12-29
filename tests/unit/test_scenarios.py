"""Independent synthetic expectations for FR-013 / V-FR-013."""

import pytest

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.entrypoints.scenarios import SCENARIOS, build


@pytest.mark.parametrize(
    "name,outcome,counts",
    [
        ("supported", "SUPPORTED", (4, 2)),
        ("inconclusive", "INCONCLUSIVE", (1, 0)),
        ("budget-exhausted", "PARTIAL", (3, 0)),
        ("operational-failure", "OPERATIONAL_ERROR", (1, 0)),
    ],
)
def test_scripts(name, outcome, counts):
    assert name in SCENARIOS
    scenario = build(name)
    assert scenario is not build(name)
    reasoning = ScriptedReasoner(scenario.reasoning)
    execution = ScriptedExecutor(scenario.execution)
    store = InMemoryInvestigationStore()
    snapshot = InvestigationOrchestrator(
        reasoning=reasoning, execution=execution, store=store
    ).run(scenario.fixture)
    assert snapshot is store.load(snapshot.investigation_id)
    assert snapshot.lifecycle.investigation.diagnostic_outcome.name == outcome
    assert (
        snapshot.admission.usage.executions,
        snapshot.admission.usage.model_calls,
    ) == counts
    assert reasoning.remaining_steps == execution.remaining_steps == 0
