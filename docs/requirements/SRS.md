# RootCause — Software Requirements Specification

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner (Jackson Press) | **Status:** Draft for baseline review (product scope agreed)

**Revision history:** 0.1.0 — Initial requirements package following scope agreement.

## Scope and terms

See [PRD](PRD.md). Must = required for initial release; Should = planned follow-on capability. Requirements specify observable behavior rather than selecting implementation technologies. An investigation is one logical diagnosis for an authorized repository, workflow run and attempt. An experiment is a permitted execution under declared revision, intervention, conditions and expected outcomes. Evidence is recorded tool output or a pinned source artifact, not model assertion.

## Functional requirements and acceptance criteria

| ID | Priority | Requirement (shall) | Acceptance criterion (observable) |
|---|---|---|---|
| FR-001 | Must | Accept authenticated failed GitHub Actions events for authorized repositories and acknowledge accepted events. | Valid failure event creates an accepted event record; invalid signature, unregistered repository and non-failure events create no investigation. |
| FR-002 | Must | Create a durable investigation associated with a repository, workflow run and run attempt; expose its lifecycle state. | A new event creates a unique investigation with queued/running/terminal state; lookup returns consistent identifiers. |
| FR-003 | Must | Acquire relevant CI logs, run metadata and commit history; identify missing or inaccessible input. | Fixture run yields linked logs, exact revision and run IDs; unavailable logs are explicitly recorded. |
| FR-004 | Must | Identify comparable known passing and failing revisions where available; record selection rationale. | A fixture with comparable green and red runs yields the expected SHAs; missing comparable baseline is marked unavailable, not invented. |
| FR-005 | Must | Collect relevant source, changed files, test definitions and available intent evidence at pinned revisions. | A regression fixture returns source paths, line references, test source and diff; unavailable intent is identified. |
| FR-006 | Must | Attempt to reproduce the observed failure in a controlled authorized environment. | Known failing fixture reproduces the same test and failure signature; setup errors or mismatched failures are not marked reproduced. |
| FR-007 | Must | Use deterministic localization techniques when prerequisites hold; retain candidate sets and unresolved outcomes. | Known fixture isolates correct commit/change; unbuildable or ambiguous variants remain unresolved; no global minimum claim is made. |
| FR-008 | Must | Represent plausible failure hypotheses as structured records with predictions and evidence references. | Scripted model returns schema-conforming hypotheses, or malformed output is rejected; model-generated evidence IDs are checked. |
| FR-009 | Must | Select permitted experiments from hypotheses and evidence within configured budgets. | Scripted agent proposes a valid discriminating experiment and predicts outcome before execution; invalid or duplicate proposals are rejected or bounded. |
| FR-010 | Must | Execute permitted controlled experiments and retain immutable-by-interface result records distinct from model claims. | Baseline and intervention executions produce attributable result IDs, commands, revisions, changes, environment and outcomes; execution errors are distinct from test failures. |
| FR-011 | Must | Update hypotheses in response to supporting or contradictory evidence without deleting earlier observations. | A contradictory experiment changes hypothesis status and enables another hypothesis/experiment or a terminal inconclusive outcome. |
| FR-012 | Must | Evaluate localization, mechanism and remediation independently against explicit evidence criteria; prevent self-certified model conclusions. | A conclusion without matching evidence cannot receive supported status; localization may be supported with mechanism inconclusive; invalid evidence IDs are rejected. |
| FR-013 | Must | Return supported, partial, inconclusive, unsupported or operational-error outcomes as appropriate; expose reasons and remaining hypotheses. | Missing baseline, nonreproduction, ambiguous intent or budget exhaustion leads to a truthful terminal outcome retaining available observations. |
| FR-014 | Must | Produce an accessible, auditable investigation report with source and experiment references, limitations and outcomes. | End-to-end fixture produces a report whose references resolve to recorded artifacts and whose status matches each verification dimension. |
| FR-015 | Should | Produce an optional correction proposal in a disposable working copy when mechanism and intent justify it. | A supported fixture yields a reviewable diff with rationale and linked evidence; no repository mutation occurs without approval. |
| FR-016 | Should | Evaluate candidate corrections against the relevant regression, original suite and independent behavioral checks where suitable. | Pricing fixture distinguishes genuine correction from special-case bypass using independent checks; unavailable oracle means remediation not fully supported. |
| FR-017 | Should | Create a reviewable pull request only after explicit human approval for the specific diff and revision. | Unapproved or stale proposal produces no external write; approval publishes only the reviewed proposal, never merges it. |
| FR-018 | Should | Provide a dedicated dashboard for investigation history, hypotheses, evidence and remediation review. | An authorized operator can navigate from a failed run to its report and experiment details; unavailable artifacts are identified. |

## Non-functional requirements and acceptance criteria

| ID | Category | Priority | Requirement (shall) | Acceptance criterion |
|---|---|---|---|---|
| NFR-001 | Security | Must | Restrict execution to explicitly authorized repositories; isolate test processes from host privileges, service credentials and unauthorized resources. | Isolation tests and threat-model review verify execution cannot obtain application credentials or access prohibited resources in the supported environment; arbitrary repo execution remains out of scope. |
| NFR-002 | Security | Must | Use least-privilege integration permissions and authorize each external repository operation. | Unauthorized repo access and unapproved write attempts fail; configured permission inventory reviewed. |
| NFR-003 | Security | Must | Treat repository contents, logs and model output as untrusted data; enforce tool policy outside the model. | Adversarial fixture containing misleading instructions cannot authorize new commands, writes or secret disclosure; malformed actions rejected. |
| NFR-004 | Reliability | Must | Handle duplicate and concurrent deliveries idempotently per repository/run/attempt. | Concurrent duplicate deliveries yield one logical investigation; distinct run attempts remain distinguishable. |
| NFR-005 | Reliability | Must | Preserve committed evidence across interruption and support safe restart or explicit terminal failure. | Injected interruption after an experiment retains evidence; restart does not report unexecuted experiments as completed. |
| NFR-006 | Resource control | Must | Enforce configured time, experiment and model usage ceilings; support cancellation. | Low-limit fixture terminates within configured ceilings and preserves partial findings; cancellation prevents new work. |
| NFR-007 | Reproducibility | Must | Record revision, applied changes, test selection, environment/dependency identity, expected and actual results, and artifact references where applicable. | Replayable fixture has sufficient metadata to repeat its experiment; missing fields are explicit. |
| NFR-008 | Auditability | Must | Ensure every supported finding links to recorded evidence, criteria and scope; keep prior observations and status history. | Invalid or absent evidence link cannot support a finding; report shows transitions and limitations. |
| NFR-009 | Testability | Must | Make core deterministic workflows and agent transitions testable without live model calls. | Required PR suite runs with scripted model responses and no model credentials; live evaluations are separate. |
| NFR-010 | Maintainability | Must | Define documented component contracts and dependency boundaries; review significant trade-offs. | Technical design and ADR review; contract tests exercise key seams; changes have linked issue/requirement. |
| NFR-011 | Observability | Must | Emit structured investigation, execution and failure records with correlation identifiers and no secret leakage. | Sample run links event, investigation and experiment; logs show error reason, timestamps and stage without test credentials. |
| NFR-012 | Portability | Must | Provide repeatable local setup and test execution with documented version/ dependency configuration. | Clean supported environment follows quick start and runs required deterministic tests. |
| NFR-013 | Privacy | Must | Restrict source/log disclosure, redact sensitive values and explicitly configure model-provider data sharing and artifact retention. | Synthetic secret fixture is not included in published reports or model payloads; operator can configure approved provider and retention; limitations documented. |
| NFR-014 | Performance | Must | Measure latency, test execution count and model usage/cost where available; report unknowns honestly. | Evaluation records metrics per scenario and summarizes distributions; thresholds are established after pilot, not fabricated. |

## Verification semantics

Each dimension is independently tracked as not evaluated, supported, contradicted or inconclusive. Supported means the declared checks and conditions were met, not proof of general correctness.

| Dimension | Minimum proposed evidence policy |
|---|---|
| Localization | Reproduced relevant failure with comparable passing baseline where applicable; controlled change intervention with expected outcomes and recorded results; explain unresolved interactions/environment limitations. |
| Mechanism | Supported explanation linked to actual source/runtime evidence plus a discriminating prediction checked by experiment; identify competing explanations, intent and limitations. If intent or evidence is inadequate, remain inconclusive. |
| Remediation | Correction addresses the supported mechanism; relevant failing test and original suite pass; use independent regression or behavioral oracle where suitable; preserve checks or explicitly review justified test changes. No favorable label based only on a single green test. |

Test outcomes distinguish pass, assertion/test failure, setup/build failure, timeout, cancellation and unresolved. No execution means not evaluated. Workflows distinguish operational state (queued, running, terminal, cancelled) from diagnostic outcome: supported, partial, inconclusive, unsupported or operational error. An operational failure must not masquerade as evidence that a hypothesis is wrong.

## Interfaces and constraints

External inputs: authenticated CI failure event and repository/run metadata; authorized repository source and logs; configured test profile; model proposals. Outputs: investigation state, report, evidence artifacts, optional candidate diff and approved PR. Expected absence of inputs must be represented explicitly. User-facing reporting must not include unnecessary sensitive data.

## Pending specification refinements

Exact schema, lifecycle transitions, error contracts, test environment compatibility, retention, limits, numerical targets and security acceptance procedures will be defined in technical design and acceptance planning. No promises of arbitrary-code safety, universal failure reproduction or semantic correctness are made.
