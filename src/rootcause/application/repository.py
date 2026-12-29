"""Synchronous repository read outcomes and structural response checks.

Allowed unsuccessful resource(target) combinations, with exact value equality:

resolve_revision(q)  REVISION(q)       or REPOSITORY(q.repository_id)
read_commit(v)       COMMIT_METADATA(v) or REVISION(v) or REPOSITORY(v.repository_id)
list_files(v)        FILE_LISTING(v)    or REVISION(v) or REPOSITORY(v.repository_id)
read_source(f)       SOURCE(f)          or REVISION(f.revision) or REPOSITORY(f.revision.repository_id)

Resolution errors retain the original request even for an explicit CommitId.
An enclosing error identifies only that resource, not a unique invocation.
"""

from dataclasses import dataclass
from enum import Enum

from rootcause.domain.identifiers import require_type
from rootcause.domain.repository import (
    CommitId,
    CommitMetadata,
    RepositoryId,
    RepositoryListing,
    RepositoryRevision,
    RepositorySourceRef,
    RevisionSelector,
    SourceContent,
)

from .contracts import CorrelationError


@dataclass(frozen=True, slots=True)
class RevisionRequest:
    repository_id: RepositoryId
    selector: RevisionSelector | CommitId

    def __post_init__(self) -> None:
        require_type(self.repository_id, RepositoryId, "repository_id")
        if not isinstance(self.selector, RevisionSelector | CommitId):
            raise TypeError("expected selector or commit ID")


class RepositoryResource(Enum):
    REPOSITORY = "repository"
    REVISION = "revision"
    COMMIT_METADATA = "commit_metadata"
    FILE_LISTING = "file_listing"
    SOURCE = "source"


class AvailabilityReason(Enum):
    MISSING = "missing"
    INACCESSIBLE = "inaccessible"
    UNSUPPORTED = "unsupported"


class RepositoryFailureReason(Enum):
    IO_ERROR = "io_error"
    TIMEOUT = "timeout"
    RESOURCE_LIMIT = "resource_limit"
    INVALID_RESPONSE = "invalid_response"


type RepositoryTarget = (
    RepositoryId | RevisionRequest | RepositoryRevision | RepositorySourceRef
)


def _whole_file(ref: RepositorySourceRef) -> None:
    require_type(ref, RepositorySourceRef, "reference")
    if ref.lines is not None:
        raise ValueError("whole file required")


def _check_target(resource: RepositoryResource, target: RepositoryTarget) -> None:
    require_type(resource, RepositoryResource, "resource")
    if resource is RepositoryResource.REPOSITORY:
        require_type(target, RepositoryId, "target")
    elif resource is RepositoryResource.REVISION:
        if not isinstance(target, RevisionRequest | RepositoryRevision):
            raise TypeError("expected revision request or pinned revision")
    elif resource is RepositoryResource.SOURCE:
        if not isinstance(target, RepositorySourceRef):
            raise TypeError("expected source reference")
        _whole_file(target)
    else:
        require_type(target, RepositoryRevision, "target")


@dataclass(frozen=True, slots=True)
class RepositoryUnavailable:
    """An identified resource is absent, inaccessible or outside supported scope."""

    resource: RepositoryResource
    target: RepositoryTarget
    reason: AvailabilityReason

    def __post_init__(self) -> None:
        _check_target(self.resource, self.target)
        require_type(self.reason, AvailabilityReason, "reason")


@dataclass(frozen=True, slots=True)
class RepositoryFailure:
    """The operation failed. No conclusion about resource existence follows."""

    resource: RepositoryResource
    target: RepositoryTarget
    reason: RepositoryFailureReason

    def __post_init__(self) -> None:
        _check_target(self.resource, self.target)
        require_type(self.reason, RepositoryFailureReason, "reason")


type ReadError = RepositoryUnavailable | RepositoryFailure
type ResolutionResult = RepositoryRevision | ReadError
type CommitReadResult = CommitMetadata | ReadError
type ListingResult = RepositoryListing | ReadError
type SourceReadResult = SourceContent | ReadError


def _check_error(
    error: ReadError,
    resource: RepositoryResource,
    target: RepositoryTarget,
    revision: RevisionRequest | RepositoryRevision,
) -> None:
    if not isinstance(error, RepositoryUnavailable | RepositoryFailure):
        raise TypeError("unexpected repository response")
    if (error.resource, error.target) not in (
        (resource, target),
        (RepositoryResource.REVISION, revision),
        (RepositoryResource.REPOSITORY, revision.repository_id),
    ):
        raise CorrelationError("unrelated repository error")


def validate_resolution(request: RevisionRequest, result: ResolutionResult) -> None:
    """Selector resolution itself is a reader observation, not independently provable."""
    require_type(request, RevisionRequest, "request")
    if isinstance(result, RepositoryRevision):
        if result.repository_id != request.repository_id or (
            isinstance(request.selector, CommitId)
            and result.commit_id != request.selector
        ):
            raise CorrelationError("unrelated resolution")
    else:
        _check_error(result, RepositoryResource.REVISION, request, request)


def validate_commit_read(
    revision: RepositoryRevision, result: CommitReadResult
) -> None:
    require_type(revision, RepositoryRevision, "revision")
    if isinstance(result, CommitMetadata):
        if result.revision != revision:
            raise CorrelationError("unrelated metadata")
    else:
        _check_error(result, RepositoryResource.COMMIT_METADATA, revision, revision)


def validate_listing(revision: RepositoryRevision, result: ListingResult) -> None:
    require_type(revision, RepositoryRevision, "revision")
    if isinstance(result, RepositoryListing):
        if result.revision != revision:
            raise CorrelationError("unrelated listing")
    else:
        _check_error(result, RepositoryResource.FILE_LISTING, revision, revision)


def validate_source_read(
    reference: RepositorySourceRef, result: SourceReadResult
) -> None:
    _whole_file(reference)
    if isinstance(result, SourceContent):
        if result.reference != reference:
            raise CorrelationError("unrelated source")
    else:
        _check_error(result, RepositoryResource.SOURCE, reference, reference.revision)
