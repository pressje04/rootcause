"""FR-003/V-FR-003, NFR-002/V-NFR-002, NFR-010/V-NFR-010."""

import shutil
from pathlib import Path

from rootcause.adapters.local_git import LocalGitRepositoryReader
from rootcause.application import repository as a
from rootcause.application.ports import RepositoryReader
from rootcause.domain import repository as r


def test_unregistered_reader_correlation() -> None:
    git = Path("/Library/Developer/CommandLineTools/usr/bin/git")
    if not git.exists():
        found = shutil.which("git")
        assert found
        git = Path(found)
    reader: RepositoryReader = LocalGitRepositoryReader((), git)
    repo = r.RepositoryId("unknown")
    revision = r.RepositoryRevision(repo, r.CommitId("a" * 40))
    request = a.RevisionRequest(repo, revision.commit_id)
    reference = r.RepositorySourceRef(revision, r.RepositoryPath("a"))
    expected = a.RepositoryUnavailable(
        a.RepositoryResource.REPOSITORY, repo, a.AvailabilityReason.INACCESSIBLE
    )
    resolution = reader.resolve_revision(request)
    metadata = reader.read_commit(revision)
    listing = reader.list_files(revision)
    source = reader.read_source(reference)
    assert resolution == metadata == listing == source == expected
    a.validate_resolution(request, resolution)
    a.validate_commit_read(revision, metadata)
    a.validate_listing(revision, listing)
    a.validate_source_read(reference, source)
