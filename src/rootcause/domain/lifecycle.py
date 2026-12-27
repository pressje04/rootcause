"""Immutable operational transitions for one investigation."""

from dataclasses import dataclass, field, replace
from typing import Self

from .identifiers import require_text, require_type
from .investigation import DiagnosticOutcome as Outcome
from .investigation import (
    Investigation,
    InvestigationId,
)
from .investigation import InvestigationPhase as Phase
from .investigation import LifecycleState as State

_NEXT_PHASES = {
    Phase.COLLECTING: (Phase.REPRODUCING, Phase.FINALIZING),
    Phase.REPRODUCING: (Phase.LOCALIZING, Phase.HYPOTHESIZING, Phase.FINALIZING),
    Phase.LOCALIZING: (Phase.HYPOTHESIZING, Phase.FINALIZING),
    Phase.HYPOTHESIZING: (Phase.PLANNING, Phase.FINALIZING),
    Phase.PLANNING: (Phase.EXECUTING, Phase.FINALIZING),
    Phase.EXECUTING: (Phase.ASSESSING,),
    Phase.ASSESSING: (Phase.HYPOTHESIZING, Phase.FINALIZING),
    Phase.FINALIZING: (),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class TransitionEvent:
    """Actor is caller-supplied attribution, not an authenticated identity."""

    investigation_id: InvestigationId
    sequence: int
    previous_state: State
    previous_phase: Phase | None
    resulting_state: State
    resulting_phase: Phase | None
    diagnostic_outcome: Outcome | None
    actor: str
    reason: str

    def __post_init__(self) -> None:
        require_text(self.actor, "actor")
        require_text(self.reason, "reason")
        require_type(self.investigation_id, InvestigationId, "investigation_id")
        if type(self.sequence) is not int:
            raise TypeError("sequence must be an integer")
        if self.sequence < 1:
            raise ValueError("sequence must be positive")
        require_type(self.previous_state, State, "previous_state")
        require_type(self.resulting_state, State, "resulting_state")
        if self.previous_phase is not None:
            require_type(self.previous_phase, Phase, "previous_phase")
        if self.resulting_phase is not None:
            require_type(self.resulting_phase, Phase, "resulting_phase")
        if self.diagnostic_outcome is not None:
            require_type(self.diagnostic_outcome, Outcome, "diagnostic_outcome")
        self._validate_edge()

    def _validate_edge(self) -> None:
        if self.previous_state not in (State.QUEUED, State.RUNNING):
            raise ValueError("terminal investigations cannot transition")
        if (self.previous_state is State.RUNNING) != (self.previous_phase is not None):
            raise ValueError("invalid previous phase")
        if (self.resulting_state is State.RUNNING) != (
            self.resulting_phase is not None
        ):
            raise ValueError("invalid resulting phase")
        if self.resulting_state in (State.CANCELLED, State.FAILED):
            expected = (
                Outcome.OPERATIONAL_ERROR
                if self.resulting_state is State.FAILED
                else None
            )
            if self.diagnostic_outcome is not expected:
                raise ValueError("invalid interruption outcome")
            return
        if self.resulting_state is State.COMPLETED:
            if self.previous_phase is not Phase.FINALIZING:
                raise ValueError("only finalizing investigations can complete")
            if (
                self.diagnostic_outcome is None
                or self.diagnostic_outcome is Outcome.OPERATIONAL_ERROR
            ):
                raise ValueError("completion requires a diagnostic outcome")
            return
        if (
            self.resulting_state is not State.RUNNING
            or self.diagnostic_outcome is not None
        ):
            raise ValueError("expected a running phase without an outcome")
        if self.previous_state is State.QUEUED:
            if self.resulting_phase is not Phase.COLLECTING:
                raise ValueError("must start in collecting")
        elif (
            self.previous_phase is None
            or self.resulting_phase not in _NEXT_PHASES[self.previous_phase]
        ):
            raise ValueError("invalid phase transition")


@dataclass(frozen=True, slots=True)
class InvestigationLifecycle:
    """Track from QUEUED or explicitly start a partial history on an existing snapshot.

    Sequence numbers count transitions within the tracked history only.
    """

    investigation: Investigation
    history: tuple[TransitionEvent, ...] = ()
    partial_history: bool = field(default=False, kw_only=True)

    def __post_init__(self) -> None:
        current = self.investigation
        require_type(current, Investigation, "investigation")
        require_type(self.history, tuple, "history")
        require_type(self.partial_history, bool, "partial_history")
        previous: TransitionEvent | None = None
        for sequence, event in enumerate(self.history, 1):
            require_type(event, TransitionEvent, "history event")
            if event.investigation_id != current.investigation_id:
                raise ValueError("foreign transition event")
            if event.sequence != sequence:
                raise ValueError("history sequence must be contiguous from 1")
            if previous is not None and (
                event.previous_state,
                event.previous_phase,
            ) != (previous.resulting_state, previous.resulting_phase):
                raise ValueError("discontinuous transition history")
            previous = event

        origin = (
            self.history[0].previous_state if self.history else current.lifecycle_state
        )
        if self.partial_history != (origin is not State.QUEUED):
            raise ValueError(
                "partial_history must be true exactly when tracking starts outside QUEUED"
            )
        if previous is not None and (
            previous.resulting_state is not current.lifecycle_state
            or previous.resulting_phase is not current.phase
            or previous.diagnostic_outcome is not current.diagnostic_outcome
        ):
            raise ValueError("history does not end at the current snapshot")

    def start(self, *, actor: str, reason: str) -> Self:
        if self.investigation.lifecycle_state is not State.QUEUED:
            raise ValueError("only queued investigations can start")
        return self._transition(State.RUNNING, actor, reason, phase=Phase.COLLECTING)

    def advance(self, phase: Phase, *, actor: str, reason: str) -> Self:
        require_type(phase, Phase, "phase")
        if self.investigation.lifecycle_state is not State.RUNNING:
            raise ValueError("only running investigations can advance")
        return self._transition(State.RUNNING, actor, reason, phase=phase)

    def complete(self, outcome: Outcome, *, actor: str, reason: str) -> Self:
        require_type(outcome, Outcome, "outcome")
        return self._transition(State.COMPLETED, actor, reason, outcome=outcome)

    def cancel(self, *, actor: str, reason: str) -> Self:
        return self._transition(State.CANCELLED, actor, reason)

    def fail(self, *, actor: str, reason: str) -> Self:
        return self._transition(
            State.FAILED, actor, reason, outcome=Outcome.OPERATIONAL_ERROR
        )

    def _transition(
        self,
        state: State,
        actor: str,
        reason: str,
        *,
        phase: Phase | None = None,
        outcome: Outcome | None = None,
    ) -> Self:
        current = self.investigation
        event = TransitionEvent(
            investigation_id=current.investigation_id,
            sequence=len(self.history) + 1,
            previous_state=current.lifecycle_state,
            previous_phase=current.phase,
            resulting_state=state,
            resulting_phase=phase,
            diagnostic_outcome=outcome,
            actor=actor,
            reason=reason,
        )
        updated = replace(
            current, lifecycle_state=state, phase=phase, diagnostic_outcome=outcome
        )
        return replace(self, investigation=updated, history=(*self.history, event))
