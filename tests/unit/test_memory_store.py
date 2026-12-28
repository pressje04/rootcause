"""NFR-008/V-NFR-008: single-writer snapshot boundaries."""

from dataclasses import replace

import pytest

from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain.admission import Admission
from rootcause.domain.budget import PILOT, ModelCall
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.identifiers import (
    EvidenceId,
    EvidenceRef,
    ExperimentResultId,
    ExperimentResultRef,
)
from rootcause.domain.investigation import (
    Investigation,
    InvestigationId,
    SyntheticRunRef,
)
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.lifecycle import InvestigationLifecycle
from rootcause.domain.records import InvestigationRecords
from rootcause.domain.verification import Identity, VerificationContext, verify

OWNER = InvestigationId("one")
OTHER = InvestigationId("two")
EVENT = dict(actor="test", reason="fixture")


def snapshot(owner=OWNER):
    inv = Investigation(
        investigation_id=owner, run_ref=SyntheticRunRef("repo", "run", 1)
    )
    ci = Evidence(
        investigation_id=owner,
        evidence_id=EvidenceId("ci"),
        kind=EvidenceKind.CI,
        source_ref=SourceRef(owner, "log"),
        observation="failed",
    )
    records = InvestigationRecords(owner, evidence=(ci,))
    context = VerificationContext(
        EvidenceRef(owner, ci.evidence_id),
        "head",
        "base",
        "test",
        "failure",
        "env",
        None,
    )
    return InvestigationSnapshot(
        InvestigationLifecycle(inv), Admission(records, PILOT), context
    )


def test_cross_owner():
    a, b = snapshot(), snapshot(OTHER)
    for field in ("lifecycle", "admission", "verification_context"):
        with pytest.raises(ValueError):
            replace(a, **{field: getattr(b, field)})


def test_orphan_identity():
    s = snapshot()
    unknown = Identity(
        ExperimentResultRef(OWNER, ExperimentResultId("missing")),
        "head",
        "test",
        None,
        "env",
    )
    with pytest.raises(ValueError):
        replace(
            s,
            verification_context=replace(s.verification_context, executions=(unknown,)),
        )


def test_missing_ci():
    s = snapshot()
    with pytest.raises(ValueError):
        replace(
            s,
            verification_context=replace(
                s.verification_context, ci=EvidenceRef(OWNER, EvidenceId("missing"))
            ),
        )


def test_pending_requires_running_snapshot():
    s = snapshot()
    life = (
        s.lifecycle.start(**EVENT)
        .advance(Phase.REPRODUCING, **EVENT)
        .advance(Phase.HYPOTHESIZING, **EVENT)
    )
    admission = s.admission.model_call(life.investigation, ModelCall(1, 2), 0).state
    active = replace(s, lifecycle=life, admission=admission)
    for closed in (
        s.lifecycle,
        life.cancel(**EVENT),
        life.fail(**EVENT),
        life.advance(Phase.FINALIZING, **EVENT).complete(
            verify(admission, s.verification_context).diagnostic_outcome, **EVENT
        ),
    ):
        with pytest.raises(ValueError):
            replace(active, lifecycle=closed)


def test_assessment_validation():
    s = snapshot()
    b = snapshot(OTHER)
    with pytest.raises(TypeError):
        replace(s, assessments=[])
    with pytest.raises(ValueError):
        replace(s, assessments=(verify(b.admission, b.verification_context),))


def test_retention_is_instance_local():
    from rootcause.adapters.memory import InMemoryInvestigationStore

    store = InMemoryInvestigationStore()
    other = InMemoryInvestigationStore()
    s = snapshot()
    assert store.load(OWNER) is None
    store.save(s)
    store.save(snapshot(OTHER))
    prior = store.load(OWNER)
    newer = replace(s, lifecycle=s.lifecycle.start(**EVENT))
    store.save(newer)
    assert prior is s and not prior.lifecycle.history
    assert store.load(OWNER) is newer
    assert store.load(OTHER).investigation_id == OTHER
    assert other.load(OWNER) is None
    with pytest.raises(TypeError):
        store.save(s.admission)
