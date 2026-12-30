"""Classify endpoint differences without acquiring unchanged content."""

from collections import Counter
from dataclasses import dataclass

from rootcause.domain.comparison import ChangeKind, FileVersion
from rootcause.domain.repository import (
    RepositoryFile,
    RepositoryInventory,
    RepositorySourceRef,
)

from .limits import Budget, admit


@dataclass(frozen=True, slots=True)
class Candidate:
    kind: ChangeKind
    old: FileVersion | None
    new: FileVersion | None


def _version(inventory: RepositoryInventory, file: RepositoryFile) -> FileVersion:
    return FileVersion(
        RepositorySourceRef(inventory.revision, file.path), file.content_id, file.mode
    )


def classify(
    base: RepositoryInventory, head: RepositoryInventory, budget: Budget
) -> list[Candidate]:
    admit(max(len(base.files), len(head.files)) <= budget.limits.files)
    deleted: list[RepositoryFile] = []
    added: list[RepositoryFile] = []
    result: list[Candidate] = []
    i = j = 0
    while i < len(base.files) or j < len(head.files):
        budget.check()
        left = base.files[i] if i < len(base.files) else None
        right = head.files[j] if j < len(head.files) else None
        if left and (not right or left.path.value < right.path.value):
            admit(len(result) + len(deleted) < budget.limits.changes)
            deleted.append(left)
            i += 1
        elif right and (not left or right.path.value < left.path.value):
            admit(len(result) + len(added) < budget.limits.changes)
            added.append(right)
            j += 1
        else:
            assert left and right
            if left != right:
                admit(
                    len(result) + max(len(deleted), len(added)) < budget.limits.changes
                )
                result.append(
                    Candidate(
                        ChangeKind.MODIFIED, _version(base, left), _version(head, right)
                    )
                )
            i += 1
            j += 1
    old_counts = Counter(f.content_id for f in deleted)
    new_counts = Counter(f.content_id for f in added)
    moves = {
        f.content_id: f
        for f in deleted
        if old_counts[f.content_id] == new_counts[f.content_id] == 1
    }
    admit(len(result) + len(deleted) + len(added) - len(moves) <= budget.limits.changes)
    for file in deleted:
        if file.content_id not in moves:
            result.append(Candidate(ChangeKind.DELETED, _version(base, file), None))
    for file in added:
        original = moves.get(file.content_id)
        result.append(
            Candidate(
                ChangeKind.RENAMED if original else ChangeKind.ADDED,
                _version(base, original) if original else None,
                _version(head, file),
            )
        )

    def key(candidate: Candidate) -> str:
        side = candidate.new or candidate.old
        assert side
        return side.reference.path.value

    return sorted(result, key=key)
