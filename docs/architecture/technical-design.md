# RootCause — Technical Design Document

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner (Jackson Press) | **Status:** Draft for design review

**Revision history:** 0.1.0 — Initial implementation-oriented design following product scope agreement and architecture discussion. Decisions are proposed until recorded as approved in repository history.

## 1. Purpose and constraints

RootCause investigates deterministic Python/pytest CI regressions by combining reproducible debugging tools with bounded semantic reasoning. Its primary output is a report with separate localization, mechanism, and remediation verification dimensions. A passing test is not proof of a correct explanation or fix. The research hypothesis remains unproven: does the hybrid approach improve investigation reliability or efficiency compared with simpler baselines?

Inputs: [PRD](../requirements/PRD.md), [SRS](../requirements/SRS.md), [traceability](../requirements/traceability-matrix.md), [risk register](../requirements/risk-register.md), [release criteria](../requirements/release-criteria.md), and [research findings](../research/research-findings.md). Paths assume the planned Git repository layout.

Initial release: authorized repositories, reproducible regressions, GitHub Actions, single-user self-hosted deployment, authenticated ingest through an evidence report. Dashboard, candidate patches and approval-gated PRs follow. No arbitrary third-party code execution, automatic merges, general coding assistant, multitenancy or guaranteed flaky-test diagnosis. The first local vertical slice is an internal milestone, NOT a release substituting for FR-001 or real CI integration.

## 2. Architecture

A modular monolith using ports and adapters. API and investigation worker are separate processes in the same application codebase; an independently restricted executor runs repository code. PostgreSQL stores authoritative job and investigation state. Artifact storage has a defined port, initially local durable files. No Redis, vector database, graph database, microservices or multi-agent framework initially.

```mermaid
flowchart TB
    GH[GitHub Actions / API]
    UI[Operator CLI / HTTP interface]
    MODEL[Approved model provider]
    subgraph CP[Control plane]
      API[API and authenticated event adapter]
      W[Investigation worker]
      CORE[Investigation use cases and state machine]
      POL[Tool policy and verification]
      CTX[Context and deterministic localization]
      DB[(PostgreSQL)]
      ART[(Evidence artifacts)]
    end
    subgraph EP[Execution plane]
      RUN[Restricted executor]
      BOX[Disposable test workspace]
    end
    GH --> API
    UI --> API
    API --> DB
    W --> DB
    W --> CORE
    CORE --> POL
    CORE --> CTX
    CTX --> GH
    CORE -->|Filtered structured context| MODEL
    CORE -->|Policy-approved request| RUN
    RUN --> BOX
    RUN -->|Result and bounded artifacts| CORE
    CORE --> DB
    CORE --> ART
    API --> ART
```

The API does not execute repository code. The worker never exposes integration/model credentials to test processes. The executor is not a general-purpose remote shell. Security design and verification gates are in [threat-model.md](threat-model.md).

### 2.1 Proposed technology choices

| Layer | Initial choice | Reason / boundary |
|---|---|---|
| Domain and use cases | Python, dataclasses, enums, Protocol ports | No framework dependencies; portable tests and CLI |
| HTTP adapter | FastAPI, Pydantic DTO validation | Boundary schemas separate from domain objects |
| Persistence | PostgreSQL, SQLAlchemy, Alembic | Transactional state, unique IDs, migrations |
| Jobs | PostgreSQL transactional queue with leases | One durable store; avoid additional broker initially |
| Repository tools | Git, Python AST, lexical search, pytest result parser | Existing deterministic tools; no completeness claims |
| Reasoning | One approved provider via adapter | Structured proposals; scripted/replay implementations |
| Executor | Restricted containers in dedicated execution environment | Controlled workspace; not a guarantee of arbitrary-code safety |
| Quality tooling | uv, Ruff, mypy, pytest | Reproducible dependency and development checks |
| Observability | Structured logs; OpenTelemetry when useful | Correlation and measurable outcomes |
| Dashboard (follow-on) | React + TypeScript | Separate UI client using HTTP API |

Pin actual Python/runtime, package versions and executor image digest in the engineering foundation; candidate Python 3.12 support for first fixtures, not a compatibility guarantee. Select exact provider/model after cost/privacy review; no model service assumed available. See [ADR register](../adr/architecture-decisions.md).

### 2.2 Module boundaries

| Module | Owns | Required ports / dependencies | SRS |
|---|---|---|---|
| domain | IDs, entities, lifecycle, finding status, budget invariants | Standard library only | FR-002,008–013 |
| application | Investigate, ingest, get report, cancel use cases | Domain; port protocols | FR-001–014 |
| intelligence | Context selection, AST/index and diff parsing, baseline selection | Repository/CI readers | FR-003–005 |
| localization | Commit search, candidate interventions, result interpretation | Revision reader, execution service | FR-007 |
| verification | Criteria, claim/evidence relationship, dimension status | Domain evidence records | FR-012–013 |
| reporting | Structured reports, source and artifact refs | Investigation/evidence reader | FR-014 |
| adapters | Local Git, GitHub, model, persistence, artifact and runner clients | Ports / application types | NFR-009–010 |
| entrypoints | CLI, API, worker bootstrap | Composition root injects implementations | FR-001–002 |
| remediation (later) | Proposal, candidate tests, approval and publication | Executor, repository writer, verifier | FR-015–017 |

No direct imports of FastAPI, SQLAlchemy, GitHub SDK or model SDK inside domain/application. Application-owned ports return domain types, not adapter-specific responses. Composition roots wire implementations; cross-module interactions go through defined interfaces. Avoid empty directories for future services.

Candidate layout:

```text
src/rootcause/
    domain/           # entities, policies, state transitions
    application/      # use cases, ports, orchestration
    intelligence/
    localization/
    verification/
    reporting/
    adapters/         # concrete integrations
    entrypoints/      # CLI, API, worker
tests/
    unit/
    integration/
    contract/
    e2e/
    fixtures/
benchmarks/
    scenarios/
    baselines/
    results/
docs/
    research/
    requirements/
    architecture/
    adr/
.github/workflows/
```

Define only modules needed by the current work item; refine package granularity by cohesion, not a layer count.

## 3. Domain model and persistence

Use globally unique internal IDs, UTC timestamps, schema/version metadata where needed and explicit source/revision identities. Do not use mutable branch names as experiment identity.

```mermaid
erDiagram
    REPOSITORY ||--o{ CI_RUN : contains
    CI_RUN ||--o| INVESTIGATION : triggers
    INVESTIGATION ||--o{ HYPOTHESIS : tracks
    INVESTIGATION ||--o{ EXPERIMENT : performs
    INVESTIGATION ||--o{ EVIDENCE : records
    INVESTIGATION ||--o{ FINDING : assesses
    HYPOTHESIS ||--o{ EXPERIMENT : motivates
    EXPERIMENT ||--o{ EVIDENCE : produces
    EVIDENCE }o--o{ FINDING : supports
    EVIDENCE }o--o{ ARTIFACT : references
    INVESTIGATION ||--o{ STATE_EVENT : records
    INVESTIGATION ||--o{ REMEDIATION_PROPOSAL : later
    REMEDIATION_PROPOSAL ||--o{ APPROVAL : later
```

A local fixture investigation has a synthetic run reference rather than pretending to be a GitHub event. Baseline/reproduction/localization experiments need not have a semantic hypothesis, so experiment.hypothesis_id is nullable; the diagram shows the linked hypothesis-driven case.

| Entity | Essential attributes / constraints |
|---|---|
| Repository | provider, external_repo_id unique within provider, authorized revision/ref policy, execution_profile_id, enabled |
| ExecutionProfile | immutable profile revision, approved image digest, dependency identity, allowed test selector/profile, resource limits, network policy |
| CI delivery | provider, delivery_id unique, event type, payload digest, received_at, disposition; minimize raw payload |
| CI run | repo_id, provider_run_id, attempt, workflow identity, head SHA, branch/ref, conclusion; unique(repo_id, run_id, attempt) |
| Investigation | run_id unique, lifecycle_state, phase, diagnostic_outcome nullable until terminal, baseline_sha nullable, failing_sha, budget configuration and counters, config/model/policy versions, state_version, timestamps |
| Job | investigation_id unique, state, available_at, attempts, lease owner/token/expiry, last error; persisted in same transaction as initial investigation |
| Hypothesis | investigation_id, claim, source_refs, proposed mechanism, prediction, status; history records revisions |
| Experiment | investigation_id, optional hypothesis_id, kind, revision, intervention fingerprint, profile version, test target, prediction, logical request ID |
| Experiment attempt | experiment_id, attempt index, start/end, lease token, observed outcome, exit status, environment fingerprint, result artifact refs; unique logical attempt |
| Evidence | investigation_id, kind (source, CI, execution), recorded_by trusted adapter, source or attempt ref, timestamp, integrity digest, bounded observation; append-only via application |
| Artifact | opaque ID, relative storage key, content digest, size, media type, classification, retention expiry; no arbitrary user path |
| Finding | investigation_id, dimension, claim, status, criteria policy version, evidence refs, caveats, supersedes previous version |
| StateEvent | investigation_id, monotonic sequence, stage, reason, actor, correlated record refs |
| Proposal / Approval (later) | proposal diff digest and base SHA, review summary, actor, time, expiry and consumption state |

Use foreign keys and uniqueness constraints; cross-investigation reference validation is mandatory. A hypothesis may cite observed evidence but cannot create it. Keep experiment outcomes, artifact metadata and supporting links transactionally consistent. Artifact file writes are staged, digest-checked and finalized before metadata is committed; orphan cleanup is safe only after checking references. Retention expiry must be reflected in reports rather than broken or misleading links.

## 4. State machine and verification semantics

Two distinct axes: lifecycle status and diagnosis. Lifecycle = QUEUED, RUNNING, COMPLETED, CANCELLED, FAILED. RUNNING has a phase. Diagnostic outcome = SUPPORTED, PARTIAL, INCONCLUSIVE, UNSUPPORTED, OPERATIONAL_ERROR (nullable until completion/failure; cancellation may report available partial evidence without claiming diagnosis). Per-dimension status = NOT_EVALUATED, SUPPORTED, CONTRADICTED, INCONCLUSIVE. Remediation remains NOT_EVALUATED in initial diagnostic-only release.

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Collecting
    Collecting --> Reproducing
    Reproducing --> Localizing: matched failure and comparable baseline
    Reproducing --> Finalizing: non-reproduction or unsupported
    Localizing --> Hypothesizing
    Hypothesizing --> Planning
    Planning --> Executing: approved action and reserved budget
    Planning --> Finalizing: no permitted useful action
    Executing --> Assessing
    Assessing --> Hypothesizing: insufficient evidence and remaining budget
    Assessing --> Finalizing: criteria or stopping rule
    Finalizing --> Completed
    Completed --> [*]
```

Any active stage can stop on cancellation, policy violation or unrecoverable operational error. Transient errors retry only under policy. If baseline is unavailable but the failure reproduces, scope may permit mechanism exploration; localization must remain inconclusive and report why.

| Phase | Entry / operation | Exit decision |
|---|---|---|
| Collect | Validate authorized run, collect exact head, CI result, test source, logs and candidate baseline | Unsupported profile/unsafe revision stops; missing input is explicit |
| Reproduce | Match failing node ID plus normalized failure signature; run comparable baseline with aligned test target | Distinct setup error, mismatch, flaky/unknown or nonreproduction; no false cause |
| Localize | Search eligible history, then candidate change groups | Retain tested candidate sets and unresolved variants; stop or continue with partial localization |
| Hypothesize | Filter context; obtain typed proposals and source references | Reject malformed/unknown refs; no viable hypothesis is inconclusive |
| Plan | Rank bounded interventions, declare prediction and expected discriminator, check novelty and policy | Admit only allowed typed action; reserve budget transactionally |
| Execute | Prepare disposable workspace and run approved profile | Record pass, matching fail, different fail, setup_error, timeout, cancelled, unresolved |
| Assess | Compare recorded outcome to prediction and check explicit evidence policy | Update hypothesis history, select next question, finalize if justified |
| Finalize | Materialize report from persisted observations, findings and limitations | Terminal transition committed with report metadata |

### 4.1 Localization strategy

1. Use CI history only to propose a comparable green SHA: same relevant workflow/test configuration and compatible environment; check ancestry and rerun the selected failing test on both revisions.
2. When a stable good/bad boundary exists, use Git bisect (or equivalently bounded search through eligible history) with a test-specific oracle. Skip unbuildable candidates and record uncertainty; do not confuse unrelated failure with the target failure.
3. Compare localized commit against its eligible parent for initial file-level interventions. Apply/revert candidate groups in fresh workspaces with the same approved profile.
4. Use delta debugging if multiple changes require isolation. Retain unresolved configurations and 1-minimal scope rather than claiming global optimality or single causality. If the relevant test did not exist at the baseline, record comparability limitations rather than treating no collected tests as pass.
5. Use stack frames, test source, changed symbols, direct imports and optionally runtime coverage to prioritize. Coverage is not a proof of irrelevance. Do not build a global call graph until experiments justify it.

### 4.2 Bounded reasoning algorithm

```text
context = collect_pinned_context(run)
reproduction = run_controlled_baseline_and_failure(context)
if unsupported or failure_not_reproduced:
    return report_with_reason()
localization = locate_changes_if_comparable(reproduction)
while budget_allows and not cancelled:
    proposals = reasoner.propose(context, persisted_evidence, hypotheses)
    candidate = policy.select_valid_novel_experiment(proposals)
    if candidate absent: break
    persist_prediction_and_reserve_budget(candidate)
    observed = executor.run(candidate)
    persist_observation_and_artifacts(observed)
    update_hypotheses_using_observations()
    findings = verify_with_versioned_criteria()
    if stopping_criteria_met(findings): break
return report_from_persisted_state()
```

Budget includes ALL localization/test/model steps, not only agent experiments. Proposed configurable defaults for controlled demo: 20 executions, 8 model calls, 10 minutes wall time, 60 seconds per test execution, and bounded model input/output tokens (initial candidate 12k/2k per call; actual provider costs tracked if available). Reserve before work, enforce run limits per attempt, record usage and stop without exceeding configured ceilings where the provider/runtime supports enforcement. Unknown billing must not be labeled zero. Provider retries consume budget. These defaults are engineering hypotheses subject to fixture measurements.

### 4.3 Verification policy (v0 proposal)

| Dimension | Supported only if | Blockers / limitations |
|---|---|---|
| Localization | target failure reproduced; comparable baseline; controlled change evidence links candidate to outcome within stated environment | different test failure, non-comparable baseline, unresolved interaction, flakiness |
| Mechanism | source/runtime evidence supports explanation AND a discriminating prediction was declared and observed; intended behavior or scoped assumptions stated | mere correlation, unsupported semantics, equally plausible competing explanations |
| Remediation (later) | candidate addresses identified mechanism; regression and existing suite pass; independent appropriate behavioral oracle/checks support correction; no unreviewed weakening of existing checks | single passing test, special-case bypass, unclear intent, unavailable adequate oracle |

An evidence reference existing is necessary but not sufficient: checks must validate kind, identity, recorded result, applicable criterion and declared scope. The model can propose a finding but only verification policy sets status. Semantic adequacy cannot be guaranteed mechanically; narrow supported criteria, explicit assumptions, and inconclusive outcomes are required. The report may expose credible unverified hypotheses as such. For an initial supported fixture, use an explicit expected behavior and known intervention outcome; for unsupported or ambiguous cases abstain.

## 5. Ports, DTO contracts and boundary policies

These are conceptual typed contracts, not API code. Start with only the methods needed by each slice.

| Port | Method (conceptual) | Contract |
|---|---|---|
| RunReader | get_run(ref), get_logs(ref), list_candidate_baselines(ref) | Returns pinned run metadata and availability status |
| RepositoryReader | snapshot(repo, sha), diff(base, head), read_source(ref) | Authorized immutable snapshot; path and digest validation |
| ReasoningProvider | propose(ReasoningContext) -> list[HypothesisProposal] | Receives bounded policy-filtered context; typed hypotheses, source/evidence IDs and candidate experiments; no credential or tool execution authority |
| ExperimentExecutor | execute(ApprovedExperiment) -> ExperimentResult | Isolated pinned input; records observed statuses, profile fingerprint, bounded artifacts; no arbitrary shell or external mutations |
| InvestigationStore | load(id), commit_transition(expected_version, changes) | Optimistic state version, atomic transition/event/evidence metadata, rejects stale worker |
| JobQueue | claim(), renew(), complete(), reschedule() | Durable lease token, ownership validation, bounded retry policy |
| ArtifactStore | put(stream, classification), get(id) | Opaque keys, integrity verification and authorization |
| VerificationPolicy | assess(evidence, hypotheses, policy_version) | Returns dimension findings and criteria results; not an LLM confidence score |
| ReportBuilder | build(investigation_snapshot) | Read-only projection of stored facts and explicitly labeled interpretations |

Illustrative approved experiment request:

```json
{
  "experiment_id": "exp-01",
  "investigation_id": "inv-01",
  "revision": "<full-commit-sha>",
  "profile_version": "fixture-py312-v1",
  "action": {"kind": "revert_change_group", "change_ids": ["change-02"]},
  "test_target_id": "target-01",
  "predicted_outcome": "pass",
  "timeout_seconds": 60
}
```

Test targets, profile and change IDs are assigned/validated by conventional code. The model cannot supply shell, URL, arbitrary path, environment, image, mount or network configuration. Result includes observed status, actual executed revision/intervention fingerprint, test count, normalized failure signature, environment digest, elapsed time and artifact refs. The executor must not infer model predictions from output. Empty test selection is not pass. Results are untrusted until schema, origin/identity and integrity checks succeed.

### 5.1 HTTP and CLI

| Interface | Purpose | Response semantics |
|---|---|---|
| POST /webhooks/github | Signed workflow completion intake | 202 accepted/duplicate, 204 authenticated ignored event, 401 invalid signature, 400 invalid payload, 503 retryable intake failure |
| GET /api/v1/investigations | Authorized paginated history | 200 summaries |
| GET /api/v1/investigations/{id} | Status, current phase, budget, diagnostic outcome | 200 or 404 |
| GET /api/v1/investigations/{id}/report | Structured report with independent dimensions | 200 or 409 if final report unavailable |
| GET /api/v1/artifacts/{id} | Controlled authorized artifact retrieval | 200, 404 or 410 for expired known artifact |
| POST /api/v1/investigations/{id}/cancel | Idempotent cancellation request | 202 or 409 if already terminal |
| CLI investigate (local) | Authorized fixture/run request, same use case | Structured report or investigation ID; nonzero on operational failure |

HTTP errors carry a stable error code, safe message, correlation ID and retryable flag. No stack traces/credentials in responses. API operator endpoints default to loopback/private access plus authentication; public webhook ingress exposes only the signed endpoint. Final routes are proposals and may change through ADR/SRS traceability.

## 6. Event ingestion, jobs and recovery

GitHub App with read-only required repository permissions initially (Actions and contents as necessary); later publication uses separate gated write permission. Subscribe to workflow_run completed and filter failed conclusions, approved workflows and authorized exact revision provenance. Do not execute fork PR code or arbitrary GitHub workflow scripts. See [GitHub webhook events](https://docs.github.com/en/webhooks/webhook-events-and-payloads#workflow_run) and [signature validation](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries).

```mermaid
sequenceDiagram
    participant G as GitHub
    participant A as API
    participant D as PostgreSQL
    participant W as Worker
    participant X as Executor
    G->>A: Signed completed workflow event
    A->>A: Authenticate, authorize, filter
    A->>D: Transaction: delivery + run + investigation + job
    D-->>A: Committed or already present
    A-->>G: Accepted without waiting for diagnosis
    W->>D: Claim lease and load state
    W->>D: Save plan and reserve budget
    W->>X: Approved experiment
    X-->>W: Recorded result and artifacts
    W->>D: Commit observation and state transition
    W->>D: Final report and terminal state
```

Deduplicate transport delivery by provider delivery ID and logical investigation by repository/run/attempt. Use database constraints for concurrent intake. A duplicate logical run can reference a new delivery record without creating another job. Acknowledge only after durable acceptance.

Queue candidate: ordered eligible rows claimed in a short transaction using row locks, optionally SKIP LOCKED for competing workers ([PostgreSQL SELECT reference](https://www.postgresql.org/docs/current/sql-select.html)). Commit lease and fencing token, release database locks before experiment. Heartbeat renewal; on expiry a new worker may claim. Token/version checks reject stale writes. At-least-once processing, NOT exactly once. A logical experiment can have multiple execution attempts; if a worker disappears, its prior attempt remains incomplete/unknown and a retry uses a fresh authorized workspace and new attempt ID. Avoid duplicate publication (later): bind approval to diff digest and base SHA, recheck external state by stable proposal identity, reconcile ambiguous write outcomes rather than blindly retry. Never auto-merge.

Retry transient network/provider failures with capped backoff; respect budgets. Permanent invalid/unsupported inputs do not retry. Cancellation prevents new work and requests termination of active work; record whether termination succeeded. Restart reconciles active attempts and cleanup. For the first vertical slice a synchronous CLI and in-memory/file test implementations are acceptable; durable PostgreSQL and real queue required before release.

## 7. Execution and reproducibility

Operator-registered, prebuilt approved execution profiles only. Supply a scrubbed source snapshot without credentials, repository hooks, unrelated host paths or service configuration. Run tests in fresh restricted workspaces separated from control plane. Profile identifies image digest, Python version, locked dependencies, relevant configuration, approved pytest target, resource and network policy. Do not assume equivalent CI image merely because both run Python. Capture explicit differences, fail closed for unsupported setup and keep target stable through interventions. Use a bounded output and artifact retention policy. No raw CI workflow replay. See [threat-model.md](threat-model.md).

## 8. Observability and evaluation

Correlate delivery_id, run_id, investigation_id, job_id, experiment_id, attempt_id. Structured events cover transition, retry, budget reservation/usage, execution outcome, model usage, verification criteria, report state, cancellation and errors; never log credentials or full sensitive source by default. Track investigation latency, reproduction rate, executions, model calls/tokens/cost when known, outcomes/abstentions and false supported findings on labeled evaluation data.

Benchmarks: retain pricing case with unrelated changes, ambiguous behavior, interacting changes, missing environment and misleading patch negative control. Split tuning from held-out cases. Compare logs-only, enriched context, general tool-calling and deterministic localization against hybrid with documented models/tool access/budgets. Report coverage/abstention and correctness separately; repeat model-dependent runs, retain raw results and disclose limitations. Numeric comparative thresholds set only after pilot. No benchmark results claimed.

## 9. Testing and CI quality gates

| Test layer | Planned coverage |
|---|---|
| Unit | State transitions, budgets, typed proposal validation, evidence policy, candidate selection, redaction, duplicate-action handling |
| Contract | GitHub payload normalization/signature fixtures, model adapter schema and error handling, executor contract and artifact references |
| Integration | Real PostgreSQL transactions/unique constraints/leases/recovery, local Git fixtures, isolated runner, artifact integrity |
| E2E | Actual authorized failed GitHub Actions run to accessible report; inconclusive case; cancel/recovery; later approved proposal publication |
| Security | Threat-model verification cases; privilege separation, source provenance, prompt injection and secret-handling fixtures |
| Live evaluations | Separate budgeted opt-in/scheduled workflow; held-out scenario metrics, not deterministic unit test substitute |

PR checks: dependency lock validation, lint/format, type check, deterministic unit and contract tests, integration tests as available, coverage report, dependency/security checks and secret scanning. Required checks before merging once repository rulesets configured. Default CI no real model keys; release and live eval workflows separated, restricted credentials and approvals. Versioned releases, changelog, build provenance/artifact checks, documented local setup. Reference SRS IDs and actual verification evidence in issues and PRs; no artificial reviewers or fake CI results.

## 10. Incremental implementation and exit criteria

| Milestone | Implementation | Exit criterion |
|---|---|---|
| M0 Foundation | Repo, docs, issue/PR templates, quality tooling, CI, fixtures | Fresh setup and real PR checks; review design baseline |
| M1 Domain / vertical slice skeleton | Domain models, ports, state machine, scripted adapters and local CLI | Given known fixture, deterministic workflow reaches expected terminal report; contradictory evidence/invalid IDs/budget stop tested |
| M2 Repository intelligence | Authorized read adapter, pinned diffs, AST/test context | Relevant symbols/test intent located and missing context explicit |
| M3 Execution/localization | Restricted runner, reproducible snapshots, bisect/change experiments | Known regression reproduced and localized; unresolved variants distinguished; threat controls tested |
| M4 Reasoning | Real model adapter, policy, hypotheses, predictions and independent verifier | Agent adapts to actual observations; unsupported result cannot be promoted; model calls measured |
| M5 Durable CI automation | PostgreSQL state/queue, worker, GitHub app, authenticated webhook, report API | Real failed workflow to report, duplicate/recovery/cancel paths pass |
| M6 Evaluation/release | Baselines, held-out cases, deployment, operational documentation | Gate C achieved with all Must requirements and real evidence; published limitations |
| M7 Product experience | Dashboard, validated remediation and approval-gated PR | Gate D after independent correction checks and no unauthorized write |

The local vertical slice spans M1–M4 and should be demonstrated before full webhook integration. M1 is a simulated skeleton, not already a genuine AI investigation. Database-backed durability and restricted execution are mandatory by the first public release even if introduced incrementally. Do not delay testing until M6.

## 11. Open decisions and review checklist

| Item | Proposed position / decision gate |
|---|---|
| Model choice and data policy | one provider, public/synthetic fixtures initially; choose before M4 |
| Execution profile | Python 3.12 candidate, pinned prepared image/dependency inputs; confirm host and controls before M3 |
| Queue implementation | short PostgreSQL leases, one worker initially; choose library vs small implementation before M5 |
| Retention | candidate 30 days local artifacts, configurable; confirm before release and test expiry; no implicit external data sharing |
| Budget values | pilot defaults above; benchmark and revise before release |
| Auth/deployment | private operator API, narrowly exposed signed webhook; select access mechanism/public ingress before M5 |
| Verification adequacy | versioned criteria + fixture-specific oracle; expand only through documented evaluations |
| Performance targets | TBD after baseline pilot, never invent accuracy claim |

Review acceptance: agree architecture boundaries, data/lifecycle invariants, verification meaning, restricted execution scope, initial profile and first milestone. Record approval/change in repository; do not claim design approved, implemented, secure or evaluated until actual work demonstrates it.
