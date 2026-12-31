"""FR-003/V-FR-003, NFR-010/V-NFR-010. In-memory context ownership only."""

from dataclasses import replace

import pytest

from rootcause.application import context as c
from rootcause.application import repository_context as rc
from rootcause.application.contracts import CorrelationError
from rootcause.application.ports import RepositoryContextPort
from rootcause.application.reasoning import ReasoningPurpose, ReasoningRequest
from rootcause.domain import repository as r
from rootcause.domain.budget import ModelCall
from rootcause.domain.experiment import Experiment, ExperimentKind, PredictedOutcome
from rootcause.domain.identifiers import ExperimentId
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.records import InvestigationRecords


def request() -> rc.RepositoryContextRequest:
    repo = r.RepositoryId("one")
    pair = r.RevisionPair(
        r.RepositoryRevision(repo, r.CommitId("1" * 40)),
        r.RepositoryRevision(repo, r.CommitId("2" * 40)),
    )
    target = c.TestTarget(
        r.RepositorySourceRef(pair.head, r.RepositoryPath("a/test.py")), "test_f"
    )
    return rc.RepositoryContextRequest(
        InvestigationId("owner"),
        SyntheticRunRef("one", "run", 1),
        c.ContextRequest(pair, target),
    )


def test_missing_context_and_foreign_run() -> None:
    provider: RepositoryContextPort = rc.SelectionProvider()
    req = request()
    reply = provider.collect(req, cancelled=lambda: False, clock=lambda: 0.0)
    rc.validate_response(req, reply)
    with pytest.raises(CorrelationError):
        rc.validate_response(
            replace(req, run_ref=replace(req.run_ref, attempt=2)), reply
        )
    view = rc.RepositoryContextView(reply)
    assert view.selection is not None
    assert view.selection.target.status is c.TargetStatus.NOT_SUPPLIED
    assert not view.evidence
    records = InvestigationRecords(req.investigation_id)
    prompt = ReasoningRequest(
        1,
        ReasoningPurpose.HYPOTHESIZE,
        records,
        ModelCall(1, 1),
        10,
        1,
        1,
        repository_context=view,
    )
    with pytest.raises(CorrelationError):
        replace(prompt, records=InvestigationRecords(InvestigationId("another")))
    plan = Experiment(
        investigation_id=req.investigation_id,
        experiment_id=ExperimentId("x"),
        kind=ExperimentKind.REPRODUCTION,
        revision="foreign",
        test_target_id=rc.target_id(view.target),
        predicted_outcome=PredictedOutcome.TEST_FAILURE,
    )
    with pytest.raises(CorrelationError):
        replace(prompt, records=records.add_experiment(plan))


def test_exact_selector_request_and_cancellation() -> None:
    req = request()
    response = rc.SelectionProvider().collect(
        req, cancelled=lambda: True, clock=lambda: 0.0
    )
    assert rc.RepositoryContextView(response).stop is c.StopReason.CANCELLED
    with pytest.raises(CorrelationError):
        replace(
            response,
            request=replace(
                req, context=replace(req.context, limits=c.ContextLimits(items=1))
            ),
        )
