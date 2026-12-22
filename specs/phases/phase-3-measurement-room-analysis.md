# Phase 3 — Measurement and Room Analysis

| Field | Value |
| --- | --- |
| Spec status | Stub |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Previous phase | [Phase 2](phase-2-audio-analysis.md) |
| Next phase | [Phase 4](phase-4-x32-integration.md) |

## Goal

Integrate the miniDSP UMIK-1 measurement microphone, apply its calibration, and measure the sanctuary's frequency response and resonances.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-MEAS-01 | Capture from the UMIK-1 |
| FR-MEAS-02 | Load and apply the UMIK-1 calibration file |
| FR-MEAS-03 | Generate controlled test signals |
| FR-MEAS-04 | Measure sanctuary frequency response and resonances |

### Entry criteria

- Phase 2 complete (real-recording FFT and band analysis available).
- UMIK-1 hardware and its calibration file available.

### Exit criteria (draft)

- Calibrated measurements can be taken and labelled as calibrated.
- A frequency-response measurement of the sanctuary has been recorded and documented.

### Constraints

- Test signals must only be played outside services and with the engineer's agreement (P-4, P-5).

### Acceptance criteria

_TBD_

## 2. Design

_TBD_

### Open questions

- Which test signal (sine sweep, pink noise, or both)?
- Through which output will test signals be played into the PA?

## 3. Tasks

_TBD_

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
