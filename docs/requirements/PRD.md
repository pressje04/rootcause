# RootCause — Product Requirements Document

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner (Jackson Press) | **Status:** Draft for baseline review (product scope agreed)

**Revision history:** 0.1.0 — Initial requirements package following scope agreement.

## Purpose and inputs

RootCause is a CI-native evidence-driven software failure investigator. Its purpose is to reduce manual regression diagnosis effort while making conclusions reproducible and inspectable. The product hypothesis is that selective AI reasoning combined with deterministic debugging can improve reliability or efficiency relative to simpler methods; this is not yet demonstrated.

Input: [research findings](../research/research-findings.md) (planned repository path). The reported pricing experiment demonstrated localization and the weakness of a special-case patch that passes one test. It was not an independent benchmark or real CI deployment.

## Stakeholders and jobs to be done

- Primary: software engineer resolving a failed CI run; needs a credible explanation, relevant evidence and actionable next steps.
- Primary: test automation engineer; needs reproducibility and independent checks against misleading fixes.
- Secondary: DevOps engineer and engineering lead; need integration, operational visibility and limits.
- Owner/operator: explicitly authorizes repositories, execution policies and any proposed external writes.

## Agreed scope decisions

| Decision | Accepted direction |
|---|---|
| Product identity | Failure investigation and causal verification |
| Failure coverage | Deterministic Python/pytest regressions |
| Experience | Dedicated dashboard plus GitHub integration |
| Remediation | Validated fix proposals, optional explicitly approved pull requests |
| Deployment | Self-hosted single-user application |
| Repository execution | Trusted repositories explicitly authorized by the operator |
| First release | Working end-to-end investigation with reproducible evidence |

## User journey

1. Operator configures a supported repository and execution profile.
2. A GitHub Actions workflow fails on a pinned revision.
3. RootCause accepts the event, creates an investigation and retrieves run/test evidence.
4. It attempts reproduction, then narrows failure-inducing changes using deterministic techniques.
5. A bounded agent interprets behavior, proposes hypotheses and selects useful experiments.
6. Controlled executions return recorded facts; verification policy evaluates the evidence.
7. Developer receives the report, including independently assessed localization, mechanism and remediation status, and any limitations.
8. If supported and enabled, a correction is proposed, independently evaluated and optionally published as an approved PR. No automatic merge.

## Release scope

- First release (Must): authenticated event ingestion, persisted state, context, reproduction, localization, bounded hypothesis/experiment loop, evidence checks, inconclusive outcomes and accessible report. A minimal accessible report may be API/HTML; the dashboard is part of the planned product experience but need not block the first vertical release.
- Follow-on (Should): dashboard, proposed correction, independent remediation validation and approval-gated GitHub PRs. These remain committed direction, but require a separate release gate.
- Excluded: arbitrary third-party code execution, multi-tenancy, multi-language support, flaky-test diagnosis guarantees, production incident response, universal CI abstraction, automatic merging/deployment, general IDE/chat assistant.

## Success measures

Measure localization and mechanism accuracy separately, false verification rate, reproduction and abstention rate, investigation time, experiment count, model usage and cost. Compare with deterministic and model-based baselines using fixed scenarios, comparable budgets and held-out examples. Capture manual effort as an exploratory metric where measurable. Publish limitations and negative results. Numerical comparative targets are TBD after baseline pilot; quality and security gates are mandatory regardless.

## Product principles

Use AI when semantic judgment adds value; conventional software owns facts, execution and verification policy. Distinguish a supported change from a supported mechanism and a supported fix. Permit partial or inconclusive outcomes. Treat prior passing behavior as a conditional oracle, not universal truth. Use source references and recorded experiment artifacts, not model confidence.

## Dependencies and constraints

GitHub Actions access; Git history and compatible test environment; authorized repository/setup profile; approved model provider for model-assisted investigations; controlled fixture repositories. No proprietary employer source or logs. Model outages and missing evidence must produce truthful outcomes.

## Pending design decisions

Model/orchestration framework, storage, queue/storage interfaces, execution boundary, authentication mechanism, dashboard implementation, exact environment reconstruction strategy and deployment packaging. These belong in technical design/ADRs. Thresholds, retention defaults and supported Python versions require explicit decisions before user-facing release.

## Change control

Owner reviews baseline and approves changes through a linked GitHub issue and PR. Changes to scope or semantics update SRS, traceability, risk and release criteria together. Do not silently renumber requirement IDs. See [SRS](SRS.md), [traceability](traceability-matrix.md), [risks](risk-register.md), [release gates](release-criteria.md).
