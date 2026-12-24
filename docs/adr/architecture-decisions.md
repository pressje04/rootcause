# RootCause — Architecture Decision Register

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner | **Status:** Proposed for review

These are concise initial ADR entries. Split into individual files when a decision changes or needs independent review, and retain superseded records. Context: [requirements](../requirements/SRS.md), [technical design](../architecture/technical-design.md). No implementation or validation is claimed.

| ID | Decision and context | Alternatives considered | Rationale and consequences | Revisit when |
|---|---|---|---|---|
| ADR-001 | Modular monolith with API and worker processes; separate restricted executor | Single process, microservices | Clear logical ownership, simpler deployment and tests; enforce module boundaries and tolerate worker failures | Independent scaling/release needs are measured |
| ADR-002 | Domain independent of infrastructure via ports/adapters | Direct SDK/ORM calls inside orchestration | Same core usable by CLI, API, benchmarks and scripted tests; interfaces add some mapping overhead | Interfaces are speculative or repeatedly leak adapter concepts |
| ADR-003 | Custom bounded state machine | LangGraph, unrestricted agent, multi-agent workflow | Explicit transitions, verification and budgets; own checkpoint/retry complexity | Measured orchestration complexity or durable execution needs justify a framework; evaluate migration cost |
| ADR-004 | PostgreSQL for durable state and initial job queue, separate artifact port | SQLite, Celery/Redis, object storage from day one | Atomic ingest/job creation, fewer dependencies; must implement/test leases, cleanup, recovery | Contention, throughput, storage needs or workflow reliability exceed measured capacity; consider broker/Redis or object store |
| ADR-005 | Separate control and execution trust domains; authorized profiles only | In-process execution, unrestricted containers, dedicated VM-only from start | Least privilege and controlled inputs; containment requires real review and tests, no arbitrary code promises | Required isolation, host constraints or scope expansion demands stronger boundary; block unsafe execution |
| ADR-006 | Git, AST, lexical search, stack traces and optional coverage | Full dependency graph, vector database | Start with measurable context enrichment, avoid premature indexing; incomplete static relationships | Held-out failures show retrieval misses or efficiency gaps |
| ADR-007 | One provider via typed reasoning port | Tight SDK coupling, multi-provider gateway from start | Testable, replayable proposals; provider schema and data-handling differences still require adaptation | Need multiple providers or abstraction reduces actual maintenance |
| ADR-008 | Independent localization/mechanism/remediation evidence dimensions | Binary success flag, model confidence as validation | Honest partial results; explicit criteria and semantic limitations; more complex status reporting | Evaluation reveals inadequate criteria or excessive unjustified abstention; version changes |
| ADR-009 | Deterministic PR tests and separate live agent evals | Live models on all PR tests, no agent eval | Fast repeatable software tests plus real empirical performance; additional evaluation workflow/fixtures | Budget, model variability and release risk justify changing run cadence |

## Decision change record

For each significant change, record ID, status (proposed/accepted/superseded), date, requirement/risk links, current context, alternatives, decision, consequences, verification evidence and revisit conditions. Mark accepted only after owner review; use issues/PRs to preserve actual decision history.
