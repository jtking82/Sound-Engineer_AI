# Phase 4 — X32 Integration

| Field | Value |
| --- | --- |
| Spec status | Stub |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Previous phase | [Phase 3](phase-3-measurement-room-analysis.md) |
| Next phase | [Phase 5](phase-5-intelligent-analysis.md) |

## Goal

Read settings and status from the Behringer X32 Compact over Ethernet using OSC, through an interface that cannot write to the mixer.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-MIX-01 | Connect to the X32 Compact over OSC |
| FR-MIX-02 | Read settings and status without writing |
| FR-MIX-03 | Document the OSC addresses used |
| FR-MIX-04 | Block writes unless a later requirement enables them |

### Entry criteria

- Phase 3 complete.
- Network access to the X32 Compact in a setting where it is not in live use (P-4).

### Exit criteria (draft)

- Selected mixer parameters can be read and displayed.
- The interface has been shown to send no write commands.

### Constraints

- Read-only (P-1). Must not disturb the live mix, P16 monitors, or livestream feed (P-5).

### Acceptance criteria

_TBD_

## 2. Design

_TBD_

### Open questions

- OQ-5 (main spec): Which X32 parameters are in scope for reading?
- Polling, subscription (`/xremote`), or both?

## 3. Tasks

_TBD_

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks; added Phase 3 to entry criteria. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
