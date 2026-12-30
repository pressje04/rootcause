import os
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path

from rootcause.application import repository as a
from rootcause.application.repository import AvailabilityReason as A
from rootcause.application.repository import RepositoryFailureReason as F
from rootcause.application.repository import RepositoryResource as R
from rootcause.domain import repository as r

from . import objects
from .registration import (
    Budget,
    GitReadLimits,
    LocalRepositoryRegistration,
    Stop,
    identity,
    layout,
    resolve_name,
)
from .runner import TEMP_ROOT, Session, verify


class LocalGitRepositoryReader:
    def __init__(
        self,
        registrations: Iterable[LocalRepositoryRegistration],
        git_executable: Path,
        limits: GitReadLimits | None = None,
    ):
        self.limits = GitReadLimits() if limits is None else replace(limits)
        if (
            sys.platform not in ("linux", "darwin")
            or not git_executable.is_absolute()
            or not git_executable.is_file()
            or not os.access(git_executable, os.X_OK)
        ):
            raise ValueError("unsupported Git environment")
        self.executable = git_executable.resolve(strict=True)
        self._binary = self.executable.stat()
        self._repos: dict[
            r.RepositoryId,
            tuple[LocalRepositoryRegistration, tuple[tuple[int, int], ...]],
        ] = {}
        seen = set()
        for registration in registrations:
            reg = replace(registration)
            if TEMP_ROOT.is_relative_to(reg.root) or self.executable.is_relative_to(
                reg.root
            ):
                raise ValueError("inspection paths overlap repository")
            b = Budget(self.limits)
            try:
                key = identity(reg.root, b)
                layout(reg.root / ".git", b)
            except (OSError, Stop):
                raise ValueError("invalid repository") from None
            if reg.repository_id in self._repos or key[-1] in seen:
                raise ValueError("duplicate repository")
            seen.add(key[-1])
            self._repos[reg.repository_id] = (reg, key)

        verify(self.executable)

    def _perform[T](
        self,
        target: a.RevisionRequest | r.RepositoryRevision,
        resource: R,
        ref: r.RepositorySourceRef | None,
        action: Callable[[Session, r.RepositoryRevision], T],
    ) -> T | a.ReadError:
        b = Budget(self.limits)
        rid = target.repository_id
        current = R.REPOSITORY
        subject: a.RepositoryTarget = rid
        reason: A | F
        try:
            if rid not in self._repos:
                raise Stop(A.INACCESSIBLE)
            reg, key = self._repos[rid]
            selector = (
                target.selector
                if isinstance(target, a.RevisionRequest)
                else target.commit_id
            )
            if isinstance(selector, r.CommitId):
                current, subject = R.REVISION, target
                if len(selector.value) != 40:
                    raise Stop(A.UNSUPPORTED)
                if selector not in reg.authorized_commits:
                    raise Stop(A.INACCESSIBLE)
            current, subject = R.REPOSITORY, rid
            try:
                if identity(reg.root, b) != key:
                    raise Stop(A.INACCESSIBLE)
                git = reg.root / ".git"
                layout(git, b)
            except FileNotFoundError:
                raise Stop(A.MISSING) from None
            current, subject = R.REVISION, target
            if not os.path.samestat(self._binary, self.executable.lstat()):
                raise Stop(A.INACCESSIBLE)
            with Session(self.executable, git / "objects", b) as session:
                if isinstance(selector, r.RevisionSelector):
                    commit = _resolve(git, selector, session)
                    if commit not in reg.authorized_commits:
                        raise Stop(A.INACCESSIBLE)
                else:
                    commit = selector
                    if session.info(commit.value)[0] != "commit":
                        raise Stop(A.UNSUPPORTED)
                revision = r.RepositoryRevision(rid, commit)
                current = resource
                if resource is not R.REVISION:
                    subject = ref or revision
                result = action(session, revision)
            current, subject = R.REPOSITORY, rid
            if identity(reg.root, b) != key:
                raise Stop(A.INACCESSIBLE)
            b.check()
            return result
        except Stop as error:
            reason = error.reason
        except PermissionError:
            reason = A.INACCESSIBLE
        except subprocess.TimeoutExpired:
            reason = F.TIMEOUT
        except OSError:
            reason = F.IO_ERROR
        if isinstance(reason, A):
            return a.RepositoryUnavailable(current, subject, reason)
        return a.RepositoryFailure(current, subject, reason)

    def resolve_revision(self, request: a.RevisionRequest) -> a.ResolutionResult:
        checked = a.RevisionRequest(
            replace(request.repository_id), replace(request.selector)
        )
        return self._perform(checked, R.REVISION, None, lambda _, rev: rev)

    @staticmethod
    def _pinned(rev: r.RepositoryRevision) -> r.RepositoryRevision:
        return r.RepositoryRevision(replace(rev.repository_id), replace(rev.commit_id))

    def read_commit(self, revision: r.RepositoryRevision) -> a.CommitReadResult:
        def metadata(s: Session, rev: r.RepositoryRevision) -> r.CommitMetadata:
            _, parents = _commit(s, rev)
            return r.CommitMetadata(
                rev,
                tuple(
                    r.RepositoryRevision(rev.repository_id, r.CommitId(p))
                    for p in parents
                ),
            )

        return self._perform(self._pinned(revision), R.COMMIT_METADATA, None, metadata)

    def list_files(self, revision: r.RepositoryRevision) -> a.ListingResult:
        result = self._inventory(revision, R.FILE_LISTING)
        if isinstance(result, r.RepositoryInventory):
            return r.RepositoryListing(
                result.revision, tuple(f.path for f in result.files)
            )
        return result

    def read_inventory(self, revision: r.RepositoryRevision) -> a.InventoryResult:
        return self._inventory(revision, R.INVENTORY)

    def _inventory(
        self, revision: r.RepositoryRevision, resource: R
    ) -> a.InventoryResult:
        def inventory(s: Session, rev: r.RepositoryRevision) -> r.RepositoryInventory:
            b = s.b
            root, _ = _commit(s, rev)
            pending = [("", root, 1)]
            paths = []
            while pending:
                prefix, oid, depth = pending.pop()
                _depth(depth, b)
                for name, (mode, child) in _tree(s, oid).items():
                    b.charge("paths", len(prefix.encode()) + len(name))
                    try:
                        component = r.RepositoryPath(name.decode())
                        path = r.RepositoryPath(prefix + component.value)
                    except ValueError:
                        raise Stop(A.UNSUPPORTED) from None
                    if mode == b"40000":
                        pending.append((path.value + "/", child, depth + 1))
                    elif mode in (b"100644", b"100755"):
                        b.charge("files")
                        paths.append(
                            r.RepositoryFile(
                                path,
                                r.FileContentId(child),
                                r.FileMode.REGULAR
                                if mode == b"100644"
                                else r.FileMode.EXECUTABLE,
                            )
                        )
                    else:
                        raise Stop(A.UNSUPPORTED)
            return r.RepositoryInventory(
                rev, tuple(sorted(paths, key=lambda p: p.path.value))
            )

        return self._perform(self._pinned(revision), resource, None, inventory)

    def read_source(self, reference: r.RepositorySourceRef) -> a.SourceReadResult:
        result = self._source(reference, None, self.limits.source)
        return result.source if isinstance(result, a.InventorySource) else result

    def read_inventory_source(
        self,
        reference: r.RepositorySourceRef,
        expected: r.FileContentId,
        max_bytes: int,
    ) -> a.InventorySourceResult:
        if type(max_bytes) is not int or max_bytes < 0:
            raise ValueError("invalid source allowance")
        return self._source(reference, r.FileContentId(expected.value), max_bytes)

    def _source(
        self,
        reference: r.RepositorySourceRef,
        expected: r.FileContentId | None,
        max_bytes: int,
    ) -> a.InventorySourceResult:
        if reference.lines is not None:
            raise ValueError("whole file required")
        ref = r.RepositorySourceRef(
            self._pinned(reference.revision), replace(reference.path)
        )

        def source(s: Session, rev: r.RepositoryRevision) -> a.InventorySource:
            current, _ = _commit(s, rev)
            encoded = ref.path.value.encode()
            s.b.charge("paths", len(encoded))
            _depth(encoded.count(b"/") + 1, s.b)
            parts = encoded.split(b"/")
            for i, part in enumerate(parts, 1):
                _depth(i, s.b)
                entry = _tree(s, current).get(part)
                if not entry:
                    raise Stop(A.MISSING)
                mode, current = entry
                if mode in (b"120000", b"160000"):
                    raise Stop(A.UNSUPPORTED)
                if i < len(parts) and mode != b"40000":
                    raise Stop(A.MISSING)
                if i == len(parts) and mode == b"40000":
                    raise Stop(A.UNSUPPORTED)
            observed = r.FileContentId(current)
            if expected is not None and observed != expected:
                raise Stop(F.INVALID_RESPONSE)
            limit = min(max_bytes, s.b.limits.source)
            if expected is not None:
                try:
                    kind, size = s.info(current)
                except Stop as error:
                    if error.reason is A.MISSING:
                        raise Stop(F.INVALID_RESPONSE) from None
                    raise
                if kind != "blob":
                    raise Stop(F.INVALID_RESPONSE)
                if size > limit:
                    raise Stop(F.RESOURCE_LIMIT)
            data = _read(s, current, "blob", limit)
            return a.InventorySource(r.SourceContent(ref, data), observed)

        return self._perform(ref.revision, R.SOURCE, ref, source)


def _depth(depth: int, b: Budget) -> None:
    if depth > b.limits.depth:
        raise Stop(F.RESOURCE_LIMIT)


def _read(s: Session, oid: str, kind: str, limit: int) -> bytes:
    try:
        return s.read(oid, kind, limit)
    except Stop as error:
        if error.reason == A.MISSING:
            raise Stop(F.INVALID_RESPONSE) from None
        raise


def _commit(s: Session, rev: r.RepositoryRevision) -> tuple[str, list[str]]:
    oid = rev.commit_id.value
    root, parents = objects.commit(_read(s, oid, "commit", s.b.limits.metadata), s.b)
    objects.require(oid not in parents)
    return root, parents


def _tree(s: Session, oid: str) -> dict[bytes, tuple[bytes, str]]:
    return objects.tree(_read(s, oid, "tree", s.b.limits.tree), s.b)


def _resolve(git: Path, selector: r.RevisionSelector, session: Session) -> r.CommitId:
    """Only type/size and annotated tag bodies may precede authorization."""
    b = session.b
    raw, peel = resolve_name(git, selector, b)
    expected = None
    while True:
        kind, size = session.info(raw)
        if expected and kind != expected:
            raise Stop(F.INVALID_RESPONSE)
        if kind == "commit":
            break
        if kind != "tag" or not peel:
            raise Stop(A.UNSUPPORTED)
        b.charge("tags")
        if size > b.limits.metadata:
            raise Stop(F.RESOURCE_LIMIT)
        raw, expected = objects.tag(session.read(raw, "tag", b.limits.metadata), b)
    return r.CommitId(raw)
