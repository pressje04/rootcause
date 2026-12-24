# RootCause — Requirements Traceability Matrix

**Version:** 0.1.0 | **Date:** 2026-12-23 | **Owner:** Project owner (Jackson Press) | **Status:** Draft for baseline review (product scope agreed)

**Revision history:** 0.1.0 — Initial requirements package following scope agreement.

## How to use

Each requirement maps to at least one planned verification case. All are planned, not implemented. Update issue, PR, test path and evidence links as actual work occurs. Use stable IDs in issue acceptance criteria and test metadata; one test may cover multiple requirements. Do not mark verified based solely on a merged PR.

| Requirement | Priority | Planned verification ID | Method | GitHub issue / PR | Test or evidence link | Status |
|---|---|---|---|---|---|---|
| FR-001 | Must | V-FR-001 | integration | TBD | TBD | Planned |
| FR-002 | Must | V-FR-002 | integration | TBD | TBD | Planned |
| FR-003 | Must | V-FR-003 | contract | TBD | TBD | Planned |
| FR-004 | Must | V-FR-004 | integration | TBD | TBD | Planned |
| FR-005 | Must | V-FR-005 | unit/integration | TBD | TBD | Planned |
| FR-006 | Must | V-FR-006 | integration | TBD | TBD | Planned |
| FR-007 | Must | V-FR-007 | integration | TBD | TBD | Planned |
| FR-008 | Must | V-FR-008 | unit | TBD | TBD | Planned |
| FR-009 | Must | V-FR-009 | unit | TBD | TBD | Planned |
| FR-010 | Must | V-FR-010 | integration | TBD | TBD | Planned |
| FR-011 | Must | V-FR-011 | unit | TBD | TBD | Planned |
| FR-012 | Must | V-FR-012 | unit/integration | TBD | TBD | Planned |
| FR-013 | Must | V-FR-013 | integration | TBD | TBD | Planned |
| FR-014 | Must | V-FR-014 | e2e | TBD | TBD | Planned |
| FR-015 | Should | V-FR-015 | integration | TBD | TBD | Planned |
| FR-016 | Should | V-FR-016 | integration/eval | TBD | TBD | Planned |
| FR-017 | Should | V-FR-017 | contract/e2e | TBD | TBD | Planned |
| FR-018 | Should | V-FR-018 | e2e | TBD | TBD | Planned |
| NFR-001 | Must | V-NFR-001 | security/integration | TBD | TBD | Planned |
| NFR-002 | Must | V-NFR-002 | security/contract | TBD | TBD | Planned |
| NFR-003 | Must | V-NFR-003 | security/unit | TBD | TBD | Planned |
| NFR-004 | Must | V-NFR-004 | integration | TBD | TBD | Planned |
| NFR-005 | Must | V-NFR-005 | integration | TBD | TBD | Planned |
| NFR-006 | Must | V-NFR-006 | unit/integration | TBD | TBD | Planned |
| NFR-007 | Must | V-NFR-007 | integration | TBD | TBD | Planned |
| NFR-008 | Must | V-NFR-008 | unit/integration | TBD | TBD | Planned |
| NFR-009 | Must | V-NFR-009 | CI inspection | TBD | TBD | Planned |
| NFR-010 | Must | V-NFR-010 | review/contract | TBD | TBD | Planned |
| NFR-011 | Must | V-NFR-011 | integration | TBD | TBD | Planned |
| NFR-012 | Must | V-NFR-012 | smoke | TBD | TBD | Planned |
| NFR-013 | Must | V-NFR-013 | security/review | TBD | TBD | Planned |
| NFR-014 | Must | V-NFR-014 | evaluation | TBD | TBD | Planned |

## Verification workflow

1. Link requirement ID and planned verification case in issue.
2. Add or update automated checks (or a documented review/evaluation procedure).
3. Link issue and IDs in pull request; required CI verifies deterministic checks.
4. Store actual test report, benchmark artifact or review result; record release/version.
5. Mark verified only when acceptance criteria pass in relevant scope. Reopen on regression; preserve history.

Status vocabulary: Planned, Implementing, Implemented (unverified), Verified, Failed, Deferred. Deferred Must items block release unless scope is formally revised. Live model evaluation claims need separate evidence from scripted-model tests.
