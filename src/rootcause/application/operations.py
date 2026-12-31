"""Single-run capability operations. Publish only complete, immutable checkpoints."""

from collections.abc import Callable
from dataclasses import replace

from rootcause.domain import admission as a
from rootcause.domain import verification as v
from rootcause.domain.evidence import Evidence, EvidenceKind
from rootcause.domain.experiment import Experiment, ExperimentResult
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.identifiers import EvidenceId, HypothesisRef, require_type
from rootcause.domain.investigation import InvestigationPhase as Phase

from . import execution as e
from . import reasoning as r
from .contracts import CorrelationError
from .events import CoordinationEvent, Decision
from .fixtures import InvestigationFixture
from .ports import ExecutionPort, InvestigationStore, ReasoningPort
from .snapshots import InvestigationSnapshot, validate_collection_transition


class Stop(Exception):
    """Internal non-local exit to a single cleanup and finalization path."""

    def __init__(self, reason: str, *, failed: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.failed = failed


def accepted(result: a.Decision) -> a.Admission:
    if isinstance(result, a.Accepted):
        return result.state
    if result.reason in (
        a.Reason.EXECUTIONS_EXHAUSTED,
        a.Reason.CALLS_EXHAUSTED,
        a.Reason.DURATION,
        a.Reason.DEADLINE,
        a.Reason.INPUT_LIMIT,
        a.Reason.OUTPUT_LIMIT,
    ):
        raise Stop(result.reason.name.lower())
    raise RuntimeError(f"unexpected admission rejection: {result.reason.name}")


class Operations:
    def __init__(
        self,
        fixture: InvestigationFixture,
        snapshot: InvestigationSnapshot,
        reasoning: ReasoningPort,
        execution: ExecutionPort,
        store: InvestigationStore,
        cancelled: Callable[[], bool] | None,
    ) -> None:
        self.fixture = fixture
        self.snapshot = snapshot
        self.reasoning = reasoning
        self.execution = execution
        self.store = store
        self.cancelled = cancelled

    @property
    def state(self) -> a.Admission:
        return self.snapshot.admission

    def publish(self, snapshot: InvestigationSnapshot) -> None:
        validate_collection_transition(self.snapshot, snapshot)
        self.store.save(snapshot)
        self.snapshot = snapshot

    def advance(self, phase: Phase, reason: str) -> None:
        life = self.snapshot.lifecycle.advance(
            phase, actor="orchestrator", reason=reason
        )
        self.publish(replace(self.snapshot, lifecycle=life))

    def check_cancel(self) -> None:
        if self.cancelled and self.cancelled():
            raise Stop("cancelled")

    def check_capacity(self, *, unresolved_attempt: bool = False) -> None:
        """A blocked retry cannot resolve an unknown execution completion."""
        self.check_cancel()
        usage = self.state.usage
        if not usage.remaining_ms:
            raise Stop("deadline", failed=unresolved_attempt)
        if not usage.available_executions:
            raise Stop("executions_exhausted", failed=unresolved_attempt)
        if self.fixture.execution_duration_ms > usage.remaining_ms:
            raise Stop("duration", failed=unresolved_attempt)

    def overran(self) -> bool:
        return self.state.history[-1].overrun or self.state.usage.wall_overrun

    def assess(self) -> v.VerificationAssessment:
        report = v.verify(self.state, self.snapshot.verification_context)
        prior = self.snapshot.assessments
        if not prior or report != prior[-1]:
            self.publish(replace(self.snapshot, assessments=(*prior, report)))
        return report

    def event(
        self,
        decision: Decision,
        previous: HypothesisRef | None = None,
        revision: HypothesisRef | None = None,
    ) -> None:
        phase = self.snapshot.lifecycle.investigation.phase
        assert phase is not None
        history = self.snapshot.events
        event = CoordinationEvent(
            self.snapshot.investigation_id,
            len(history) + 1,
            phase,
            self.state.history[-1].reservation.sequence,
            decision,
            previous,
            revision,
        )
        self.publish(replace(self.snapshot, events=(*history, event)))

    def close_pending(self) -> None:
        state = self.state
        ticket = state.pending
        if ticket is None:
            return
        inv = self.snapshot.lifecycle.investigation
        ctx = self.snapshot.verification_context
        if state.started_ms is None:
            closed = state.release(inv, ticket, state.elapsed_ms)
            ctx = replace(
                ctx,
                declarations=tuple(
                    d for d in ctx.declarations if d.ticket is not ticket
                ),
            )
        else:
            closed = state.abandon(inv, ticket, state.elapsed_ms)
        self.publish(
            replace(self.snapshot, admission=accepted(closed), verification_context=ctx)
        )

    def start(self) -> a.Reservation:
        self.check_cancel()
        state = self.state
        ticket = state.pending
        assert ticket is not None
        started = accepted(
            state.start(self.snapshot.lifecycle.investigation, ticket, state.elapsed_ms)
        )
        self.publish(replace(self.snapshot, admission=started))
        self.check_cancel()
        return ticket

    def reserve_execution(self, held: a.Admission, rule: v.Expectation | None) -> None:
        ctx = self.snapshot.verification_context
        if rule:
            ctx = replace(ctx, declarations=(*ctx.declarations, v.declare(held, rule)))
        self.publish(replace(self.snapshot, admission=held, verification_context=ctx))

    def execute(self, plan: Experiment, rule: v.Expectation | None = None) -> None:
        self.check_capacity()
        inv = self.snapshot.lifecycle.investigation
        duration = self.fixture.execution_duration_ms
        decision = self.state.propose(inv, plan, self.state.elapsed_ms, duration)
        if isinstance(decision, a.Rejected) and decision.reason in (
            a.Reason.DUPLICATE,
            a.Reason.DUPLICATE_ID,
        ):
            self.event(Decision.DUPLICATE)
            return
        self.reserve_execution(accepted(decision), rule)
        if plan.kind is K.HYPOTHESIS_TEST:
            self.check_cancel()
            self.advance(Phase.EXECUTING, "experiment_reserved")
        policy = self.fixture.retry_policy
        while True:
            ticket = self.start()
            work = ticket.work
            assert isinstance(work, a.Execution)
            request = e.ExecutionRequest.from_started(
                self.state, self.snapshot.verification_context.environment
            )
            reply = self.execution.execute(request)
            require_type(reply, e.ExecutionResponse, "execution response")
            try:
                e.validate_execution_response(request, reply)
            except CorrelationError as error:
                raise Stop("execution_correlation_failure", failed=True) from error
            result = self.record_execution(ticket, reply)
            self.check_cancel()
            if (
                isinstance(reply.observation, e.ExecutionFailure)
                and reply.observation.reason is e.ExecutionFailureReason.UNAVAILABLE
            ):
                raise Stop("executor_unavailable", failed=True)
            if self.overran():
                if result is None:
                    raise Stop("unknown_completion", failed=True)
                raise Stop("resource_overrun")
            transient = (
                result.observed_outcome in policy.transient
                if result
                else policy.safe_repeat_unknown
            )
            if not transient or work.attempt > policy.max_retries:
                if result is None:
                    raise Stop("unknown_completion", failed=True)
                return
            self.check_capacity(unresolved_attempt=result is None)
            self.event(Decision.RETRY_REQUESTED)
            self.check_cancel()
            retry = self.state.retry(
                self.snapshot.lifecycle.investigation,
                work.ref,
                self.state.elapsed_ms,
                duration,
            )
            self.reserve_execution(accepted(retry), rule)

    def record_execution(
        self, ticket: a.Reservation, reply: e.ExecutionResponse
    ) -> ExperimentResult | None:
        observation = reply.observation
        result = (
            observation.result
            if isinstance(observation, e.ExecutionObservation)
            else None
        )
        at = self.state.elapsed_ms + reply.duration_ms
        inv = self.snapshot.lifecycle.investigation
        closed = self.state.settle(inv, ticket, at, result)
        if isinstance(closed, a.Rejected) and closed.reason is a.Reason.RESULT_MISMATCH:
            state = accepted(self.state.settle(inv, ticket, at, None))
            self.publish(replace(self.snapshot, admission=state))
            raise Stop("invalid_execution_result", failed=True)
        state = accepted(closed)
        ctx = self.snapshot.verification_context
        if isinstance(observation, e.ExecutionObservation):
            name = f"execution-{ticket.sequence}"
            used = {item.evidence_id.value for item in state.records.evidence}
            while name in used:
                name += "-"
            item = Evidence(
                investigation_id=self.snapshot.investigation_id,
                evidence_id=EvidenceId(name),
                kind=EvidenceKind.EXECUTION,
                observation=observation.result.observed_outcome.value,
                result_ref=observation.identity.result,
            )
            state = replace(state, records=state.records.record_evidence(item))
            ctx = replace(ctx, executions=(*ctx.executions, observation.identity))
        self.publish(replace(self.snapshot, admission=state, verification_context=ctx))
        return result

    def reason(
        self, purpose: r.ReasoningPurpose, focus: HypothesisRef | None
    ) -> r.HypothesisProposal | r.ExperimentProposal:
        # Each rejection has already consumed a model call before we repeat.
        while True:
            self.check_capacity()
            inv = self.snapshot.lifecycle.investigation
            held = accepted(
                self.state.model_call(
                    inv, self.fixture.model_call, self.state.elapsed_ms
                )
            )
            self.publish(replace(self.snapshot, admission=held))
            ticket = self.start()
            budget = self.state.usage
            request = r.ReasoningRequest(
                ticket.sequence,
                purpose,
                self.state.records,
                self.fixture.model_call,
                budget.remaining_ms,
                budget.available_executions,
                budget.available_calls,
                focus,
                self.snapshot.repository_context,
            )
            response = self.reasoning.reason(request)
            require_type(response, r.ReasoningResponse, "reasoning response")
            decision: r.ReasoningDecision | None = response.decision
            try:
                r.validate_reasoning_response(request, response)
            except CorrelationError as error:
                raise Stop("reasoning_correlation_failure", failed=True) from error
            except ValueError:
                decision = None
            settled = accepted(
                self.state.settle(
                    inv,
                    ticket,
                    self.state.elapsed_ms + response.duration_ms,
                    response.usage,
                )
            )
            self.publish(replace(self.snapshot, admission=settled))
            if decision is None:
                self.event(Decision.INVALID_PROPOSAL)
            self.check_cancel()
            if isinstance(decision, r.ReasoningFailure):
                raise Stop("reasoning_" + decision.reason.name.lower(), failed=True)
            if self.overran():
                raise Stop("resource_overrun")
            if isinstance(decision, r.StopProposal):
                raise Stop(decision.reason.name.lower())
            if decision is not None:
                return decision
