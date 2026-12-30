# Pinned revision comparison

[Issue #40](https://github.com/pressje04/rootcause/issues/40) compares the exact
ordered endpoint trees. Trusted composition supplies a [ComparisonReader](../../src/rootcause/application/ports.py)
and two immutable, repository-qualified revisions. The application never
chooses a CI baseline, substitutes a merge base or executes investigated code.

```python
from rootcause.application.comparison import (
    ComparisonComplete,
    ComparisonRequest,
    RevisionComparisonService,
    validate_comparison,
)
from rootcause.domain.repository import RevisionPair

request = ComparisonRequest(RevisionPair(base, head))
result = RevisionComparisonService(reader).compare(request)
validate_comparison(request, result)
if isinstance(result, ComparisonComplete):
    history = result.observation.ancestry
    changes = result.observation.changes
```

## Evidence and trust

The domain rejects incompatible repositories and ID widths. Both endpoint
commits must pass independent reader authorization and metadata validation
before inventory reads. Equal endpoints share a read and still require a
complete supported inventory. Successful comparison establishes repository
compatibility. Other outcomes withhold that assessment. CI baseline
comparability is always NOT_ASSESSED.

Only ComparisonComplete exposes changes. An empty tuple means the inventories
have no differences under the policy. ComparisonUnavailable reports missing,
inaccessible or unsupported inputs. ComparisonIncomplete reports work limits,
required reader timeout, cancellation or overall deadline. ComparisonFailure
reports inconsistent evidence, I/O failure or unexpected errors. No partial
change set escapes. There is no raw diff stream to truncate. A reader that
exhausts an acquisition limit reports RESOURCE_LIMIT. Malformed or truncated
object framing reported as INVALID_RESPONSE remains a failure.

Validators check the ordered request including policy and limits, exact read
targets, source path and observed opaque identity. Domain records validate
ownership, separate endpoint namespaces, file modes, edit ordering and paired
unchanged spans. The application bounds coordinates against counted physical
lines. Reconstruction checks the minimum extent on each side against the
requested line limit. An unchanged gap advances both sides even if the
following edit has only one range. A missing file contributes zero lines.
These lower bounds exclude any trailing unchanged lines.
A reconstructed record alone cannot establish source length, actual
acquisition cost, complete inventories, authorization or authenticity.

The reader guarantees stable content identities within the repository and
verifies returned bytes against the inventoried identity. The [local adapter](local-git-reader.md)
retraverses the authorized path, matches its observed object ID, checks type
and size before requesting the body and verifies its digest. No caller-supplied
content ID is used for lookup. Skipped blobs have tree identity evidence only.
Stable authorized storage and a trusted reader are required across calls.
No atomic multi-read snapshot is claimed.

## revision-comparison-v1

1. Merge complete sorted inventories. Skip matching paths with equal identity
   and mode. A mode-only modification has unassessed content and no edits.
2. Match a deleted and added path only for an identity unique among candidates
   on each side. Confirm equal bytes. This infers an endpoint rename without
   establishing historical intent. Keep both modes. Ambiguity and edited moves
   remain separate additions and deletions. Order by exact destination path
   or original path for deletions. Paths cannot participate in two changes.
3. Treat NUL or invalid strict UTF-8 on either side as binary. Otherwise compare
   original lines including LF terminators. CR remains data. Empty files have
   zero lines and a final LF adds no phantom line. Emit one-based inclusive
   old/new ranges with absent sides omitted. No content enters the result.
4. Strip equal prefix and suffix lines, intern exact byte lines and compute a
   longest common subsequence on the remaining rectangle. Prefer deletion on
   equal scores, coalesce adjacent edits and bypass the matrix for empty sides.
5. Assess history after file work. Traverse recorded parents breadth first
   from both endpoints. Each new commit requires its own authorized read.
   A recorded edge grants no read permission. Cache results only for this
   comparison. Validate admitted metadata for cycles by topological removal.
   Shared ancestors are valid. A positive path can settle ancestry early.
   Divergence and unrelatedness require exhaustive traversal with and without
   a shared ancestor respectively. Missing or denied history, operational
   history errors or history limits can leave ancestry UNKNOWN. Correlation
   violations, invalid responses and detected cycles fail the comparison.
   No claims extend to unexamined history.

## Bounds

[ComparisonLimits](../../src/rootcause/application/comparison/limits.py)
defaults to 30 seconds, 256 unique commit attempts including endpoints,
2,048 unique recorded parent edges, 25,000 files per inventory, 1,000 changes,
2,000 source attempts, 1 MiB per body and 16 MiB total, 50,000 lines per
tokenized side, 1,000,000 matrix slots per file, 4,000,000 aggregate slots
and 10,000 edits. Trusted overrides are positive and capped at four times
each default. Reserve at least two commit attempts.

The reader independently bounds acquisition before application admission.
Charge complete parent lists before traversal. If a list exceeds the remaining
edge allowance, stop expansion. The reader-bounded metadata retains the immutable
parent index built for duplicate detection. With only the endpoints observed,
two membership checks suffice to detect a mutual cycle. For a later oversized
record, topological validation marks acquired commits that are its parents and
propagates the mark through admitted edges. A marked path back to the record
closes a cycle. This takes at most one indexed probe per admitted commit,
without walking the oversized list, authorizing a parent or fetching more data.

Detected invalid evidence takes precedence over UNKNOWN/LIMIT. Only a successful
integrity check permits that result on edge overflow. If cancellation or the
overall deadline prevents validation, the comparison is incomplete. Validation
errors fail the comparison. Unexamined history remains outside these guarantees.

Pass the remaining byte
allowance to each source read. For m unmatched old and n unmatched new lines,
reserve m × n direction bytes and two score rows of n + 1 slots before
allocation. Slots measure work and storage elements, not exact Python heap
bytes. Limits can leave a sparse but wide comparison incomplete.

Cancellation and the overall monotonic deadline apply through final result
construction, including optional history. Checks are cooperative. In-progress
synchronous reads and cleanup retain their own limits and can outlast the
comparison deadline. Process-level interrupts propagate through reader cleanup.

## Verification scope

[Integration fixtures](../../tests/integration/test_revision_comparison.py),
[response contracts](../../tests/contract/test_revision_comparison.py) and the
[small-sequence oracle](../../tests/unit/test_comparison_lines.py) contribute
partial evidence for FR-004/V-FR-004, FR-005/V-FR-005 and NFR-007/V-NFR-007.
CI selection, wider source context and experiment replay remain separate.
