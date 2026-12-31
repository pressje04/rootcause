"""Correlate only attested head observations. Never translate old coordinates."""

from bisect import bisect_left
from dataclasses import replace

from rootcause.application import comparison as comp
from rootcause.application.comparison import limits as comparison
from rootcause.application.comparison.lines import is_binary
from rootcause.application.contracts import CorrelationError
from rootcause.application.repository import validate_inventory_source
from rootcause.domain import comparison as diff
from rootcause.domain import repository as r
from rootcause.domain.python_structure import SymbolId

from . import contracts as c
from .inputs import Inputs
from .limits import Budget


def relevance(change: diff.FileChange) -> c.LineRelevance:
    if change.content_kind is diff.ContentKind.BINARY:
        return c.LineRelevance.UNAVAILABLE
    return c.LineRelevance.UNASSESSED


def _other_minimum(
    data: bytes, change: diff.FileChange, *, head: bool, budget: Budget
) -> int:
    """Unchanged bytes survive verbatim. Each unknown edited line needs a byte."""
    budget.charge(1 + len(data) // 1024)
    offset = line = 0
    minimum = len(data)

    def advance(end: int) -> int:
        nonlocal offset, line
        while line < end:
            if line % 64 == 0:
                budget.charge()
            if offset == len(data):
                raise CorrelationError("inconsistent text extent")
            lf = data.find(b"\n", offset)
            offset = len(data) if lf < 0 else lf + 1
            line += 1
        return offset

    for edit in change.line_changes:
        known, unknown = (edit.new, edit.old) if head else (edit.old, edit.new)
        if known and known.lines:
            start = advance(known.lines.start - 1)
            minimum -= advance(known.lines.end) - start
        if unknown and unknown.lines:
            minimum += unknown.lines.end - unknown.lines.start + 1
    return minimum


def _check_costs(
    files: tuple[diff.FileChange, ...],
    identities: dict[r.FileContentId, bytes],
    limits: comparison.ComparisonLimits,
    budget: Budget,
) -> None:
    # Check static costs only. Selection owns the live deadline and cancellation.
    costs = comparison.Budget(limits, clock=lambda: 0.0)
    minimum = {identity: len(data) for identity, data in identities.items()}
    binary: dict[r.FileContentId, bool] = {}
    for change in files:
        budget.charge(1 + len(change.line_changes))
        if change.content_kind is diff.ContentKind.UNASSESSED:
            continue
        sides = [side.content_id for side in (change.old, change.new) if side]
        if change.content_kind is diff.ContentKind.BINARY:
            # One endpoint must be binary. Never assume both are nonempty.
            possible = set(sides)
            for key in sides:
                if key in identities:
                    if key not in binary:
                        binary[key] = is_binary(identities[key])
                    if not binary[key]:
                        possible.discard(key)
            if len(possible) == 1:
                key = possible.pop()
                minimum[key] = max(1, minimum.get(key, 0))
            continue
        if not change.line_changes:
            continue
        old, new = change.minimum_line_extents()
        first = change.line_changes[0]
        ref = first.old or first.new
        assert ref and ref.lines
        prefix = ref.lines.start - 1
        # The last edit ends before the common suffix. Interior gaps remain.
        if old > prefix and new > prefix:
            try:
                costs.matrix(old - prefix, new - prefix)
            except comparison.Interrupted:
                raise CorrelationError("comparison matrix limit exceeded") from None

        for side, extent in ((change.old, old), (change.new, new)):
            if side:
                key = side.content_id
                minimum[key] = max(minimum.get(key, 0), extent)
        if change.old and change.new:
            left, right = sides
            if (left in identities) != (right in identities):
                head = right in identities
                known, unknown = (right, left) if head else (left, right)
                bound = _other_minimum(
                    identities[known], change, head=head, budget=budget
                )
                minimum[unknown] = max(minimum[unknown], bound)

    # Charge every read, including repeated identities. A later observation
    # can supply a stronger lower bound for an earlier read of the same blob.
    total = 0
    for change in files:
        budget.charge()
        if change.content_kind is diff.ContentKind.UNASSESSED:
            continue
        sizes = [
            minimum.get(side.content_id, 0) for side in (change.old, change.new) if side
        ]
        total += max(sum(sizes), int(change.content_kind is diff.ContentKind.BINARY))
        if max(sizes) > limits.source or total > limits.total_bytes:
            raise CorrelationError("comparison source limit exceeded")


class Changes:
    def __init__(self, req: c.ContextRequest, inputs: Inputs, b: Budget):
        self.b = b
        self.files: tuple[diff.FileChange, ...] = ()
        self.default = c.LineRelevance.UNAVAILABLE
        self.bound: dict[r.RepositoryPath, int] = {}
        self.index: dict[int, list[tuple[int, int, int]]] = {}
        self.cache: dict[SymbolId, c.ContextItem] = {}
        if req.comparison:
            original, result = req.comparison
            if isinstance(result, comp.ComparisonComplete):
                self.files = result.observation.changes
                self.default = c.LineRelevance.UNCHANGED
        proofs = {}
        for proof in req.attestations:
            ref = proof.source.reference
            if ref in proofs:
                raise CorrelationError("duplicate attestation")
            proofs[ref] = proof
        missing = []
        identities: dict[r.FileContentId, bytes] = {}
        for i, change in enumerate(self.files, 1):
            b.charge(1 + len(change.line_changes))
            if change.old and (
                not change.new or change.old.reference.path != change.new.reference.path
            ):
                if (
                    replace(change.old.reference, revision=req.pair.head)
                    in inputs.sources
                ):
                    raise CorrelationError("absent head path")
            if not change.new:
                continue
            ref = change.new.reference
            src = inputs.sources.get(ref)
            if src is None:
                continue
            attested = proofs.pop(ref, None)
            if not attested:
                missing.append(i)
                self.bound[ref.path] = 0
                continue
            validate_inventory_source(ref, change.new.content_id, attested)
            if (
                attested.source != src
                or identities.setdefault(attested.content_id, src.data) != src.data
            ):
                raise CorrelationError("inconsistent analyzed bytes")
            self.bound[ref.path] = i
            if change.content_kind is diff.ContentKind.TEXT:
                data = src.data
                lines = data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))
                old_end, new_end = change.minimum_line_extents()
                # The unchanged suffix advances both sides by the same count.
                trailing = lines - new_end
                if (
                    is_binary(data)
                    or trailing < 0
                    or (not change.old and trailing != 0)
                    or (
                        change.kind is diff.ChangeKind.MODIFIED
                        and old_end + trailing > original.limits.lines
                    )
                    or (
                        change.kind is not diff.ChangeKind.RENAMED
                        and lines > original.limits.lines
                    )
                ):
                    raise CorrelationError("inconsistent text extent")
                spans = []
                for j, edit in enumerate(change.line_changes, 1):
                    if edit.new and edit.new.lines:
                        spans.append((edit.new.lines.end, edit.new.lines.start, j))
                self.index[i] = spans
            elif (
                change.content_kind is diff.ContentKind.BINARY
                and (not change.old or change.kind is diff.ChangeKind.RENAMED)
                and not is_binary(src.data)
            ):
                raise CorrelationError("inconsistent binary classification")
        if proofs:
            raise CorrelationError("unrelated attestation")
        if self.files:
            _check_costs(self.files, identities, original.limits, b)
        inputs.coverage = replace(inputs.coverage, unattested=tuple(missing))

    def item(
        self,
        tier: int,
        ref: r.RepositorySourceRef,
        sid: SymbolId,
        reason: c.SelectionReason,
        assertion: int | None = None,
    ) -> c.ContextItem:
        self.b.charge()
        if assertion is None and sid in self.cache:
            previous = self.cache[sid]
            self.b.charge(len(previous.reasons))
            updated = (reason, *previous.reasons[1:])
            return replace(previous, tier=tier, reasons=tuple(dict.fromkeys(updated)))
        index = self.bound.get(ref.path)
        state = self.default
        reasons = [reason]
        if index == 0:
            state = c.LineRelevance.UNAVAILABLE
        elif index:
            if reason.kind is not c.Reason.CHANGE:
                reasons.append(c.SelectionReason(c.Reason.CHANGE, change=index))
            state = relevance(self.files[index - 1])
            if index in self.index:
                spans = self.index[index]
                assert ref.lines
                state = c.LineRelevance.DISJOINT
                start = bisect_left(spans, (ref.lines.start, 0, 0))
                for k in range(start, len(spans)):
                    self.b.charge()
                    _, line, j = spans[k]
                    if line > ref.lines.end:
                        break
                    state = c.LineRelevance.OVERLAP
                    reasons.append(
                        c.SelectionReason(c.Reason.OVERLAP, change=index, edit=j)
                    )
        item = c.ContextItem(tier, ref, sid, assertion, tuple(reasons), state)
        if assertion is None:
            self.cache[sid] = item
        return item

    def file_items(
        self, target: r.RepositoryPath | None, candidates: set[r.RepositoryPath]
    ) -> list[c.ContextItem]:
        items = []
        for i, change in enumerate(self.files, 1):
            self.b.charge()
            endpoint = change.new or change.old
            assert endpoint
            path = endpoint.reference.path
            reasons = [c.SelectionReason(c.Reason.CHANGE, change=i)]
            if self.bound.get(path):
                if path == target:
                    reasons.append(c.SelectionReason(c.Reason.TARGET_FILE, change=i))
                if path in candidates:
                    reasons.append(c.SelectionReason(c.Reason.CANDIDATE_FILE, change=i))
            items.append(
                c.ContextItem(
                    6, endpoint.reference, None, None, tuple(reasons), relevance(change)
                )
            )
        return items
