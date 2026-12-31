"""Bounded synthetic investigation use case. One synchronous writer per run."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from time import monotonic_ns

from rootcause.domain.admission import Admission
from rootcause.domain.identifiers import HypothesisRef
from rootcause.domain.investigation import DiagnosticOutcome as Outcome
from rootcause.domain.investigation import FindingStatus, Investigation, LifecycleState
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.lifecycle import InvestigationLifecycle
from rootcause.domain.records import InvestigationRecords
from rootcause.domain.verification import Criterion, Reason, verify

from . import reasoning as r
from .context import StopReason as SelectionStop
from .events import Decision
from .fixtures import InvestigationFixture
from .operations import Operations, Stop
from .ports import (
    ExecutionPort,
    InvestigationStore,
    ReasoningPort,
    RepositoryContextPort,
)
from .repository_context import (
    CollectionStop,
    RepositoryContextRequest,
    RepositoryContextView,
)
from .repository_context.collection import Collection, bind
from .snapshots import InvestigationSnapshot


@dataclass(frozen=True, slots=True, kw_only=True)
class InvestigationOrchestrator:
    reasoning: ReasoningPort
    execution: ExecutionPort
    store: InvestigationStore
    repository_context: RepositoryContextPort | None = None
    clock_ns: Callable[[], int] = monotonic_ns

    def run(
        self,
        fixture: InvestigationFixture,
        *,
        cancelled: Callable[[], bool] | None = None,
        repository_request: RepositoryContextRequest | None = None,
    ) -> InvestigationSnapshot:
        if not isinstance(fixture, InvestigationFixture):
            raise TypeError("expected synthetic fixture")
        if self.store.load(fixture.investigation_id) is not None:
            raise ValueError("investigation already exists")
        if repository_request is not None:
            if self.repository_context is None:
                raise ValueError("repository context capability required")
            bind(fixture, repository_request)
        inv = Investigation(
            investigation_id=fixture.investigation_id, run_ref=fixture.run_ref
        )
        records = InvestigationRecords(
            fixture.investigation_id, evidence=fixture.initial_evidence
        )
        initial = InvestigationSnapshot(
            InvestigationLifecycle(inv),
            Admission(records, fixture.limits),
            fixture.verification_context,
        )
        run = _Run(
            fixture, initial, self.reasoning, self.execution, self.store, cancelled
        )
        run.publish(initial)
        try:
            try:
                run.investigate(
                    repository_request, self.repository_context, self.clock_ns
                )
            except Stop as stop:
                return run.finish(stop)
            raise RuntimeError("investigation ended without a decision")
        except Exception as original:
            # Includes unexpected exceptions inside ordinary finalization.
            try:
                run.fail_unexpected()
            except Exception as cleanup:
                original.add_note(f"Failure checkpoint error: {type(cleanup).__name__}")
            raise


class _Run(Operations):
    def fail_unexpected(self) -> None:
        """Best effort only. Never put exception contents in the snapshot."""
        if self.snapshot.lifecycle.investigation.lifecycle_state not in (
            LifecycleState.QUEUED,
            LifecycleState.RUNNING,
        ):
            return
        self.close_pending()
        try:
            self.finish(Stop("unexpected_error", failed=True))
        except Exception:
            # Verification itself may be broken. Preserve the last consistent
            # history without inventing findings or changing a terminal state.
            life = self.snapshot.lifecycle
            if life.investigation.lifecycle_state in (
                LifecycleState.QUEUED,
                LifecycleState.RUNNING,
            ):
                failed = life.fail(actor="orchestrator", reason="unexpected_error")
                self.publish(replace(self.snapshot, lifecycle=failed))
            raise

    def collect_repository(
        self,
        request: RepositoryContextRequest,
        provider: RepositoryContextPort,
        clock_ns: Callable[[], int],
    ) -> None:
        window = Collection(
            request, self.state.usage.remaining_ms, clock_ns, self.cancelled
        )
        view = window.collect(provider)
        prior = self.snapshot
        records = self.state.records
        enriched = replace(records, evidence=records.evidence + view.evidence)
        window.interrupted()
        elapsed = prior.admission.elapsed_ms + window.milliseconds
        if window.cancel or view.stop is SelectionStop.CANCELLED:
            view = RepositoryContextView(request, interruption=CollectionStop.CANCELLED)
        elif elapsed >= self.state.limits.max_wall_time_ms:
            view = RepositoryContextView(request, interruption=CollectionStop.DEADLINE)
        elif window.expired and view.stop is None:
            view = RepositoryContextView(request, interruption=CollectionStop.DEADLINE)
        charged = replace(self.state, elapsed_ms=elapsed)
        candidate = replace(
            prior,
            admission=replace(charged, records=enriched if view.evidence else records),
            repository_context=view,
        )
        try:
            self.publish(candidate)
        except Exception:
            # Preserve measured time even if the enriched checkpoint was rejected.
            if self.store.load(prior.investigation_id) is candidate:
                self.snapshot = candidate
            raise
        finally:
            # Include checkpoint latency on both success and failure. The next
            # transition publishes the final elapsed total without a second batch.
            window.sample()
            final = prior.admission.elapsed_ms + window.milliseconds
            if final != self.state.elapsed_ms:
                self.snapshot = replace(
                    self.snapshot, admission=replace(self.state, elapsed_ms=final)
                )
        if view.stop is CollectionStop.CANCELLED:
            raise Stop("cancelled")
        self.check_cancel()
        if not self.state.usage.remaining_ms:
            raise Stop("deadline")
        if view.stop in (CollectionStop.FAILED, SelectionStop.UNEXPECTED):
            raise Stop("repository_collection_failed", failed=True)

    def investigate(
        self,
        request: RepositoryContextRequest | None,
        provider: RepositoryContextPort | None,
        clock_ns: Callable[[], int],
    ) -> None:
        self.check_cancel()
        life = self.snapshot.lifecycle.start(
            actor="orchestrator", reason="collect_fixture"
        )
        self.publish(replace(self.snapshot, lifecycle=life))
        self.check_cancel()
        fixture = self.fixture
        if (
            fixture.supported_environments is not None
            and fixture.verification_context.environment
            not in fixture.supported_environments
        ):
            raise Stop("unsupported_environment")
        if request is not None:
            assert provider is not None
            self.collect_repository(request, provider, clock_ns)
        self.advance(Phase.REPRODUCING, "fixture_collected")
        self.execute(fixture.reproduction)
        report = self.assess()
        if Criterion.REPRODUCTION in report.localization.unmet:
            exclusion = report.observations[-1].reason
            if exclusion is Reason.OPERATIONAL:
                outcome = self.state.records.results[-1].observed_outcome
                raise Stop("reproduction_" + outcome.value)
            if exclusion:
                raise Stop("reproduction_" + exclusion.name.lower())
            raise Stop("failure_not_reproduced")
        if fixture.baseline:
            self.execute(fixture.baseline)
            if (
                Criterion.BASELINE not in self.assess().localization.unmet
                and fixture.localization_plans
            ):
                self.advance(Phase.LOCALIZING, "comparable_baseline")
                for plan in fixture.localization_plans:
                    self.execute(plan)
                    self.assess()
        self.explore()

    def explore(self) -> None:
        # Each pass requires a new charged hypothesis call. Every rejected
        # plan below similarly consumes a call, even at zero simulated time.
        focus = None
        while True:
            self.check_capacity()
            if not any(
                not any(probe.matches(p) for p in self.state.records.experiments)
                for probe in self.fixture.permitted_probes
            ):
                raise Stop("no_useful_experiment")
            self.advance(
                Phase.HYPOTHESIZING, "reconsider" if focus else "explore_mechanism"
            )
            purpose = (
                r.ReasoningPurpose.REVISE_HYPOTHESIS
                if focus
                else r.ReasoningPurpose.HYPOTHESIZE
            )
            proposal = self.reason(purpose, focus)
            assert isinstance(proposal, r.HypothesisProposal)
            candidate = proposal.hypothesis
            records = self.state.records.add_hypothesis(candidate)
            self.publish(
                replace(self.snapshot, admission=replace(self.state, records=records))
            )
            focus = HypothesisRef(records.investigation_id, candidate.hypothesis_id)
            if proposal.revises:
                self.event(Decision.REVISED, proposal.revises, focus)
            self.assess()
            self.check_cancel()
            self.advance(Phase.PLANNING, "hypothesis_recorded")
            while self.snapshot.lifecycle.investigation.phase is Phase.PLANNING:
                proposed = self.reason(r.ReasoningPurpose.PLAN_EXPERIMENT, focus)
                assert isinstance(proposed, r.ExperimentProposal)
                plan = proposed.experiment
                if not any(
                    probe.matches(plan) for probe in self.fixture.permitted_probes
                ):
                    self.event(Decision.UNAUTHORIZED)
                    continue
                rule = next(
                    (
                        rule
                        for rule in self.fixture.expectations
                        if rule.candidate == candidate
                        and rule.intervention == plan.intervention_fingerprint
                        and rule.expected is plan.predicted_outcome
                    ),
                    None,
                )
                self.execute(plan, rule)
            self.advance(Phase.ASSESSING, "probe_settled")
            report = self.assess()
            self.check_cancel()
            if report.mechanism.status is FindingStatus.SUPPORTED:
                raise Stop("verification_complete")

    def finish(self, stop: Stop) -> InvestigationSnapshot:
        self.close_pending()
        if not stop.failed and stop.reason != "cancelled":
            if self.snapshot.lifecycle.investigation.phase is Phase.EXECUTING:
                self.advance(Phase.ASSESSING, "execution_stopped")
            self.advance(Phase.FINALIZING, stop.reason)
        if (
            not stop.failed
            and stop.reason != "cancelled"
            and self.cancelled
            and self.cancelled()
        ):
            stop = Stop("cancelled")
        report = verify(self.state, self.snapshot.verification_context)
        history = self.snapshot.assessments
        if not history or history[-1] != report:
            history = (*history, report)
        life = self.snapshot.lifecycle
        published = replace(
            life.investigation,
            localization_status=report.localization.status,
            mechanism_status=report.mechanism.status,
            remediation_status=report.remediation.status,
        )
        life = replace(life, investigation=published)
        if stop.reason == "cancelled":
            terminal = life.cancel(actor="orchestrator", reason=stop.reason)
        elif stop.failed:
            terminal = life.fail(actor="orchestrator", reason=stop.reason)
        else:
            outcome = (
                Outcome.UNSUPPORTED
                if stop.reason == "unsupported_environment"
                else report.diagnostic_outcome
            )
            terminal = life.complete(outcome, actor="orchestrator", reason=stop.reason)
        self.publish(replace(self.snapshot, lifecycle=terminal, assessments=history))
        if self.store.load(self.snapshot.investigation_id) is not self.snapshot:
            raise RuntimeError("store failed to retain terminal snapshot")
        return self.snapshot
