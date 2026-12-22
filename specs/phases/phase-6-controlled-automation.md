# Phase 6 — Controlled Automation

| Field | Value |
| --- | --- |
| Spec status | Stub |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Previous phase | [Phase 5](phase-5-intelligent-analysis.md) |

## Goal

Allow bounded, human-approved mixer adjustments with full logging, and evaluate their reliability before any live use.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-CTL-01 | Human approval before any adjustment is sent |
| FR-CTL-02 | Per-parameter adjustment bounds |
| FR-CTL-03 | Extra safeguards or exclusion for critical controls |
| FR-CTL-04 | Log every adjustment |

### Entry criteria

- Phase 5 complete, and Phases 4 and 5 judged reliable.

### Exit criteria (draft)

- Approved adjustments have been tested in a controlled environment with no unapproved writes.
- A decision has been recorded on whether live deployment is appropriate.

### Constraints

- P-2, P-3, P-4, and P-5 apply in full. FR-MIX-04 must be explicitly superseded before any write path exists.

### Acceptance criteria

_TBD_

## 2. Design

_TBD_

### Open questions

- Which parameters are eligible for adjustment, and what are their bounds?
- How is approval given during a live service?
- How is an adjustment undone?

## 3. Tasks

_TBD_

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
