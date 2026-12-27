# M0 Sprint Retrospective — Engineering Foundation

| Field | Record |
|---|---|
| Project | RootCause |
| Milestone | M0 — Engineering Foundation (closed) |
| Prepared | 2026-12-27 (retrospective reconstruction) |
| Working model | Solo maintainer, AI-assisted implementation |

> This retrospective was reconstructed after M0 closed. It reflects the maintainer's comments, the development conversation and retained repository/verification evidence. It is not a record of a contemporaneous meeting or independent participant feedback. See the [M0 review](review.md) for delivery evidence.

## Reflection

The sprint established a useful foundation for disciplined, incremental development. The main process improvement identified by the maintainer was that milestone ceremonies were discussed but their outcomes were not recorded formally at closure. The appropriate response is to capture useful outcomes and introduce a lightweight, repeatable closure practice rather than simulate meetings or add administrative overhead to a solo project.

## Continue — what worked well

| Practice | Why retain it |
|---|---|
| Explicit issue scope and independently observable acceptance criteria | Creates concrete boundaries for AI-assisted work and clear conditions for PR review. |
| Plan-first coding-agent workflow | Allows the maintainer to refine technical choices and authorize scope before implementation. |
| Small feature branches and focused PRs | Reduces review complexity and enables traceability between an issue and an integrated change. The maintainer confirmed squash merging and issue closure. |
| Human source review and independent local checks | Prevents agent completion reports from becoming the sole basis for claiming correctness. |
| Deterministic automated quality checks | Provides rapid, repeatable feedback without requiring application credentials or live model requests. |
| Red–Green–Refactor for behavioral changes | Tests should expose incorrect behavior and preserve intent rather than be weakened to make CI green. Documentation-only changes use proportionate review and verification. |
| Demonstration of negative-path enforcement | The temporary failing PR helped verify that the required CI check actually blocked merging, rather than merely showing a green status badge. |
| Controlled dependency and security decisions | Keep tools scoped, dependencies intentional, and privileged or irreversible actions subject to maintainer authorization. |

The negative-control experiment and local/hosted test results above are observed engineering evidence. The judgment that these practices are valuable is a retrospective assessment, not a measured productivity or reliability comparison.

## Start — improvements for M1

- Record a concise milestone review and retrospective before beginning the next milestone.
- Include architecture and workflow diagrams that reflect actual implementation, clearly distinguishing implemented components from proposed components.
- Conduct a short source-code walkthrough and acceptance-criteria review for each completed issue, not merely a review of the coding agent's summary.
- Capture relevant verification commands, observed results and linked PR/CI evidence while the work is fresh.
- Link meaningful changes to applicable requirement and verification IDs without marking a complete product requirement verified on partial evidence.
- Use measured evidence to justify new infrastructure, frameworks or quality tooling instead of introducing them for appearance.

## Stop — practices to improve or avoid

- Relying only on conversation history to preserve milestone-level decisions and outcomes.
- Leaving ceremony documentation until after starting the next milestone.
- Treating test counts, green status indicators or a coding-agent completion report as substitutes for behavioral verification.
- Creating process artifacts solely to make a solo project resemble a larger organization. Use GitHub issues, PRs and the board as the primary work record rather than duplicating them in artificial standup notes.

These are improvement commitments and guardrails; they do not imply that every listed undesirable practice occurred during M0.

## M1 improvement actions

The following actions are proposed based on the retrospective. The maintainer owns or reviews them as part of the normal project workflow. Dates and success criteria describe checkpoints, not fabricated deadlines or completed work.

| Action | Owner | Checkpoint / observable success criterion |
|---|---|---|
| Backfill M0 ceremony records | Maintainer | Both M0 documents are reviewed and integrated in a focused documentation PR. |
| Record the M1 review | Maintainer | At M1 closure, document milestone scope, implemented capabilities, acceptance evidence, limitations and outcome. Link actual issues, PRs and CI runs where available. |
| Record the M1 retrospective | Maintainer | Before M2 begins, review what worked, what did not, and the disposition of these improvement actions. Carry forward only actionable unresolved items. |
| Maintain accurate architecture visuals | Maintainer | M1 review includes the actual system/component diagram, investigation state machine and, where useful, an interaction sequence. Proposed integrations are clearly labeled as future work. |
| Perform per-issue mini reviews | Maintainer | Inspect relevant source and tests, compare acceptance criteria with evidence, and capture limitations in the PR before merge. |
| Preserve meaningful verification evidence | Maintainer | Record applicable commands, results and CI references in PRs; distinguish executed checks, reported evidence, and checks not run. |
| Keep process proportionate | Maintainer | At M1 retrospective, assess whether documentation helped traceability and technical understanding; avoid new process tooling unless it addresses a demonstrated need. |

At M0 closure, these actions had not been formally tracked in a retrospective. They are being recorded now for review during M1 and are not claimed as already completed.

## Lightweight ceremony cadence going forward

| Ceremony | Artifact / location |
|---|---|
| Sprint planning | GitHub milestone and prioritized issue backlog; issue-level acceptance criteria. |
| Ongoing progress and blockers | Existing project board, issue updates and PR records; no simulated daily meetings. |
| Issue mini review | Human source/test walkthrough, acceptance evidence and PR description. |
| Sprint review | `docs/milestones/<milestone>/review.md` — delivery, demonstration, architecture, verification and limitations. |
| Sprint retrospective | `docs/milestones/<milestone>/retrospective.md` — Start/Stop/Continue and actionable improvements. |

## Closing assessment

M0's engineering foundation was successfully delivered. The most valuable process adjustment is to make milestone closure evidence and continuous improvement explicit without slowing development. The next retrospective should assess the actual effectiveness of these changes rather than assume that producing documentation alone improves the project.
