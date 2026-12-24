# RootCause — Release Criteria

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner (Jackson Press) | **Status:** Draft for baseline review (product scope agreed)

**Revision history:** 0.1.0 — Initial requirements package following scope agreement.

## Gate A — Requirements baseline

- Owner confirms scope (agreed) and reviews this package.
- PRD, SRS, traceability and risk register agree on initial Must vs follow-on Should.
- Unresolved choices are recorded; requirements are verifiable, with stable IDs.
- Record baseline approval and subsequent changes in the actual repository; no fictional reviews.

## Gate B — Design and engineering foundation

- Design document, data/permission boundaries, threat model and significant ADRs reviewed.
- Repo has real issues, meaningful PRs, protected main/required checks where supported, reproducible local setup and clear contribution process.
- PR CI runs formatting/lint, type checks as selected, deterministic tests, integration smoke checks and appropriate secret/dependency/security scans. Live agent evaluations are separate and budgeted.
- Quality gates and test evidence are linked to requirements. No false badges, fabricated review or unexecuted benchmarks.

## Gate C — First end-to-end release (proposed v0.1.0)

- All Must requirements have actual verification evidence and no unresolved release-blocking defect.
- Demonstrate a real failed GitHub Actions run from an authorized fixture repository to a persisted report with reproducible artifacts; show authenticated event handling and duplicate delivery behavior.
- Exercise a supported reproducible regression and an inconclusive or unsupported case, plus an interrupted/budget-limited run.
- Demonstrate rejection of unsupported model findings and unauthorized actions; execution boundary and credential isolation reviewed and tested.
- Demonstrate separately recorded localization/mechanism/remediation statuses; unavailable evidence is visible.
- Versioned build/release with documented supported environment, setup, run, known limitations, troubleshooting and rollback/recovery as applicable.
- Publish initial evaluation scenarios/method, measured results and limitations. Comparative performance thresholds are TBD after pilot; no unmeasured superiority claim. A negative comparative result does not invalidate a correctly scoped research release, but must be disclosed.

## Gate D — Product experience and remediation release

- Verify Should FR-015–018 and applicable Must requirements again.
- Pricing benchmark includes the special-case bypass negative control; independent tests distinguish it from genuine restoration.
- Show reviewable diff and explicit approval bound to revision/change; reject stale/unapproved publication and never auto-merge.
- Dashboard provides real report and evidence access, not mock metrics.
- Update evaluation results, security review, release notes, traceability and operations guidance.

## Definition of done (per issue)

Acceptance criteria satisfied; relevant deterministic tests added/updated; required CI checks passed; evidence linked; docs/ADRs updated if necessary; scope/security impact reviewed; no secrets committed; linked issue and PR accurately reflect work. Owner self-review is acceptable for a solo project; do not invent second-party approval.

## Gate record template

Release/version: TBD  
Requirement coverage/evidence: TBD  
CI run / artifact links: TBD  
Open risks and accepted limitations: TBD  
Decision and rationale: TBD  
Owner/date: TBD

No gate beyond product scope agreement has yet been passed. No GitHub repository, pipelines or tests have been created by this requirements package.
