# Contributing to RootCause

Start with a GitHub issue. Describe the problem, scope, exclusions, observable acceptance criteria and how you will check them. For a bug, include reproduction steps, expected and actual behavior, revision and environment. Use sanitized evidence only. Coding agents must also follow [AGENTS.md](AGENTS.md).

## Trace the work

- For product changes, use existing [SRS](docs/requirements/SRS.md) IDs and matching verification IDs from the [traceability matrix](docs/requirements/traceability-matrix.md) in the issue, applicable test metadata and PR.
- For engineering work without a product mapping, cite the milestone and issue criteria. Never invent IDs or mappings.
- Link the PR with `Closes #123` when it completes the issue or `Refs #123` for partial work. Replace the example number with the actual issue.
- Keep the issue and applicable matrix entries current with PR, test paths, evidence and release information as available. Mark a requirement verified only when evidence demonstrates its criteria in the relevant scope. A merge alone proves nothing. Reopen regressions and preserve history.

## Branches and commits

Use a short-lived `<type>/<kebab-case-description>` branch, such as `chore/contribution-standards` or `fix/duplicate-delivery`. An issue number in the description is optional.

Use Conventional Commits with a concise imperative summary. Use the same types for branches and commits — `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, `build`, `perf`, `style` or `revert`. A commit scope is optional. For breaking changes, add `!` before the colon and explain the impact and migration in a `BREAKING CHANGE:` footer.

```text
docs: establish contribution standards
fix(ingestion): deduplicate repeated deliveries
```

## Red–Green–Refactor

For behavior changes, work in small cycles.

1. **Red** — Write a focused failing test. For a bug, reproduce the regression. Confirm the failure reflects the missing behavior and rule out setup errors.
2. **Green** — Make the smallest change that satisfies the test and intended behavior.
3. **Refactor** — Improve the design while keeping tests green. Rerun the focused tests and relevant broader suite.

Cover meaningful failure paths and negative cases. Preserve existing checks and explain any justified test changes against the intended behavior. Use an independent behavioral check where a special-case fix could pass a narrow test.

Keep PR tests deterministic with fixtures and scripted model responses. Run applicable unit, contract, integration and security checks as available. Keep live evaluations separate, explicitly authorized and budgeted. Never use live model credentials in ordinary PR tests.

For documentation or other changes where a failing behavioral test is inapplicable, explain why and record appropriate checks such as link review and form validation.

## Changes to the baseline

Follow [PRD change control](docs/requirements/PRD.md#change-control). Obtain human maintainer authorization before expanding scope, changing requirements or significant architecture, making dependency decisions, granting security exceptions or taking irreversible actions.

- Record requirements changes through a linked issue and PR with owner approval. For scope or semantics changes, update the PRD, SRS, traceability matrix, [risk register](docs/requirements/risk-register.md) and [release criteria](docs/requirements/release-criteria.md) together. Preserve stable IDs.
- For a significant design decision, follow the [ADR register](docs/adr/architecture-decisions.md#decision-change-record) and keep the [technical design](docs/architecture/technical-design.md) aligned. Record status, date, context, requirement and risk links, alternatives, decision, consequences, evidence and revisit conditions. Split out changed or independently reviewed decisions, retain superseded records and mark accepted only after owner review.
- Review affected trust boundaries against the [threat model](docs/architecture/threat-model.md). Update controls, risks and verification plans when affected. Escalate unresolved containment or unauthorized-write risks to the maintainer. These block release.

## Review and merge

The [per-issue Definition of Done](docs/requirements/release-criteria.md#definition-of-done-per-issue) is authoritative project-wide. Use the PR template to record how the change meets it.

All changes to `main` must go through a pull request. Before opening a PR, run the [local quality checks](README.md#continuous-integration).

The [GitHub Actions **Quality checks** job](.github/workflows/ci.yml) must pass before merging. It runs Ruff linting and formatting checks, strict Mypy checks on `src/`, and the deterministic pytest suite. If a required check fails, resolve the failure and wait for a passing result. Never bypass required checks.

Keep the diff focused. Walk through each issue criterion against actual evidence, inspect tests and security impact, check for secrets, and reconcile documentation and links. Record commands or review steps, results, limitations and skipped checks with reasons. Identify unavailable checks explicitly and never count them as passing.

The single maintainer may self-review. Record the actual review and resolve blocking findings before merge. Preserve any specific security review obligations. Prefer **squash merging** with a Conventional Commit summary and retain the issue reference in the PR.
