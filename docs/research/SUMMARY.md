# RootCause — Research Findings and Design Implications

**Status:** Exploratory research complete; proposed design direction, pending implementation and evaluation.

## 1. Executive summary

RootCause is a proposed autonomous CI failure investigation platform focused on reproducible evidence rather than speculative fixes. The research suggests that conventional debugging tools should perform as much reliable mechanical work as possible, while an AI agent concentrates on semantic reasoning, hypothesis generation, experiment design and explanation.

The central engineering question is whether bounded agentic reasoning combined with deterministic debugging improves root cause identification, verification and efficiency compared with simpler alternatives. This remains a hypothesis, not an established result.

## 2. Key research findings

| Finding | Design implication |
| --- | --- |
| Excessive agent autonomy introduces opportunities for inconsistent behavior. | Prefer a controlled investigation lifecycle with narrowly scoped agent responsibilities. |
| Context quality matters as much as agent sophistication. | Collect relevant CI logs, diffs, test source and behavioral intent before requesting model reasoning. |
| Regression localization is not equivalent to root cause explanation. | Separate identification of a failure-inducing change from explanation of its mechanism. |
| Passing tests do not necessarily establish a correct fix. | Use independent regression, differential and property-based checks where appropriate. |
| Controlled interventions provide stronger evidence than correlation alone. | Record experiments, expected outcomes, actual results and environmental assumptions. |
| Some investigations cannot establish a defensible conclusion. | Support inconclusive and partially validated findings as first-class outcomes. |

## 3. Exploratory Python experiment

The supplied research report describes a disposable six-commit Python cart/pricing repository with five pytest tests. A cleanup commit changed discount arithmetic from integer calculation to float-then-truncate, reformatted a helper and reordered an import.

### Reported observations

- The first commit passed and HEAD failed.
- `git bisect run pytest` identified the cleanup commit without an LLM.
- File-level delta debugging isolated `shop/pricing.py` in three experiments.
- The failing test expected 1700 cents but received 1699 cents for a 1999-cent item with a 15% discount.
- The stack trace pointed to the assertion; a comment in the test supplied the only explicit statement of rounding intent.

The original calculation subtracts a rounded-down discount: `1999 - (1999 * 15 // 100) = 1700`. The replacement truncates the final discounted price: `int(1999 * 0.85) = 1699`. Even with exact arithmetic, truncating 1699.15 yields 1699; the primary defect is changed rounding semantics. Floating-point imprecision introduces additional discrepancies, as reported by the broader input sweep.

### Remediation integrity experiment

The report compares three implementations against the last green version over 250,000 input combinations.

| Implementation | Cases differing from baseline |
| --- | ---: |
| Regressed implementation | 238,651 (95.5%) |
| Special-case patch for the failing input | 238,650 (95.5%) |
| Restored integer arithmetic | 0 (0%) |

The special-case patch made the failing test pass while correcting only one behavioral difference. The report also identifies discrepancies in 401 of 11,750 whole-cent cases, challenging the initial assumption that those cases were unaffected.

**Implication:** a green test is evidence, not proof of a correct remediation. Preserve this scenario as a reproducible benchmark, including the misleading patch as a negative control.

## 4. Refinements to the research conclusions

| Initial conclusion | Refined engineering position |
| --- | --- |
| Delta debugging assumes monotonic failures. | Monotonicity simplifies search, but delta debugging can operate on non-monotonic outcomes. A 1-minimal result is not necessarily globally smallest or unique. Treat unbuildable variants as unresolved, not passing. |
| A minimal set containing several changes proves their interaction. | It establishes minimality under the tested removal procedure and conditions; further experiments are needed to explain interactions or rule out alternative sets. |
| Revert/reintroduce experiments prove the root cause. | They support causal localization under controlled conditions, but do not necessarily establish the underlying mechanism or generalize to other environments. |
| A deterministic verifier decides whether the root cause is correct. | It checks explicit evidence requirements and experimental outcomes. It cannot universally guarantee semantic correctness or adequacy of the requirements themselves. |
| Fixes must never modify tests. | Preserve existing behavioral checks and prevent test weakening. Permit new regression tests and explicitly justified changes to incorrect expectations, subject to review. |
| Fixes must match the last green implementation. | Differential testing is useful when prior behavior is an appropriate reference. Intentional behavior changes require explicit specifications or alternative oracles. |
| Test-derived literals or branches must always be forbidden. | Treat suspicious special-casing as a signal for review and independent tests, not a universal rejection rule. Legitimate domain constants can appear in both code and tests. |
| AST extraction provides call relationships. | ASTs expose syntax and some statically inferable relationships; dynamic dispatch and imports may require runtime evidence. |
| Coverage can eliminate irrelevant changes. | Coverage can prioritize candidates but should not categorically exclude changes affecting setup, configuration or indirect behavior. The experiment did not measure coverage. |

## 5. Proposed separation of responsibilities

| Deterministic software | Agentic reasoning |
| --- | --- |
| Retrieve CI logs and commit history | Interpret ambiguous failure context |
| Reproduce failures and run tests | Generate competing hypotheses |
| Extract source symbols, diffs and test information | Propose targeted experiments and predictions |
| Perform bisect and change-localization experiments | Adapt hypotheses to contradictory evidence |
| Enforce execution permissions and budgets | Explain mechanisms using recorded evidence |
| Record artifacts and evaluate explicit checks | Propose remediation for human review |

The application owns workflow state, tool permissions, experiment execution and verification status. The agent proposes actions through structured interfaces; it cannot fabricate execution results or independently promote its own conclusions to validated status.

## 6. Proposed investigation lifecycle

```mermaid
flowchart TD
    A[CI failure] --> B[Collect context and reproduce]
    B --> C[Localize regression]
    C --> D[Generate hypotheses and predictions]
    D --> E[Execute controlled experiment]
    E --> F[Evaluate recorded evidence]
    F -->|More evidence needed and budget remains| D
    F -->|Evidence requirements met| G[Report supported findings]
    F -->|Insufficient evidence or budget exhausted| H[Report inconclusive or partial findings]
    G --> I[Optional remediation proposal and validation]
```

Logical components: context engine, localization engine, investigation agent, verification engine and reporting engine. These are module boundaries, not a requirement for separate services. Localization and context collection may be revisited during an investigation.

## 7. Three independent verification dimensions

| Dimension | Question | Example evidence |
| --- | --- | --- |
| Localization | Which change contributed to the failure? | Passing/failing revisions, bisect results, controlled reversions |
| Mechanism | Why does that change produce the failure? | Source references, runtime observations, tested predictions |
| Remediation | Does the correction address the identified defect? | Independent regression tests, differential/property tests, existing suite results |

Track each dimension separately as supported, inconclusive, contradicted or not evaluated. A localized failure need not have a verified mechanism or remediation. Evidence records should include commit identifiers, applied changes, environment, test selection, expected and actual outcomes, and artifact references.

## 8. Initial scope recommendations

- Start with Python, pytest, GitHub Actions and reproducible regressions in controlled repositories.
- Begin with stack traces, test source, Git diffs, symbol extraction and simple code retrieval. Defer sophisticated dependency graphs until evidence demonstrates their value.
- Use bounded agentic reasoning and explicit investigation budgets; defer multi-agent orchestration.
- Treat flaky, ambiguous and unsupported failures as possible inconclusive outcomes rather than forcing a diagnosis.
- Require human approval for proposed repository changes; isolate execution and keep credentials outside test environments.
- Keep the orchestration framework, storage and deployment choices open until technical design.

## 9. Evaluation plan and limitations

Compare the hybrid system with a logs-only LLM, context-enriched LLM, general tool-calling agent and deterministic localization baseline. Control model versions, available tools, scenario sets and resource budgets where possible. Measure localization and mechanism accuracy separately, false verification rate, abstention quality, patch correctness, experiment count, latency and cost. Use held-out scenarios and repeated runs for model-dependent comparisons.

The reported experiment is a single toy repository with one regression, six commits, no real CI, no interacting changes, no flakiness, no coverage measurement and no model execution. Its results were reported in an AI-assisted research document and have not been independently reproduced for this summary. It does not establish that the proposed hybrid architecture outperforms alternatives. Add interacting changes, ambiguous intent, flaky tests and misleading patches to future benchmarks.

## 10. Research references

- User-supplied *RootCause: Research Plan, Revised*, pp. 1–4 (primary source for the experiment and reported results).
- [Trunk — Don't Build Agents, Build Context Enrichment](https://trunk.io/blog/don-t-build-agents-build-context-enrichment): motivation for selective autonomy and context enrichment.
- Fariha, Nath and Meliou — *Causality-Guided Adaptive Interventional Debugging* (SIGMOD 2020): motivation for controlled interventions and causal debugging.
- [Delta Debugging — The Debugging Book](https://www.debuggingbook.org/html/DeltaDebugger.html) and [Git bisect documentation](https://git-scm.com/docs/git-bisect): deterministic localization techniques.
- [Anthropic — Building Effective Agents](https://www.anthropic.com/research/building-effective-agents): workflows versus agents and justified complexity.

These external references are retained from the earlier research plan; they were not independently re-reviewed for this summary.

## 11. Next step

Close exploratory research and move into the product requirements document, MVP specification and technical design. Record significant decisions in ADRs, preserve the experiment and its raw artifacts, and establish GitHub issues, pull requests, automated quality gates and testing infrastructure before substantial implementation. Treat remaining uncertainties as explicit engineering questions and evaluation scenarios rather than extending preliminary research indefinitely.
