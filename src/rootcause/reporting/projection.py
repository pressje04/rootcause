"""Read-only projection of a terminal investigation."""

from copy import deepcopy
from enum import Enum
from typing import Literal, NotRequired, TypedDict

from rootcause.application.repository_preparation import Summary
from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain.admission import Admission, Execution, Settlement
from rootcause.domain.budget import TokenUsage
from rootcause.domain.experiment import ExperimentResult
from rootcause.domain.investigation import DiagnosticOutcome, LifecycleState
from rootcause.domain.verification import (
    FindingAssessment,
    VerificationAssessment,
    VerificationContext,
)

from . import repository

type Row = dict[str, str | int | bool | None | list[str]]


class Finding(TypedDict):
    status: str
    details: Row | None


class Assessment(TypedDict):
    diagnostic_outcome: str
    localization: Row
    mechanism: Row
    remediation: Row
    hypotheses: list[Row]
    observations: list[Row]


class History(TypedDict):
    partial_lifecycle: bool
    lifecycle: list[Row]
    coordination: list[Row]
    settlements: list[Row]
    assessments: list[Assessment]


class Investigation(TypedDict):
    id: str
    provenance: Row
    lifecycle_state: str
    diagnostic_outcome: str | None
    stopping_reason: str | None


class Resources(TypedDict):
    limits: Row
    execution_attempts: int
    model_calls: int
    elapsed_ms: int
    time_source: Literal["scripted", "measured_collection_and_scripted"]
    wall_overrun: bool
    input_tokens: int | None
    output_tokens: int | None
    cost: None


class Context(TypedDict):
    comparison: Row
    observed_identities: list[Row]
    declarations: list[Row]


class InvestigationReport(TypedDict):
    schema: Literal["rootcause.investigation-report"]
    schema_version: Literal[1, 2]
    preparation: NotRequired[repository.Fields]
    repository_context: NotRequired[repository.Fields | None]
    investigation: Investigation
    findings: dict[str, Finding]
    hypotheses: list[Row]
    experiments: list[Row]
    results: list[Row]
    evidence: list[Row]
    verification_context: Context
    resources: Resources
    history: History
    limitations: list[str]


def _name(value: Enum | None) -> str | None:
    return value.name.lower() if value else None


def _finding(f: FindingAssessment) -> Row:
    return dict(
        status=f.status.value,
        hypothesis_ref=f.hypothesis.hypothesis_id.value if f.hypothesis else None,
        criteria=[c.name.lower() for c in f.criteria],
        unmet_criteria=[c.name.lower() for c in f.unmet],
        evidence_refs=[e.evidence_id.value for e in f.evidence],
        result_refs=[r.result_id.value for r in f.results],
        reasons=[r.name.lower() for r in f.reasons],
        scope=f.scope,
        limitations=list(f.limitations),
    )


def _assessment(a: VerificationAssessment) -> Assessment:
    return Assessment(
        diagnostic_outcome=a.diagnostic_outcome.value,
        localization=_finding(a.localization),
        mechanism=_finding(a.mechanism),
        remediation=_finding(a.remediation),
        hypotheses=[_finding(h) for h in a.hypotheses],
        observations=[
            dict(
                experiment_ref=o.plan.experiment_id.value,
                attempt=o.attempt,
                result_ref=o.result.result_id.value if o.result else None,
                evidence_refs=[e.evidence_id.value for e in o.evidence],
                comparison=_name(o.comparison),
                reason=_name(o.reason),
                bound_expectation=_name(o.expectation.expected)
                if o.expectation
                else None,
            )
            for o in a.observations
        ],
    )


def _context(ctx: VerificationContext) -> Context:
    return Context(
        comparison=dict(
            ci_ref=ctx.ci.evidence_id.value,
            head=ctx.head,
            baseline=ctx.baseline,
            target=ctx.target,
            signature=ctx.signature,
            environment=ctx.environment,
            intervention=ctx.intervention,
        ),
        observed_identities=[
            dict(
                result_ref=i.result.result_id.value,
                revision=i.revision,
                target=i.target,
                intervention=i.intervention,
                environment=i.environment,
            )
            for i in ctx.executions
        ],
        declarations=[
            dict(
                reservation_sequence=d.ticket.sequence,
                hypothesis_ref=d.expectation.candidate.hypothesis_id.value,
                source_ref=d.expectation.source.evidence_id.value,
                intent_ref=d.expectation.intent.evidence_id.value
                if d.expectation.intent
                else None,
                intervention=d.expectation.intervention,
                expected=_name(d.expectation.expected),
                alternative=d.expectation.alternative,
                alternative_outcome=_name(d.expectation.alternative_outcome),
            )
            for d in ctx.declarations
        ],
    )


def _settlement(s: Settlement) -> Row:
    ticket = s.reservation
    work = ticket.work
    obs = s.observation
    row: Row = dict(
        reservation_sequence=ticket.sequence,
        reserved_ms=ticket.reserved_ms,
        started_ms=s.started_ms,
        elapsed_ms=s.elapsed_ms,
        overrun=s.overrun,
    )
    if isinstance(work, Execution):
        row.update(
            kind="execution",
            experiment_ref=work.plan.experiment_id.value,
            attempt=work.attempt,
            duration_limit_ms=work.duration_ms,
            result_ref=obs.result_id.value
            if isinstance(obs, ExperimentResult)
            else None,
            observation=obs.observed_outcome.value
            if isinstance(obs, ExperimentResult)
            else "unknown",
        )
    else:
        row.update(
            kind="reasoning",
            planned_input_tokens=work.input_tokens,
            max_output_tokens=work.max_output_tokens,
            input_tokens=obs.input_tokens if isinstance(obs, TokenUsage) else None,
            output_tokens=obs.output_tokens if isinstance(obs, TokenUsage) else None,
        )
    return row


def _total(values: list[int | None]) -> int | None:
    total = 0
    for value in values:
        if value is None:
            return None
        total += value
    return total


def _resources(state: Admission) -> Resources:
    limits = state.limits
    usage = state.usage
    calls = [
        s.observation
        for s in state.history
        if not isinstance(s.reservation.work, Execution)
    ]
    return Resources(
        execution_attempts=usage.executions,
        model_calls=usage.model_calls,
        elapsed_ms=state.elapsed_ms,
        time_source="scripted",
        wall_overrun=usage.wall_overrun,
        cost=None,
        input_tokens=_total(
            [c.input_tokens if isinstance(c, TokenUsage) else None for c in calls]
        ),
        output_tokens=_total(
            [c.output_tokens if isinstance(c, TokenUsage) else None for c in calls]
        ),
        limits=dict(
            max_execution_attempts=limits.max_execution_attempts,
            max_model_calls=limits.max_model_calls,
            max_wall_time_ms=limits.max_wall_time_ms,
            max_execution_duration_ms=limits.max_execution_duration_ms,
            max_model_input_tokens=limits.max_model_input_tokens,
            max_model_output_tokens=limits.max_model_output_tokens,
        ),
    )


def _history(s: InvestigationSnapshot) -> History:
    return History(
        partial_lifecycle=s.lifecycle.partial_history,
        lifecycle=[
            dict(
                sequence=t.sequence,
                previous_state=t.previous_state.value,
                previous_phase=_name(t.previous_phase),
                resulting_state=t.resulting_state.value,
                resulting_phase=_name(t.resulting_phase),
                actor=t.actor,
                reason=t.reason,
                diagnostic_outcome=_name(t.diagnostic_outcome),
            )
            for t in s.lifecycle.history
        ],
        coordination=[
            dict(
                sequence=e.sequence,
                phase=_name(e.phase),
                reservation_sequence=e.reservation_sequence,
                decision=_name(e.decision),
                previous=e.previous.hypothesis_id.value if e.previous else None,
                revision=e.revision.hypothesis_id.value if e.revision else None,
            )
            for e in s.events
        ],
        settlements=[_settlement(entry) for entry in s.admission.history],
        assessments=[_assessment(a) for a in s.assessments],
    )


class ReportBuilder:
    def build(
        self, snapshot: InvestigationSnapshot, *, preparation: Summary | None = None
    ) -> InvestigationReport:
        life = snapshot.lifecycle
        inv = life.investigation
        if inv.lifecycle_state in (LifecycleState.RUNNING, LifecycleState.QUEUED):
            raise ValueError("terminal snapshot required")
        run = inv.run_ref
        records = snapshot.admission.records
        history = _history(snapshot)
        # Only ordinary completion guarantees equality with current verification.
        final = (
            history["assessments"][-1]
            if inv.diagnostic_outcome
            in (
                DiagnosticOutcome.SUPPORTED,
                DiagnosticOutcome.PARTIAL,
                DiagnosticOutcome.INCONCLUSIVE,
            )
            else None
        )
        evidence = {e.evidence_id for e in records.evidence}
        results = {r.result_id for r in records.results}
        for assessment in snapshot.assessments:
            for finding in (
                assessment.localization,
                assessment.mechanism,
                assessment.remediation,
                *assessment.hypotheses,
            ):
                if any(
                    e.evidence_id not in evidence
                    or e.investigation_id != inv.investigation_id
                    for e in finding.evidence
                ) or any(
                    r.result_id not in results
                    or r.investigation_id != inv.investigation_id
                    for r in finding.results
                ):
                    raise ValueError("unresolved finding reference")
        report = InvestigationReport(
            schema="rootcause.investigation-report",
            schema_version=1,
            investigation=Investigation(
                id=inv.investigation_id.value,
                provenance=dict(
                    kind="synthetic",
                    reasoning="scripted",
                    execution="scripted",
                    repository_id=run.repository_id,
                    run_id=run.run_id,
                    attempt=run.attempt,
                ),
                lifecycle_state=inv.lifecycle_state.value,
                diagnostic_outcome=_name(inv.diagnostic_outcome),
                stopping_reason=life.history[-1].reason if life.history else None,
            ),
            findings={
                "localization": Finding(
                    status=inv.localization_status.value,
                    details=deepcopy(final["localization"]) if final else None,
                ),
                "mechanism": Finding(
                    status=inv.mechanism_status.value,
                    details=deepcopy(final["mechanism"]) if final else None,
                ),
                "remediation": Finding(
                    status=inv.remediation_status.value,
                    details=deepcopy(final["remediation"]) if final else None,
                ),
            },
            hypotheses=[
                dict(
                    id=h.hypothesis_id.value,
                    claim=h.claim,
                    proposed_mechanism=h.proposed_mechanism,
                    prediction=h.prediction,
                    evidence_refs=[e.evidence_id.value for e in h.evidence_refs],
                )
                for h in records.hypotheses
            ],
            experiments=[
                dict(
                    id=p.experiment_id.value,
                    kind=_name(p.kind),
                    revision=p.revision,
                    target=p.test_target_id,
                    intervention=p.intervention_fingerprint,
                    hypothesis_ref=p.hypothesis_ref.hypothesis_id.value
                    if p.hypothesis_ref
                    else None,
                    predicted_outcome=_name(p.predicted_outcome),
                )
                for p in records.experiments
            ],
            results=[
                dict(
                    id=r.result_id.value,
                    experiment_ref=r.experiment_ref.experiment_id.value,
                    attempt=r.attempt,
                    observed_outcome=r.observed_outcome.value,
                    test_count=r.test_count,
                    failure_signature=r.failure_signature,
                )
                for r in records.results
            ],
            evidence=[
                dict(
                    id=e.evidence_id.value,
                    kind=e.kind.value,
                    source_ref=e.source_ref.reference if e.source_ref else None,
                    result_ref=e.result_ref.result_id.value if e.result_ref else None,
                )
                for e in records.evidence
            ],
            resources=_resources(snapshot.admission),
            history=history,
            verification_context=_context(snapshot.verification_context),
            limitations=[
                "Synthetic scripted investigation. No live model or repository execution.",
                "Diagnostic only. Remediation was not evaluated.",
            ],
        )

        if preparation is not None:
            report["schema_version"] = 2
            report["preparation"] = repository.preparation(preparation)
            report["repository_context"] = repository.project(snapshot, preparation)
            report["resources"]["time_source"] = "measured_collection_and_scripted"
            report["investigation"]["provenance"]["repository_observations"] = (
                "local_git_static"
            )
            report["limitations"] = [
                "Local Git and static Python observations within the supplied scope.",
                "Synthetic CI input and scripted execution. No runtime collection, repository execution or live reasoning.",
                "Static candidates do not establish intent or causation. Only retained references are shown.",
                "Preparation measured separately. Investigation time combines measured collection and scripted durations.",
            ]
        elif snapshot.repository_context is not None:
            raise ValueError("repository preparation required")
        return report
