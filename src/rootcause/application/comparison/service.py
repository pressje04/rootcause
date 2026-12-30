"""Compare complete pinned trees before optional, separately bounded history."""

from collections.abc import Callable
from time import monotonic
from typing import TYPE_CHECKING

from rootcause.domain import comparison as c
from rootcause.domain import repository as r
from rootcause.domain.identifiers import require_type

from .. import repository as a
from ..contracts import CorrelationError
from .ancestry import assess_ancestry
from .changes import Candidate, classify
from .contracts import (
    ComparisonComplete,
    ComparisonFailure,
    ComparisonIncomplete,
    ComparisonRequest,
    ComparisonResult,
    ComparisonUnavailable,
    FailureReason,
)
from .limits import Budget, Interrupted, StopReason, admit
from .lines import is_binary, text_edits

if TYPE_CHECKING:
    from ..ports import ComparisonReader


class _Unavailable(Exception):
    def __init__(self, reason: a.AvailabilityReason):
        self.reason = reason


def _required[T](result: T | a.ReadError) -> T:
    if isinstance(result, a.RepositoryUnavailable):
        raise _Unavailable(result.reason)
    if isinstance(result, a.RepositoryFailure):
        match result.reason:
            case a.RepositoryFailureReason.RESOURCE_LIMIT:
                raise Interrupted(StopReason.LIMIT)
            case a.RepositoryFailureReason.TIMEOUT:
                raise Interrupted(StopReason.READER_TIMEOUT)
            case a.RepositoryFailureReason.IO_ERROR:
                raise OSError
            case _:
                raise CorrelationError("invalid repository response")
    return result


class RevisionComparisonService:
    def __init__(
        self,
        reader: "ComparisonReader",
        *,
        cancelled: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = monotonic,
    ):
        self.reader = reader
        self.cancelled = cancelled
        self.clock = clock

    def compare(self, request: ComparisonRequest) -> ComparisonResult:
        require_type(request, ComparisonRequest, "request")
        try:
            budget = Budget(request.limits, self.cancelled, self.clock)
            observation = self._compare(request.pair, budget)
            response = ComparisonComplete(request, observation)
            budget.check()
            return response
        except _Unavailable as error:
            return ComparisonUnavailable(request, error.reason)
        except Interrupted as stop:
            return ComparisonIncomplete(request, stop.reason)
        except (ValueError, TypeError):
            return ComparisonFailure(request, FailureReason.INVALID_RESPONSE)
        except OSError:
            return ComparisonFailure(request, FailureReason.IO_ERROR)
        except Exception:
            return ComparisonFailure(request, FailureReason.UNEXPECTED)

    def _compare(self, pair: r.RevisionPair, budget: Budget) -> c.RevisionComparison:
        endpoints = {}
        for v in dict.fromkeys((pair.base, pair.head)):
            budget.check()
            metadata = self.reader.read_commit(v)
            a.validate_commit_read(v, metadata)
            endpoints[v] = _required(metadata)
        inventories = {}
        for v in endpoints:
            budget.check()
            result = self.reader.read_inventory(v)
            a.validate_inventory_read(v, result)
            inventory = _required(result)
            admit(len(inventory.files) <= budget.limits.files)
            inventories[v] = inventory
        candidates = classify(inventories[pair.base], inventories[pair.head], budget)
        changes = tuple(self._change(candidate, budget) for candidate in candidates)
        history = assess_ancestry(pair, endpoints, self.reader.read_commit, budget)
        return c.RevisionComparison(pair, history, changes)

    def _source(
        self, version: c.FileVersion | None, budget: Budget
    ) -> r.SourceContent | None:
        if version is None:
            return None
        allowance = budget.source_allowance()
        ref = version.reference
        result = self.reader.read_inventory_source(ref, version.content_id, allowance)
        a.validate_inventory_source(ref, version.content_id, result)
        if (
            isinstance(result, a.RepositoryUnavailable)
            and result.resource is a.RepositoryResource.SOURCE
            and result.reason is a.AvailabilityReason.MISSING
        ):
            raise CorrelationError("missing inventoried file")
        source = _required(result).source
        if len(source.data) > allowance:
            raise CorrelationError("reader exceeded source allowance")
        budget.acquired += len(source.data)
        budget.check()
        return source

    def _change(self, candidate: Candidate, budget: Budget) -> c.FileChange:
        old, new = candidate.old, candidate.new
        if (
            old
            and new
            and old.content_id == new.content_id
            and candidate.kind is c.ChangeKind.MODIFIED
        ):
            return c.FileChange(candidate.kind, old, new, c.ContentKind.UNASSESSED, ())
        left, right = self._source(old, budget), self._source(new, budget)
        if (
            left
            and right
            and (left.data == right.data) != (candidate.kind is c.ChangeKind.RENAMED)
        ):
            raise CorrelationError("inconsistent content observations")
        binary = any(is_binary(source.data) for source in (left, right) if source)
        kind = c.ContentKind.BINARY if binary else c.ContentKind.TEXT
        edits = (
            ()
            if binary or candidate.kind is c.ChangeKind.RENAMED
            else text_edits(left, right, budget)
        )
        return c.FileChange(candidate.kind, old, new, kind, edits)
