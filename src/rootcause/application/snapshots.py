"""Process-local checkpoints on one authoritative timeline.

Capture after fixture CI collection and after cleaning up terminal reservations.
Earlier assessments describe observation prefixes. Ordinary diagnostic
completion retains the final verification and publishes all its findings.
"""

from dataclasses import dataclass, replace

from rootcause.domain.admission import Admission, Execution
from rootcause.domain.evidence import EvidenceKind
from rootcause.domain.experiment import ExperimentResult
from rootcause.domain.identifiers import (
    EvidenceRef,
    ExperimentResultRef,
    HypothesisRef,
    require_type,
)
from rootcause.domain.investigation import (
    DiagnosticOutcome,
    FindingStatus,
    InvestigationId,
    InvestigationPhase,
    LifecycleState,
)
from rootcause.domain.lifecycle import InvestigationLifecycle
from rootcause.domain.verification import (
    Comparison,
    Identity,
    VerificationAssessment,
    VerificationContext,
    compare,
    verify,
)

from .events import CoordinationEvent, validate_events
from .repository_context import RepositoryContextView, validate_records, validate_scope


@dataclass(frozen=True, slots=True)
class InvestigationSnapshot:
    lifecycle: InvestigationLifecycle
    admission: Admission
    verification_context: VerificationContext
    assessments: tuple[VerificationAssessment, ...] = ()
    events: tuple[CoordinationEvent, ...] = ()
    repository_context: RepositoryContextView | None = None

    @property
    def investigation_id(self) -> InvestigationId:
        return self.lifecycle.investigation.investigation_id

    def __post_init__(self) -> None:
        require_type(self.lifecycle, InvestigationLifecycle, "lifecycle")
        require_type(self.admission, Admission, "admission")
        require_type(self.verification_context, VerificationContext, "context")
        require_type(self.assessments, tuple, "assessments")
        state = self.lifecycle.investigation.lifecycle_state
        if self.admission.records.investigation_id != self.investigation_id:
            raise ValueError("foreign admission")
        if self.admission.pending and state is not LifecycleState.RUNNING:
            raise ValueError("close outstanding work before a terminal checkpoint")
        if state is LifecycleState.QUEUED and (
            self.admission.history or self.assessments
        ):
            raise ValueError("queued investigation cannot have work history")
        view = self.repository_context
        validate_records(self.admission.records, view)
        if view is not None:
            if (
                view.run_ref != self.lifecycle.investigation.run_ref
                or not self.lifecycle.history
                or self.lifecycle.history[0].resulting_phase
                is not InvestigationPhase.COLLECTING
            ):
                raise ValueError("invalid collection owner or timeline")
            validate_scope(view.pair, view.target, self.verification_context)
            if self.lifecycle.investigation.phase is InvestigationPhase.COLLECTING and (
                self.admission.records.hypotheses
                or self.admission.records.experiments
                or self.admission.history
                or self.admission.pending
            ):
                raise ValueError("investigation work during collection")
        validate_events(self.events, self.admission)
        self._check_context()
        self._check_history()
        self._check_claims()

    def _check_claims(self) -> None:
        """Allow unpublished dimensions until ordinary diagnostic completion."""
        inv = self.lifecycle.investigation
        statuses = (
            inv.localization_status,
            inv.mechanism_status,
            inv.remediation_status,
        )
        ordinary = inv.diagnostic_outcome in (
            DiagnosticOutcome.SUPPORTED,
            DiagnosticOutcome.PARTIAL,
            DiagnosticOutcome.INCONCLUSIVE,
        )
        if not ordinary and all(s is FindingStatus.NOT_EVALUATED for s in statuses):
            return
        current = verify(self.admission, self.verification_context)
        findings = (current.localization, current.mechanism, current.remediation)
        for status, finding in zip(statuses, findings, strict=True):
            if not ordinary and status is FindingStatus.NOT_EVALUATED:
                continue
            if status is not finding.status:
                raise ValueError("current finding disagrees with verification")
        if ordinary:
            if inv.diagnostic_outcome is not current.diagnostic_outcome:
                raise ValueError("diagnosis disagrees with verification")
            if not self.assessments or self.assessments[-1] != current:
                raise ValueError("completion requires the current final assessment")

    def _check_context(self) -> None:
        records = self.admission.records
        ctx = self.verification_context
        try:
            ci = records.get_evidence(ctx.ci)
        except KeyError as error:
            raise ValueError("missing fixture CI evidence") from error
        if ci.kind is not EvidenceKind.CI:
            raise ValueError("expected CI evidence")
        results = {
            ExperimentResultRef(self.investigation_id, r.result_id)
            for r in records.results
        }
        if any(identity.result not in results for identity in ctx.executions):
            raise ValueError("execution identity without a settled result")
        tickets = {
            entry.reservation.sequence: entry.reservation
            for entry in self.admission.history
        }
        if self.admission.pending:
            tickets[self.admission.pending.sequence] = self.admission.pending
        seen = set()
        for declaration in ctx.declarations:
            ticket = declaration.ticket
            expected = declaration.expectation
            if (
                tickets.get(ticket.sequence) is not ticket
                or ticket.sequence in seen
                or expected.candidate not in records.hypotheses
                or expected.source not in records.evidence
                or (
                    expected.intent is not None
                    and expected.intent not in records.evidence
                )
            ):
                raise ValueError("invalid declaration for this timeline")
            seen.add(ticket.sequence)

    def _check_history(self) -> None:
        records = self.admission.records
        ctx = self.verification_context
        executions = [
            s
            for s in self.admission.history
            if isinstance(s.reservation.work, Execution)
        ]
        hypotheses = {
            HypothesisRef(self.investigation_id, h.hypothesis_id)
            for h in records.hypotheses
        }
        evidence = {
            EvidenceRef(self.investigation_id, e.evidence_id): e
            for e in records.evidence
        }
        previous = 0
        for report in self.assessments:
            require_type(report, VerificationAssessment, "assessment")
            if report.investigation_id != self.investigation_id or not previous <= len(
                report.observations
            ) <= len(executions):
                raise ValueError("invalid assessment history")
            previous = len(report.observations)
            for finding in (report.localization, report.mechanism, *report.hypotheses):
                if (
                    finding.hypothesis and finding.hypothesis not in hypotheses
                ) or not evidence.keys() >= set(finding.evidence):
                    raise ValueError("unknown finding reference")
            for row, entry in zip(
                report.observations, executions[:previous], strict=True
            ):
                work = entry.reservation.work
                if not isinstance(work, Execution) or (row.plan, row.attempt) != (
                    work.plan,
                    work.attempt,
                ):
                    raise ValueError("assessment belongs to another attempt")
                result = entry.observation
                if isinstance(result, ExperimentResult):
                    if row.result != ExperimentResultRef(
                        self.investigation_id, result.result_id
                    ):
                        raise ValueError("wrong assessment result")
                    if row.comparison is not Comparison.UNRESOLVED:
                        plan = work.plan
                        actual = Identity(
                            ExperimentResultRef(
                                self.investigation_id, result.result_id
                            ),
                            plan.revision,
                            plan.test_target_id,
                            plan.intervention_fingerprint,
                            ctx.environment,
                        )
                        if (
                            actual not in ctx.executions
                            or row.comparison
                            is not compare(
                                plan.predicted_outcome,
                                result.observed_outcome,
                                result.failure_signature,
                                ctx.signature,
                            )
                        ):
                            raise ValueError("comparison disagrees with settlement")
                elif row.result is not None:
                    raise ValueError("no result for this attempt")
                if any(
                    link not in evidence or evidence[link].result_ref != row.result
                    for link in row.evidence
                ):
                    raise ValueError("misdirected execution evidence")
                if row.expectation and not any(
                    d.ticket is entry.reservation and d.expectation == row.expectation
                    for d in ctx.declarations
                ):
                    raise ValueError("assessment lacks its original declaration")


def validate_collection_transition(
    previous: InvestigationSnapshot | None, current: InvestigationSnapshot
) -> None:
    """A single writer can attach once during collection and must retain that batch."""
    before = previous.repository_context if previous else None
    after = current.repository_context
    if before is None and after is None:
        return
    if previous is None:
        raise ValueError("collection requires an existing investigation")
    prior = previous.admission.records.evidence
    if (
        previous.investigation_id != current.investigation_id
        or current.admission.records.evidence[: len(prior)] != prior
    ):
        raise ValueError("changed investigation evidence history")
    if (
        current.admission.elapsed_ms < previous.admission.elapsed_ms
        or current.admission.limits != previous.admission.limits
    ):
        raise ValueError("changed repository collection accounting")
    if before is not None:
        # Settlement and probe admission evolve these histories. All other
        # verification inputs remain fixed from the collection checkpoint.
        if replace(
            previous.verification_context, executions=(), declarations=()
        ) != replace(current.verification_context, executions=(), declarations=()):
            raise ValueError("changed repository verification scope")
        hypotheses = previous.admission.records.hypotheses
        if (
            before is not after
            or current.admission.records.hypotheses[: len(hypotheses)] != hypotheses
        ):
            raise ValueError("changed repository collection or hypothesis history")
        return
    assert after is not None
    if (
        previous.lifecycle.investigation.phase is not InvestigationPhase.COLLECTING
        or current.lifecycle != previous.lifecycle
        or current.verification_context != previous.verification_context
        or current.admission.records
        != replace(previous.admission.records, evidence=prior + after.evidence)
    ):
        raise ValueError("repository evidence outside collection")
