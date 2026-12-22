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

### Entry criteria

- Phase 4 complete (read-only mixer data available for FR-AI-02).

### Exit criteria (draft)

- Recommendations are produced from real measurements and each one can be traced to its source data.

### Constraints

- Output is advisory only (P-2).

### Acceptance criteria

_TBD_

## 2. Design

_TBD_

### Open questions

- OQ-3 (main spec): What form should the interface take?
- OQ-4 (main spec): Rule-based, trained model, LLM, or a combination?

## 3. Tasks

_TBD_

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks; entry criteria now follow phase order. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
