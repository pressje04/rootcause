"""Trusted registration and bounded reads of conventional files-backend metadata."""

import os
import re
import stat
import time
from dataclasses import dataclass, fields
from pathlib import Path

from rootcause.application.repository import AvailabilityReason as A
from rootcause.application.repository import RepositoryFailureReason as F
from rootcause.domain.repository import CommitId, RepositoryId, RevisionSelector


class Stop(Exception):
    def __init__(self, reason: A | F):
        self.reason = reason


@dataclass(frozen=True, slots=True)
class GitReadLimits:
    seconds: float = 10
    process_seconds: float = 5
    stdout: int = 16 << 20
    stderr: int = 64 << 10
    source: int = 1 << 20
    metadata: int = 256 << 10
    tree: int = 4 << 20
    files: int = 25000
    entries: int = 50000
    paths: int = 4 << 20
    depth: int = 128
    tags: int = 8
    links: int = 8
    packed: int = 2 << 20
    ref: int = 4096
    config: int = 256 << 10
    administrative: int = 100000
    admin_bytes: int = 4 << 20
    objects: int = 10000
    processes: int = 4
    grace: float = 0.25

    def __post_init__(self) -> None:
        for f in fields(self):
            n = getattr(self, f.name)
            assert isinstance(f.default, (int, float))
            if (
                type(n) is not int and not (type(n) is float and f.type is float)
            ) or not 0 < n <= f.default * 4:
                raise ValueError("invalid Git limit")


@dataclass(frozen=True, slots=True)
class LocalRepositoryRegistration:
    repository_id: RepositoryId
    root: Path
    authorized_commits: frozenset[CommitId]

    def __post_init__(self) -> None:
        if (
            type(self.repository_id) is not RepositoryId
            or not isinstance(self.root, Path)
            or self.root.anchor != "/"
            or not self.root.parts[1:]
            or ".." in self.root.parts
        ):
            raise ValueError("invalid registration")
        object.__setattr__(
            self, "repository_id", RepositoryId(self.repository_id.value)
        )
        ids = frozenset(self.authorized_commits)
        if not ids or any(
            type(c) is not CommitId or len(CommitId(c.value).value) != 40 for c in ids
        ):
            raise ValueError("expected approved SHA-1 commits")
        object.__setattr__(
            self, "authorized_commits", frozenset(CommitId(c.value) for c in ids)
        )


class Budget:
    def __init__(self, limits: GitReadLimits):
        self.limits = limits
        self.end = time.monotonic() + limits.seconds
        self.used: dict[str, int] = {}

    def check(self) -> None:
        if time.monotonic() >= self.end:
            raise Stop(F.TIMEOUT)

    def charge(self, key: str, n: int = 1) -> None:
        self.check()
        self.used[key] = self.used.get(key, 0) + n
        if self.used[key] > getattr(self.limits, key):
            raise Stop(F.RESOURCE_LIMIT)


def inspect(path: Path, b: Budget, directory: bool = False) -> os.stat_result:
    b.charge("administrative")
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode):
        raise Stop(A.INACCESSIBLE)
    if not (
        stat.S_ISDIR(s.st_mode)
        if directory
        else stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    ):
        raise Stop(A.UNSUPPORTED)
    return s


def data(path: Path, b: Budget, limit: int) -> bytes:
    inspect(path, b)
    size = min(limit, b.limits.admin_bytes - b.used.get("admin_bytes", 0))
    with path.open("rb", buffering=0) as stream:
        raw = stream.read(size + 1)
    b.charge("admin_bytes", len(raw))
    if len(raw) > limit:
        raise Stop(F.RESOURCE_LIMIT)
    if len(raw) != path.stat().st_size:
        raise Stop(F.IO_ERROR)
    return raw


def identity(root: Path, b: Budget) -> tuple[tuple[int, int], ...]:
    result = []
    path = Path("/")
    for part in (*root.parts[1:], ".git", "objects"):
        path /= part
        s = inspect(path, b, True)
        result.append((s.st_dev, s.st_ino))
    return tuple(result)


def layout(git: Path, b: Budget) -> None:
    inspect(git / "refs", b, True)
    try:
        inspect(git / "info", b, True)
    except FileNotFoundError:
        pass
    for name in (
        "shallow",
        "commondir",
        "config.worktree",
        "info/grafts",
        "worktrees",
        "refs/replace",
    ):
        try:
            b.charge("administrative")
            (git / name).lstat()
        except FileNotFoundError:
            continue
        raise Stop(A.UNSUPPORTED)
    raw = data(git / "config", b, b.limits.config)
    core = False
    version = False
    for line in raw.lower().splitlines():
        b.charge("administrative")
        line = line.strip()
        if not line or line.startswith((b"#", b";")):
            continue
        if line.startswith(b"["):
            if not re.fullmatch(
                rb'\[(core|user|branch|remote|diff|filter|credential|gc|maintenance|init)( "[^"\\]*")?\]',
                line,
            ):
                raise Stop(A.UNSUPPORTED)
            core = line == b"[core]"
            continue
        key, sep, value = line.partition(b"=")
        if (
            not sep
            or not re.fullmatch(rb"[a-z][a-z0-9-]*", key.strip())
            or line.endswith(b"\\")
        ):
            raise Stop(A.UNSUPPORTED)
        key = key.strip()
        if key in (b"promisor", b"partialclonefilter", b"worktree") or (
            key == b"bare" and value.strip() != b"false"
        ):
            raise Stop(A.UNSUPPORTED)
        if key == b"repositoryformatversion":
            if not core or value.strip() != b"0":
                raise Stop(A.UNSUPPORTED)
            version = True
    if not version:
        raise Stop(A.UNSUPPORTED)
    store = git / "objects"
    with os.scandir(store) as dirs:
        for item in dirs:
            folder = Path(item.path)
            inspect(folder, b, True)
            if item.name == "info":
                pattern = r"(packs|commit-graph)"
            elif item.name == "pack":
                pattern = r"pack-[0-9a-f]{40}\.(pack|idx|rev|bitmap)"
            elif re.fullmatch("[0-9a-f]{2}", item.name):
                pattern = "[0-9a-f]{38}"
            else:
                raise Stop(A.UNSUPPORTED)
            with os.scandir(folder) as files:
                for file in files:
                    inspect(Path(file.path), b)
                    if not re.fullmatch(pattern, file.name):
                        raise Stop(A.UNSUPPORTED)


def _packed_name(key: bytes) -> bool:
    # Other namespaces can appear in a packed file but are never selectable.
    return (
        key.startswith(b"refs/")
        and not key.endswith(b".")
        and b".." not in key
        and b"@{" not in key
        and not re.search(rb"[\x00-\x20\x7f~^:?*\[\\]", key)
        and all(
            part and not part.startswith(b".") and not part.endswith(b".lock")
            for part in key.split(b"/")
        )
    )


def resolve_name(git: Path, selector: RevisionSelector, b: Budget) -> tuple[str, bool]:
    """One files-backend lookup. Only HEAD may be symbolic."""
    from .objects import oid

    name = selector.value
    if len(name) > b.limits.ref:
        raise Stop(F.RESOURCE_LIMIT)
    if name == "HEAD":
        head = data(git / "HEAD", b, b.limits.ref).removesuffix(b"\n")
        if not head.startswith(b"ref: "):
            return oid(head), False
        b.charge("links")
        if not head.startswith(b"ref: refs/heads/"):
            raise Stop(A.UNSUPPORTED)
        try:
            name = RevisionSelector(head[5:].decode("ascii")).value
        except ValueError:
            raise Stop(A.UNSUPPORTED) from None
    names = (
        [name]
        if name.startswith("refs/")
        else ["refs/heads/" + name, "refs/tags/" + name]
    )
    matches = {}
    try:
        packed = data(git / "packed-refs", b, b.limits.packed)
    except FileNotFoundError:
        packed = b""
    if packed and (not packed.endswith(b"\n") or b"\r" in packed or b"\0" in packed):
        raise Stop(F.INVALID_RESPONSE)
    seen: set[bytes] = set()
    can_peel = False
    previous = b""
    sorted_refs = False
    for index, line in enumerate(packed.splitlines()):
        b.charge("administrative")
        if line.startswith(b"#"):
            if index or not line.startswith(b"# pack-refs with: "):
                raise Stop(F.INVALID_RESPONSE)
            traits = line.removeprefix(b"# pack-refs with: ").split()
            if (
                not traits
                or len(set(traits)) != len(traits)
                or not set(traits) <= {b"sorted", b"peeled", b"fully-peeled"}
            ):
                raise Stop(F.INVALID_RESPONSE)
            sorted_refs = b"sorted" in traits
            continue
        if line.startswith(b"^"):
            if not can_peel:
                raise Stop(F.INVALID_RESPONSE)
            oid(line[1:])
            can_peel = False
            continue
        raw, _, key = line.partition(b" ")
        if not _packed_name(key) or key in seen or (sorted_refs and key <= previous):
            raise Stop(F.INVALID_RESPONSE)
        seen.add(key)
        previous = key
        can_peel = True
        value = oid(raw)
        for candidate in names:
            if key == candidate.encode():
                matches[candidate] = value
    for candidate in names:
        path = git
        for part in candidate.split("/"):
            with os.scandir(path) as items:
                for item in items:
                    b.charge("administrative")
                    if item.name == part:
                        break
                else:
                    break
            path /= part
            if path == git / candidate:
                if stat.S_ISDIR(path.lstat().st_mode):
                    break
                raw = data(path, b, b.limits.ref).removesuffix(b"\n")
                if raw.startswith(b"ref:"):
                    raise Stop(A.UNSUPPORTED)
                matches[candidate] = oid(raw)
            else:
                if stat.S_ISREG(path.lstat().st_mode):
                    break
                inspect(path, b, True)
    if not matches:
        raise Stop(A.MISSING)
    if len(matches) != 1:
        raise Stop(A.UNSUPPORTED)
    selected, value = matches.popitem()
    return value, selected.startswith("refs/tags/")
