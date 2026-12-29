"""FR-003/V-FR-003. Expected correlation table specified independently of the reader."""

from dataclasses import replace

import pytest

from rootcause.application import repository as a
from rootcause.application.contracts import CorrelationError
from rootcause.domain import repository as r

repo = r.RepositoryId("prices")
rev = r.RepositoryRevision(repo, r.CommitId("1" * 40))
other = replace(rev, commit_id=r.CommitId("2" * 40))
foreign = replace(rev, repository_id=r.RepositoryId("different"))
ref = r.RepositorySourceRef(rev, r.RepositoryPath("src/a.py"))
request = a.RevisionRequest(repo, r.RevisionSelector("main"))
R = a.RepositoryResource
targets = {
    "repo": (R.REPOSITORY, repo),
    "selector": (R.REVISION, request),
    "pin": (R.REVISION, rev),
    "metadata": (R.COMMIT_METADATA, rev),
    "listing": (R.FILE_LISTING, rev),
    "source": (R.SOURCE, ref),
    "another repo": (R.REPOSITORY, foreign.repository_id),
    "another selector": (
        R.REVISION,
        replace(request, selector=r.RevisionSelector("release")),
    ),
    "another pin": (R.REVISION, other),
    "another metadata": (R.COMMIT_METADATA, foreign),
    "another listing": (R.FILE_LISTING, other),
    "another path": (R.SOURCE, replace(ref, path=r.RepositoryPath("b"))),
    "another revision": (R.SOURCE, replace(ref, revision=other)),
    "foreign source": (R.SOURCE, replace(ref, revision=foreign)),
}
operations = [
    (a.validate_resolution, request, rev, {"repo", "selector"}),
    (
        a.validate_commit_read,
        rev,
        r.CommitMetadata(rev, ()),
        {"repo", "pin", "metadata"},
    ),
    (a.validate_listing, rev, r.RepositoryListing(rev, ()), {"repo", "pin", "listing"}),
    (a.validate_source_read, ref, r.SourceContent(ref, b""), {"repo", "pin", "source"}),
]


@pytest.mark.parametrize("validate,arg,success,allowed", operations)
@pytest.mark.parametrize("target", targets)
def test_failure_matrix(validate, arg, success, allowed, target):
    resource, value = targets[target]
    for result in (
        a.RepositoryUnavailable(resource, value, a.AvailabilityReason.MISSING),
        a.RepositoryFailure(resource, value, a.RepositoryFailureReason.IO_ERROR),
    ):
        if target in allowed:
            validate(arg, result)
        else:
            with pytest.raises(CorrelationError):
                validate(arg, result)


@pytest.mark.parametrize("validate,arg,success,allowed", operations)
def test_success_only_for_correct_operation(validate, arg, success, allowed):
    validate(arg, success)
    for candidate in [
        None,
        True,
        {},
        object(),
        *(row[2] for row in operations if row[2] != success),
    ]:
        with pytest.raises(TypeError):
            validate(arg, candidate)


@pytest.mark.parametrize("reason", list(a.AvailabilityReason))
def test_unavailable(reason):
    unavailable = a.RepositoryUnavailable(R.SOURCE, ref, reason)
    a.validate_source_read(ref, unavailable)
    with pytest.raises(TypeError):
        replace(unavailable, reason=a.RepositoryFailureReason.TIMEOUT)
    with pytest.raises(TypeError):
        replace(unavailable, target=rev)


@pytest.mark.parametrize("reason", list(a.RepositoryFailureReason))
def test_failure(reason):
    failure = a.RepositoryFailure(R.FILE_LISTING, rev, reason)
    a.validate_listing(rev, failure)
    with pytest.raises(TypeError):
        replace(failure, resource=R.SOURCE)
    with pytest.raises(TypeError):
        replace(failure, reason="missing")


def test_whole_file_even_for_errors():
    ranged = replace(ref, lines=r.LineRange(1, 1))
    for response in (
        r.SourceContent(ref, b"x"),
        a.RepositoryFailure(R.REPOSITORY, repo, a.RepositoryFailureReason.TIMEOUT),
        a.RepositoryUnavailable(R.REVISION, rev, a.AvailabilityReason.INACCESSIBLE),
    ):
        with pytest.raises(ValueError, match="whole file"):
            a.validate_source_read(ranged, response)
    with pytest.raises(ValueError, match="whole file"):
        a.RepositoryUnavailable(R.SOURCE, ranged, a.AvailabilityReason.MISSING)


def test_resolution_requires_requested_owner_and_explicit_commit():
    a.validate_resolution(request, other)
    exact = replace(request, selector=rev.commit_id)
    a.validate_resolution(exact, rev)
    for arg, bad in ((request, foreign), (exact, other)):
        with pytest.raises(CorrelationError):
            a.validate_resolution(arg, bad)
    with pytest.raises(TypeError):
        replace(request, selector="main")


@pytest.mark.parametrize("bad", [other, foreign])
def test_valid_but_unrelated_success(bad):
    with pytest.raises(CorrelationError):
        a.validate_commit_read(rev, r.CommitMetadata(bad, ()))
    with pytest.raises(CorrelationError):
        a.validate_listing(rev, r.RepositoryListing(bad, ()))
    for wrong in (replace(ref, revision=bad), replace(ref, path=r.RepositoryPath("b"))):
        with pytest.raises(CorrelationError):
            a.validate_source_read(ref, r.SourceContent(wrong, b""))


def test_explicit_resolution_error_retains_request():
    exact = replace(request, selector=rev.commit_id)
    error = a.RepositoryUnavailable(R.REVISION, exact, a.AvailabilityReason.MISSING)
    a.validate_resolution(exact, error)
    for unrelated in (request, rev, replace(exact, selector=other.commit_id)):
        with pytest.raises(CorrelationError):
            a.validate_resolution(exact, replace(error, target=unrelated))


def test_listing_unsupported_and_incomplete_are_distinct_from_empty():
    unsupported = a.RepositoryUnavailable(
        R.FILE_LISTING, rev, a.AvailabilityReason.UNSUPPORTED
    )
    incomplete = a.RepositoryFailure(
        R.FILE_LISTING, rev, a.RepositoryFailureReason.RESOURCE_LIMIT
    )
    for result in (unsupported, incomplete, r.RepositoryListing(rev, ())):
        a.validate_listing(rev, result)
    assert not hasattr(unsupported, "paths") and not hasattr(incomplete, "paths")


@pytest.mark.parametrize(
    "resource,target",
    [
        (R.REPOSITORY, rev),
        (R.REVISION, repo),
        (R.COMMIT_METADATA, request),
        (R.FILE_LISTING, ref),
        (R.SOURCE, r.RepositoryPath("x")),
        ("source", ref),
    ],
)
def test_malformed_resource_targets(resource, target):
    with pytest.raises(TypeError):
        a.RepositoryFailure(
            resource, target, a.RepositoryFailureReason.INVALID_RESPONSE
        )
    with pytest.raises(TypeError):
        a.RepositoryUnavailable(resource, target, a.AvailabilityReason.MISSING)
