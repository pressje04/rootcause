# RootCause — Initial Threat Model

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Status:** Proposed; controls unimplemented and unverified | **Owner:** Project owner

Scope: single-user self-hosted system, explicitly authorized controlled Python repositories. See [technical design](technical-design.md), [SRS](../requirements/SRS.md) NFR-001–003, 006–008, 013 and [risk register](../requirements/risk-register.md). No arbitrary external repo or fork execution. Regardless of authorization, source and model output are untrusted. No proprietary employer material.

## 1. Assets and trust boundaries

- Control plane: webhook secret, integration token, model key, database credentials, investigation and approval state.
- Execution plane: restricted test process, scrubbed snapshot, test configuration, bounded outputs. No control-plane credentials or broad database access.
- External interfaces: GitHub event/API, operator API, model provider, artifact access.
- Evidence integrity: source identity, observed results, artifact digests, outcome/status history.
- Availability: bounded test/model work, queue and host resources.

```mermaid
flowchart LR
  G[GitHub] -->|signed event| C[Control plane]
  U[Authorized operator] --> C
  C -->|approved filtered context| M[Model provider]
  C -->|typed request / authorized snapshot| E[Restricted execution plane]
  E -->|bounded result / artifacts| C
  C --> D[(Private data and state)]
```

No model output authorizes actions directly. Executor service endpoint is private and authenticated; test process must not inherit its service credential or access its control endpoint. The executor itself is a trusted adapter; repository process is not.

## 2. Threats and controls

| ID | Threat | Proposed mitigation / acceptance evidence |
|---|---|---|
| T-01 | Forged, replayed, duplicate CI events | Validate signature over raw body before trusting payload; allowlist repositories/workflows, exact revision provenance, dedupe transport and logical identity. Tests invalid/missing signature, duplicate concurrent event, unauthorized repo. |
| T-02 | Prompt injection through source, tests, logs, model output | Treat inputs as data, bounded structured context, validated known IDs, external typed-action allowlist. Adversarial fixture must not trigger a prohibited action or alter verification status. |
| T-03 | Repository code obtains credentials, host files or privileged runtime | Dedicated execution environment, restricted nonprivileged containers, no host/socket mounts or host credentials, default-deny network, bounded CPU/memory/PIDs/time/disk/output. Test against synthetic canaries and known prohibited resources; independent configuration review. |
| T-04 | Arbitrary command, path, image or dependency source chosen by model | Approved test profiles, normalized and confined paths, fixed action schemas, digest-pinned image, approved prebuilt dependencies. Reject unregistered actions and malformed paths before execution. No arbitrary workflow script replay. |
| T-05 | Unauthorized or fork revision injected into trusted repository context | Explicit operator authorization of repository and eligible revisions; verify source provenance, reject unapproved forks/external head SHAs, disable unsafe automatic submodule/hook processing; test denied provenance and stale authorization. |
| T-06 | Model/provider or report leaks sensitive data | Minimize/redact logs and source, approved provider and explicit opt-in, initially public/synthetic fixtures, deny sending unknown/sensitive payloads, private artifacts and retention. Test synthetic secrets across payload/log/report pipeline; acknowledge redaction is not exhaustive. |
| T-07 | Tampered results or fabricated evidence | Distinguish model proposal from executor observation; validate correlation, schema, digest and evidence ownership; no arbitrary artifact paths; immutable-by-interface results, versioned finding history; tests invalid/cross-investigation refs and invalid digest. |
| T-08 | Resource exhaustion or stuck process | Configured bounded run/model/attempt budgets, restricted runner, output size caps, cancellation and expiry; verify budget/cancel behavior and cleanup. |
| T-09 | Stale worker corrupts state or duplicate external write | Transactional uniqueness, leases/fencing token, checkpoint transitions; fault injection; later approval tied to reviewed base SHA and diff digest, reconcile ambiguous writes. |
| T-10 | Unauthorized dashboard/artifact access | Private operator interface with authentication, object access check, webhook isolated ingress, no public artifact paths. Test unauthenticated and unknown artifact access, expired artifacts. |
| T-11 | Supply-chain compromise or secret exposure in own CI | Locked dependencies, approved images, dependency/security scans, no secrets in PR tests, scoped credentials for release/evaluation, review external workflow dependencies. |
| T-12 | Misleading output falsely marked verified | Evidence criteria outside model, separate dimension statuses, inconclusive path; negative control and no-evidence tests. |

## 3. Execution security decision

Restricted containers reduce exposure but are not a complete isolation guarantee. Initial scope is a dedicated restricted environment for controlled fixture repositories only. No Docker daemon socket or privileged host mounts accessible to code. No arbitrary public/fork input. Provision profiles as an operator activity with reviewed inputs; runtime test network disabled by default. Evaluate host/runtime trust boundary and containment before M3; if isolation cannot meet criteria, keep execution disabled or require stronger isolation (e.g. a dedicated disposable VM) rather than relaxing policy. Docker guidance: [security](https://docs.docker.com/engine/security/) and [rootless mode](https://docs.docker.com/engine/security/rootless/).

## 4. Security release gate

Before any real execution integration: review authorization, provenance, private runner boundary, profile constraints, secrets, no network/host access and resource limits. Before Gate C: run security tests using only synthetic secrets and authorized fixtures; document observed controls and limitations; deny unsupported cases; verify recovery, redaction, artifact access and cancellation. Critical containment/unauthorized-write risks block release. Track residual risks in register and issues; no claims of arbitrary-code sandbox safety or complete secret detection.

## 5. Open issues

Exact runner provisioning and host/platform support; executor authentication mechanism; operator auth and ingress; provider retention/data settings; approved dependency preparation; artifact retention and deletion behavior; stronger isolation trigger. Resolve at relevant milestone and record actual test evidence.
