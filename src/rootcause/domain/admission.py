"""Structural admission only. No repository authorization or runtime enforcement.

Keep one authoritative snapshot per investigation and pass the latest Investigation
to each operation. Independently branched snapshots need persistence-level fencing.
Only settlement appends results. Carry the returned snapshot forward when adding
hypotheses or evidence, never reconstruct accounting from observations alone.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum, auto

from .budget import BudgetLimits, BudgetUsage, ModelCall, TokenUsage, require_count
from .experiment import Experiment, ExperimentResult, ObservedOutcome
from .experiment import ExperimentKind as K
from .identifiers import ExperimentRef, require_type
from .investigation import Investigation, InvestigationId, LifecycleState
from .investigation import InvestigationPhase as Phase
from .records import InvestigationRecords


class Reason(Enum):
    UNSUPPORTED = auto()
    OWNER = auto()
    NOT_RUNNING = auto()
    PHASE = auto()
    UNKNOWN_HYPOTHESIS = auto()
    UNKNOWN_EXPERIMENT = auto()
    DUPLICATE_ID = auto()
    DUPLICATE = auto()
    INVALID_RETRY = auto()
    BUSY = auto()
    STALE = auto()
    INVALID_STATE = auto()
    RESULT_MISMATCH = auto()
    EXECUTIONS_EXHAUSTED = auto()
    CALLS_EXHAUSTED = auto()
    DEADLINE = auto()
    DURATION = auto()
    INPUT_LIMIT = auto()
    OUTPUT_LIMIT = auto()
    INVALID_TIME = auto()


@dataclass(frozen=True, slots=True)
class Rejected:
    reason: Reason


@dataclass(frozen=True, slots=True)
class Accepted:
    state: Admission


type Decision = Accepted | Rejected


@dataclass(frozen=True, slots=True)
class Execution:
    plan: Experiment
    attempt: int
    duration_ms: int

    @property
    def ref(self) -> ExperimentRef:
        return ExperimentRef(self.plan.investigation_id, self.plan.experiment_id)


@dataclass(frozen=True, slots=True)
class Reservation:
    investigation_id: InvestigationId
    sequence: int
    work: Execution | ModelCall
    reserved_ms: int

    def __post_init__(self) -> None:
        require_count(self.reserved_ms)


@dataclass(frozen=True, slots=True)
class Settlement:
    reservation: Reservation
    started_ms: int | None
    elapsed_ms: int
    observation: ExperimentResult | TokenUsage | None

    @property
    def overrun(self) -> bool:
        work = self.reservation.work
        if isinstance(work, Execution):
            return (
                self.started_ms is not None
                and self.elapsed_ms - self.started_ms > work.duration_ms
            )
        return isinstance(self.observation, TokenUsage) and self.observation.exceeds(
            work
        )


def _retryable(entry: Settlement) -> bool:
    observed = entry.observation
    return observed is None or (
        isinstance(observed, ExperimentResult)
        and observed.observed_outcome
        in (
            ObservedOutcome.SETUP_ERROR,
            ObservedOutcome.TIMEOUT,
            ObservedOutcome.UNRESOLVED,
        )
    )


def _matches(
    work: Execution | ModelCall, observation: ExperimentResult | TokenUsage | None
) -> bool:
    if observation is None:
        return True
    if isinstance(work, Execution):
        return (
            isinstance(observation, ExperimentResult)
            and observation.experiment_ref == work.ref
            and observation.attempt == work.attempt
        )
    return isinstance(observation, TokenUsage)


def _token_limit(call: ModelCall, limits: BudgetLimits) -> Reason | None:
    if (
        not limits.max_model_input_tokens
        or call.input_tokens > limits.max_model_input_tokens
    ):
        return Reason.INPUT_LIMIT
    if call.max_output_tokens > limits.max_model_output_tokens:
        return Reason.OUTPUT_LIMIT
    return None


def _identity(plan: Experiment) -> tuple[str, str, str | None]:
    # Kind selects a phase, not a different physical execution. Assume one
    # profile and opaque, stable identifiers supplied by the trusted caller.
    return plan.revision, plan.test_target_id, plan.intervention_fingerprint


_PHASE = {
    K.BASELINE: Phase.REPRODUCING,
    K.REPRODUCTION: Phase.REPRODUCING,
    K.LOCALIZATION: Phase.LOCALIZING,
    K.HYPOTHESIS_TEST: Phase.PLANNING,
}


@dataclass(frozen=True, slots=True)
class Admission:
    """Start with owned records without results and explicit limits.

    Use the exact pending object for start and cleanup. Pass the Accepted state
    forward, including after settlement. To append evidence or hypotheses, use
    dataclasses.replace(state, records=state.records.record_evidence(...)) or
    the corresponding add_hypothesis operation. Never reset history or limits.
    """

    records: InvestigationRecords
    limits: BudgetLimits
    elapsed_ms: int = 0
    pending: Reservation | None = None
    started_ms: int | None = None
    history: tuple[Settlement, ...] = ()
    _sequence: int = 0

    def __post_init__(self) -> None:
        require_type(self.records, InvestigationRecords, "records")
        require_type(self.limits, BudgetLimits, "limits")
        require_type(self.history, tuple, "history")
        if self.records.results != tuple(
            s.observation
            for s in self.history
            if isinstance(s.observation, ExperimentResult)
        ):
            raise ValueError("results must come from settlement")
        require_count(self._sequence)
        previous = 0
        elapsed = 0
        attempts: dict[ExperimentRef, list[Settlement]] = {}
        for entry in self.history:
            require_type(entry, Settlement, "settlement")
            ticket = entry.reservation
            self._validate_ticket(ticket, previous, attempts)
            self._validate_window(ticket, ticket.reserved_ms, elapsed)
            previous = ticket.sequence
            require_count(entry.elapsed_ms, ticket.reserved_ms)
            if entry.started_ms is not None:
                self._validate_window(ticket, entry.started_ms, ticket.reserved_ms)
                require_count(entry.elapsed_ms, entry.started_ms)
            elif entry.observation is not None:
                raise ValueError("unconfirmed dispatch cannot have an observation")
            if not _matches(ticket.work, entry.observation):
                raise ValueError("observation mismatch")
            if isinstance(ticket.work, Execution):
                attempts.setdefault(ticket.work.ref, []).append(entry)
            elapsed = entry.elapsed_ms
        if self.pending is not None:
            self._validate_ticket(self.pending, previous, attempts)
            self._validate_window(self.pending, self.pending.reserved_ms, elapsed)
            elapsed = self.pending.reserved_ms
            if self.pending.sequence != self._sequence:
                raise ValueError("stale reservation")
        if self.started_ms is not None:
            if self.pending is None:
                raise ValueError("no reservation")
            self._validate_window(self.pending, self.started_ms, elapsed)
            elapsed = self.started_ms
        require_count(self.elapsed_ms, elapsed)
        _ = self.usage  # Validate held plus consumed capacity on construction.

    def _validate_window(self, ticket: Reservation, at_ms: int, previous: int) -> None:
        require_count(at_ms, previous)
        remaining = self.limits.max_wall_time_ms - at_ms
        if remaining <= 0 or (
            isinstance(ticket.work, Execution) and ticket.work.duration_ms > remaining
        ):
            raise ValueError("reservation or start exceeds investigation deadline")

    def _validate_ticket(
        self,
        ticket: Reservation,
        previous: int,
        attempts: dict[ExperimentRef, list[Settlement]],
    ) -> None:
        require_type(ticket, Reservation, "reservation")
        require_count(ticket.sequence, previous + 1)
        if (
            ticket.investigation_id != self.records.investigation_id
            or ticket.sequence > self._sequence
        ):
            raise ValueError("invalid reservation identity")
        work = ticket.work
        if isinstance(work, Execution):
            require_count(work.attempt, 1)
            require_count(work.duration_ms, 1)
            if (
                work.plan not in self.records.experiments
                or work.duration_ms > self.limits.max_execution_duration_ms
            ):
                raise ValueError("invalid execution reservation")
            prior = attempts.get(work.ref, [])
            if prior and not _retryable(prior[-1]):
                raise ValueError("ineligible retry")
            if work.attempt != len(prior) + 1:
                raise ValueError("invalid attempt sequence")
        elif not isinstance(work, ModelCall) or _token_limit(work, self.limits):
            raise ValueError("invalid call reservation")

    def observe_elapsed(self, elapsed_ms: int) -> Admission:
        """Checkpoint elapsed time outside work. Rejections never advance time."""
        require_count(elapsed_ms, self.elapsed_ms)
        return replace(self, elapsed_ms=elapsed_ms)

    @property
    def usage(self) -> BudgetUsage:
        executions = sum(
            isinstance(s.reservation.work, Execution) for s in self.history
        )
        calls = len(self.history) - executions
        held_execution = held_call = 0
        if self.pending:
            execution = isinstance(self.pending.work, Execution)
            if self.started_ms is None:
                held_execution, held_call = int(execution), int(not execution)
            elif execution:
                executions += 1
            else:
                calls += 1
        return BudgetUsage(
            self.limits, self.elapsed_ms, executions, calls, held_execution, held_call
        )

    def _check(
        self, inv: Investigation, elapsed_ms: int, *, cleanup: bool = False
    ) -> Rejected | None:
        if inv.investigation_id != self.records.investigation_id:
            return Rejected(Reason.OWNER)
        if type(elapsed_ms) is not int or elapsed_ms < self.elapsed_ms:
            return Rejected(Reason.INVALID_TIME)
        if not cleanup:
            if inv.lifecycle_state is not LifecycleState.RUNNING:
                return Rejected(Reason.NOT_RUNNING)
            if elapsed_ms >= self.limits.max_wall_time_ms:
                return Rejected(Reason.DEADLINE)
        return None

    def _reserve(
        self,
        work: Execution | ModelCall,
        elapsed_ms: int,
        records: InvestigationRecords,
    ) -> Accepted:
        seq = self._sequence + 1
        return Accepted(
            replace(
                self,
                records=records,
                pending=Reservation(
                    records.investigation_id, seq, work, reserved_ms=elapsed_ms
                ),
                elapsed_ms=elapsed_ms,
                _sequence=seq,
            )
        )

    def propose(
        self, inv: Investigation, plan: object, elapsed_ms: int, duration_ms: int
    ) -> Decision:
        if not isinstance(plan, Experiment):
            return Rejected(Reason.UNSUPPORTED)
        if error := self._check(inv, elapsed_ms):
            return error
        if plan.investigation_id != inv.investigation_id:
            return Rejected(Reason.OWNER)
        if inv.phase != _PHASE[plan.kind]:
            return Rejected(Reason.PHASE)
        if plan.hypothesis_ref and not any(
            h.hypothesis_id == plan.hypothesis_ref.hypothesis_id
            for h in self.records.hypotheses
        ):
            return Rejected(Reason.UNKNOWN_HYPOTHESIS)
        if any(e.experiment_id == plan.experiment_id for e in self.records.experiments):
            return Rejected(Reason.DUPLICATE_ID)
        if any(_identity(e) == _identity(plan) for e in self.records.experiments):
            return Rejected(Reason.DUPLICATE)
        return self._execution(
            plan, 1, elapsed_ms, duration_ms, self.records.add_experiment(plan)
        )

    def _execution(
        self,
        plan: Experiment,
        attempt: int,
        elapsed_ms: int,
        duration_ms: int,
        records: InvestigationRecords,
    ) -> Decision:
        if self.pending:
            return Rejected(Reason.BUSY)
        if not self.usage.available_executions:
            return Rejected(Reason.EXECUTIONS_EXHAUSTED)
        if type(duration_ms) is not int or not 0 < duration_ms <= min(
            self.limits.max_execution_duration_ms,
            self.limits.max_wall_time_ms - elapsed_ms,
        ):
            return Rejected(Reason.DURATION)
        return self._reserve(Execution(plan, attempt, duration_ms), elapsed_ms, records)

    def existing(
        self, inv: Investigation, ref: ExperimentRef, elapsed_ms: int, duration_ms: int
    ) -> Decision:
        """Reserve the first attempt of a saved, never charged plan."""
        return self._repeat(inv, ref, elapsed_ms, duration_ms, retry=False)

    def retry(
        self, inv: Investigation, ref: ExperimentRef, elapsed_ms: int, duration_ms: int
    ) -> Decision:
        """The caller must independently establish that the failure is transient."""
        return self._repeat(inv, ref, elapsed_ms, duration_ms, retry=True)

    def _repeat(
        self,
        inv: Investigation,
        ref: ExperimentRef,
        elapsed_ms: int,
        duration_ms: int,
        *,
        retry: bool,
    ) -> Decision:
        if error := self._check(inv, elapsed_ms):
            return error
        if not isinstance(ref, ExperimentRef):
            return Rejected(Reason.UNSUPPORTED)
        if ref.investigation_id != inv.investigation_id:
            return Rejected(Reason.OWNER)
        plan = next(
            (
                p
                for p in self.records.experiments
                if p.experiment_id == ref.experiment_id
            ),
            None,
        )
        if plan is None:
            return Rejected(Reason.UNKNOWN_EXPERIMENT)
        if any(
            p != plan and _identity(p) == _identity(plan)
            for p in self.records.experiments
        ):
            return Rejected(Reason.DUPLICATE)
        phase = (
            Phase.EXECUTING
            if (retry or inv.phase == Phase.EXECUTING)
            and plan.kind == K.HYPOTHESIS_TEST
            else _PHASE[plan.kind]
        )
        if inv.phase != phase:
            return Rejected(Reason.PHASE)
        if self.pending:
            return Rejected(Reason.BUSY)
        prior = [
            s
            for s in self.history
            if isinstance(s.reservation.work, Execution)
            and s.reservation.work.ref == ref
        ]
        if bool(prior) != retry or (prior and not _retryable(prior[-1])):
            return Rejected(Reason.INVALID_RETRY)
        return self._execution(
            plan, len(prior) + 1, elapsed_ms, duration_ms, self.records
        )

    def model_call(
        self, inv: Investigation, call: ModelCall, elapsed_ms: int
    ) -> Decision:
        if error := self._check(inv, elapsed_ms):
            return error
        if not isinstance(call, ModelCall):
            return Rejected(Reason.UNSUPPORTED)
        if inv.phase not in (Phase.HYPOTHESIZING, Phase.PLANNING):
            return Rejected(Reason.PHASE)
        if self.pending:
            return Rejected(Reason.BUSY)
        if not self.usage.available_calls:
            return Rejected(Reason.CALLS_EXHAUSTED)
        if reason := _token_limit(call, self.limits):
            return Rejected(reason)
        return self._reserve(call, elapsed_ms, self.records)

    def _ticket(
        self,
        inv: Investigation,
        ticket: Reservation,
        elapsed_ms: int,
        *,
        cleanup: bool = True,
    ) -> Rejected | None:
        if error := self._check(inv, elapsed_ms, cleanup=cleanup):
            return error
        if self.pending is None or ticket is not self.pending:
            return Rejected(Reason.STALE)
        return None

    def start(
        self, inv: Investigation, ticket: Reservation, elapsed_ms: int
    ) -> Decision:
        if error := self._ticket(inv, ticket, elapsed_ms, cleanup=False):
            return error
        if self.started_ms is not None:
            return Rejected(Reason.INVALID_STATE)
        work = ticket.work
        if isinstance(work, Execution):
            phase = (
                Phase.EXECUTING
                if work.plan.kind == K.HYPOTHESIS_TEST
                else _PHASE[work.plan.kind]
            )
            if inv.phase != phase:
                return Rejected(Reason.PHASE)
            if elapsed_ms + work.duration_ms > self.limits.max_wall_time_ms:
                return Rejected(Reason.DURATION)
        elif inv.phase not in (Phase.HYPOTHESIZING, Phase.PLANNING):
            return Rejected(Reason.PHASE)
        return Accepted(replace(self, started_ms=elapsed_ms, elapsed_ms=elapsed_ms))

    def release(
        self, inv: Investigation, ticket: Reservation, elapsed_ms: int
    ) -> Decision:
        """Caller confirms no dispatch occurred."""
        if error := self._ticket(inv, ticket, elapsed_ms):
            return error
        if self.started_ms is not None:
            return Rejected(Reason.INVALID_STATE)
        return Accepted(replace(self, pending=None, elapsed_ms=elapsed_ms))

    def abandon(
        self, inv: Investigation, ticket: Reservation, elapsed_ms: int
    ) -> Decision:
        """Dispatch or completion uncertain. Charge once without inventing a result."""
        if error := self._ticket(inv, ticket, elapsed_ms):
            return error
        return self._close(ticket, elapsed_ms, None, self.records)

    def settle(
        self,
        inv: Investigation,
        ticket: Reservation,
        elapsed_ms: int,
        observation: ExperimentResult | TokenUsage | None,
    ) -> Decision:
        """Atomically close a started attempt and append its observation if known."""
        if error := self._ticket(inv, ticket, elapsed_ms):
            return error
        if self.started_ms is None:
            return Rejected(Reason.INVALID_STATE)
        records = self.records
        work = ticket.work
        if not _matches(work, observation):
            return Rejected(Reason.RESULT_MISMATCH)
        if isinstance(observation, ExperimentResult):
            if any(r.result_id == observation.result_id for r in records.results):
                return Rejected(Reason.RESULT_MISMATCH)
            records = records.record_result(observation)
        return self._close(ticket, elapsed_ms, observation, records)

    def _close(
        self,
        ticket: Reservation,
        elapsed_ms: int,
        observation: ExperimentResult | TokenUsage | None,
        records: InvestigationRecords,
    ) -> Accepted:
        entry = Settlement(ticket, self.started_ms, elapsed_ms, observation)
        return Accepted(
            replace(
                self,
                records=records,
                pending=None,
                started_ms=None,
                elapsed_ms=elapsed_ms,
                history=(*self.history, entry),
            )
        )
