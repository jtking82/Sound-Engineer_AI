# Phase 2 — Audio Analysis

| Field | Value |
| --- | --- |
| Spec status | Stub |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Previous phase | [Phase 1](phase-1-foundation.md) |
| Next phase | [Phase 3](phase-3-measurement-room-analysis.md) |

## Goal

Move from synthetic signals to real recordings: analyse captured audio in the frequency domain, measure energy by band, and present the results clearly.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-AUD-08 | Selectable input device |
| FR-AUD-09 | Return metrics to the caller |
| FR-AUD-10 | Report levels in dBFS |
| FR-FFT-05 | Label dB output as relative and uncalibrated |
| FR-FFT-06 | Analyse captured recordings |
| FR-FFT-07 | Report frequency-bin resolution |
| FR-FFT-08 | Energy per frequency band |
| FR-FFT-09 | Ignore numerical noise in peak reporting |
| FR-FFT-10 | Spectrum plot |
| FR-FFT-11 | Window function for real recordings |
| NFR-07 | Importable, side-effect-free analysis functions |

Roadmap item without a requirement yet: "Explore noise and signal-quality measurements."

Known issues to resolve: KI-1, KI-2, KI-3, KI-5, KI-6, KI-7, KI-11, KI-15 ([known-issues.md](../main/known-issues.md)).

### Entry criteria

- Phase 1 complete.

### Exit criteria (draft)

- A real microphone recording can be captured and its spectrum and band energies reported.
- Analysis functions can be imported and called from other modules.

### Acceptance criteria

_TBD_

## 2. Design

_TBD_

Design constraint from later phases: analysis functions should accept multichannel arrays of shape `(samples, channels)` and return results per channel. Phase 4 reuses them for per-channel audio from the X32 USB interface (FR-CHAN-02, D-15, proposed).

### Open questions

- OQ-2 (main spec): Which frequency bands to use?
- Which plotting library, if any, should be added as a dependency?

## 3. Tasks

_TBD_

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks. |
| 2026-12-21 | Known-issue references now point to `known-issues.md`. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
| 2026-12-21 | Added KI-11 and KI-15 to the known issues to resolve. |
| 2026-12-21 | Added the multichannel design constraint for analysis functions (D-15). |
