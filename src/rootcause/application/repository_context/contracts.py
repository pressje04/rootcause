"""In-process bindings. Requests and responses can contain sensitive source."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from rootcause.application import context as c
from rootcause.application.contracts import CorrelationError
from rootcause.domain.identifiers import require_type
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.repository import RevisionPair
from rootcause.domain.verification import VerificationContext

PREFIX = "repository-static-v1-"
_MAX_BINDING = 16 * 1024


def target_id(target: c.TestTarget) -> str:
    """Canonical static scope, never a pytest invocation or collection claim."""
    require_type(target, c.TestTarget, "target")
    source = target.source
    rev = source.revision
    sid = target.identity
    parts = (
        rev.repository_id.value,
        rev.commit_id.value,
        source.path.value,
        target.qualified_name,
    )
    if sum(map(len, parts)) > _MAX_BINDING or (
        sid and max(sid.line, sid.ordinal).bit_length() > 63
    ):
        raise ValueError("oversized static target")
    value = json.dumps(
        ("static-v1", *parts, (sid.line, sid.ordinal) if sid else None),
        separators=(",", ":"),
    )
    if len(value) > _MAX_BINDING:
        raise ValueError("oversized static target")
    return value


def validate_scope(
    pair: RevisionPair, target: c.TestTarget, ctx: VerificationContext
) -> None:
    if (
        ctx.head != pair.head.commit_id.value
        or (ctx.baseline is not None and ctx.baseline != pair.base.commit_id.value)
        or ctx.target != target_id(target)
    ):
        raise CorrelationError("incompatible repository investigation scope")


@dataclass(frozen=True, slots=True)
class RepositoryContextRequest:
    investigation_id: InvestigationId
    run_ref: SyntheticRunRef
    context: c.ContextRequest = field(repr=False)

    def __post_init__(self) -> None:
        require_type(self.investigation_id, InvestigationId, "owner")
        require_type(self.run_ref, SyntheticRunRef, "run")
        require_type(self.context, c.ContextRequest, "prepared context")
        if self.run_ref.repository_id != self.context.pair.head.repository_id.value:
            raise CorrelationError("foreign repository")
        target_id(self.context.target)
        if self.run_ref.attempt.bit_length() > 63 or any(
            len(x) > _MAX_BINDING or len(x.encode()) > _MAX_BINDING
            for x in (self.investigation_id.value, self.run_ref.run_id)
        ):
            raise ValueError("oversized collection identity")


@dataclass(frozen=True, slots=True)
class RepositoryContextResponse:
    request: RepositoryContextRequest = field(repr=False)
    result: c.SelectionResult = field(repr=False)

    def __post_init__(self) -> None:
        require_type(self.request, RepositoryContextRequest, "request")
        c.validate_selection(self.request.context, self.result)


def validate_response(
    request: RepositoryContextRequest, response: RepositoryContextResponse
) -> None:
    if type(response) is not RepositoryContextResponse or response.request != request:
        raise CorrelationError("unrelated repository collection")
    c.validate_selection(request.context, response.result)


class RepositoryContextPort(Protocol):
    def collect(
        self,
        request: RepositoryContextRequest,
        *,
        cancelled: Callable[[], bool],
        clock: Callable[[], float],
    ) -> RepositoryContextResponse: ...


class SelectionProvider:
    def collect(
        self,
        request: RepositoryContextRequest,
        *,
        cancelled: Callable[[], bool],
        clock: Callable[[], float],
    ) -> RepositoryContextResponse:
        return RepositoryContextResponse(
            request, c.select(request.context, cancelled=cancelled, clock=clock)
        )
