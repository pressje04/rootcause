"""NFR-008 / V-NFR-008 — structural provenance."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.domain import evidence as ev
from rootcause.domain.identifiers import (
    EvidenceId,
    ExperimentResultId,
    ExperimentResultRef,
)
from rootcause.domain.investigation import InvestigationId

OWNER = InvestigationId("a")


def source_evidence():
    return ev.Evidence(
        evidence_id=EvidenceId("v"),
        investigation_id=OWNER,
        kind=ev.EvidenceKind.SOURCE,
        observation="two calls",
        source_ref=ev.SourceRef(OWNER, "fixture-green:pricing"),
    )


@pytest.mark.parametrize("kind", ["SOURCE", "CI", "EXECUTION"])
@pytest.mark.parametrize("source", [False, True])
@pytest.mark.parametrize("result", [False, True])
def test_provenance(kind, source, result):
    initial = source_evidence()
    fields = dict(
        kind=ev.EvidenceKind[kind],
        source_ref=initial.source_ref if source else None,
        result_ref=ExperimentResultRef(OWNER, ExperimentResultId("r"))
        if result
        else None,
    )
    if (source, result) == (kind != "EXECUTION", kind == "EXECUTION"):
        assert replace(initial, **fields).kind.name == kind
    else:
        with pytest.raises(ValueError):
            replace(initial, **fields)


def test_source_and_observation():
    item = source_evidence()
    with pytest.raises(ValueError):
        replace(
            item, source_ref=ev.SourceRef(InvestigationId("b"), "fixture-green:pricing")
        )
    with pytest.raises(ValueError):
        ev.SourceRef(OWNER, " ")
    with pytest.raises(ValueError):
        replace(item, observation=" ")
    with pytest.raises(TypeError):
        replace(item, source_ref="fixture")
    with pytest.raises(FrozenInstanceError):
        item.observation = "changed"
