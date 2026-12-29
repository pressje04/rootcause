"""FR-012/V-FR-012, FR-014/V-FR-014, NFR-008/V-NFR-008."""

from copy import deepcopy
from dataclasses import replace

import pytest

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.domain.budget import TokenUsage
from rootcause.domain.investigation import (
    DiagnosticOutcome,
    FindingStatus,
    LifecycleState,
)
from rootcause.domain.lifecycle import InvestigationLifecycle
from rootcause.entrypoints.scenarios import build
from rootcause.reporting.projection import ReportBuilder


def run(scenario, cancel=False):
    store = InMemoryInvestigationStore()

    def cancelled():
        saved = store.load(scenario.fixture.investigation_id)
        return (
            cancel and saved is not None and len(saved.admission.records.results) >= 3
        )

    return InvestigationOrchestrator(
        reasoning=ScriptedReasoner(scenario.reasoning),
        execution=ScriptedExecutor(scenario.execution),
        store=store,
    ).run(scenario.fixture, cancelled=cancelled)


def project(s):
    return ReportBuilder().build(s)


def test_terminal_projection(monkeypatch):
    s = run(build("supported"))
    before = deepcopy(s)

    def forbidden(*args):
        pytest.fail("reporting must be passive")

    monkeypatch.setattr("rootcause.domain.verification.verify", forbidden)
    monkeypatch.setattr(ScriptedExecutor, "execute", forbidden)
    monkeypatch.setattr(ScriptedReasoner, "reason", forbidden)
    report = project(s)
    f = report["findings"]["mechanism"]
    assert f["status"] == "supported"
    assert f["details"] == report["history"]["assessments"][-1]["mechanism"]
    assert f["details"]["limitations"] == list(s.assessments[-1].mechanism.limitations)
    assert (
        report["verification_context"]["declarations"][0]["reservation_sequence"] == 6
    )
    assert report["resources"]["input_tokens"] == 40
    assert report["resources"]["output_tokens"] == 7
    report["evidence"].clear()
    assert s == before


@pytest.mark.parametrize("history", ["full", "prefix", "empty"])
def test_failure_does_not_publish_history(history):
    s = run(build("supported"))
    old = s.assessments
    assert len(old) > 1
    inv = replace(
        s.lifecycle.investigation,
        lifecycle_state=LifecycleState.FAILED,
        diagnostic_outcome=DiagnosticOutcome.OPERATIONAL_ERROR,
        mechanism_status=FindingStatus.NOT_EVALUATED,
    )
    retained = {"full": old, "prefix": old[:-1], "empty": ()}[history]
    failed = replace(
        s,
        lifecycle=InvestigationLifecycle(inv, partial_history=True),
        assessments=retained,
    )
    doc = project(failed)
    assert doc["investigation"]["diagnostic_outcome"] == "operational_error"
    assert doc["investigation"]["stopping_reason"] is None
    assert doc["findings"]["mechanism"] == {"status": "not_evaluated", "details": None}
    rows = doc["history"]["assessments"]
    assert len(rows) == len(retained)
    if history == "full":
        assert rows[-1]["mechanism"]["status"] == "supported"
    if history == "prefix":
        assert len(rows[-1]["observations"]) < len(doc["results"])


def test_cancel_after_observations():
    doc = project(run(build("supported"), True))
    assert doc["investigation"]["diagnostic_outcome"] is None
    assert doc["investigation"]["lifecycle_state"] == "cancelled"
    assert len(doc["results"]) == 3
    assert doc["findings"]["localization"]["details"] is None


@pytest.mark.parametrize(
    "usage,expected",
    [
        (TokenUsage(0, None), (20, None)),
        (TokenUsage(None, 0), (None, 4)),
        (TokenUsage(), (None, None)),
    ],
)
def test_partial_measurements(usage, expected):
    scenario = build("supported")
    first, second = scenario.reasoning
    first = replace(first, response=replace(first.response, usage=usage))
    doc = project(run(replace(scenario, reasoning=(first, second))))
    r = doc["resources"]
    assert (r["input_tokens"], r["output_tokens"]) == expected
    assert r["cost"] is None
    assert doc["history"]["settlements"][3]["input_tokens"] == usage.input_tokens


def test_overrun():
    scenario = build("inconclusive")
    (step,) = scenario.execution
    step = replace(step, response=replace(step.response, duration_ms=101))
    doc = project(run(replace(scenario, execution=(step,))))
    assert doc["resources"]["elapsed_ms"] == 101
    assert doc["resources"]["wall_overrun"]
    assert doc["resources"]["input_tokens"] == 0
    assert doc["history"]["settlements"][0]["overrun"]


def test_missing_observation_does_not_become_a_result():
    from rootcause.application.execution import ExecutionFailure, ExecutionFailureReason

    scenario = build("operational-failure")
    (step,) = scenario.execution
    unknown = ExecutionFailure(ExecutionFailureReason.UNKNOWN_COMPLETION)
    step = replace(step, response=replace(step.response, observation=unknown))
    doc = project(run(replace(scenario, execution=(step,))))
    assert doc["investigation"]["stopping_reason"] == "unknown_completion"
    assert doc["results"] == []
    assert doc["history"]["settlements"][0]["observation"] == "unknown"
    assert (
        doc["history"]["assessments"][0]["observations"][0]["comparison"]
        == "unresolved"
    )


def test_reject_nonterminal():
    from rootcause.application.snapshots import InvestigationSnapshot
    from rootcause.domain.admission import Admission
    from rootcause.domain.investigation import Investigation
    from rootcause.domain.records import InvestigationRecords

    f = build("supported").fixture
    initial = InvestigationSnapshot(
        InvestigationLifecycle(
            Investigation(investigation_id=f.investigation_id, run_ref=f.run_ref)
        ),
        Admission(
            InvestigationRecords(f.investigation_id, evidence=f.initial_evidence),
            f.limits,
        ),
        f.verification_context,
    )
    with pytest.raises(ValueError, match="terminal"):
        project(initial)


def test_measured_token_overrun():
    scenario = build("supported")
    first, second = scenario.reasoning
    second = replace(
        second, response=replace(second.response, usage=TokenUsage(45, 13))
    )
    report = project(run(replace(scenario, reasoning=(first, second))))
    assert report["resources"]["input_tokens"] == 65
    assert report["resources"]["output_tokens"] == 16
    assert report["history"]["settlements"][-1]["overrun"]
    assert report["findings"]["localization"]["status"] == "supported"


def test_mismatched_observed_metadata_stays_distinct():
    scenario = build("inconclusive")
    (step,) = scenario.execution
    obs = step.response.observation
    changed = replace(obs, identity=replace(obs.identity, revision="other-head"))
    step = replace(step, response=replace(step.response, observation=changed))
    report = project(run(replace(scenario, execution=(step,))))
    assert report["experiments"][0]["revision"] == "head"
    assert (
        report["verification_context"]["observed_identities"][0]["revision"]
        == "other-head"
    )
    assert (
        report["history"]["assessments"][-1]["observations"][0]["reason"] == "identity"
    )


@pytest.mark.parametrize("dimension", ["localization", "mechanism", "remediation"])
def test_published_details_independent_of_history(dimension):
    snapshot = run(build("supported"))
    doc = project(snapshot)
    history = doc["history"]["assessments"][-1][dimension]
    original = deepcopy(history)
    published = doc["findings"][dimension]["details"]
    published["scope"] = "edited"
    published["evidence_refs"].append("new")
    published["limitations"].append("edited")
    assert history == original
    history["reasons"].clear()
    assert published["reasons"] == original["reasons"]
    assert project(snapshot)["findings"][dimension]["details"] == original
