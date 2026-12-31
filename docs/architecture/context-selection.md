# Deterministic context selection (#43)

[The V1 selector](../../src/rootcause/application/context/selection.py) operates
on immutable observations in memory. Trusted composition supplies authorized
endpoints and original request/response pairs. No repository reader, parser,
matching pass, executor or model is invoked during selection.

```python
from rootcause.application import context

request = context.ContextRequest(
    pair,
    context.TestTarget(test_source.reference, "TestPricing.test_discount"),
    comparison=(comparison_request, comparison_result),
    discovery=(discovery_request, discovery_result),
    matching=(matching_request, matching_result),
    attestations=changed_head_sources,
)
result = context.select(request)
context.validate_selection(request, result)
if isinstance(result, context.SelectedContext):
    ordered = result.items
    coverage = result.selection.coverage
    omissions = result.selection.omissions
```

## Composition and attribution

Each stage is optional. Matching requires the exact successful discovery,
including source bytes, limits and enriched observations. The matching
request owns the implementation analyses, roots and package. An upstream
stop never provides partial relationships. Independently complete analyses
in that scope can still contribute changed symbols. A file excluded by
matching layout is excluded from import resolution only.

Use the [comparison](revision-comparison.md) with its original ordered
pair. Supply one [reader attestation](local-git-reader.md) per analyzed
changed head file, including changed test sources. InventorySource must
match the new endpoint's repository, revision, whole path, opaque content
identity and the analysis input bytes. Unrelated, duplicated or contradictory
attestations and analyzed paths absent at head are invalid. Missing
attestation disables the join. Both the file change and independent static
observations remain eligible. No new identity is calculated.

The [Python profile](python-source-analysis.md) and comparison use inclusive
one-based LF coordinates. For attested text, check new-side minimum extent
including gaps before old-only edits. For modifications, subtract the
minimum head extent from the complete attested head line count. Add this
unchanged suffix length to the minimum base extent. Both complete extents
must fit the original comparison line limit. An addition must cover the
whole new file. Byte-identical renames bypass comparison tokenization. Index new spans
by end line, find the first ending at or after the observation start and
retain edits starting at or before its end. Old-only edits cannot overlap a
head range. Preserve disjoint, unassessed mode, unavailable binary or
unattested, and unchanged outcomes separately. A file-level item makes no
range assessment. It points to the new endpoint or the old one for deletion.
Its change index preserves both endpoints and all original edit coordinates.
Never translate deleted lines or track symbols across revisions.

The retained request is internal and sensitive. Items contain references,
identities, enums and indices only. All indices are one-based within the
original comparison changes, change edits, discovery symbols, matching
implementations or assessments. An assertion ordinal belongs to its owning
test. Assessment indices recover use, binding evidence, original disposition
and all candidates. Unavailable and excluded indices address implementations.
Unattested indices address changes. Inspect the correlated upstream outcomes
for exact failure reasons. Do not serialize the request or treat this result
as a report or disclosure authorization.

## Comparison cost consistency

The selector checks the original comparison ceilings separately from its
own processing budget. Each acquired endpoint counts once, including both
reads of an identical rename and repeated reads of a shared content identity.
Mode-only changes cost no source reads. A validated attestation establishes
the byte length of that opaque identity within the repository. This does
not enable relevance joins on other paths lacking their own attestations.

For text without a known length, each physical line in the minimum extent
requires at least one byte. When one side is known, count the bytes outside
its edited spans, including LF terminators, and add at least one byte per
edited line on the unknown side. Use the strongest observed lower bound per
identity before checking individual and aggregate reads. A binary change
requires at least one nonempty binary endpoint. Unobserved edited payloads,
unknown unchanged spans and unobserved binary sizes can cost more. Passing
these checks cannot establish actual acquisition cost or authenticate data.

For a text edit sequence, subtract the unchanged prefix before the first
edit from both minimum extents. This leaves the dimensions through the last
edit, including unchanged internal gaps and excluding the unreported suffix.
Pass positive dimensions once per file to the existing
[comparison matrix counter](../../src/rootcause/application/comparison/limits.py).
It checks both the per-file and cumulative ceilings without allocating a
matrix. Empty dimensions and changes without edits incur no matrix work.
The check does not replay the diff or its deadline. Selection retains its
own cancellation and deadline checks.

## Relevance and coverage

Match the exact qualified name in one head file against
[static discoveries](test-discovery.md). An optional SymbolId can identify a
specific declaration. A conflicting known identity is invalid. Resolution
and collection uncertainty survive omissions. Missing, excluded, unavailable
and unsupplied targets remain distinct. No pytest identity is inferred.

1. Target declarations as one group.
2. Assertions owned by those declarations.
3. Supported candidates from assertion conditions.
4. Supported candidates from ordinary body uses.
5. Other overlapping declarations in supplied implementation analyses.
6. Changed files, including files without analysis.

Within the first five tiers, prioritize overlap, then attested file change,
then other eligible observations. Order by exact path, inclusive start and
end, declaration ordinal and assertion ordinal. Rank each assessment group
by its earliest eligible member then assessment index. File priority follows
admitted target, admitted candidate, then other changes, with head before
base within priority and exact path as the final key.

Merge by SymbolId, by owner and assertion ordinal, or by change index.
Admit each group with all additional distinct reasons or omit the whole
contribution. Continue with later groups that fit. If declarations cannot
fit, omit dependent assertions and relationships. An independently relevant
changed symbol can remain visible. Relationship coverage retains assessment
index, disposition, basis, candidate count and admission even for omitted
groups. Matching uniqueness is limited to the supplied scope. Omitted input
files cannot be detected. Ranking establishes no execution, causality,
behavioral intent or repository-wide uniqueness.

Construction and replacement use the same canonical selection. Supplied
views must match its structure, order, types and accounting. Validate the
response against the original request on receipt. These checks cannot
authenticate jointly fabricated observations or attestations, prove
complete acquisition, or establish authorization.

## Bounds and interruption

[Limits](../../src/rootcause/application/context/limits.py) default to 256
analyzed files including discovery, 16 MiB source, 1,000 changes, 10,000
edits, 100,000 aggregate records, 25,000 links, 250,000 work units and five
seconds. Trusted positive overrides are capped at four times each default.
Charge each analysis including unsuccessful inputs once and each attestation
separately even when bytes share storage. Count nested structural records,
discovery operands and operators, roots, assessments, evidence, candidate
links and variable-length coverage entries. Work includes admission, root
checks, indexing, overlap expansion, repeated contributions and reason
merging. These ceilings do not measure heap size or guarantee process isolation.

Output defaults to 100 items, 500 reasons and 64 KiB of UTF-8 repository
identifier, commit and path text counted once per selected item. Indices
and fixed enum fields use record limits. Coverage stays under the aggregate
record ceiling independently of selected item capacity. An output omission
is a successful selection. Policy exclusions, upstream availability and
omissions remain separate. Failure to fit required metadata stops processing.

Cancellation precedes deadline at checkpoints through final construction.
Resource, deadline, cancellation and unexpected stops publish no partial
selection. Invalid inputs raise validation or correlation errors. Synchronous
validation, sorting and native operations are cooperatively bounded.
Completed results exclude elapsed timing.
