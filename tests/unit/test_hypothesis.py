"""FR-008 / V-FR-008 — structured proposals and typed citations."""

from dataclasses import FrozenInstanceError, replace

import pytest

from rootcause.domain import hypothesis
from rootcause.domain import identifiers as ids
from rootcause.domain.investigation import InvestigationId

OWNER = InvestigationId("a")


@pytest.mark.parametrize(
    "name", ["HypothesisId", "ExperimentId", "ExperimentResultId", "EvidenceId"]
)
def test_record_identity(name):
    cls = getattr(ids, name)
    assert len({cls("one"), cls("one"), cls("two")}) == 2
    assert cls("one") != InvestigationId("one")
    for invalid in ("", " ", " a", "a "):
        with pytest.raises(ValueError):
            cls(invalid)
    with pytest.raises(TypeError):
        cls(1)


def test_proposal():
    first, second = (ids.EvidenceRef(OWNER, ids.EvidenceId(key)) for key in ("b", "a"))
    proposal = hypothesis.Hypothesis(
        hypothesis_id=ids.HypothesisId("h"),
        investigation_id=OWNER,
        claim="wrong total",
        proposed_mechanism="double discount",
        prediction="revert restores total",
    )
    assert proposal.evidence_refs == ()
    cited = replace(proposal, evidence_refs=(first, second))
    assert cited.evidence_refs == (first, second)
    assert cited.prediction == "revert restores total"
    with pytest.raises(FrozenInstanceError):
        cited.claim = "changed"
    for field in ("claim", "proposed_mechanism", "prediction"):
        with pytest.raises(ValueError):
            replace(cited, **{field: " "})
    with pytest.raises(ValueError):
        replace(cited, evidence_refs=(first, first))
    for invalid in ([first], (first.evidence_id,), (proposal,)):
        with pytest.raises(TypeError):
            replace(cited, evidence_refs=invalid)
    with pytest.raises(TypeError):
        replace(cited, hypothesis_id=first.evidence_id)
    with pytest.raises(TypeError):
        ids.EvidenceRef(OWNER, proposal.hypothesis_id)
