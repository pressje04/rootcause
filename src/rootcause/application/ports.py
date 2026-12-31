"""Synchronous application capabilities. The caller owns admission, settlement and policy."""

from typing import Protocol

from rootcause.domain.investigation import InvestigationId
from rootcause.domain.repository import (
    FileContentId,
    RepositoryRevision,
    RepositorySourceRef,
)

from .comparison.contracts import ComparisonRequest, ComparisonResult
from .execution import ExecutionRequest, ExecutionResponse
from .reasoning import ReasoningRequest, ReasoningResponse
from .repository import (
    CommitReadResult,
    InventoryResult,
    InventorySourceResult,
    ListingResult,
    ResolutionResult,
    RevisionRequest,
    SourceReadResult,
)
from .repository_context import RepositoryContextPort as RepositoryContextPort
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


class ComparisonReader(RepositoryReader, Protocol):
    def read_inventory(self, revision: RepositoryRevision) -> InventoryResult:
        """Return complete committed file identities and modes or an error."""
        ...

    def read_inventory_source(
        self, reference: RepositorySourceRef, expected: FileContentId, max_bytes: int
    ) -> InventorySourceResult:
        """Recheck authority and path, verify bytes against expected identity.
        Reject oversized bodies before acquisition. Never look up a supplied ID directly.
        """
        ...


class RevisionComparator(Protocol):
    def compare(self, request: ComparisonRequest) -> ComparisonResult: ...
