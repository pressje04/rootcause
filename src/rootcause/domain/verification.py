"""Scoped M1 verification. Only the boundary reads Admission.

Trusted fixture code supplies normalized CI identity, profile/environment digests,
observed execution identities and a behavioral contract derived independently
from the referenced specification and source. Never populate these from model
output. Neither semantic truth nor execution authenticity can be inferred from
opaque references. A reservation binds the declared plan, but retained snapshots
can be replayed by Python callers: chronology requires one authoritative timeline.
"""

from dataclasses import InitVar, dataclass, field
from enum import Enum, auto

from .admission import Admission, Execution, Reservation, Settlement
from .evidence import Evidence, EvidenceKind
from .experiment import Experiment, ExperimentResult
from .experiment import ExperimentKind as K
from .experiment import ObservedOutcome as O
from .experiment import PredictedOutcome as P
from .hypothesis import Hypothesis
from .identifiers import (
    EvidenceRef,
    ExperimentResultRef,
    HypothesisRef,
    require_text,
    require_type,
)
from .investigation import DiagnosticOutcome as D
from .investigation import FindingStatus as F
from .investigation import InvestigationId
from .records import InvestigationRecords


class Comparison(Enum):
    MATCHED = auto()
    CONTRADICTED = auto()
    UNRESOLVED = auto()


def compare(
    prediction: P, actual: O | None, signature: str | None, target: str
) -> Comparison:
    require_type(prediction, P, "prediction")
    if actual is O.PASS:
        observed = P.PASS
    elif actual is O.TEST_FAILURE and target and signature == target:
        observed = P.TEST_FAILURE
    else:
        return Comparison.UNRESOLVED
    return Comparison.MATCHED if prediction is observed else Comparison.CONTRADICTED


def aggregate(localization: F, mechanism: F) -> D:
    require_type(localization, F, "localization")
    require_type(mechanism, F, "mechanism")
    return (D.INCONCLUSIVE, D.PARTIAL, D.SUPPORTED)[
        (localization, mechanism).count(F.SUPPORTED)
    ]


class Criterion(Enum):
    REPRODUCTION = auto()
    BASELINE = auto()
    INTERVENTION = auto()
    SOURCE = auto()
    INTENT = auto()
    DISCRIMINATOR = auto()
    PREDICTION = auto()
    NO_RIVAL = auto()
    CONSISTENCY = auto()


class Reason(Enum):
    DISABLED = auto()
    NO_EXECUTION = auto()
    INVALID_CI = auto()
    IDENTITY = auto()
    OUTSIDE_SCOPE = auto()
    MISSING_EVIDENCE = auto()
    UNKNOWN_RESULT = auto()
    OTHER_FAILURE = auto()
    OPERATIONAL = auto()
    CONFLICT = auto()
    REFUTED = auto()
    INSUFFICIENT = auto()
    SATISFIED = auto()
    UNRESOLVED_COUNTEREVIDENCE = auto()
    MECHANISM_CONFLICT = auto()


@dataclass(frozen=True, slots=True)
class FindingAssessment:
    status: F
    criteria: tuple[Criterion, ...]
    unmet: tuple[Criterion, ...]
    evidence: tuple[EvidenceRef, ...]
    results: tuple[ExperimentResultRef, ...]
    reasons: tuple[Reason, ...]
    scope: str
    limitations: tuple[str, ...]
    hypothesis: HypothesisRef | None = None

    def __post_init__(self) -> None:
        require_type(self.status, F, "status")
        for items, kind in (
            (self.criteria, Criterion),
            (self.unmet, Criterion),
            (self.evidence, EvidenceRef),
            (self.results, ExperimentResultRef),
            (self.reasons, Reason),
            (self.limitations, str),
        ):
            require_type(items, tuple, "assessment")
            for item in items:
                require_type(item, kind, "assessment item")
        require_text(self.scope, "scope")
        if self.hypothesis is not None:
            require_type(self.hypothesis, HypothesisRef, "hypothesis")
        if (
            not self.limitations
            or (Reason.SATISFIED in self.reasons) != (self.status is F.SUPPORTED)
            or (Reason.REFUTED in self.reasons) != (self.status is F.CONTRADICTED)
        ):
            raise ValueError("inconsistent finding reasons")
        if self.status is F.NOT_EVALUATED and not {
            Reason.NO_EXECUTION,
            Reason.DISABLED,
        }.intersection(self.reasons):
            raise ValueError("expected no evaluation")
        if not self.reasons or not set(self.unmet) <= set(self.criteria):
            raise ValueError("invalid criteria or reasons")
        if self.status in (F.SUPPORTED, F.CONTRADICTED) and not (
            self.criteria and self.results and self.evidence and self.scope
        ):
            raise ValueError("decisive findings require evidence")
        if self.status is F.SUPPORTED and (
            self.unmet
            or self.criteria != (_MECHANISM if self.hypothesis else _LOCALIZATION)
            or any(
                reason
                not in (
                    Reason.SATISFIED,
                    Reason.OPERATIONAL,
                    Reason.UNKNOWN_RESULT,
                    Reason.OUTSIDE_SCOPE,
                )
                for reason in self.reasons
            )
        ):
            raise ValueError("unmet criteria")
        if self.status is F.CONTRADICTED and Reason.REFUTED not in self.reasons:
            raise ValueError("missing contradiction")
        if self.status is F.INCONCLUSIVE and not self.unmet:
            raise ValueError("missing uncertainty")


def remediation() -> FindingAssessment:
    return FindingAssessment(
        F.NOT_EVALUATED,
        (),
        (),
        (),
        (),
        (Reason.DISABLED,),
        "remediation",
        ("Diagnostic-only M1",),
    )


@dataclass(frozen=True, slots=True)
class Identity:
    result: ExperimentResultRef
    revision: str
    target: str
    intervention: str | None
    environment: str

    def __post_init__(self) -> None:
        require_type(self.result, ExperimentResultRef, "result")
        for value in (self.revision, self.target, self.environment):
            require_text(value, "identity")
        if self.intervention is not None:
            require_text(self.intervention, "intervention")


@dataclass(frozen=True, slots=True)
class Expectation:
    """Independent synthetic specification, never copied from a model proposal.

    The fixture author identifies an exact candidate and source fact, a distinct
    behavioral specification, and the outcome under a competing explanation.
    Matching these records cannot establish the meaning of arbitrary prose.
    """

    candidate: Hypothesis
    source: Evidence
    intent: Evidence | None
    intervention: str
    expected: P
    alternative: str
    alternative_outcome: P

    def __post_init__(self) -> None:
        require_type(self.candidate, Hypothesis, "candidate")
        require_type(self.source, Evidence, "source")
        if self.intent is not None:
            require_type(self.intent, Evidence, "intent")
        require_text(self.intervention, "intervention")
        require_text(self.alternative, "alternative")
        require_type(self.expected, P, "expected")
        require_type(self.alternative_outcome, P, "alternative outcome")


@dataclass(frozen=True, slots=True)
class Declaration:
    snapshot: InitVar[Admission]
    expectation: Expectation
    ticket: Reservation = field(init=False)

    def __post_init__(self, snapshot: Admission) -> None:
        ticket = snapshot.pending
        if (
            not ticket
            or snapshot.started_ms is not None
            or not isinstance(ticket.work, Execution)
            or ticket.work.plan.kind is not K.HYPOTHESIS_TEST
        ):
            raise ValueError("expected a reserved, unstarted hypothesis test")
        require_type(self.expectation, Expectation, "expectation")
        contract = self.expectation
        records = snapshot.records
        plan = ticket.work.plan
        if (
            contract.candidate not in records.hypotheses
            or plan.hypothesis_ref
            != HypothesisRef(records.investigation_id, contract.candidate.hypothesis_id)
            or contract.source not in records.evidence
            or (contract.intent is not None and contract.intent not in records.evidence)
            or contract.intervention != plan.intervention_fingerprint
            or contract.expected is not plan.predicted_outcome
        ):
            raise ValueError(
                "expectation must match the pending plan and existing records"
            )
        object.__setattr__(self, "ticket", ticket)


def declare(snapshot: Admission, expectation: Expectation) -> Declaration:
    return Declaration(snapshot, expectation)


@dataclass(frozen=True, slots=True)
class VerificationContext:
    ci: EvidenceRef
    head: str
    baseline: str | None
    target: str
    signature: str
    environment: str
    intervention: str | None
    executions: tuple[Identity, ...] = ()
    declarations: tuple[Declaration, ...] = ()

    def __post_init__(self) -> None:
        require_type(self.declarations, tuple, "declarations")
        for declaration in self.declarations:
            require_type(declaration, Declaration, "declaration")
        require_type(self.ci, EvidenceRef, "ci")
        for value in (self.head, self.target, self.signature, self.environment):
            require_text(value, "scope")
        for optional in (self.baseline, self.intervention):
            if optional is not None:
                require_text(optional, "scope")
        require_type(self.executions, tuple, "executions")
        for identity in self.executions:
            require_type(identity, Identity, "identity")
        if len({i.result for i in self.executions}) != len(self.executions):
            raise ValueError("duplicate execution identity")


@dataclass(frozen=True, slots=True)
class Observation:
    plan: Experiment
    attempt: int
    result: ExperimentResultRef | None
    evidence: tuple[EvidenceRef, ...]
    comparison: Comparison
    reason: Reason | None
    expectation: Expectation | None = None

    def __post_init__(self) -> None:
        require_type(self.plan, Experiment, "experiment")
        require_type(self.comparison, Comparison, "comparison")
        require_type(self.evidence, tuple, "execution evidence")
        if type(self.attempt) is not int or self.attempt < 1:
            raise ValueError("invalid attempt")
        if self.reason is not None:
            require_type(self.reason, Reason, "reason")
        if self.expectation is not None:
            require_type(self.expectation, Expectation, "expectation")
        for link in self.evidence:
            require_type(link, EvidenceRef, "link")
            if link.investigation_id != self.plan.investigation_id:
                raise ValueError("foreign evidence")
        if self.result is not None:
            require_type(self.result, ExperimentResultRef, "result")
            if self.result.investigation_id != self.plan.investigation_id:
                raise ValueError("foreign result")
        if (self.result is None) != (self.reason is Reason.UNKNOWN_RESULT):
            raise ValueError("missing result")
        if (self.reason is None) != (self.comparison is not Comparison.UNRESOLVED) or (
            not self.reason and not self.evidence
        ):
            raise ValueError("inconsistent prediction assessment")


def _observe(
    records: InvestigationRecords,
    entry: Settlement,
    work: Execution,
    ctx: VerificationContext,
) -> Observation:
    plan = work.plan
    result = entry.observation
    if not isinstance(result, ExperimentResult):
        return Observation(
            plan, work.attempt, None, (), Comparison.UNRESOLVED, Reason.UNKNOWN_RESULT
        )
    owner = records.investigation_id
    ref = ExperimentResultRef(owner, result.result_id)
    links = tuple(
        EvidenceRef(owner, e.evidence_id)
        for e in records.evidence
        if e.result_ref == ref
    )
    expected = Identity(
        ref,
        plan.revision,
        plan.test_target_id,
        plan.intervention_fingerprint,
        ctx.environment,
    )
    reason = None
    comparison = Comparison.UNRESOLVED
    if expected not in ctx.executions:
        reason = Reason.IDENTITY
    elif plan.test_target_id != ctx.target or plan.revision not in (
        ctx.head,
        ctx.baseline,
    ):
        reason = Reason.OUTSIDE_SCOPE
    elif (
        plan.kind is K.LOCALIZATION
        and plan.intervention_fingerprint
        and plan.intervention_fingerprint != ctx.intervention
    ):
        reason = Reason.OUTSIDE_SCOPE
    elif not links:
        reason = Reason.MISSING_EVIDENCE
    else:
        comparison = compare(
            plan.predicted_outcome,
            result.observed_outcome,
            result.failure_signature,
            ctx.signature,
        )
        if comparison is Comparison.UNRESOLVED:
            reason = (
                Reason.OTHER_FAILURE
                if result.observed_outcome is O.TEST_FAILURE
                else Reason.OPERATIONAL
            )
    bound = [d.expectation for d in ctx.declarations if d.ticket is entry.reservation]
    return Observation(
        plan,
        work.attempt,
        ref,
        links,
        comparison,
        reason,
        bound[0] if len(bound) == 1 else None,
    )


def _kind(records: InvestigationRecords, ref: EvidenceRef, kind: EvidenceKind) -> bool:
    try:
        return records.get_evidence(ref).kind is kind
    except (KeyError, ValueError):
        return False


@dataclass(frozen=True, slots=True)
class VerificationAssessment:
    investigation_id: InvestigationId
    localization: FindingAssessment
    mechanism: FindingAssessment
    observations: tuple[Observation, ...]
    hypotheses: tuple[FindingAssessment, ...]

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "owner")
        require_type(self.observations, tuple, "observations")
        require_type(self.hypotheses, tuple, "hypotheses")
        results = set()
        for row in self.observations:
            require_type(row, Observation, "observation")
            if row.plan.investigation_id != self.investigation_id:
                raise ValueError("foreign observation")
            if row.result:
                results.add(row.result)
        for finding in (self.localization, self.mechanism, *self.hypotheses):
            require_type(finding, FindingAssessment, "finding")
            if (
                not results.issuperset(finding.results)
                or any(
                    r.investigation_id != self.investigation_id
                    for group in (finding.results, finding.evidence)
                    for r in group
                )
                or (
                    finding.hypothesis
                    and finding.hypothesis.investigation_id != self.investigation_id
                )
            ):
                raise ValueError("unattributed finding")
        if self.localization.status is F.SUPPORTED:
            matched = {
                r.plan.kind
                for r in self.observations
                if _linked_match(r, self.localization)
            }
            if not {K.BASELINE, K.REPRODUCTION, K.LOCALIZATION} <= matched:
                raise ValueError("missing supporting observations")
        for finding in self.hypotheses:
            if finding.hypothesis is None:
                raise ValueError("missing hypothesis identity")
            if finding.status is F.SUPPORTED:
                _validate_support(finding, self.observations)
        if (
            self.mechanism != _mechanism(self.hypotheses)
            or self.localization.criteria != _LOCALIZATION
        ):
            raise ValueError("inconsistent diagnostic dimensions")

    @property
    def remediation(self) -> FindingAssessment:
        return remediation()

    @property
    def diagnostic_outcome(self) -> D:
        return aggregate(self.localization.status, self.mechanism.status)


def _finding(
    status: F,
    criteria: tuple[Criterion, ...],
    met: set[Criterion],
    rows: tuple[Observation, ...],
    links: tuple[EvidenceRef, ...],
    scope: str,
    limitation: str,
    hypothesis: HypothesisRef | None = None,
    extra: tuple[Reason, ...] = (),
) -> FindingAssessment:
    decision = {
        F.SUPPORTED: Reason.SATISFIED,
        F.CONTRADICTED: Reason.REFUTED,
        F.NOT_EVALUATED: Reason.NO_EXECUTION,
        F.INCONCLUSIVE: Reason.INSUFFICIENT,
    }[status]
    reasons = tuple(
        dict.fromkeys((decision, *extra, *(r.reason for r in rows if r.reason)))
    )
    evidence = tuple(dict.fromkeys((*links, *(e for r in rows for e in r.evidence))))
    return FindingAssessment(
        status,
        criteria,
        tuple(c for c in criteria if c not in met),
        evidence,
        tuple(r.result for r in rows if r.result),
        reasons,
        scope,
        (limitation,),
        hypothesis,
    )


_LOCALIZATION = (
    Criterion.BASELINE,
    Criterion.REPRODUCTION,
    Criterion.INTERVENTION,
    Criterion.CONSISTENCY,
)


def _localize(
    rows: tuple[Observation, ...], ctx: VerificationContext, ci: tuple[EvidenceRef, ...]
) -> FindingAssessment:
    criteria = _LOCALIZATION
    relevant = []
    met: set[Criterion] = set()
    incomplete = False
    refuted = False
    conflict = False
    for row in rows:
        plan = row.plan
        if plan.test_target_id != ctx.target or plan.revision not in (
            ctx.head,
            ctx.baseline,
        ):
            continue
        head = plan.revision == ctx.head
        if plan.intervention_fingerprint is None:
            role = Criterion.REPRODUCTION if head else Criterion.BASELINE
            kind = K.REPRODUCTION if head else K.BASELINE
            expected = P.TEST_FAILURE if head else P.PASS
        elif plan.intervention_fingerprint == ctx.intervention:
            role = Criterion.INTERVENTION
            kind = K.LOCALIZATION
            expected = P.PASS if head else P.TEST_FAILURE
        else:
            continue
        relevant.append(row)
        if row.reason in (Reason.OPERATIONAL, Reason.UNKNOWN_RESULT):
            continue
        if row.reason:
            incomplete = True
        elif plan.kind is not kind or plan.predicted_outcome is not expected:
            conflict = True
        elif row.comparison is Comparison.MATCHED:
            met.add(role)
        elif role is Criterion.INTERVENTION:
            refuted = True
        else:
            conflict = True
    if not ci:
        met.discard(Criterion.REPRODUCTION)
    conflict |= refuted and Criterion.INTERVENTION in met
    if not (conflict or incomplete):
        met.add(Criterion.CONSISTENCY)
    status = F.INCONCLUSIVE if relevant else F.NOT_EVALUATED
    if set(criteria) <= met:
        status = F.SUPPORTED
    elif refuted and set(criteria) - met == {Criterion.INTERVENTION}:
        status = F.CONTRADICTED
    extra: tuple[Reason, ...] = () if ci else (Reason.INVALID_CI,)
    if conflict:
        extra = (*extra, Reason.CONFLICT)
    return _finding(
        status,
        criteria,
        met,
        tuple(relevant),
        ci,
        ctx.intervention or "unspecified",
        "Whole intervention only. Internal interactions and individual contributions remain unresolved.",
        extra=extra,
    )


def verify(
    admission: Admission, context: VerificationContext
) -> VerificationAssessment:
    records = admission.records
    rows = tuple(
        _observe(records, s, s.reservation.work, context)
        for s in admission.history
        if isinstance(s.reservation.work, Execution)
    )
    ci = (context.ci,) if _kind(records, context.ci, EvidenceKind.CI) else ()
    localization = _localize(rows, context, ci)
    hypotheses = tuple(
        _assess(records, h, rows, context, ci) for h in records.hypotheses
    )
    mechanism = _mechanism(hypotheses)
    return VerificationAssessment(
        records.investigation_id, localization, mechanism, rows, hypotheses
    )


_MECHANISM = (
    Criterion.REPRODUCTION,
    Criterion.SOURCE,
    Criterion.INTENT,
    Criterion.DISCRIMINATOR,
    Criterion.PREDICTION,
    Criterion.CONSISTENCY,
)
_LIMIT = "Only the specified behavior and tested alternative in this fixture."


def _contract_checks(
    row: Observation, h: Hypothesis, records: InvestigationRecords | None = None
) -> tuple[tuple[Criterion, ...], tuple[EvidenceRef, ...]]:
    """Check one probe. Only live verification can re-resolve the records."""
    contract = row.expectation
    owner = row.plan.investigation_id
    if (
        not contract
        or contract.candidate != h
        or h.investigation_id != owner
        or row.plan.hypothesis_ref != HypothesisRef(owner, h.hypothesis_id)
        or contract.intervention != row.plan.intervention_fingerprint
        or contract.expected is not row.plan.predicted_outcome
    ):
        return (), ()
    source = EvidenceRef(owner, contract.source.evidence_id)
    if (
        contract.source.investigation_id != owner
        or contract.source.kind is not EvidenceKind.SOURCE
        or source not in h.evidence_refs
        or (records is not None and contract.source not in records.evidence)
    ):
        return (), ()
    intent = contract.intent
    if (
        not intent
        or intent.investigation_id != owner
        or intent.kind is not EvidenceKind.SOURCE
        or intent.source_ref == contract.source.source_ref
        or (records is not None and intent not in records.evidence)
    ):
        return (Criterion.SOURCE,), (source,)
    criteria = [Criterion.SOURCE, Criterion.INTENT]
    if (
        contract.expected is not contract.alternative_outcome
        and contract.alternative != h.proposed_mechanism
    ):
        criteria.append(Criterion.DISCRIMINATOR)
    return tuple(criteria), (source, EvidenceRef(owner, intent.evidence_id))


def _linked_match(row: Observation, finding: FindingAssessment) -> bool:
    return (
        row.comparison is Comparison.MATCHED
        and row.result in finding.results
        and set(row.evidence) <= set(finding.evidence)
    )


def _validate_support(
    finding: FindingAssessment, rows: tuple[Observation, ...]
) -> None:
    """Require linked structural witnesses, without rerunning the live policy."""
    reproductions = {
        (r.plan.revision, r.plan.test_target_id)
        for r in rows
        if r.plan.kind is K.REPRODUCTION
        and r.plan.intervention_fingerprint is None
        and r.plan.predicted_outcome is P.TEST_FAILURE
        and _linked_match(r, finding)
    }
    witnessed = False
    for row in rows:
        plan = row.plan
        if (
            plan.kind is not K.HYPOTHESIS_TEST
            or plan.hypothesis_ref != finding.hypothesis
        ):
            continue
        if row.comparison is Comparison.CONTRADICTED:
            raise ValueError("unresolved counterevidence against supported hypothesis")
        if not row.expectation or not _linked_match(row, finding):
            continue
        candidate = row.expectation.candidate
        criteria, links = _contract_checks(row, candidate)
        if (
            Criterion.DISCRIMINATOR in criteria
            and candidate.proposed_mechanism == finding.scope
            and set(links) <= set(finding.evidence)
            and (plan.revision, plan.test_target_id) in reproductions
        ):
            witnessed = True
    if not witnessed:
        raise ValueError("missing bound mechanism evidence")


def _assess(
    records: InvestigationRecords,
    h: Hypothesis,
    rows: tuple[Observation, ...],
    ctx: VerificationContext,
    ci: tuple[EvidenceRef, ...],
) -> FindingAssessment:
    ref = HypothesisRef(records.investigation_id, h.hypothesis_id)
    probes = tuple(
        r
        for r in rows
        if r.plan.kind is K.HYPOTHESIS_TEST and r.plan.hypothesis_ref == ref
    )
    reproduction = tuple(
        r
        for r in rows
        if r.plan.kind is K.REPRODUCTION
        and r.plan.revision == ctx.head
        and r.plan.test_target_id == ctx.target
        and r.plan.intervention_fingerprint is None
    )
    met: set[Criterion] = set()
    if (
        ci
        and any(r.comparison is Comparison.MATCHED for r in reproduction)
        and all(
            r.reason in (Reason.UNKNOWN_RESULT, Reason.OPERATIONAL)
            or (
                r.comparison is Comparison.MATCHED
                and r.plan.predicted_outcome is P.TEST_FAILURE
            )
            for r in reproduction
        )
    ):
        met.add(Criterion.REPRODUCTION)
    links = list(ci)
    incomplete = False
    bound_refutation = False
    unresolved_counter = False
    for row in probes:
        if row.reason in (
            Reason.UNKNOWN_RESULT,
            Reason.OPERATIONAL,
            Reason.OUTSIDE_SCOPE,
        ):
            continue
        if row.reason or row.plan.revision != ctx.head:
            incomplete = True
            continue
        criteria, references = _contract_checks(row, h, records)
        met.update(criteria)
        links.extend(references)
        if Criterion.DISCRIMINATOR not in criteria:
            # Missing declarations cannot hide disagreement. An unbound
            # match also cannot rescue an experimentally refuted mechanism.
            unresolved_counter |= row.comparison is Comparison.CONTRADICTED
        elif row.comparison is Comparison.MATCHED:
            met.add(Criterion.PREDICTION)
        else:
            bound_refutation = True

    supported_probe = Criterion.PREDICTION in met
    material_conflict = supported_probe and bound_refutation
    conflict = material_conflict or (supported_probe and unresolved_counter)
    reasons = []
    if conflict:
        reasons.append(Reason.CONFLICT)
    if material_conflict:
        reasons.append(Reason.MECHANISM_CONFLICT)
    if unresolved_counter:
        reasons.append(Reason.UNRESOLVED_COUNTEREVIDENCE)
    if not (conflict or incomplete):
        met.add(Criterion.CONSISTENCY)
    status = F.INCONCLUSIVE if probes else F.NOT_EVALUATED
    if bound_refutation and not (conflict or incomplete):
        status = F.CONTRADICTED
    elif set(_MECHANISM) <= met:
        status = F.SUPPORTED
    return _finding(
        status,
        _MECHANISM,
        met,
        (*reproduction, *probes),
        tuple(links),
        h.proposed_mechanism,
        _LIMIT,
        ref,
        tuple(reasons),
    )


def _mechanism(findings: tuple[FindingAssessment, ...]) -> FindingAssessment:
    if len(findings) == 1:
        return findings[0]
    remaining = [f for f in findings if f.status is not F.CONTRADICTED]
    if len(remaining) == 1 and remaining[0].status is F.SUPPORTED:
        return remaining[0]
    status = (
        F.NOT_EVALUATED
        if all(f.status is F.NOT_EVALUATED for f in findings)
        else F.INCONCLUSIVE
    )
    criteria = (*_MECHANISM, Criterion.NO_RIVAL)
    return FindingAssessment(
        status,
        criteria,
        criteria,
        tuple(dict.fromkeys(e for f in findings for e in f.evidence)),
        tuple(dict.fromkeys(r for f in findings for r in f.results)),
        (Reason.NO_EXECUTION if status is F.NOT_EVALUATED else Reason.INSUFFICIENT,),
        "mechanism",
        ("No unique supported explanation. See individual hypothesis assessments.",),
    )
