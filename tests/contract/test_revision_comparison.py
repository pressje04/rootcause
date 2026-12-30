"""FR-004/V-FR-004, FR-005/V-FR-005 and NFR-007/V-NFR-007 partial contracts."""

from dataclasses import replace

import pytest

from rootcause.application import repository as a
from rootcause.application.comparison import ComparisonLimits
from rootcause.application.contracts import CorrelationError
from rootcause.domain import comparison as c
from rootcause.domain import repository as r


def test_ordered_comparison_contract() -> None:
    from rootcause.application.comparison import contracts as api

    repo = r.RepositoryId("r")
    base = r.RepositoryRevision(repo, r.CommitId("a" * 40))
    head = r.RepositoryRevision(repo, r.CommitId("b" * 40))
    pair = r.RevisionPair(base, head)
    request = api.ComparisonRequest(pair)
    history = c.AncestryAssessment(pair, c.AncestryRelationship.UNRELATED)
    complete = api.ComparisonComplete(request, c.RevisionComparison(pair, history, ()))
    assert complete.compatibility is api.EndpointCompatibility.COMPATIBLE
    assert complete.baseline is api.BaselineComparability.NOT_ASSESSED
    reversed_request = api.ComparisonRequest(r.RevisionPair(head, base))
    for response in (
        complete,
        api.ComparisonUnavailable(request, a.AvailabilityReason.MISSING),
        api.ComparisonFailure(request, api.FailureReason.INVALID_RESPONSE),
        api.ComparisonIncomplete(request, api.StopReason.LIMIT),
    ):
        api.validate_comparison(request, response)
        with pytest.raises(CorrelationError):
            api.validate_comparison(reversed_request, response)
        with pytest.raises(CorrelationError):
            api.validate_comparison(
                replace(request, limits=replace(request.limits, reads=3)), response
            )
    with pytest.raises(ValueError):
        replace(complete, request=reversed_request)
    with pytest.raises(CorrelationError):
        a.validate_inventory_read(base, r.RepositoryInventory(head, ()))
    with pytest.raises(CorrelationError):
        a.validate_inventory_read(
            base,
            a.RepositoryUnavailable(
                a.RepositoryResource.FILE_LISTING, base, a.AvailabilityReason.MISSING
            ),
        )


def test_reconstructed_result_exceeds_requested_lines() -> None:
    from rootcause.application.comparison import contracts as api

    repo = r.RepositoryId("r")
    base = r.RepositoryRevision(repo, r.CommitId("a" * 40))
    head = r.RepositoryRevision(repo, r.CommitId("b" * 40))
    pair = r.RevisionPair(base, head)
    ref = r.RepositorySourceRef(head, r.RepositoryPath("file"))
    version = c.FileVersion(ref, r.FileContentId("id"), r.FileMode.REGULAR)
    change = c.FileChange(
        c.ChangeKind.ADDED,
        None,
        version,
        c.ContentKind.TEXT,
        (c.LineChange(None, replace(ref, lines=r.LineRange(1, 2))),),
    )
    history = c.AncestryAssessment(pair, c.AncestryRelationship.UNRELATED)
    request = api.ComparisonRequest(pair)
    with pytest.raises(ValueError):
        api.ComparisonComplete(
            replace(request, limits=replace(request.limits, lines=1)),
            c.RevisionComparison(pair, history, (change,)),
        )


@pytest.mark.parametrize("reverse", [False, True])
def test_implied_physical_extent(reverse: bool) -> None:
    from rootcause.application.comparison import contracts as api

    repo = r.RepositoryId("r")
    base = r.RepositoryRevision(repo, r.CommitId("a" * 40))
    head = r.RepositoryRevision(repo, r.CommitId("b" * 40))
    pair = r.RevisionPair(base, head)
    path = r.RepositoryPath("file")
    old = c.FileVersion(
        r.RepositorySourceRef(base, path), r.FileContentId("old"), r.FileMode.REGULAR
    )
    new = c.FileVersion(
        r.RepositorySourceRef(head, path), r.FileContentId("new"), r.FileMode.REGULAR
    )
    first = r.LineRange(1, 3)
    second = r.LineRange(2, 2)
    if reverse:
        edits = (
            c.LineChange(None, replace(new.reference, lines=first)),
            c.LineChange(replace(old.reference, lines=second), None),
        )
    else:
        edits = (
            c.LineChange(replace(old.reference, lines=first), None),
            c.LineChange(None, replace(new.reference, lines=second)),
        )
    change = c.FileChange(c.ChangeKind.MODIFIED, old, new, c.ContentKind.TEXT, edits)
    history = c.AncestryAssessment(pair, c.AncestryRelationship.UNRELATED)
    request = api.ComparisonRequest(pair, ComparisonLimits(lines=4))
    complete = api.ComparisonComplete(
        request, c.RevisionComparison(pair, history, (change,))
    )
    tighter = replace(request, limits=replace(request.limits, lines=3))
    with pytest.raises(ValueError):
        api.ComparisonComplete(tighter, complete.observation)
    with pytest.raises(ValueError):
        replace(complete, request=tighter)


@pytest.mark.parametrize(
    "kind", [c.ChangeKind.ADDED, c.ChangeKind.DELETED, c.ChangeKind.MODIFIED]
)
def test_exact_line_limit_for_whole_span(kind: c.ChangeKind) -> None:
    from rootcause.application.comparison import contracts as api

    repo = r.RepositoryId("r")
    base = r.RepositoryRevision(repo, r.CommitId("a" * 40))
    head = r.RepositoryRevision(repo, r.CommitId("b" * 40))
    pair = r.RevisionPair(base, head)
    path = r.RepositoryPath("file")
    old = (
        None
        if kind is c.ChangeKind.ADDED
        else c.FileVersion(
            r.RepositorySourceRef(base, path),
            r.FileContentId("old"),
            r.FileMode.REGULAR,
        )
    )
    new = (
        None
        if kind is c.ChangeKind.DELETED
        else c.FileVersion(
            r.RepositorySourceRef(head, path),
            r.FileContentId("new"),
            r.FileMode.REGULAR,
        )
    )
    span = r.LineRange(1, 3)
    edit = c.LineChange(
        replace(old.reference, lines=span) if old else None,
        replace(new.reference, lines=span) if new else None,
    )
    change = c.FileChange(kind, old, new, c.ContentKind.TEXT, (edit,))
    history = c.AncestryAssessment(pair, c.AncestryRelationship.UNRELATED)
    request = api.ComparisonRequest(pair, ComparisonLimits(lines=3))
    response = api.ComparisonComplete(
        request, c.RevisionComparison(pair, history, (change,))
    )
    assert response.observation.changes == (change,)
    assert change.minimum_line_extents() == (3 if old else 0, 3 if new else 0)
