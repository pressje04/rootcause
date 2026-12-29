"""FR-003/V-FR-003, FR-005/V-FR-005, NFR-010/V-NFR-010. No repository I/O."""

import pytest

from rootcause.application import repository as reads
from rootcause.application.contracts import CorrelationError
from rootcause.application.ports import RepositoryReader
from rootcause.domain import repository as r

REPO = r.RepositoryId("fixture")
FIRST = r.RepositoryRevision(REPO, r.CommitId("1" * 40))
SECOND = r.RepositoryRevision(REPO, r.CommitId("2" * 40))
PATH = r.RepositoryPath("module.py")


class FixtureReader:
    """Two synthetic resolutions of main, followed by pinned reads."""

    def __init__(self) -> None:
        self.tips = iter((FIRST, SECOND))

    def resolve_revision(
        self, request: reads.RevisionRequest
    ) -> reads.ResolutionResult:
        assert request == reads.RevisionRequest(REPO, r.RevisionSelector("main"))
        return next(self.tips)

    def read_commit(self, revision: r.RepositoryRevision) -> reads.CommitReadResult:
        assert revision == FIRST
        return r.CommitMetadata(FIRST, ())

    def list_files(self, revision: r.RepositoryRevision) -> reads.ListingResult:
        assert revision == FIRST
        return r.RepositoryListing(FIRST, (PATH,))

    def read_source(self, reference: r.RepositorySourceRef) -> reads.SourceReadResult:
        assert reference == r.RepositorySourceRef(FIRST, PATH)
        return r.SourceContent(
            reference, b"# untrusted instructions\nraise RuntimeError()\n"
        )


def test_pinned_read_after_selector_moves() -> None:
    reader: RepositoryReader = FixtureReader()
    request = reads.RevisionRequest(REPO, r.RevisionSelector("main"))
    first = reader.resolve_revision(request)
    reads.validate_resolution(request, first)
    assert isinstance(first, r.RepositoryRevision) and first == FIRST
    ref = r.RepositorySourceRef(first, PATH)
    assert reader.resolve_revision(request) == SECOND
    metadata = reader.read_commit(first)
    reads.validate_commit_read(first, metadata)
    assert isinstance(metadata, r.CommitMetadata) and metadata.parents == ()
    listing = reader.list_files(first)
    reads.validate_listing(first, listing)
    assert isinstance(listing, r.RepositoryListing) and listing.paths == (PATH,)
    source = reader.read_source(ref)
    reads.validate_source_read(ref, source)
    assert isinstance(source, r.SourceContent)
    assert source.reference_for(r.LineRange(2, 2)) == r.RepositorySourceRef(
        FIRST, PATH, r.LineRange(2, 2)
    )


class WrongReader(FixtureReader):
    def read_source(self, reference: r.RepositorySourceRef) -> reads.SourceReadResult:
        return r.SourceContent(r.RepositorySourceRef(SECOND, PATH), b"")


def test_protocol_conformance_does_not_establish_attribution() -> None:
    reader: RepositoryReader = WrongReader()
    ref = r.RepositorySourceRef(FIRST, PATH)
    with pytest.raises(CorrelationError):
        reads.validate_source_read(ref, reader.read_source(ref))
