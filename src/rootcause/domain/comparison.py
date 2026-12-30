"""Immutable observations about ordered repository endpoints."""

from collections import Counter
from dataclasses import dataclass
from enum import Enum

from .identifiers import require_type
from .repository import (
    FileContentId,
    FileMode,
    RepositoryListing,
    RepositoryPath,
    RepositorySourceRef,
    RevisionPair,
)


class AncestryRelationship(Enum):
    IDENTICAL = "identical"
    BASE_ANCESTOR = "base_ancestor"
    HEAD_ANCESTOR = "head_ancestor"
    DIVERGED = "diverged"
    UNRELATED = "unrelated"
    UNKNOWN = "unknown"


class HistoryReason(Enum):
    MISSING = "missing"
    INACCESSIBLE = "inaccessible"
    UNSUPPORTED = "unsupported"
    LIMIT = "limit"
    TIMEOUT = "timeout"
    IO_ERROR = "io_error"


@dataclass(frozen=True, slots=True)
class AncestryAssessment:
    pair: RevisionPair
    relationship: AncestryRelationship
    reason: HistoryReason | None = None

    def __post_init__(self) -> None:
        require_type(self.pair, RevisionPair, "pair")
        require_type(self.relationship, AncestryRelationship, "relationship")
        if (self.pair.base == self.pair.head) != (
            self.relationship is AncestryRelationship.IDENTICAL
        ):
            raise ValueError("inconsistent endpoint equality")
        if self.relationship is AncestryRelationship.UNKNOWN:
            if self.reason is None:
                raise ValueError("missing history reason")
            require_type(self.reason, HistoryReason, "reason")
        elif self.reason is not None:
            raise ValueError("unexpected uncertainty")


class ChangeKind(Enum):
    ADDED = "added"
    DELETED = "deleted"
    MODIFIED = "modified"
    RENAMED = "renamed"


class ContentKind(Enum):
    TEXT = "text"
    BINARY = "binary"
    UNASSESSED = "unassessed"


@dataclass(frozen=True, slots=True)
class FileVersion:
    reference: RepositorySourceRef
    content_id: FileContentId
    mode: FileMode

    def __post_init__(self) -> None:
        require_type(self.reference, RepositorySourceRef, "reference")
        if self.reference.lines is not None:
            raise ValueError("expected whole file")
        require_type(self.content_id, FileContentId, "content_id")
        require_type(self.mode, FileMode, "mode")


@dataclass(frozen=True, slots=True)
class LineChange:
    old: RepositorySourceRef | None
    new: RepositorySourceRef | None

    def __post_init__(self) -> None:
        if self.old is None and self.new is None:
            raise ValueError("empty edit")
        for ref in (self.old, self.new):
            if ref is not None:
                require_type(ref, RepositorySourceRef, "side")
                if ref.lines is None:
                    raise ValueError("expected line range")
        if self.old and self.new:
            RevisionPair(self.old.revision, self.new.revision)
            if self.old.path != self.new.path or self.old.revision == self.new.revision:
                raise ValueError("inconsistent replacement")


def _gap(
    version: FileVersion | None, ref: RepositorySourceRef | None, end: int
) -> int | None:
    if ref is None:
        return None
    if (
        version is None
        or (ref.path, ref.revision)
        != (version.reference.path, version.reference.revision)
        or ref.lines is None
        or ref.lines.start <= end
    ):
        raise ValueError("unrelated or overlapping edit")
    return ref.lines.start - end - 1


@dataclass(frozen=True, slots=True)
class FileChange:
    kind: ChangeKind
    old: FileVersion | None
    new: FileVersion | None
    content_kind: ContentKind
    line_changes: tuple[LineChange, ...]

    def __post_init__(self) -> None:
        require_type(self.kind, ChangeKind, "kind")
        require_type(self.content_kind, ContentKind, "content_kind")
        if type(self.line_changes) is not tuple:
            raise TypeError("immutable edits required")
        if (self.old is None) != (self.kind is ChangeKind.ADDED) or (
            self.new is None
        ) != (self.kind is ChangeKind.DELETED):
            raise ValueError("wrong file sides")
        for side in (self.old, self.new):
            if side is not None:
                require_type(side, FileVersion, "side")
        mode_only = False
        if self.old and self.new:
            a, b = self.old.reference, self.new.reference
            RevisionPair(a.revision, b.revision)
            moved = a.path != b.path
            same = self.old.content_id == self.new.content_id
            if (
                a.revision == b.revision
                or moved != (self.kind is ChangeKind.RENAMED)
                or (moved and not same)
            ):
                raise ValueError("invalid endpoint change")
            mode_only = not moved and same
            if mode_only and self.old.mode == self.new.mode:
                raise ValueError("unchanged file")
            if same and self.line_changes:
                raise ValueError("identical content has no edits")
            if (
                not same
                and self.content_kind is ContentKind.TEXT
                and not self.line_changes
            ):
                raise ValueError("missing text edits")
        if mode_only != (self.content_kind is ContentKind.UNASSESSED):
            raise ValueError("only mode-only changes omit classification")
        if self.line_changes and self.content_kind is not ContentKind.TEXT:
            raise ValueError("nontext edit")
        self.minimum_line_extents()

    def minimum_line_extents(self) -> tuple[int, int]:
        """Validate edit order and count explicit spans and implied unchanged gaps.

        Unobserved trailing lines do not contribute to these lower bounds.
        """
        old_end = new_end = 0
        for i, edit in enumerate(self.line_changes):
            require_type(edit, LineChange, "edit")
            left = _gap(self.old, edit.old, old_end)
            right = _gap(self.new, edit.new, new_end)
            gap = left if left is not None else right
            if (
                gap is None
                or (right is not None and right != gap)
                or (i and not gap)
                or ((not self.old or not self.new) and gap)
            ):
                raise ValueError("inconsistent unchanged spans")
            old_end = (
                edit.old.lines.end if edit.old and edit.old.lines else old_end + gap
            )
            new_end = (
                edit.new.lines.end if edit.new and edit.new.lines else new_end + gap
            )

        return old_end, new_end

    def sort_key(self) -> tuple[str, str, str, str]:
        old = self.old.reference.path.value if self.old else ""
        new = self.new.reference.path.value if self.new else ""
        return new or old, old, new, self.kind.value


@dataclass(frozen=True, slots=True)
class RevisionComparison:
    pair: RevisionPair
    ancestry: AncestryAssessment
    changes: tuple[FileChange, ...]

    def __post_init__(self) -> None:
        require_type(self.pair, RevisionPair, "pair")
        require_type(self.ancestry, AncestryAssessment, "ancestry")
        if type(self.changes) is not tuple:
            raise TypeError("immutable changes required")
        if self.ancestry.pair != self.pair or (
            self.pair.base == self.pair.head and self.changes
        ):
            raise ValueError("inconsistent comparison")
        for change in self.changes:
            require_type(change, FileChange, "change")
        if tuple(sorted(self.changes, key=FileChange.sort_key)) != self.changes:
            raise ValueError("unordered changes")
        # A path present at both endpoints must be classified in one record.
        owners: dict[RepositoryPath, int] = {}
        for index, item in enumerate(self.changes):
            for side in (item.old, item.new):
                if side and owners.setdefault(side.reference.path, index) != index:
                    raise ValueError("split ownership of path")
        for endpoint, old in ((self.pair.base, True), (self.pair.head, False)):
            paths = []
            candidates: Counter[FileContentId] = Counter()
            moved = set()
            for change in self.changes:
                version = change.old if old else change.new
                if version:
                    if version.reference.revision != endpoint:
                        raise ValueError("wrong endpoint")
                    paths.append(version.reference.path)
                    if change.kind is not ChangeKind.MODIFIED:
                        candidates[version.content_id] += 1
                    if change.kind is ChangeKind.RENAMED:
                        moved.add(version.content_id)
            if any(candidates[identity] != 1 for identity in moved):
                raise ValueError("ambiguous rename")
            RepositoryListing(
                endpoint, tuple(sorted(paths, key=lambda path: path.value))
            )
