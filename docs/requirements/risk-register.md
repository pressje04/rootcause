# RootCause — Initial Risk Register

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner (Jackson Press) | **Status:** Draft for baseline review (product scope agreed)

**Revision history:** 0.1.0 — Initial requirements package following scope agreement.

Assessment is qualitative: likelihood (L/M/H) and impact (L/M/H/Critical). Owner is project owner until assigned. All risks below are open; controls are proposed, not established.

| ID | Risk | Likelihood | Impact | Mitigation / planned evidence | Linked requirements |
|---|---|---|---|---|---|
| R-001 | Unsupported model conclusion | H | H | Evidence IDs, independent verification statuses, negative scenarios | FR-008–014, NFR-008 |
| R-002 | Patch passes test by bypassing behavior | M | H | Independent behavioral checks, pricing bypass negative control, human review | FR-015–017 |
| R-003 | Repository execution compromises host or credentials | M | Critical | Restrict authorized repo scope, threat model, isolation and access-denial tests; block release if containment fails | NFR-001–003 |
| R-004 | Prompt injection or malformed model action | H | H | Constrained action schema, external policy checks, adversarial tests | NFR-003, FR-009 |
| R-005 | CI failure cannot be reproduced | H | H | Record environment mismatch and distinct terminal outcomes | FR-004, FR-006, FR-013 |
| R-006 | Static analysis misses dynamic relationships | M | M | Avoid completeness claims, runtime evidence and fallback retrieval | FR-005, FR-012 |
| R-007 | Runaway model/execution cost | M | M | Configured hard budgets, cancellation, metrics | NFR-006, NFR-014 |
| R-008 | Scope creep delays usable release | H | H | Must/Should separation, staged release gates and ADRs | PRD, release criteria |
| R-009 | Benchmark overfits simple synthetic regressions | H | H | Held-out, diverse scenarios; publish methodology and limitations | NFR-014 |
| R-010 | Simpler methods perform equally well | M | M | Compare baselines and ablations; prefer simplest supported architecture | NFR-014 |
| R-011 | Duplicate events or recursive triggers | M | H | Idempotency, filter own generated events, explicit run-attempt policy | FR-001–002, NFR-004 |
| R-012 | Private source/log data leaks to provider or report | M | H | Configure data scope and provider, redact and restrict artifacts | NFR-002, NFR-013 |
| R-013 | Prior behavior is not intended behavior | M | H | Record intent, use independent specifications, allow abstention | FR-012–016 |
| R-014 | Interrupted run loses or misattributes evidence | M | H | Durable checkpoints and fault-injection tests | NFR-005, NFR-007–008 |

## Review policy

Review at design approval, before execution integration and at each release. Record owner, status, residual likelihood/impact, updated evidence and decision in the issue/PR. Escalate critical execution/security risks; do not release if unresolved controls allow unsafe execution or unauthorized writes. For other accepted residual risks, record explicit rationale and scope limitations.
