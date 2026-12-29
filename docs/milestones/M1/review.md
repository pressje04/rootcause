# M1 — Investigation Core: Sprint Review

| Field | Record |
|---|---|
| Date | 2026-12-29 |
| Milestone | M1 — Investigation Core |
| Implementation baseline | `99a9620` on local `main`, matching the local `origin/main` reference |
| Working model | Solo maintainer, AI-assisted implementation and review |
| Outcome | Implementation integrated; formal milestone closure pending documentation merge and GitHub tracking reconciliation |

## Sprint goal and result

Deliver a bounded, infrastructure-independent investigation engine and demonstrate a deterministic vertical slice from synthetic CI failure inputs to an auditable terminal report. M1 implements all eight planned issues. The final integrated CLI demonstration and locked local quality checks satisfy the milestone's synthetic demonstration objective. This is the foundation for repository intelligence, not a live CI failure investigation service.

## Delivered scope

| Issue | Implementation PR | Capability | Cumulative tests at issue completion |
|---|---|---|---:|
| [#18](https://github.com/pressje04/rootcause/issues/18) | [#26](https://github.com/pressje04/rootcause/pull/26) | Immutable investigation identity, lifecycle/phase, diagnostic outcome and independent findings | 335 |
| [#19](https://github.com/pressje04/rootcause/issues/19) | [#27](https://github.com/pressje04/rootcause/pull/27) | Hypotheses, predictions, experiments and evidence; ownership and immutable observations | 405 |
| [#20](https://github.com/pressje04/rootcause/issues/20) | [#28](https://github.com/pressje04/rootcause/pull/28) | Explicit state machine and transition history | 594 |
| [#21](https://github.com/pressje04/rootcause/issues/21) | [#31](https://github.com/pressje04/rootcause/pull/31) | Bounded resource accounting, reservation and experiment admission | 692 |
| [#22](https://github.com/pressje04/rootcause/issues/22) | [#32](https://github.com/pressje04/rootcause/pull/32) | Evidence-backed verification and independent diagnostic aggregation | 792 |
| [#23](https://github.com/pressje04/rootcause/issues/23) | [#33](https://github.com/pressje04/rootcause/pull/33) | Application-owned ports, deterministic scripted adapters and in-memory store | 908 |
| [#24](https://github.com/pressje04/rootcause/issues/24) | [#34](https://github.com/pressje04/rootcause/pull/34) | Bounded investigation orchestrator composing the preceding policies | 1,044 |
| [#25](https://github.com/pressje04/rootcause/issues/25) | [#35](https://github.com/pressje04/rootcause/pull/35) | Synthetic CLI, text/JSON report projection and exit behavior | 1,096 |

Counts reflect completion reports and maintainer local checks at issue boundaries; they are not a coverage percentage or a measure of live diagnostic accuracy. The final local suite was executed on the integrated baseline. The maintainer's Git log confirms the final CLI PR is integrated, along with the preceding four PRs; earlier integrations were recorded during issue reviews. GitHub issue and run status for the final baseline still require confirmation in the UI.

## Architecture at M1 closure

### Component relationships

```mermaid
flowchart TD
    CLI["CLI / composition"] --> O["Application orchestrator"]
    CLI --> F["Synthetic scenarios"]
    CLI --> SR["Scripted reasoner"]
    CLI --> SE["Scripted executor"]
    CLI --> MS["In-memory store"]
    O --> D["Domain models, lifecycle, admission and verification"]
    O --> R["Reasoning port"]
    O --> E["Execution port"]
    O --> S["Storage port"]
    SR -. implements .-> R
    SE -. implements .-> E
    MS -. implements .-> S
    O --> T["Terminal snapshot and recorded results"]
    T --> P["Report projection"]
    P --> J["Text and JSON rendering"]
```

Logical dependencies and data relationships, not a deployment diagram. The domain remains independent of the CLI, orchestration, external frameworks and concrete adapters. Ports express application capabilities; adapters implement them. Reporting projects existing results without rerunning verification. The workflow runs synchronously in one process.

The implemented architecture preserves the modular monolith and a custom explicit state machine. The reasoner proposes typed hypotheses and experiments; conventional code enforces admission, dispatch, accounting, verification and termination. No live model is invoked by M1.

### Investigation lifecycle

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING: start
    state RUNNING {
        [*] --> COLLECTING
        COLLECTING --> REPRODUCING
        COLLECTING --> FINALIZING
        REPRODUCING --> LOCALIZING
        REPRODUCING --> HYPOTHESIZING
        REPRODUCING --> FINALIZING
        LOCALIZING --> HYPOTHESIZING
        LOCALIZING --> FINALIZING
        HYPOTHESIZING --> PLANNING
        HYPOTHESIZING --> FINALIZING
        PLANNING --> EXECUTING
        PLANNING --> FINALIZING
        EXECUTING --> ASSESSING
        ASSESSING --> HYPOTHESIZING
        ASSESSING --> FINALIZING
        FINALIZING --> [*]
    }
    RUNNING --> COMPLETED: complete from FINALIZING only
    QUEUED --> FAILED: operational failure
    RUNNING --> FAILED: operational failure
    QUEUED --> CANCELLED: cancel
    RUNNING --> CANCELLED: cancel
    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

The eight phases exist only within RUNNING. Terminal investigations cannot transition again. Operational lifecycle and diagnostic outcome are separate; FAILED is an operational error, whereas COMPLETED can have a partial or inconclusive diagnosis. Cancellation has no diagnostic outcome. Independent finding statuses survive applicable interruptions.

### Supported synthetic workflow

```mermaid
sequenceDiagram
    participant C as CLI
    participant O as Orchestrator
    participant A as Domain admission
    participant E as Scripted executor
    participant R as Scripted reasoner
    participant V as Verification policy
    participant S as In-memory store
    C->>O: Start supported scenario
    loop Reproduction, baseline and controlled intervention
        O->>A: Reserve and start permitted work
        O->>E: Authorized experiment inputs
        E-->>O: Recorded observation
        O->>A: Settle execution
    end
    O->>V: Assess localization
    O->>R: Request hypothesis and experiment proposal
    R-->>O: Structured claims and predicted outcome
    O->>A: Reserve permitted hypothesis test
    Note over O,A: Bind independent behavioral expectation before start
    O->>A: Start
    O->>E: Admitted experiment inputs
    E-->>O: Observation, not a certification
    O->>A: Settle execution
    O->>V: Assess mechanism and aggregate findings
    O->>S: Save terminal snapshot
    O-->>C: Terminal investigation
    C->>C: Project text or JSON report
```

Illustrative supported fixture path; intermediate checkpoints, reasoning accounting and failure branches are omitted for clarity. Expected and observed outcomes are separate. The executor does not receive the model's desired result as an instruction to produce it. Verification compares applicable recorded evidence, including contradictions, against explicit criteria.

### Deferred boundaries

| Capability | M1 status |
|---|---|
| Real GitHub event ingestion, source and log acquisition | Not implemented |
| Pinned Git/source/diff and test-context intelligence | Next milestone focus |
| Real test execution and restricted execution plane | Not implemented; investigated code must not run in the control plane |
| Live model provider and evaluation | Not implemented |
| Durable storage, async processing, external service hosting | Not implemented |
| Remediation, PR publication and dashboard | Not implemented |
| LangGraph, Redis or other orchestration/storage frameworks | Deferred pending demonstrated need |

The in-memory store and synthetic executor do not provide durable recovery, isolation or execution authenticity. The intended control/execution-plane separation remains a design constraint for later implementation, not a security guarantee demonstrated here.

## Sprint demonstration

The maintainer ran CLI help, scenario discovery and each of the four text scenarios. Representative commands:

```sh
uv run --locked rootcause --help
uv run --locked rootcause scenarios
uv run --locked rootcause investigate supported
uv run --locked rootcause investigate inconclusive
uv run --locked rootcause investigate budget-exhausted
uv run --locked rootcause investigate operational-failure
```

| Scenario | Lifecycle | Diagnostic outcome | Localization | Mechanism | Executions | Reasoning calls | Exit |
|---|---|---|---|---|---:|---:|---:|
| supported | COMPLETED | SUPPORTED | SUPPORTED | SUPPORTED | 4 | 2 | 0 (JSON invocation) |
| inconclusive | COMPLETED | INCONCLUSIVE | INCONCLUSIVE | NOT_EVALUATED | 1 | 0 | 0 |
| budget-exhausted | COMPLETED | PARTIAL | SUPPORTED | NOT_EVALUATED | 3 | 0 | 0 |
| operational-failure | FAILED | OPERATIONAL_ERROR | INCONCLUSIVE | NOT_EVALUATED | 1 | 0 | 1 |

All four reports leave remediation NOT_EVALUATED. The supported report includes nine lifecycle transitions and five assessments, with localization limited to the demonstrated intervention bundle and mechanism limited to fixture semantics. The inconclusive scenario identifies a mismatched reproduction signature (`reproduction_other_failure`). Budget exhaustion stops further experiments, preserving supported localization (`executions_exhausted`). Operational failure records a charged execution attempt with unknown observation rather than inventing a result (`executor_unavailable`).

These are scripted demonstration results. The reported elapsed time and token usage are synthetic accounting, not measured live latency or provider costs.

### Additional CLI verification on integrated main

```sh
uv run --locked rootcause investigate supported --format json > /tmp/rootcause-run1.json
uv run --locked rootcause investigate supported --format json > /tmp/rootcause-run2.json
python3 -m json.tool /tmp/rootcause-run1.json > /dev/null
diff /tmp/rootcause-run1.json /tmp/rootcause-run2.json
uv run --locked rootcause investigate nonexistent
```

| Check | Observed result |
|---|---|
| Supported scenario (two JSON invocations) | Both exit 0 |
| JSON syntax validation | Exit 0 |
| Byte-for-byte output comparison | No differences; exit 0 |
| Invalid scenario | Sanitized usage error; exit 2 |

JSON syntax and repeatability were demonstrated directly. This is not a manual semantic audit of every JSON field; report behavior is also covered by the deterministic suite and previously reviewed text output.

## Integrated quality evidence

Maintainer terminal results on local `main` at `99a9620`:

| Check | Observed result |
|---|---|
| `git status --short` | Clean |
| `uv lock --check` | Pass; 14 packages resolved |
| `uv run --locked ruff check .` | All checks passed |
| `uv run --locked ruff format --check .` | 78 files already formatted |
| `uv run --locked mypy src` | Pass; 31 source files |
| `uv run --locked mypy --strict src tests/contract` | Pass; 34 source/contract files |
| `uv run --locked pytest -q` | **1,096 passed in 3.33 s** |
| `git diff --check` | No reported whitespace errors |

M0 ended with one smoke test; M1 added 1,095 collected tests. Maintainer review of #21–25 identified 12 confirmed defects and added 79 regression cases (included in the final test total). See the [retrospective](retrospective.md) for the breakdown and limits of these counts. No new runtime dependencies were reported.

The final suite and CLI checks were executed by the maintainer, not independently rerun by the reviewing assistant. Historical issue-level results additionally include coding-agent reports and source walkthroughs. The local Git reference comparison is not a fresh remote query. The attempted GitHub CLI queries were blocked because `gh` is not authenticated. Final PR and hosted main CI results must be checked through GitHub; no unobserved CI run is claimed as passing.

## Requirements and release significance

The [traceability matrix](../../requirements/traceability-matrix.md) records the partial M1 evidence without declaring whole product requirements verified. Notable contributions include FR-002, FR-006–014 and NFR-003–014 where applicable. Actual event ingestion, repository acquisition, real execution/isolation, persistent reports, recovery, provider integration and live evaluation remain outside the tested M1 workflow. The [SRS](../../requirements/SRS.md), [technical design](../../architecture/technical-design.md) and [release criteria](../../requirements/release-criteria.md) retain their existing scope and approval status. This milestone is not Gate C or a v0.1.0 production release.

## Closure record and remaining administrative checks

At the review date:

- [x] Integrated implementation baseline identified on local main.
- [x] All four synthetic scenarios demonstrated.
- [x] Supported JSON exit, syntax and repeatability checked; invalid arguments checked.
- [x] Integrated locked quality checks and 1,096-test suite passed locally.
- [x] Sprint review and retrospective conducted and prepared before M2.
- [x] Partial traceability evidence and proposed review-process improvements prepared.
- [ ] Confirm [PR #35](https://github.com/pressje04/rootcause/pull/35) required check, [main CI](https://github.com/pressje04/rootcause/actions), and issue #25 closure in GitHub. Reconcile all M1 issues #18–25 and board status.
- [ ] Reconcile previously identified M0 tracking discrepancy ([#3](https://github.com/pressje04/rootcause/issues/3), [#4](https://github.com/pressje04/rootcause/issues/4)) against actual acceptance evidence; close or explicitly disposition remaining work.
- [ ] Integrate this documentation PR through the required CI gate.
- [ ] Close M1 in GitHub once the remaining scope and tracking checks are resolved.

This record documents evidence as of the closure review; pending boxes identify actions to complete as part of final administration, not unfinished M1 application features. The documentation PR and GitHub milestone record provide the subsequent closure history.

## Next milestone

M2 introduces repository intelligence through an authorized read adapter, pinned revisions/diffs and source/test context. It should plug into the existing boundaries while making unavailable and ambiguous context explicit. Preserve M1's verified synthetic behavior and negative-path coverage as regression constraints. No M2 implementation was undertaken in this review.
