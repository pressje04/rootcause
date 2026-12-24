### Research Finding 001 — Selective Agent Autonomy

AI agents should not be responsible for tasks that can be accomplished reliably through deterministic software. Excessive delegation to an LLM introduces unnecessary uncertainty, computational cost, and opportunities for inconsistent behavior.

Instead, RootCause should leverage specialized software tools for repository analysis, context collection, test execution, regression localization, and evidence verification.

The agent should concentrate on tasks where semantic understanding and adaptive reasoning provide meaningful value, particularly hypothesis generation, experiment selection, interpretation of ambiguous evidence, and root cause explanation.

**Architectural implication:** Favor a deterministic investigation engine with bounded agentic reasoning over an unrestricted, agent-controlled debugging workflow.

**Validation requirement:** Evaluate whether this separation improves investigation accuracy, reproducibility, latency, and cost compared with fully agentic and purely deterministic alternatives.

