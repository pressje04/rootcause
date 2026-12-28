"""Application decisions keyed to charged work. Terminal reasons use lifecycle history."""

from dataclasses import dataclass
from enum import Enum, auto

from rootcause.domain.admission import Admission, Execution
from rootcause.domain.budget import TokenUsage, require_count
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ExperimentResult
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.identifiers import HypothesisRef, require_type
from rootcause.domain.investigation import InvestigationId
from rootcause.domain.investigation import InvestigationPhase as Phase


class Decision(Enum):
    INVALID_PROPOSAL = auto()
    UNAUTHORIZED = auto()
    DUPLICATE = auto()
    REVISED = auto()
    RETRY_REQUESTED = auto()


@dataclass(frozen=True, slots=True)
class CoordinationEvent:
    investigation_id: InvestigationId
    sequence: int
    phase: Phase
    reservation_sequence: int
    decision: Decision
    previous: HypothesisRef | None = None
    revision: HypothesisRef | None = None

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "owner")
        require_type(self.phase, Phase, "phase")
        require_count(self.sequence, 1)
        require_count(self.reservation_sequence, 1)
        require_type(self.decision, Decision, "decision")
        if self.decision is Decision.REVISED:
            for ref in (self.previous, self.revision):
                if (
                    not isinstance(ref, HypothesisRef)
                    or ref.investigation_id != self.investigation_id
                ):
                    raise ValueError("missing or foreign revision reference")
            if self.previous == self.revision or self.phase is not Phase.HYPOTHESIZING:
                raise ValueError("invalid revision")
        elif self.previous is not None or self.revision is not None:
            raise ValueError("unexpected revision references")
        elif (
            self.decision is not Decision.RETRY_REQUESTED
            and self.phase is not Phase.PLANNING
            and not (
                self.phase is Phase.HYPOTHESIZING
                and self.decision is Decision.INVALID_PROPOSAL
            )
        ):
            raise ValueError("unexpected reasoning phase")


def validate_events(events: tuple[CoordinationEvent, ...], state: Admission) -> None:
    require_type(events, tuple, "events")
    if not events:
        return
    entries = {s.reservation.sequence: s for s in state.history}
    owner = state.records.investigation_id
    order = {
        HypothesisRef(owner, h.hypothesis_id): i
        for i, h in enumerate(state.records.hypotheses)
    }
    last = 0
    for index, event in enumerate(events, 1):
        require_type(event, CoordinationEvent, "event")
        entry = entries.get(event.reservation_sequence)
        if (
            event.investigation_id != owner
            or index != event.sequence
            or event.reservation_sequence <= last
            or entry is None
            or entry.started_ms is None
        ):
            raise ValueError("misattributed coordination event")
        last = event.reservation_sequence
        work = entry.reservation.work
        if event.decision is Decision.RETRY_REQUESTED:
            if not isinstance(work, Execution):
                raise ValueError("expected execution")
            phase = {
                K.REPRODUCTION: Phase.REPRODUCING,
                K.BASELINE: Phase.REPRODUCING,
                K.LOCALIZATION: Phase.LOCALIZING,
                K.HYPOTHESIS_TEST: Phase.EXECUTING,
            }[work.plan.kind]
            if event.phase is not phase or (
                isinstance(entry.observation, ExperimentResult)
                and entry.observation.observed_outcome
                in (O.PASS, O.TEST_FAILURE, O.CANCELLED)
            ):
                raise ValueError("invalid retry attribution")
        elif not isinstance(entry.observation, TokenUsage):
            raise ValueError("expected settled reasoning usage")

    _check_reasoning_order(events, state, order)


def _check_reasoning_order(
    events: tuple[CoordinationEvent, ...],
    state: Admission,
    order: dict[HypothesisRef, int],
) -> None:
    """Check necessary ordering constraints of the sequential M1 workflow.

    Between experiments the first non-rejected reasoning call supplies the
    hypothesis. A revision follows the previous probe and introduces its
    immediate successor. Settlements do not retain request purposes or replies,
    so compatible calls cannot be authenticated or distinguished by content.
    """
    by_call = {event.reservation_sequence: event for event in events}
    previous = None
    revision = None
    unmarked_calls = 0
    for entry in state.history:
        ticket = entry.reservation
        work = ticket.work
        if isinstance(work, Execution):
            if revision is not None and revision != work.plan.hypothesis_ref:
                raise ValueError("revision does not match subsequent probe")
            previous = work.plan.hypothesis_ref
            revision = None
            unmarked_calls = 0
            continue
        event = by_call.get(ticket.sequence)
        if event is None:
            unmarked_calls += 1
            continue
        # Only one successful hypothesis call can precede a rejection.
        # An unmarked planning call ends this block (dispatch or stop).
        prior_calls = unmarked_calls + int(revision is not None)
        if prior_calls > 1:
            raise ValueError("reasoning decision after the planning call")
        phase = Phase.PLANNING if prior_calls else Phase.HYPOTHESIZING
        if event.phase is not phase:
            raise ValueError("reasoning event incompatible with call order")
        if event.decision is Decision.REVISED:
            if (
                previous is None
                or event.previous != previous
                or event.revision is None
                or order.get(event.revision) != order[previous] + 1
            ):
                raise ValueError(
                    "revision must follow the previously tested hypothesis"
                )
            revision = event.revision
