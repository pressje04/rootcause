"""Single synchronous collection window. M1 and M2 retain separate limits."""

from collections.abc import Callable

from rootcause.application.contracts import CorrelationError
from rootcause.application.fixtures import InvestigationFixture
from rootcause.domain.identifiers import require_type

from .contracts import (
    PREFIX,
    RepositoryContextPort,
    RepositoryContextRequest,
    validate_response,
    validate_scope,
)
from .translation import CollectionStop, ProjectionLimit, RepositoryContextView


def bind(fixture: InvestigationFixture, request: RepositoryContextRequest) -> None:
    require_type(request, RepositoryContextRequest, "repository request")
    if (
        fixture.investigation_id != request.investigation_id
        or fixture.run_ref != request.run_ref
    ):
        raise CorrelationError("unrelated investigation")
    validate_scope(
        request.context.pair, request.context.target, fixture.verification_context
    )
    if any(
        e.evidence_id.value.startswith(PREFIX)
        or (e.source_ref and e.source_ref.reference.startswith(PREFIX))
        for e in fixture.initial_evidence
    ):
        raise CorrelationError("repository reference collision")


class _Interrupted(Exception):
    pass


class Collection:
    def __init__(
        self,
        request: RepositoryContextRequest,
        remaining_ms: int,
        clock_ns: Callable[[], int],
        cancelled: Callable[[], bool] | None,
    ):
        self.request = request
        self.clock_ns = clock_ns
        self.start = clock_ns()
        self.elapsed = 0
        self.limit = remaining_ms * 1_000_000
        self.cancelled = cancelled
        self.cancel = False

    def sample(self) -> int:
        elapsed = self.clock_ns() - self.start
        if type(elapsed) is not int or elapsed < self.elapsed:
            raise ValueError("invalid collection clock")
        self.elapsed = elapsed
        return elapsed

    @property
    def milliseconds(self) -> int:
        return (self.elapsed + 999_999) // 1_000_000

    def clock(self) -> float:
        return self.sample() / 1_000_000_000

    def interrupted(self) -> bool:
        if self.cancelled and self.cancelled():
            self.cancel = True
        self.sample()
        return self.cancel or self.elapsed >= self.limit

    @property
    def expired(self) -> bool:
        return self.elapsed / 1_000_000_000 >= self.request.context.limits.seconds

    def check(self) -> None:
        if self.interrupted() or self.expired:
            raise _Interrupted

    def collect(self, provider: RepositoryContextPort) -> RepositoryContextView:
        try:
            self.check()
            response = provider.collect(
                self.request, cancelled=self.interrupted, clock=self.clock
            )
            validate_response(self.request, response)
            self.check()
            view = RepositoryContextView(response, check=self.check)
            self.check()
            return view
        except _Interrupted:
            reason = (
                CollectionStop.CANCELLED if self.cancel else CollectionStop.DEADLINE
            )
        except ProjectionLimit:
            reason = CollectionStop.PROJECTION_LIMIT
        except Exception:
            # No untrusted exception text or partially translated observations.
            reason = CollectionStop.FAILED
        return RepositoryContextView(self.request, interruption=reason)
