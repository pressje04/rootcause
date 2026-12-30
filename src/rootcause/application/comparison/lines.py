"""Deterministic byte-preserving physical line edits."""

from rootcause.domain.comparison import LineChange
from rootcause.domain.repository import LineRange, RepositorySourceRef, SourceContent

from .limits import Budget, admit


def is_binary(data: bytes) -> bool:
    if b"\0" in data:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _tokens(
    source: SourceContent | None, ids: dict[bytes, int], budget: Budget
) -> list[int]:
    if source is None:
        return []
    data = source.data
    count = data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))
    admit(count <= budget.limits.lines)
    result: list[int] = []
    start = 0
    while start < len(data):
        if len(result) % 1024 == 0:
            budget.check()
        end = data.find(b"\n", start) + 1 or len(data)
        result.append(ids.setdefault(data[start:end], len(ids)))
        start = end
    return result


_MATCH, _DELETE, _INSERT = 0, 1, 2


def _directions(
    a: list[int], b: list[int], start: int, m: int, n: int, budget: Budget
) -> bytearray:
    if not m or not n:
        return bytearray()
    budget.matrix(m, n)
    directions = bytearray(m * n)
    below, row = [0] * (n + 1), [0] * (n + 1)
    for i in reversed(range(m)):
        if i % 64 == 0:
            budget.check()
        for j in reversed(range(n)):
            if j % 4096 == 0 and n > 4096:
                budget.check()
            if a[start + i] == b[start + j]:
                row[j] = below[j + 1] + 1
            elif below[j] >= row[j + 1]:
                row[j] = below[j]
                directions[i * n + j] = _DELETE
            else:
                row[j] = row[j + 1]
                directions[i * n + j] = _INSERT
        row, below = below, row
    return directions


def _range(
    source: SourceContent | None, start: int, end: int, count: int
) -> RepositorySourceRef | None:
    if start == end:
        return None
    # Counted once in _tokens, avoiding a full file scan per edit.
    if source is None or not 0 <= start < end <= count:
        raise ValueError("invalid physical span")
    ref = source.reference
    return RepositorySourceRef(ref.revision, ref.path, LineRange(start + 1, end))


def text_edits(
    old: SourceContent | None, new: SourceContent | None, budget: Budget
) -> tuple[LineChange, ...]:
    ids: dict[bytes, int] = {}
    a, b = _tokens(old, ids, budget), _tokens(new, ids, budget)
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    m, n = len(a) - start, len(b) - start
    while m and n and a[start + m - 1] == b[start + n - 1]:
        m -= 1
        n -= 1
    directions = _directions(a, b, start, m, n, budget)
    edits = []
    i = j = 0
    while i < m or j < n:
        if i < m and j < n and directions[i * n + j] == _MATCH:
            i += 1
            j += 1
            continue
        budget.edit()
        left, right = i, j
        while i < m or j < n:
            if i == m:
                j = n
            elif j == n:
                i = m
            elif directions[i * n + j] == _DELETE:
                i += 1
            elif directions[i * n + j] == _INSERT:
                j += 1
            else:
                break
        edits.append(
            LineChange(
                _range(old, start + left, start + i, len(a)),
                _range(new, start + right, start + j, len(b)),
            )
        )
    return tuple(edits)
