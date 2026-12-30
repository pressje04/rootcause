"""Bounded two-sided reachability over individually authorized metadata."""

from collections import deque
from collections.abc import Callable

from rootcause.domain.comparison import AncestryAssessment, HistoryReason
from rootcause.domain.comparison import AncestryRelationship as Relation
from rootcause.domain.repository import CommitMetadata, RepositoryRevision, RevisionPair

from ..contracts import CorrelationError
from ..repository import (
    CommitReadResult,
    RepositoryFailureReason,
    RepositoryUnavailable,
    validate_commit_read,
)
from .limits import Budget


def _validate_graph(
    graph: dict[RepositoryRevision, CommitMetadata],
    budget: Budget,
    overflow: CommitMetadata | None = None,
) -> None:
    # Kahn's algorithm on observed nodes only. Multiple parents can share ancestors.
    incoming = dict.fromkeys(graph, 0)
    for commit in graph.values():
        budget.check()
        for parent in commit.parents:
            if parent in incoming:
                incoming[parent] += 1
    ready = [node for node, count in incoming.items() if not count]
    # An unadmitted parent list must never be enumerated. Seed reachability
    # with indexed membership probes against acquired commits only. Kahn order
    # then propagates that mark along already admitted edges.
    reachable: set[RepositoryRevision] = set()
    while ready:
        budget.check()
        node = ready.pop()
        marked = overflow is not None and (
            node in reachable or overflow.has_parent(node)
        )
        for parent in graph[node].parents:
            if marked and overflow is not None and parent == overflow.revision:
                raise CorrelationError("cycle through unadmitted history")
            if parent in incoming:
                if marked:
                    reachable.add(parent)
                incoming[parent] -= 1
                if not incoming[parent]:
                    ready.append(parent)
    if any(incoming.values()):
        raise CorrelationError("cycle in observed history")


def assess_ancestry(
    pair: RevisionPair,
    endpoints: dict[RepositoryRevision, CommitMetadata],
    read: Callable[[RepositoryRevision], CommitReadResult],
    budget: Budget,
) -> AncestryAssessment:
    budget.check()
    if pair.base == pair.head:
        return AncestryAssessment(pair, Relation.IDENTICAL)
    graph = dict(endpoints)
    seen = ({pair.base}, {pair.head})
    queue = deque([(0, pair.base), (1, pair.head)])
    attempts = set(graph)
    remaining = budget.limits.edges - sum(
        len(commit.parents) for commit in graph.values()
    )
    if remaining < 0:
        # Only the two endpoints are observed. Self edges are invalid at construction.
        if graph[pair.base].has_parent(pair.head) and graph[pair.head].has_parent(
            pair.base
        ):
            raise CorrelationError("cycle between endpoints")
        return AncestryAssessment(pair, Relation.UNKNOWN, HistoryReason.LIMIT)
    reason = None
    proof = None
    while queue and proof is None:
        budget.check()
        side, node = queue.popleft()
        if node not in attempts:
            if len(attempts) >= budget.limits.commits:
                reason = HistoryReason.LIMIT
                continue
            attempts.add(node)
            result = read(node)
            validate_commit_read(node, result)
            if isinstance(result, CommitMetadata):
                if len(result.parents) > remaining:
                    _validate_graph(graph, budget, result)
                    return AncestryAssessment(
                        pair, Relation.UNKNOWN, HistoryReason.LIMIT
                    )
                remaining -= len(result.parents)
                graph[node] = result
            elif isinstance(result, RepositoryUnavailable):
                reason = reason or HistoryReason(result.reason.value)
            elif result.reason is RepositoryFailureReason.INVALID_RESPONSE:
                raise CorrelationError("invalid history response")
            elif result.reason is RepositoryFailureReason.RESOURCE_LIMIT:
                reason = reason or HistoryReason.LIMIT
            else:
                reason = reason or HistoryReason(result.reason.value)
            budget.check()
        if node not in graph:
            continue
        parents = graph[node].parents
        for parent in parents:
            if parent == (pair.head if side == 0 else pair.base):
                proof = Relation.HEAD_ANCESTOR if side == 0 else Relation.BASE_ANCESTOR
                break
            if parent not in seen[side]:
                seen[side].add(parent)
                queue.append((side, parent))
    _validate_graph(graph, budget)
    if proof:
        return AncestryAssessment(pair, proof)
    if reason:
        return AncestryAssessment(pair, Relation.UNKNOWN, reason)
    return AncestryAssessment(
        pair, Relation.UNRELATED if seen[0].isdisjoint(seen[1]) else Relation.DIVERGED
    )
