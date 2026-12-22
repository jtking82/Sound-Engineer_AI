# Phase 1 — Foundation

| Field | Value |
| --- | --- |
| Spec status | Stub |
| Phase state | Complete |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Next phase | [Phase 2](phase-2-audio-analysis.md) |

## Goal

Set up the development environment and prove the basic audio path: list devices, capture microphone audio, measure level and clipping, and run an FFT on a known signal.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-SYS-01–04 | Audio device inspection report |
| FR-AUD-01–07 | Microphone capture, peak, RMS, clipping, signal status |
| FR-FFT-01–04 | Synthetic two-tone FFT and top-10 bins |

Requirement statements are in the main spec, §6.1–6.3.

### Entry criteria

None (first phase).

### Exit criteria

- All in-scope requirements implemented and verified manually (main spec §8). **Met.**

### Acceptance criteria

_TBD_

## 2. Design

The as-built design is described in [main-design.md](../main/main-design.md) §3 and in the main spec, §6.1–6.3.

## 3. Tasks

- [x] 1.1 Set up the Python virtual environment and install dependencies
- [x] 1.2 Create the project directory structure
- [x] 1.3 Inspect available audio devices (FR-SYS-01–04)
- [x] 1.4 Capture microphone audio (FR-AUD-01, FR-AUD-06, FR-AUD-07)
- [x] 1.5 Calculate peak and RMS levels (FR-AUD-02, FR-AUD-03)
- [x] 1.6 Detect digital clipping and classify signal status (FR-AUD-04, FR-AUD-05)
- [x] 1.7 Generate synthetic test audio (FR-FFT-01)
- [x] 1.8 Implement FFT analysis and report the strongest components (FR-FFT-02, FR-FFT-04)
- [x] 1.9 Calculate relative logarithmic magnitude levels (FR-FFT-03)

## Carried forward

Known issues KI-1 to KI-8 ([known-issues.md](../main/known-issues.md)) were found while reviewing this phase. Most are addressed in Phase 2.

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks; added completed task list. |
| 2026-12-21 | Known-issue references now point to `known-issues.md`. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
| 2026-12-21 | Design section now points to `main-design.md` §3. |
