# M1 — Investigation Core: Sprint Retrospective

| Field | Record |
|---|---|
| Date | 2026-12-29 |
| Milestone | M1 — Investigation Core |
| Implementation baseline | `99a9620` |
| Participants / working model | Solo maintainer, AI-assisted implementation and review |

This records the retrospective conducted during the project conversation, not a separate team meeting or an independent participant survey. See the [sprint review](review.md) for delivery and verification evidence. Formal milestone closure follows documentation integration and GitHub tracking reconciliation.

## Evaluate M0 improvement commitments

The seven actions below correspond to the [M0 retrospective](../M0/retrospective.md). Evaluate actual outcomes rather than assuming that recording commitments improved the work.

| M0 action | Assessment | Evidence and disposition |
|---|---|---|
| Backfill M0 ceremony records | Met | M0 review and retrospective integrated via [PR #30](https://github.com/pressje04/rootcause/pull/30). |
| Record the M1 review | In progress at closure review | Delivery, architecture, demonstrations, limitations and local checks recorded before M2. Publication and final hosted CI confirmation pending. Complete in closure PR. |
| Record the M1 retrospective | In progress at closure review | Previous actions reviewed here before M2; publication pending in closure PR. |
| Maintain accurate architecture visuals | Met in prepared review | Component, lifecycle and sequence diagrams reflect implemented synthetic architecture; future adapters and security boundaries identified separately. Diagrams still subject to maintainer review in PR. |
| Perform per-issue mini reviews | Partially met | Source and test walkthroughs were used across M1. Corrected #24–25 source was inspected; review of corrected #21–23 relied in part on remediation reports rather than an independent corrected-source walkthrough. Carry forward explicit re-review. |
| Preserve meaningful verification evidence | Partially met | Local commands, negative cases, reported TDD and PR references preserved; integrated baseline passed 1,096 tests and CLI checks. Not every hosted run link is recorded; final hosted CI pending confirmation. |
| Keep process proportionate | Met in observed workflow | Eight focused implementation issues, no new review infrastructure or artificial daily meeting records. Review findings drove targeted tests and scope decisions; retain lightweight process. |

The process is more explicit than during M0, especially for source review and milestone documentation. This is a qualitative assessment of the work record, not a causal productivity or defect-rate comparison.

## Review findings and lessons

During maintainer review, several suspected defects were tested rather than accepted on authority. The coding-agent remediation reports and review discussion support the following counts.

| Issue | Confirmed defects | Added review regression tests | Main lessons |
|---|---:|---:|---|
| [#21](https://github.com/pressje04/rootcause/issues/21) | 2 | 13 | Reconstruction and admission integrity must hold outside happy-path method calls. |
| [#22](https://github.com/pressje04/rootcause/issues/22) | 2 | 16 | Preserve unresolved counterevidence and validate reconstructed supported assessments. |
| [#23](https://github.com/pressje04/rootcause/issues/23) | 2 | 18 | Check coherent terminal snapshots and adapter composition. |
| [#24](https://github.com/pressje04/rootcause/issues/24) | 3 | 25 | Unexpected exceptions, termination precedence and event attribution need explicit coverage. |
| [#25](https://github.com/pressje04/rootcause/issues/25) | 3 | 7 | Process-wide side effects, unused scripts and mutable presentation aliasing can undermine boundaries. |
| **Total** | **12** | **79** | |

The figures count the confirmed defects and regression cases from these review passes, not every implementation defect or every test added during the sprint. A regression case is not equivalent to a distinct defect. Additional findings included one maintainability concern (#21), one refuted suspected defect (#22), and an integration testability concern resolved through design (#23). Preventive planning refinements are not counted as defects.

Examples demonstrate why green tests are necessary but insufficient: #22's original 776 tests passed while review exposed two defects, and a separate suspected defect was refuted by targeted tests. The final 792 tests included 16 review regressions. Across M1, review added concrete negative-path coverage, but we cannot conclude that all defects were found or quantify a reduction in escaped defects.

The repeated pattern was that invariants held for typical API use but needed additional attention under reconstruction, composition, temporal edge conditions and external/caller boundaries. We should move those checks earlier into planning and TDD instead of repeatedly discovering them only after an implementation report.

## Start / Stop / Continue

### Start

- Apply the five-category implementation integrity review from issue planning through merge.
- Specify adversarial construction, cross-component, exception and ownership cases before implementation where applicable.
- Record confirmed/refuted findings and re-review corrected source and tests before merging.
- Capture a small, reproducible milestone demonstration and actual quality evidence; reconcile GitHub tracking before closing the milestone.

### Stop

- Treating a passing suite or an agent report as sufficient independent evidence of acceptance.
- Leaving boundaries and negative-path analysis exclusively to post-implementation review.
- Allowing the board, issue state and milestone status to drift, or treating a lack of authenticated CLI access as remote verification.

### Continue

- Small issue-scoped PRs, read-only plans and maintainer authorization for material decisions.
- Red–Green–Refactor, deterministic tests, strict code quality and protected main.
- Separating model proposals from observations, verification from generation, and domain logic from integrations.
- Treating review findings as testable hypotheses and preferring targeted fixes over unrelated cleanup.
- Discussing code after each issue to improve the maintainer's ability to explain architecture and trade-offs.
- Recording honest limitations, avoiding speculative tooling and keeping sprint ceremonies lightweight.

## Permanent review standard

The proposed updates to [CONTRIBUTING.md](../../../CONTRIBUTING.md#implementation-integrity-review) and [AGENTS.md](../../../AGENTS.md#review-implementation-integrity) make the following review categories part of normal engineering work when merged.

| Category | Question |
|---|---|
| Component correctness | Does each contract enforce intended valid and invalid behavior? |
| Reconstruction integrity | Can direct construction, replacement or rehydration bypass an invariant? |
| Composition integrity | Can individually valid records become inconsistent when composed? |
| Temporal and failure-path correctness | Are ordering, cancellation, exceptions, termination and accounting correct under adverse conditions? |
| Boundary correctness | Are data ownership, external effects, permissions, cleanup and integration contracts respected? |

Review categories that do not apply receive a short reason. This is a risk-focused extension of the existing per-issue Definition of Done, not a replacement for required CI or a demand for more tests merely to increase counts.

## M2 improvement actions

| Action | Owner | Checkpoint | Observable success measure |
|---|---|---|---|
| Apply the five-category review in plans | Maintainer | Each behavior issue, before approval | Every applicable category addressed; non-applicable categories explained. |
| Move adversarial tests earlier | Maintainer | Each applicable implementation plan | Representative negative, reconstruction, ownership or failure cases specified before coding; executed or explicitly justified at review. |
| Independently re-review blocking fixes | Maintainer | Before merge | Each confirmed blocking finding has focused regression evidence and corrected source/test inspection recorded. Refuted findings include the reason and evidence. |
| Retain clean verification evidence | Maintainer | Before merge and sprint closure | PR records relevant actual local checks, required hosted status/run links when available, and any limitations; no claimed pass without observation. |
| Reconcile tracking and finish ceremonies | Maintainer | M2 closure, before M3 | Issues, PRs and board reconciled; review and retro committed; partial traceability updated; any carried work explicitly dispositioned. |
| Review external integration boundaries | Maintainer | Each repository intelligence adapter issue | Authorized read scope, pinned revision, missing/malformed input, cleanup and resource ownership covered in applicable contract/failure tests. No unnecessary credentials or writes. |

At the M2 retrospective, evaluate each action using issue plans, PR descriptions, code review evidence, executed tests and actual milestone records. Report met, partially met or not met with examples and carry forward only unresolved actions. Review defect patterns again without creating a defect-count target or using raw test counts as a productivity proxy.

## Closing assessment

M1 delivered a functioning, deterministic synthetic investigation engine and a meaningful basis for learning how to design reliable agentic systems. The biggest improvement opportunity is to anticipate integrity and boundary failures earlier, and independently inspect corrections before merge. Keep the review discipline, but resist adding frameworks, infrastructure or ceremony artifacts for their own sake.
