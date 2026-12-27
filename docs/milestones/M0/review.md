# M0 Sprint Review — Engineering Foundation

| Field | Record |
|---|---|
| Project | RootCause |
| Milestone | M0 — Engineering Foundation |
| Milestone status | Closed; integration into `main` confirmed by the maintainer |
| Review prepared | 2026-12-27 (retrospective reconstruction) |
| Scope | Engineering foundation, not a product release |

> This review was reconstructed after M0 closed using the maintainer's development conversation, implementation reports, terminal output and GitHub screenshots. It is not a contemporaneous meeting record. M1 implementation results are intentionally excluded.

## Sprint objective

Establish a reproducible, maintainable and quality-controlled engineering foundation before implementing RootCause's investigation domain. The intended deliverable was a repository in which small, reviewable changes can be developed, tested, traced to requirements and integrated through controlled pull requests.

## Outcomes and delivery evidence

The maintainer reported that every M0 issue was moved to Done, the milestone was closed and `main` was synchronized. The available records support the following six work areas.

| Work area | Delivered outcome | Available evidence |
|---|---|---|
| Repository contribution standards | Contribution guide, shared coding-agent instructions and structured issue and PR templates. | [Issue #6](https://github.com/pressje04/rootcause/issues/6); maintainer confirmed squash merge and issue closure. |
| Python development environment | Installable `src/` package, Python 3.12, uv-managed dependencies and lockfile, setup documentation and ignore rules. | Implementation report and maintainer-confirmed merge. |
| Automated testing | Development-only pytest, centralized configuration, deterministic package smoke test and test conventions. | [PR #13](https://github.com/pressje04/rootcause/pull/13); local terminal output: one passing test. Implementation report also records an intentional assertion failure and clean reconstruction. |
| Static analysis and formatting | Ruff linting/formatting and strict Mypy checking of application source. | [PR #14](https://github.com/pressje04/rootcause/pull/14); local terminal output: successful lock, lint, format, type and test checks. |
| Continuous integration | GitHub Actions workflow for PRs targeting `main` and pushes to `main`, running locked quality checks. | [Workflow](../../../.github/workflows/ci.yml); hosted Quality checks job succeeded in 11 seconds in the supplied screenshot; maintainer confirmed successful post-merge CI. |
| Required CI enforcement | Existing main ruleset updated to require the Quality checks job; negative-control PR demonstrated a failing required check and disabled merge action. | [PR #17](https://github.com/pressje04/rootcause/pull/17) documents enforcement; supplied screenshot of temporary verification PR at commit `584c6f7`. |

The links above are identifiers retained in the conversation or implementation reports. The exact CI run URL and remaining PR/issue numbers were not retained in the available evidence; no identifiers have been inferred. See the [repository pull requests](https://github.com/pressje04/rootcause/pulls?q=is%3Apr) and [Actions history](https://github.com/pressje04/rootcause/actions) for the original records.

## Engineering and architectural decisions

| Decision | Rationale / trade-off |
|---|---|
| Python 3.12 with uv and a committed lockfile | Reproducible package and development environments without introducing unnecessary runtime dependencies. |
| `src/` layout and standard Python packaging | Exercise the installed package rather than relying on working-directory imports. |
| pytest as a development-only dependency | Provide a deterministic test harness before the first domain functionality; reserve live model evaluation for later work. |
| Ruff for linting/formatting; Mypy strict for `src/` | Fast local feedback and consistent typing/style. Initial lint policy was `E4`, `E7`, `E9`, `F`, `I`, `UP`, `B`; formatter target 88 characters. |
| Single hosted CI quality job | Keep PR verification easy to understand and maintain; defer additional jobs until product or security needs justify them. |
| Restricted CI permissions and pinned actions | Read-only contents permission, checkout credential persistence disabled, commit-pinned actions and a pinned uv version/checksum. These are safeguards, not a claim of complete supply-chain security. |
| Issue-scoped branches, PR review and squash merge | Preserve clear change history and traceability; maintainer self-review is acceptable for a solo project when honestly recorded. |
| Human-authorized AI-assisted development | Coding agents prepare plans and propose or implement bounded changes; the maintainer authorizes scope, reviews source/evidence and handles integration. Significant changes require explicit authorization. |

The authoritative project policies remain [CONTRIBUTING.md](../../../CONTRIBUTING.md), [AGENTS.md](../../../AGENTS.md) and the [release criteria](../../requirements/release-criteria.md). M0 did not implement the product's planned architecture or approve every proposed ADR merely by establishing the repository foundation.

## Engineering workflow established in M0

```mermaid
flowchart TD
    A[Issue and acceptance criteria] --> B[Feature branch]
    B --> C[Implementation plan]
    C --> D[Maintainer authorization]
    D --> E[Implementation and local verification]
    E --> F[Maintainer source and evidence review]
    F --> G[Pull request]
    G --> H{Required CI checks pass?}
    H -->|No| I[Correct defects]
    I --> E
    H -->|Yes| J[Squash and merge]
    J --> K[Close issue and update board]
    J --> L[Post-merge CI on main]
```

For behavioral work, the agreed implementation practice is Red–Green–Refactor. Documentation-only changes require relevant content and repository verification rather than artificial test failures. The diagram depicts the adopted development workflow, not a claim that every step is automatically enforced by GitHub or that an independent reviewer participated.

## Verification snapshot at M0 closure

| Check | Retained result |
|---|---|
| Local interpreter / dependency manager | Python 3.12.3; uv 0.13.17 |
| Lockfile | Valid; `uv lock --check` passed |
| Lint and formatting | Ruff 0.17.8; both checks passed |
| Type checking | Mypy 2.5.0; strict source check passed (one application source file at that point) |
| Deterministic tests | pytest 9.2.0; one package smoke test passed locally in approximately 0.01 seconds in the retained run |
| Hosted CI | Ubuntu 24.04; Quality checks job observed passing, 11 seconds in the screenshot |
| Negative-control enforcement | Required check failed and merge button was disabled on the temporary verification PR; not a production defect |

Local commands used for the foundation:

```sh
uv sync --locked
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest
```

The CI workflow ran checkout, uv setup, Python installation, locked installation, version reporting, lint, format, static typing and deterministic testing with a ten-minute job timeout. Timing observations above are individual runs, not a latency benchmark. No live model calls or application credentials were needed for these checks.

### Requirements and release-gate contribution

M0 provides foundational evidence toward NFR-012 / V-NFR-012 (repeatable setup and portability), and infrastructure for NFR-009 / V-NFR-009 (deterministic testability). See the [SRS](../../requirements/SRS.md), [traceability matrix](../../requirements/traceability-matrix.md) and [technical design](../../architecture/technical-design.md).

The work supports Gate B (design and engineering foundation). It does **not** establish full Gate B verification: product integration smoke checks and appropriate security/dependency/secret scanning were not demonstrated as completed M0 checks in the retained records. No requirement or release gate is marked fully verified by this review.

## Known limitations and deferred work

- The single smoke test demonstrated test infrastructure readiness, not product functionality or application-level test coverage.
- Strict typing initially exercised only a minimal application package. Its value grows with application code.
- Local evidence was macOS ARM64, with hosted CI on Ubuntu 24.04; broader supported-platform verification was not demonstrated.
- The negative-control PR demonstrated required-check enforcement in the observed configuration, not exhaustive testing of repository access controls or every possible bypass.
- Domain models, investigation execution, AI reasoning, evidence verification, execution isolation, persistence and integrations were not M0 deliverables.
- Broader security scanning, coverage measurement where justified and live agent evaluation remain separate future work.

## Milestone disposition

**M0 delivery: complete and closed, as reported by the maintainer.** The repository foundation is ready for incremental domain work, with the observed quality checks serving as the baseline for subsequent milestones. This is a milestone-level delivery record, not a production readiness claim or a new release-gate approval.

The companion [retrospective](retrospective.md) records improvements to carry into M1.
