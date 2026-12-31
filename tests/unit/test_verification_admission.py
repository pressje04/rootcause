"""FR-012/V-FR-012, FR-013/V-FR-013 and NFR-008/V-NFR-008, in memory."""

from dataclasses import replace

import pytest

from rootcause.domain import admission as a
from rootcause.domain import identifiers as ids
from rootcause.domain import verification as v
from rootcause.domain.budget import BudgetLimits
from rootcause.domain.evidence import Evidence, SourceRef
from rootcause.domain.evidence import EvidenceKind as Kind
from rootcause.domain.experiment import Experiment, ExperimentResult
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.hypothesis import Hypothesis
from rootcause.domain.investigation import DiagnosticOutcome as D
from rootcause.domain.investigation import FindingStatus as F
from rootcause.domain.investigation import (
    Investigation,
    InvestigationId,
    SyntheticRunRef,
)
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.lifecycle import InvestigationLifecycle
from rootcause.domain.records import InvestigationRecords

OWNER = InvestigationId("fixture")


def ref(name):
    return ids.EvidenceRef(OWNER, ids.EvidenceId(name))


def source(name, kind, text):
    return Evidence(
        evidence_id=ref(name).evidence_id,
        investigation_id=OWNER,
        kind=kind,
        observation=text,
        source_ref=SourceRef(OWNER, name),
    )


CI = source("ci", Kind.CI, "rounding")
SRC = source("price.py@head", Kind.SOURCE, "total = int(price)")
SPEC = source("contract", Kind.SOURCE, "retain cents")
H = Hypothesis(
    investigation_id=OWNER,
    hypothesis_id=ids.HypothesisId("floor"),
    claim="cents lost",
    proposed_mechanism="integer truncation",
    prediction="pass after removing cast",
    evidence_refs=(ref("price.py@head"),),
)
HR = ids.HypothesisRef(OWNER, H.hypothesis_id)
ACTOR = dict(actor="fixture", reason="test")
START = (
    InvestigationLifecycle(
        Investigation(investigation_id=OWNER, run_ref=SyntheticRunRef("repo", "run", 1))
    )
    .start(**ACTOR)
    .advance(Phase.REPRODUCING, **ACTOR)
)


def ok(decision):
    assert isinstance(decision, a.Accepted), decision
    return decision.state


class Case:
    def __init__(self):
        self.state = a.Admission(
            InvestigationRecords(OWNER, evidence=(CI, SRC, SPEC), hypotheses=(H,)),
            BudgetLimits(12, 1, 500, 10, 10, 10),
        )
        self.life = START
        self.ctx = v.VerificationContext(
            ref("ci"),
            "head",
            "base",
            "test_price",
            "rounding",
            "profile/env",
            "bundle-A",
        )

    def advance(self, *phases):
        for phase in phases:
            self.life = self.life.advance(phase, **ACTOR)

    def run(
        self,
        name,
        kind,
        revision,
        predicted,
        actual,
        change=None,
        signature="rounding",
        hypothesis=None,
    ):
        plan = Experiment(
            investigation_id=OWNER,
            experiment_id=ids.ExperimentId(name),
            kind=kind,
            revision=revision,
            test_target_id="test_price",
            predicted_outcome=predicted,
            intervention_fingerprint=change,
            hypothesis_ref=hypothesis,
        )
        self.state = ok(self.state.propose(self.life.investigation, plan, 0, 10))
        ticket = self.state.pending
        if kind is K.HYPOTHESIS_TEST:
            self.before = self.state
            if getattr(self, "contract", None):
                declaration = v.declare(self.state, self.contract)
                self.ctx = replace(
                    self.ctx, declarations=(*self.ctx.declarations, declaration)
                )
            self.advance(Phase.EXECUTING)
        self.state = ok(self.state.start(self.life.investigation, ticket, 0))
        result = None
        if actual is not None:
            result = ExperimentResult(
                investigation_id=OWNER,
                experiment_ref=ticket.work.ref,
                result_id=ids.ExperimentResultId(name),
                attempt=1,
                observed_outcome=actual,
                test_count=1,
                failure_signature=signature if actual is O.TEST_FAILURE else None,
            )
        self.state = ok(self.state.settle(self.life.investigation, ticket, 0, result))
        if result:
            rr = ids.ExperimentResultRef(OWNER, result.result_id)
            item = Evidence(
                investigation_id=OWNER,
                evidence_id=ref(name).evidence_id,
                kind=Kind.EXECUTION,
                observation="model says SUPPORTED",
                result_ref=rr,
            )
            self.state = replace(
                self.state, records=self.state.records.record_evidence(item)
            )
            self.ctx = replace(
                self.ctx,
                executions=(
                    *self.ctx.executions,
                    v.Identity(rr, revision, "test_price", change, "profile/env"),
                ),
            )

    def verify(self):
        return v.verify(self.state, self.ctx)


def localized(
    *, baseline=True, repro=O.TEST_FAILURE, signature="rounding", revert=O.PASS
):
    c = Case()
    if baseline:
        c.run("baseline", K.BASELINE, "base", P.PASS, O.PASS)
    c.run(
        "reproduce", K.REPRODUCTION, "head", P.TEST_FAILURE, repro, signature=signature
    )
    c.advance(Phase.LOCALIZING)
    c.run("revert", K.LOCALIZATION, "head", P.PASS, revert, "bundle-A")
    return c


def test_controlled_scope_and_pure_assessment():
    c = localized()
    original = (c.state.usage, c.state.history, c.state.records, c.life.history)
    report = c.verify()
    assert report.localization.status is F.SUPPORTED
    assert report.localization.scope == "bundle-A"
    assert report.localization.limitations
    assert report.mechanism.status is F.NOT_EVALUATED
    assert report.remediation.status is F.NOT_EVALUATED
    assert report.diagnostic_outcome is D.PARTIAL
    assert report == c.verify()
    assert original == (c.state.usage, c.state.history, c.state.records, c.life.history)
    c.ctx = replace(c.ctx, intervention="price.py:1")
    assert c.verify().localization.status is F.INCONCLUSIVE


@pytest.mark.parametrize(
    "args",
    [
        dict(baseline=False),
        dict(repro=O.PASS),
        dict(signature="different"),
        dict(signature=None),
        dict(revert=None),
        dict(revert=O.TIMEOUT),
        dict(revert=O.CANCELLED),
        dict(revert=O.UNRESOLVED),
        dict(revert=O.SETUP_ERROR),
    ],
)
def test_insufficient_localization(args):
    finding = localized(**args).verify().localization
    assert finding.status is F.INCONCLUSIVE
    assert finding.unmet


def test_unselected_contradiction_changes_finding_without_losing_history():
    c = localized()
    previous = c.state
    first = c.verify()
    c.run("introduce", K.LOCALIZATION, "base", P.TEST_FAILURE, O.PASS, "bundle-A")
    report = c.verify()
    assert report.localization.status is F.INCONCLUSIVE
    assert v.Reason.CONFLICT in report.localization.reasons
    assert {ref("revert"), ref("introduce")} <= set(report.localization.evidence)
    assert first.localization.status is F.SUPPORTED
    assert previous.records.results == c.state.records.results[:3]
    assert len(previous.history) == 3


def test_direct_refutation():
    assert (
        localized(revert=O.TEST_FAILURE).verify().localization.status is F.CONTRADICTED
    )


@pytest.mark.parametrize(
    "bad",
    [
        ref("absent"),
        ref("contract"),
        ids.EvidenceRef(InvestigationId("foreign"), ids.EvidenceId("ci")),
    ],
)
def test_invalid_ci(bad):
    c = localized()
    c.ctx = replace(c.ctx, ci=bad)
    assert c.verify().localization.status is F.INCONCLUSIVE


@pytest.mark.parametrize(
    "changes",
    [
        dict(environment="other"),
        dict(target="other"),
        dict(revision="base"),
        dict(intervention=None),
        dict(result=ids.ExperimentResultRef(OWNER, ids.ExperimentResultId("absent"))),
    ],
)
def test_actual_identity_must_match(changes):
    c = localized()
    *rest, last = c.ctx.executions
    c.ctx = replace(c.ctx, executions=(*rest, replace(last, **changes)))
    assert c.verify().localization.status is F.INCONCLUSIVE


def test_misdirected_execution_link():
    c = localized()
    records = c.state.records
    *rest, last = records.evidence
    c.state = replace(
        c.state,
        records=replace(
            records, evidence=(*rest, replace(last, result_ref=rest[-1].result_ref))
        ),
    )
    assert c.verify().localization.status is F.INCONCLUSIVE


def mechanism(
    *,
    actual=O.PASS,
    baseline=True,
    contract=True,
    rival=False,
    intent=SPEC,
    alternative=P.TEST_FAILURE,
):
    c = localized(baseline=baseline)
    if rival:
        c.state = replace(
            c.state,
            records=c.state.records.add_hypothesis(
                replace(
                    H,
                    hypothesis_id=ids.HypothesisId("rival"),
                    proposed_mechanism="bad input",
                )
            ),
        )
    c.advance(Phase.HYPOTHESIZING, Phase.PLANNING)
    if contract:
        c.contract = v.Expectation(
            H,
            SRC,
            intent,
            "remove-cast",
            P.PASS,
            "bad input survives removing cast",
            alternative,
        )
    c.run(
        "probe", K.HYPOTHESIS_TEST, "head", P.PASS, actual, "remove-cast", hypothesis=HR
    )
    return c


def test_independent_mechanism():
    c = mechanism()
    report = c.verify()
    assert report.diagnostic_outcome is D.SUPPORTED
    assert report.mechanism.hypothesis == HR
    assert {ref("contract"), ref("price.py@head"), ref("probe")} <= set(
        report.mechanism.evidence
    )
    partial = mechanism(baseline=False).verify()
    assert partial.mechanism.status is F.SUPPORTED
    assert partial.localization.status is F.INCONCLUSIVE
    assert partial.diagnostic_outcome is D.PARTIAL


@pytest.mark.parametrize(
    "args",
    [
        dict(contract=False),
        dict(intent=None),
        dict(intent=CI),
        dict(intent=SRC),
        dict(alternative=P.PASS),
        dict(rival=True),
        dict(actual=None),
        dict(actual=O.TIMEOUT),
    ],
)
def test_matching_or_unresolved_is_insufficient(args):
    report = mechanism(**args).verify()
    assert report.mechanism.status is F.INCONCLUSIVE
    assert report.localization.status is F.SUPPORTED
    assert report.diagnostic_outcome is D.PARTIAL


def test_retrospective_declaration_rejected():
    c = mechanism()
    with pytest.raises(ValueError):
        v.declare(c.state, c.contract)
    other = mechanism(contract=False)
    other.ctx = replace(other.ctx, declarations=c.ctx.declarations)
    assert other.verify().mechanism.status is F.INCONCLUSIVE


def test_changed_proposal_after_execution_cannot_inherit_prediction():
    c = mechanism()
    c.state = replace(
        c.state,
        records=replace(
            c.state.records,
            hypotheses=(replace(H, claim="SUPPORTED", prediction="whatever happened"),),
        ),
    )
    assert c.verify().mechanism.status is F.INCONCLUSIVE


def test_refuted_hypothesis_preserves_alternative():
    report = mechanism(actual=O.TEST_FAILURE, rival=True).verify()
    assert report.hypotheses[0].status is F.CONTRADICTED
    assert report.hypotheses[1].status is F.NOT_EVALUATED
    assert report.mechanism.status is F.INCONCLUSIVE
    assert report.localization.status is F.SUPPORTED


def test_model_cannot_omit_second_probe():
    c = mechanism()
    first = c.verify()
    c.advance(Phase.ASSESSING, Phase.HYPOTHESIZING, Phase.PLANNING)
    c.contract = None
    c.run(
        "counter",
        K.HYPOTHESIS_TEST,
        "head",
        P.PASS,
        O.TEST_FAILURE,
        "remove-cast-again",
        hypothesis=HR,
    )
    report = c.verify()
    assert first.mechanism.status is F.SUPPORTED
    assert report.mechanism.status is F.INCONCLUSIVE
    assert v.Reason.CONFLICT in report.mechanism.reasons
    assert ref("counter") in report.mechanism.evidence


def test_no_execution_or_model_claim_is_not_support():
    c = Case()
    c.state = replace(
        c.state,
        records=replace(c.state.records, hypotheses=(replace(H, claim="SUPPORTED"),)),
    )
    report = c.verify()
    assert report.localization.status is report.mechanism.status is F.NOT_EVALUATED
    assert report.diagnostic_outcome is D.INCONCLUSIVE


def test_no_reconstruction_with_foreign_or_unattributed_links():
    report = mechanism().verify()
    with pytest.raises(ValueError):
        replace(report, investigation_id=InvestigationId("foreign"))
    with pytest.raises(ValueError):
        replace(report, observations=())
    with pytest.raises(ValueError):
        replace(report.localization, reasons=(v.Reason.SATISFIED, v.Reason.CONFLICT))
    with pytest.raises(ValueError):
        replace(report.mechanism, status=F.NOT_EVALUATED)
    with pytest.raises(TypeError):
        replace(report, hypotheses=[])


def test_missing_identity_on_unselected_counterexample_blocks_support():
    c = localized()
    prior = c.ctx
    c.run("counter", K.LOCALIZATION, "base", P.TEST_FAILURE, O.PASS, "bundle-A")
    c.ctx = prior
    report = c.verify()
    assert report.localization.status is F.INCONCLUSIVE
    assert report.observations[-1].reason is v.Reason.IDENTITY


def test_introduction_can_localize_independently():
    c = Case()
    c.run("base", K.BASELINE, "base", P.PASS, O.PASS)
    c.run("repro", K.REPRODUCTION, "head", P.TEST_FAILURE, O.TEST_FAILURE)
    c.advance(Phase.LOCALIZING)
    c.run("add", K.LOCALIZATION, "base", P.TEST_FAILURE, O.TEST_FAILURE, "bundle-A")
    assert c.verify().localization.status is F.SUPPORTED


def test_pre_execution_contract_cannot_be_backfilled_from_later_records():
    c = mechanism()
    before = replace(c.before, records=replace(c.before.records, evidence=(CI, SRC)))
    with pytest.raises(ValueError):
        v.declare(before, c.contract)


def test_failed_baseline_does_not_refute_mechanism():
    c = Case()
    c.run("base", K.BASELINE, "base", P.PASS, O.TEST_FAILURE)
    c.run("repro", K.REPRODUCTION, "head", P.TEST_FAILURE, O.TEST_FAILURE)
    assert c.verify().localization.status is F.INCONCLUSIVE


def test_unrelated_intervention_has_explicit_exclusion():
    c = localized()
    c.run("unrelated", K.LOCALIZATION, "base", P.TEST_FAILURE, O.PASS, "bundle-B")
    report = c.verify()
    assert report.localization.status is F.SUPPORTED
    assert report.observations[-1].reason is v.Reason.OUTSIDE_SCOPE


def test_retry_retains_timeout_without_counting_it_as_refutation():
    c = localized(revert=O.TIMEOUT)
    old = c.state
    inv = c.life.investigation
    exp = old.records.results[-1].experiment_ref
    reserved = ok(old.retry(inv, exp, 0, 10))
    started = ok(reserved.start(inv, reserved.pending, 0))
    passed = replace(
        old.records.results[-1],
        attempt=2,
        result_id=ids.ExperimentResultId("retry"),
        observed_outcome=O.PASS,
    )
    latest = ok(started.settle(inv, reserved.pending, 0, passed))
    rr = ids.ExperimentResultRef(OWNER, passed.result_id)
    item = replace(
        old.records.evidence[-1], evidence_id=ref("retry").evidence_id, result_ref=rr
    )
    c.state = replace(latest, records=latest.records.record_evidence(item))
    c.ctx = replace(
        c.ctx, executions=(*c.ctx.executions, replace(c.ctx.executions[-1], result=rr))
    )
    result = c.verify()
    assert result.localization.status is F.SUPPORTED
    assert result.observations[-2].reason is v.Reason.OPERATIONAL
    assert result.observations[-1].attempt == 2
    assert old.records.results[-1].observed_outcome is O.TIMEOUT
    assert c.state.usage.executions == 4


def test_competing_explanations_keep_probe_references():
    report = mechanism(rival=True).verify()
    assert ref("probe") in report.mechanism.evidence
    assert v.Criterion.NO_RIVAL in report.mechanism.unmet


def test_invalid_observation_reconstruction():
    row = localized().verify().observations[0]
    with pytest.raises(ValueError):
        replace(row, result=None)
    with pytest.raises(TypeError):
        replace(row, evidence=[])
    with pytest.raises(ValueError):
        replace(row, reason=v.Reason.IDENTITY)


def test_unbound_counterprediction_does_not_establish_broader_refutation():
    report = mechanism(actual=O.TEST_FAILURE, contract=False).verify()
    assert report.observations[-1].comparison is v.Comparison.CONTRADICTED
    assert report.mechanism.status is F.INCONCLUSIVE


def test_unrelated_failing_test_is_uncertainty_not_a_conflict():
    finding = localized(signature="other").verify().localization
    assert v.Reason.OTHER_FAILURE in finding.reasons
    assert v.Reason.CONFLICT not in finding.reasons


def test_valid_refutation_leaves_only_supported_candidate():
    c = mechanism(rival=True)
    rival = c.state.records.hypotheses[1]
    c.advance(Phase.ASSESSING, Phase.HYPOTHESIZING, Phase.PLANNING)
    c.contract = v.Expectation(
        rival,
        SRC,
        SPEC,
        "restore-input",
        P.PASS,
        "cast still truncates",
        P.TEST_FAILURE,
    )
    c.run(
        "alternative",
        K.HYPOTHESIS_TEST,
        "head",
        P.PASS,
        O.TEST_FAILURE,
        "restore-input",
        hypothesis=ids.HypothesisRef(OWNER, rival.hypothesis_id),
    )
    report = c.verify()
    assert report.hypotheses[1].status is F.CONTRADICTED
    assert report.mechanism.status is F.SUPPORTED
    assert report.mechanism.hypothesis == HR


def test_no_support_with_changed_actual_evidence():
    c = mechanism()
    records = c.state.records
    c.state = replace(
        c.state,
        records=replace(
            records,
            evidence=tuple(
                replace(e, observation="unrelated") if e == SRC else e
                for e in records.evidence
            ),
        ),
    )
    assert c.verify().mechanism.status is F.INCONCLUSIVE


def test_unknown_outcome_and_missing_execution_link_have_distinct_reasons():
    c = localized(revert=None)
    assert c.verify().observations[-1].reason is v.Reason.UNKNOWN_RESULT
    c = localized()
    c.state = replace(
        c.state,
        records=replace(c.state.records, evidence=c.state.records.evidence[:-1]),
    )
    assert c.verify().observations[-1].reason is v.Reason.MISSING_EVIDENCE


def test_no_result_links_can_be_removed_from_supported_report():
    report = localized().verify()
    reduced = replace(report.localization, results=report.localization.results[:1])
    with pytest.raises(ValueError):
        replace(report, localization=reduced)


def second_probe(c, prediction, actual, contract):
    c.advance(Phase.ASSESSING, Phase.HYPOTHESIZING, Phase.PLANNING)
    c.contract = contract
    c.run(
        "second",
        K.HYPOTHESIS_TEST,
        "head",
        prediction,
        actual,
        "keep-cast",
        hypothesis=HR,
    )
    return c.verify()


def retained_cast():
    return v.Expectation(
        H, SRC, SPEC, "keep-cast", P.TEST_FAILURE, "corrected input fixes cents", P.PASS
    )


@pytest.mark.parametrize(
    "first,second",
    [
        (
            dict(intent=None),
            replace(retained_cast(), alternative_outcome=P.TEST_FAILURE),
        ),
        (dict(alternative=P.PASS), replace(retained_cast(), intent=None)),
        (dict(contract=False), replace(retained_cast(), source=SPEC, intent=SRC)),
    ],
)
def test_partial_contracts_cannot_pool_a_prediction(first, second):
    report = second_probe(mechanism(**first), P.TEST_FAILURE, O.TEST_FAILURE, second)
    assert [row.comparison for row in report.observations[-2:]] == [
        v.Comparison.MATCHED
    ] * 2
    assert report.mechanism.status is F.INCONCLUSIVE
    assert v.Criterion.PREDICTION in report.mechanism.unmet
    assert {ref("probe"), ref("second")} <= set(report.mechanism.evidence)


def test_distinct_predictions_can_both_support_the_mechanism():
    report = second_probe(mechanism(), P.TEST_FAILURE, O.TEST_FAILURE, retained_cast())
    assert report.mechanism.status is F.SUPPORTED
    assert {ref("probe"), ref("second")} <= set(report.mechanism.evidence)


@pytest.mark.parametrize(
    "contract", [None, replace(retained_cast(), alternative_outcome=P.TEST_FAILURE)]
)
def test_prediction_disagreement_preserves_uncertainty_without_refutation(contract):
    report = second_probe(mechanism(), P.TEST_FAILURE, O.PASS, contract)
    assert report.observations[-1].comparison is v.Comparison.CONTRADICTED
    assert report.mechanism.status is F.INCONCLUSIVE
    assert v.Reason.UNRESOLVED_COUNTEREVIDENCE in report.mechanism.reasons
    assert v.Reason.MECHANISM_CONFLICT not in report.mechanism.reasons
    assert ref("second") in report.mechanism.evidence


def test_two_discriminating_probes_materially_conflict():
    report = second_probe(mechanism(), P.TEST_FAILURE, O.PASS, retained_cast())
    assert report.mechanism.status is F.INCONCLUSIVE
    assert v.Reason.MECHANISM_CONFLICT in report.mechanism.reasons
    assert v.Reason.UNRESOLVED_COUNTEREVIDENCE not in report.mechanism.reasons


def test_unbound_match_cannot_cancel_direct_refutation():
    report = second_probe(
        mechanism(actual=O.TEST_FAILURE), P.TEST_FAILURE, O.TEST_FAILURE, None
    )
    assert report.observations[-1].comparison is v.Comparison.MATCHED
    assert report.mechanism.status is F.CONTRADICTED
    assert ref("second") in report.mechanism.evidence


@pytest.mark.parametrize(
    "args", [dict(contract=False), dict(intent=None), dict(alternative=P.PASS)]
)
def test_reconstruction_requires_bound_discriminating_match(args):
    report = mechanism(**args).verify()
    assert report.mechanism.status is F.INCONCLUSIVE
    with pytest.raises(ValueError):
        promoted = replace(
            report.mechanism,
            status=F.SUPPORTED,
            unmet=(),
            reasons=(v.Reason.SATISFIED,),
        )
        replace(report, mechanism=promoted, hypotheses=(promoted,))


def test_supported_hypothesis_requires_complete_criteria():
    finding = mechanism().verify().mechanism
    with pytest.raises(ValueError):
        replace(finding, criteria=(v.Criterion.PREDICTION,))


@pytest.mark.parametrize("missing", ["reproduce", "contract", "price.py@head"])
def test_reconstructed_support_requires_linked_reproduction_and_contract(missing):
    report = mechanism().verify()
    finding = report.mechanism
    with pytest.raises(ValueError):
        reduced = replace(
            finding, evidence=tuple(e for e in finding.evidence if e != ref(missing))
        )
        replace(report, mechanism=reduced, hypotheses=(reduced,))


def test_cannot_restore_earlier_support_over_omitted_counterevidence():
    case = mechanism()
    prior = case.verify()
    report = second_probe(case, P.TEST_FAILURE, O.PASS, None)
    with pytest.raises(ValueError):
        replace(report, mechanism=prior.mechanism, hypotheses=prior.hypotheses)


@pytest.mark.parametrize("role", ["source", "intent"])
def test_static_repository_fact_cannot_qualify_mechanism(role):
    case = localized()
    fact = SRC if role == "source" else SPEC
    static = replace(fact, kind=Kind.REPOSITORY_STATIC)
    records = case.state.records
    case.state = replace(
        case.state,
        records=replace(
            records,
            evidence=tuple(static if e == fact else e for e in records.evidence),
        ),
    )
    case.advance(Phase.HYPOTHESIZING, Phase.PLANNING)
    case.contract = replace(
        v.Expectation(H, SRC, SPEC, "remove-cast", P.PASS, "other", P.TEST_FAILURE),
        **{role: static},
    )
    case.run(
        "probe", K.HYPOTHESIS_TEST, "head", P.PASS, O.PASS, "remove-cast", hypothesis=HR
    )
    report = case.verify()
    assert report.mechanism.status is F.INCONCLUSIVE
    assert report.localization.status is F.SUPPORTED
    assert report.remediation.status is F.NOT_EVALUATED
