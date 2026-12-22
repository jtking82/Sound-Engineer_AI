# Phase 5 — Intelligent Analysis

| Field | Value |
| --- | --- |
| Spec status | Stub |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Previous phase | [Phase 4](phase-4-x32-integration.md) |
| Next phase | [Phase 6](phase-6-controlled-automation.md) |

## Goal

Detect audio conditions such as feedback risk and frequency buildup, combine microphone measurements with mixer state, and give the engineer explainable recommendations.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-AI-01 | Detect audio conditions (feedback risk, frequency buildup) |
| FR-AI-02 | Correlate measurements with mixer state |
| FR-AI-03 | Explain each recommendation with its triggering measurement |
| FR-AI-04 | Interface for viewing results and recommendations |
| FR-CHAN-03 | Estimate each channel's processed signal from its captured signal and its OSC settings |
| FR-CHAN-04 | Estimate each channel's contribution to the room sound, per band, and report the unexplained part |

### Entry criteria

- Phase 4 complete (read-only mixer data and per-channel audio available for FR-AI-02 and FR-CHAN-03).

### Exit criteria (draft)

- Recommendations are produced from real measurements and each one can be traced to its source data.

### Constraints

- Output is advisory only (P-2).

### Acceptance criteria

_TBD_

## 2. Design

_TBD._ Proposed approach for FR-CHAN-03 and FR-CHAN-04 (D-15, proposed):

1. Take each channel's raw signal from the X32 USB capture (Phase 4).
2. Apply a model of the channel's processing (trim, high-pass, gate, EQ, compressor, fader, mute, pan) using the settings read over OSC. Check the model against channels captured post-fader (A-14).
3. Time-align the modelled channels with the room microphone, and correct for drift between the console's and the microphone's sample clocks (A-16).
4. Per frequency band, estimate how much of the microphone signal each channel explains. Report the remainder as sound that did not come through the PA, such as live drums or amp spill (A-15).

### Open questions

- OQ-3 (main spec): What form should the interface take?
- OQ-4 (main spec): Rule-based, trained model, LLM, or a combination?
- What accuracy must the processing model reach before contribution estimates are shown to the engineer? (A-14)

## 3. Tasks

_TBD_

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks; entry criteria now follow phase order. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
| 2026-12-21 | Added FR-CHAN-03 and FR-CHAN-04 and the proposed contribution approach (D-15). |
