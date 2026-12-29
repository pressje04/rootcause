"""Synchronous application capabilities. The caller owns admission, settlement and policy."""

from typing import Protocol

from rootcause.domain.investigation import InvestigationId
from rootcause.domain.repository import RepositoryRevision, RepositorySourceRef

from .execution import ExecutionRequest, ExecutionResponse
from .reasoning import ReasoningRequest, ReasoningResponse
from .repository import (
    CommitReadResult,
    ListingResult,
    ResolutionResult,
    RevisionRequest,
    SourceReadResult,
)
from .snapshots import InvestigationSnapshot


class ReasoningPort(Protocol):
    def reason(self, request: ReasoningRequest) -> ReasoningResponse: ...


class ExecutionPort(Protocol):
    def execute(self, request: ExecutionRequest) -> ExecutionResponse: ...


class InvestigationStore(Protocol):
    def save(self, snapshot: InvestigationSnapshot) -> None: ...
    def load(
        self, investigation_id: InvestigationId
    ) -> InvestigationSnapshot | None: ...


class RepositoryReader(Protocol):
    """Read only authorized committed data. Never fall back to a working tree.

    Readers enforce authorization and bounds independently of typed identities.
    Callers validate returned targets with application.repository before use.
    """

    def resolve_revision(self, request: RevisionRequest) -> ResolutionResult:
        """Resolve an unambiguous name or confirm a full commit in this repository."""
        ...

    def read_commit(self, revision: RepositoryRevision) -> CommitReadResult:
        """Return all direct parents in order or an explicit error."""
        ...

    def list_files(self, revision: RepositoryRevision) -> ListingResult:
        """Return the complete listing or an error, including UNSUPPORTED for
        unrepresentable paths or entry types. Never filter or truncate silently.
        """
        ...

    def read_source(self, reference: RepositorySourceRef) -> SourceReadResult:
        """Require a whole-file reference and preserve all committed bytes."""
        ...
