# Investigation-owned repository observations (#44)

The [existing orchestrator](../../src/rootcause/application/orchestrator.py)
optionally collects an authorized, prepared [context request](context-selection.md).
Acquisition and analysis precede this boundary. Trusted composition owns access,
source handling and the association of the synthetic CI run with the repository.
No repository code is imported or executed.

```python
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.application.repository_context import (
    RepositoryContextRequest,
    SelectionProvider,
    target_id,
)

# Build the fixture with the full commit IDs and target_id(prepared.target).
request = RepositoryContextRequest(fixture.investigation_id, fixture.run_ref, prepared)
service = InvestigationOrchestrator(
    reasoning=scripted_reasoner,
    execution=scripted_executor,
    store=store,
    repository_context=SelectionProvider(),
)
snapshot = service.run(fixture, repository_request=request, cancelled=cancelled)
```

Omitting the request preserves the existing synthetic workflow and its opaque
identifiers. With a request, [binding](../../src/rootcause/application/repository_context/contracts.py)
checks investigation ID, synthetic repository, run ID and attempt, exact
head and any configured baseline. A comparison base alone confers no baseline
authorization. The static target ID is a compact ASCII JSON array containing
the version, repository ID, head commit, exact path, qualified name and either
null or the declaration line and ordinal. Spelling is preserved. No shell or
pytest interprets this identifier. Static discovery cannot establish collection.

## Collection and trust

After cancellation and environment checks in COLLECTING, call the injected
capability once with the bound request. The default provider delegates to #43.
Validate the entire returned request including its run, original policy,
limits, inputs and selection correlation. Valid upstream stops and missing
stages retain their own meaning. A mismatched reply or unexpected provider
failure stops investigation work with a sanitized operational failure.
Invalid caller bindings fail before the initial checkpoint.

[Translation](../../src/rootcause/application/repository_context/translation.py)
creates a frozen view directly from the response. Only this projection and
its evidence join the investigation. The response and prepared request may
retain sensitive source bytes and must stay outside reasoning and reports.

* Each selected item has exactly one REPOSITORY_STATIC record. Evidence ID
  and SourceRef use the same one-based key, for example
  `repository-static-v1-0001`. Resolve it within the owning investigation by
  matching the evidence entry and corresponding selection item in order.
  The prefix is reserved for repository-enabled runs. Initial fixtures cannot
  contain static evidence.
* Pinned declarations, assertion owners, ordinals, ranges, operator kinds
  and the equality operand position preserve syntax without literal payloads.
  Resolve target ordinals through declarations. Collection uncertainty and
  target ambiguity are independent of admission.
* Relationship coverage identifies the original assessment, disposition,
  basis and group admission. Each group retains its test, use location, role,
  occurrence, assertion reference when applicable, binding locations and
  complete candidate identities and ranges. Membership survives omission.
  An independently selected changed candidate never upgrades that group.
* Resolve change indices through the indexed change entries, then edit indices
  within their original ordered line changes. Keep both available endpoints.
  Unattested indices resolve even when the file item was omitted.
* Implementation indices address the supplied scope in order. Preserve
  layout roots, package, exclusions and unavailable outcomes. Stage reasons
  follow comparison, discovery and matching order. A complete empty
  selection differs from no request, upstream incompleteness, excluded or
  omitted observations and a stopped collection.

Repository strings remain untrusted inert data. Paths, qualified names and
other identifiers can themselves be sensitive. The projection neither
authenticates historical source nor guarantees redaction. No live provider
or public rendering is authorized by this boundary.

## Authority over evidence

Publish the whole batch and attachment together before REPRODUCING.
[Snapshot checks](../../src/rootcause/application/snapshots.py) and
[reasoning requests](../../src/rootcause/application/reasoning.py) verify
the owner, corresponding static evidence objects in order and experiment
coordinates. The snapshot additionally checks run and verification scope.
The in-process attachment keeps the exact immutable evidence instances.
The orchestrator and in-memory store compare successive checkpoints to
enforce a single collection and preserve the attachment, prior evidence,
hypotheses and accounting. From attachment onward, the CI evidence reference,
head, optional baseline authorization, target, expected failure signature,
environment and intervention stay fixed. Execution identities and behavioral
declarations evolve under the existing settlement and declaration checks.
A failed publication uses the existing best-effort
failure path and checks whether the store already accepted the batch.

A standalone structurally valid snapshot cannot prove that an earlier
checkpoint existed or detect joint removal of an attachment and all
unreferenced evidence. Temporal checks depend on the authoritative prior
checkpoint, a single writer and a trusted store. This is not durable history
or a rehydration protocol.

Static evidence is citable by hypotheses. It cannot fulfill the verifier's
trusted SOURCE or independent intent checks, establish CI observations,
supply execution identities or authorize experiments. No expectation,
intervention, result or finding is derived from repository observations.
The existing admission, settlement, verification and finalization policies
remain authoritative for each finding dimension.

## Bounds and timing

Selection uses the original #43 request unchanged. A cooperative cancellation
callback also observes the remaining investigation time. The integration
checks the original selection time allowance through projection. The fixed
binding header caps the encoded static target, investigation ID and run ID
at 16 KiB each and limits attempt and declaration coordinates to 63 bits.
The separate projection pass uses the configured records, text bytes and
work ceilings, charging nested tuple entries, repeated UTF-8 text and visited
values. If complete attribution cannot fit, discard the batch and record
projection exhaustion. No partial candidate subset is published.

Measure synchronous collection with an injectable monotonic nanosecond clock,
including unsuccessful provider work, translation and publication. Round
elapsed time up to milliseconds without clamping. The next checkpoint
includes any publication latency. Earlier preparation and the rest of the
scripted workflow are outside this measured interval. M1 adds its existing
synthetic response durations and token counts. Collection creates no model
or execution reservations. Identical scripts and clock observations support
deterministic tests. Real elapsed values can vary.

Cancellation takes precedence over deadline at checkpoints. No reasoning
or execution follows cancellation or exhaustion of the investigation
deadline. A local selection deadline, resource stop or projection limit can
leave time for independently authorized scripted work. Synchronous callbacks
and store operations cannot be preempted. No hard isolation is claimed.
