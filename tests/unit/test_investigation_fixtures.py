"""FR-009/V-FR-009 trusted physical actions."""

from dataclasses import replace

import pytest

from rootcause.application.fixtures import (
    InvestigationFixture,
    PermittedProbe,
    RetryPolicy,
)
from rootcause.domain.budget import PILOT, ModelCall
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import Experiment
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.identifiers import EvidenceId, EvidenceRef, ExperimentId
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.verification import VerificationContext

OWNER = InvestigationId("unit")
CI = Evidence(
    investigation_id=OWNER,
    evidence_id=EvidenceId("ci"),
    kind=EvidenceKind.CI,
    source_ref=SourceRef(OWNER, "job"),
    observation="failure",
)
CTX = VerificationContext(
    EvidenceRef(OWNER, CI.evidence_id),
    "head",
    "base",
    "test",
    "failure",
    "linux",
    "bundle",
)
PLAN = Experiment(
    investigation_id=OWNER,
    experiment_id=ExperimentId("repro"),
    kind=K.REPRODUCTION,
    revision="head",
    test_target_id="test",
    predicted_outcome=P.TEST_FAILURE,
)
BASE = replace(
    PLAN,
    experiment_id=ExperimentId("base"),
    kind=K.BASELINE,
    revision="base",
    predicted_outcome=P.PASS,
)
PROBE = PermittedProbe("head", "test", "probe")


def valid():
    return InvestigationFixture(
        investigation_id=OWNER,
        run_ref=SyntheticRunRef("repo", "job", 1),
        initial_evidence=(CI,),
        verification_context=CTX,
        limits=PILOT,
        reproduction=PLAN,
        baseline=BASE,
        model_call=ModelCall(10, 5),
        execution_duration_ms=20,
        permitted_probes=(PROBE,),
    )


@pytest.mark.parametrize(
    "changes",
    [
        dict(initial_evidence=[]),
        dict(initial_evidence=()),
        dict(initial_evidence=(CI, CI)),
        dict(investigation_id=InvestigationId("other")),
        dict(reproduction=BASE),
        dict(baseline=None),
        dict(baseline=replace(BASE, revision="head")),
        dict(baseline=replace(BASE, experiment_id=PLAN.experiment_id)),
        dict(localization_plans=(PLAN,)),
        dict(execution_duration_ms=True),
        dict(execution_duration_ms=0),
        dict(permitted_probes=(PROBE, PROBE)),
        dict(permitted_probes=(replace(PROBE, revision="other"),)),
        dict(permitted_probes=(replace(PROBE, intervention_fingerprint="bundle"),)),
        dict(expectations=[True]),
    ],
)
def test_malformed_fixture(changes):
    with pytest.raises((TypeError, ValueError)):
        replace(valid(), **changes)


def test_missing_baseline_is_allowed():
    assert (
        replace(
            valid(), baseline=None, verification_context=replace(CTX, baseline=None)
        ).baseline
        is None
    )


@pytest.mark.parametrize(
    "args",
    [
        (-1, ()),
        (True, ()),
        (2, [O.TIMEOUT]),
        (1, (O.PASS,)),
        (1, (O.CANCELLED,)),
        (1, (O.TEST_FAILURE,)),
    ],
)
def test_invalid_retry_policy(args):
    with pytest.raises((ValueError, TypeError)):
        RetryPolicy(*args)


def test_false_baseline_cannot_bypass_validation():
    with pytest.raises(TypeError):
        replace(valid(), baseline=False)
