"""Repository coordinates and observations. No access, authorization or authenticity checks."""

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

from .identifiers import require_type


def _string(value: str) -> None:
    if type(value) is not str:
        raise TypeError("expected a string")


@dataclass(frozen=True, slots=True)
class RepositoryId:
    """Case-sensitive logical key in trusted configuration."""

    value: str

    def __post_init__(self) -> None:
        _string(self.value)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", self.value):
            raise ValueError("invalid repository identifier")


@dataclass(frozen=True, slots=True)
class RevisionSelector:
    """Unresolved HEAD, short name or explicit refs/heads or refs/tags name.

    Slash-separated ASCII components start with an alphanumeric, then allow
    alphanumerics, dots, underscores and hyphens. Exclude '..', trailing dots
    and .lock suffixes. Reserve refs/ for the two explicit namespaces.
    Reject every bare hex name (even 'abc') to exclude abbreviated IDs.
    A named branch such as refs/heads/abc remains explicitly selectable.
    """

    value: str

    def __post_init__(self) -> None:
        _string(self.value)
        parts = self.value.split("/")
        if parts[0] == "refs" and (len(parts) < 3 or parts[1] not in ("heads", "tags")):
            raise ValueError("unsupported reference namespace")
        if re.fullmatch(r"[a-fA-F0-9]+", self.value) or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", part)
            or ".." in part
            or part.endswith((".", ".lock"))
            for part in parts
        ):
            raise ValueError("unsupported revision selector")


@dataclass(frozen=True, slots=True)
class CommitId:
    """Canonical full object ID. Membership and object type require a reader."""

    value: str

    def __post_init__(self) -> None:
        _string(self.value)
        if (
            len(self.value) not in (40, 64)
            or not re.fullmatch("[a-f0-9]+", self.value)
            or not self.value.strip("0")
        ):
            raise ValueError("invalid commit identifier")


@dataclass(frozen=True, slots=True)
class RepositoryRevision:
    repository_id: RepositoryId
    commit_id: CommitId

    def __post_init__(self) -> None:
        require_type(self.repository_id, RepositoryId, "repository_id")
        require_type(self.commit_id, CommitId, "commit_id")


@dataclass(frozen=True, slots=True)
class RepositoryPath:
    """Exact repository tree spelling, with no host path interpretation.

    Reject administrative components, drive/stream syntax, backslashes and
    Unicode control, format and surrogate characters. Never normalize a path.
    """

    value: str

    def __post_init__(self) -> None:
        _string(self.value)
        if (
            ":" in self.value
            or "\\" in self.value
            or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in self.value)
            or any(
                part in ("", ".", "..") or part.lower() == ".git"
                for part in self.value.split("/")
            )
        ):
            raise ValueError("unsupported repository path")


@dataclass(frozen=True, slots=True)
class LineRange:
    """One-based inclusive physical line numbers."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if type(self.start) is not int or type(self.end) is not int:
            raise TypeError("line numbers must be integers")
        if not 1 <= self.start <= self.end:
            raise ValueError("invalid line range")


@dataclass(frozen=True, slots=True)
class RepositorySourceRef:
    revision: RepositoryRevision
    path: RepositoryPath
    lines: LineRange | None = None

    def __post_init__(self) -> None:
        require_type(self.revision, RepositoryRevision, "revision")
        require_type(self.path, RepositoryPath, "path")
        if self.lines is not None:
            require_type(self.lines, LineRange, "lines")


@dataclass(frozen=True, slots=True)
class SourceContent:
    """Complete committed bytes. A ranged or truncated response is invalid."""

    reference: RepositorySourceRef
    data: bytes = field(repr=False)

    def __post_init__(self) -> None:
        require_type(self.reference, RepositorySourceRef, "reference")
        if self.reference.lines is not None:
            raise ValueError("whole file required")
        if type(self.data) is not bytes:
            raise TypeError("immutable bytes required")

    def reference_for(self, lines: LineRange) -> RepositorySourceRef:
        """LF terminates a physical line, including in CRLF. Bare CR is data.
        Empty files have zero lines. A trailing LF creates no extra line.
        These byte coordinates imply no encoding or parser compatibility.
        """
        require_type(lines, LineRange, "lines")
        count = self.data.count(b"\n")
        if self.data and not self.data.endswith(b"\n"):
            count += 1
        if lines.end > count:
            raise ValueError("range outside file")
        return RepositorySourceRef(self.reference.revision, self.reference.path, lines)


def _compatible(left: RepositoryRevision, right: RepositoryRevision) -> None:
    if left.repository_id != right.repository_id or len(left.commit_id.value) != len(
        right.commit_id.value
    ):
        raise ValueError("incompatible repository or object format")


@dataclass(frozen=True, slots=True)
class RevisionPair:
    """Ordered comparison endpoints. No claim about ancestry."""

    base: RepositoryRevision
    head: RepositoryRevision

    def __post_init__(self) -> None:
        require_type(self.base, RepositoryRevision, "base")
        require_type(self.head, RepositoryRevision, "head")
        _compatible(self.base, self.head)


@dataclass(frozen=True, slots=True)
class CommitMetadata:
    """All direct parents in recorded order. Only a known root has none."""

    revision: RepositoryRevision
    parents: tuple[RepositoryRevision, ...]
    _parent_index: frozenset[RepositoryRevision] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        require_type(self.revision, RepositoryRevision, "revision")
        if type(self.parents) is not tuple:
            raise TypeError("parents must be a tuple")
        for parent in self.parents:
            require_type(parent, RepositoryRevision, "parent")
            _compatible(self.revision, parent)
        index = frozenset(self.parents)
        if self.revision in index or len(index) != len(self.parents):
            raise ValueError("self or duplicate parent")
        object.__setattr__(self, "_parent_index", index)

    def has_parent(self, revision: RepositoryRevision) -> bool:
        """Check a known edge without traversing or authorizing the parent."""
        return revision in self._parent_index


@dataclass(frozen=True, slots=True)
class RepositoryListing:
    """All regular files recursively at one commit, sorted by exact path value.

    Directories are containers. An empty tuple means a known empty tree of
    files. Readers must report unsupported paths or entry types (including
    symlinks and submodules) as UNSUPPORTED, never skip them. Interrupted or
    truncated reads must fail. Completeness is a reader obligation.
    """

    revision: RepositoryRevision
    paths: tuple[RepositoryPath, ...]

    def __post_init__(self) -> None:
        require_type(self.revision, RepositoryRevision, "revision")
        if type(self.paths) is not tuple:
            raise TypeError("paths must be a tuple")
        files: set[str] = set()
        previous = ""
        for path in self.paths:
            require_type(path, RepositoryPath, "path")
            if path.value <= previous:
                raise ValueError("paths must be unique and ordered")
            # A file prefix sorts before every child, though not always adjacent.
            if any(
                path.value[:i] in files for i, c in enumerate(path.value) if c == "/"
            ):
                raise ValueError("regular file cannot contain another file")
            files.add(path.value)
            previous = path.value


@dataclass(frozen=True, slots=True)
class FileContentId:
    """Opaque identity within one repository. Never an access capability."""

    value: str

    def __post_init__(self) -> None:
        _string(self.value)
        if not self.value.strip():
            raise ValueError("empty content identity")


class FileMode(Enum):
    REGULAR = "regular"
    EXECUTABLE = "executable"


@dataclass(frozen=True, slots=True)
class RepositoryFile:
    path: RepositoryPath
    content_id: FileContentId
    mode: FileMode

    def __post_init__(self) -> None:
        require_type(self.path, RepositoryPath, "path")
        require_type(self.content_id, FileContentId, "content_id")
        require_type(self.mode, FileMode, "mode")


@dataclass(frozen=True, slots=True)
class RepositoryInventory:
    revision: RepositoryRevision
    files: tuple[RepositoryFile, ...]

    def __post_init__(self) -> None:
        if type(self.files) is not tuple:
            raise TypeError("immutable inventory required")
        for entry in self.files:
            require_type(entry, RepositoryFile, "entry")
        RepositoryListing(self.revision, tuple(entry.path for entry in self.files))
