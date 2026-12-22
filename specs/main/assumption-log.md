# Church Sound AI — Assumption Log

| Field | Value |
| --- | --- |
| Status | Living document; kept current with the project |
| Last updated | 2026-12-21 |
| Companion documents | [main-spec.md](main-spec.md), [main-design.md](main-design.md), [known-issues.md](known-issues.md), [decision-log.md](decision-log.md) |

This log records things the project takes as true but has not fully proven, and tracks how each one will be checked. An assumption that turns out to be wrong usually means a requirement, design, or decision has to change.

## How to use this log

- **Recording an assumption.** Add a row to the index with the next free `A-NN` ID and the status `Unvalidated`. Then add a full entry below it. Record assumptions that a requirement, design, or decision depends on.
- **Validating an assumption.** Check it by test, measurement, or authoritative documentation. Record the evidence with its date and source, then update the status and the "Last checked" date.
- **When an assumption is invalidated,** do both of these in the same change:
  1. Open a known issue or record a decision that deals with the consequences.
  2. Cite that `KI-N` or `D-NN` ID in the entry.
- **Re-checking.** Re-check an assumption when the hardware, operating system, or dependencies it depends on change.
- **Never delete or reuse an ID.**

### Validation status values

| Status | Meaning |
| --- | --- |
| `Unvalidated` | Not yet checked |
| `In validation` | A check is in progress |
| `Partially validated` | Holds in some conditions; the conditions not yet checked are listed |
| `Validated` | Confirmed by recorded evidence |
| `Invalidated` | Shown to be false; a linked issue or decision handles it |

## Index

| ID | Assumption | Status | Validate by | Related | Last checked |
| --- | --- | --- | --- | --- | --- |
| A-01 | Device index 0 is a usable input device | Partially validated | Phase 2 | FR-AUD-08, KI-1 | 2026-12-11 |
| A-02 | Captured `float32` samples reach ±1.0 when the input clips | Partially validated | Phase 3 | FR-AUD-04, KI-4 | 2026-12-11 |
| A-03 | 44,100 Hz mono capture is supported by the target input devices | Partially validated | Phase 3 | FR-AUD-01, FR-MEAS-01 | 2026-12-11 |
| A-04 | The UMIK-1 works through PortAudio on Linux Mint without extra drivers | Unvalidated | Phase 3 | FR-MEAS-01, D-04 | — |
| A-05 | The UMIK-1 calibration file can be applied as a per-frequency magnitude correction | Unvalidated | Phase 3 | FR-MEAS-02, D-04 | — |
| A-06 | The X32 Compact can be queried over OSC without changing any setting | Unvalidated | Phase 4 | FR-MIX-01, FR-MIX-02, D-03 | — |
| A-07 | Polling the X32 from a development computer will not disturb the live mix, P16 monitors, or livestream | Unvalidated | Phase 4 | P-5, FR-MIX-02, D-03 | — |
| A-08 | The built-in laptop microphone is adequate for developing level and clipping logic | Validated | — | FR-AUD-01–05, P-6 | 2026-12-11 |
| A-09 | The pinned dependency versions install and run on Python 3.12 | Partially validated | Phase 2 | NFR-03, D-02, KI-17 | 2026-12-21 |

## Assumptions

### A-01 — Device index 0 is a usable input device

- **Status:** Partially validated
- **Basis:** `audio/analyzer.py` records from `device=0`.
- **Impact if wrong:** Capture fails or records from the wrong device.
- **How to validate:** Run capture on each target host and operating system.
- **Evidence:**
  - 2026-12-11, Linux Mint development machine: capture with `device=0` succeeded (`docs/development-log.md`).
  - Not checked on other hosts. Device numbering is host-specific, so this is not expected to hold in general. Tracked as KI-1.

### A-02 — Captured `float32` samples reach ±1.0 when the input clips

- **Status:** Partially validated
- **Basis:** Clipping detection counts samples with `|x| ≥ 1.0` (FR-AUD-04).
- **Impact if wrong:** Clipping goes undetected on some hardware.
- **How to validate:** Overdrive each target input and confirm that clipped samples are counted.
- **Evidence:**
  - 2026-12-11, Linux Mint built-in microphone: early tests reported clipped samples, which were removed by lowering the ALSA mic boost (`docs/development-log.md`).
  - Not checked with the UMIK-1. Related to KI-4.

### A-03 — 44,100 Hz mono capture is supported by the target input devices

- **Status:** Partially validated
- **Basis:** `analyze_microphone` defaults to 44,100 Hz, one channel.
- **Impact if wrong:** Capture fails, or the host resamples, which changes measurement accuracy.
- **How to validate:** Check the supported rates of the UMIK-1 and any other target input, and capture at the chosen rate.
- **Evidence:**
  - 2026-12-11, Linux Mint built-in microphone: capture at 44,100 Hz succeeded.
  - The UMIK-1 has not been checked.

### A-04 — The UMIK-1 works through PortAudio on Linux Mint without extra drivers

- **Status:** Unvalidated
- **Basis:** The UMIK-1 is a USB microphone, and the capture code uses sounddevice (PortAudio).
- **Impact if wrong:** Phase 3 capture needs a different driver or library.
- **How to validate:** Connect the UMIK-1, confirm it appears in `python app/main.py`, and record from it.
- **Evidence:** None yet.

### A-05 — The UMIK-1 calibration file can be applied as a per-frequency magnitude correction

- **Status:** Unvalidated
- **Basis:** Planned approach for FR-MEAS-02.
- **Impact if wrong:** The calibration design for Phase 3 changes.
- **How to validate:** Review the calibration file format and the manufacturer's documentation. Then compare corrected results against a known reference.
- **Evidence:** None yet.

### A-06 — The X32 Compact can be queried over OSC without changing any setting

- **Status:** Unvalidated
- **Basis:** The read-only design for Phase 4 (P-1, FR-MIX-02).
- **Impact if wrong:** The read-only interface cannot be built as planned. This would need a new decision before Phase 4 continues.
- **How to validate:** Against the X32 Compact outside a service:
  1. Save a scene.
  2. Run read queries.
  3. Confirm that no parameter changed.
- **Evidence:** None yet.

### A-07 — Polling the X32 from a development computer will not disturb the live mix, P16 monitors, or livestream

- **Status:** Unvalidated
- **Basis:** P-5 requires that existing operations are not disrupted.
- **Impact if wrong:** Polling would have to be limited, or kept out of service times.
- **How to validate:** Poll at the planned rate during a rehearsal, with the engineer's agreement. Watch for audio, control-surface, or network problems.
- **Evidence:** None yet.

### A-08 — The built-in laptop microphone is adequate for developing level and clipping logic

- **Status:** Validated (for software development only)
- **Basis:** Phase 1 used the development computer's built-in microphone.
- **Impact if wrong:** Phase 1 results would need re-checking with other hardware.
- **How to validate:** Capture produces usable signal and clipping can be provoked and removed.
- **Evidence:**
  - 2026-12-11: a clean capture measured peak 0.918268, RMS 0.030342, and 0 clipped samples. Clipping was observed and removed in earlier runs (`docs/development-log.md`).
  - This does not make the built-in microphone suitable for acoustic measurement (P-6).

### A-09 — The pinned dependency versions install and run on Python 3.12

- **Status:** Partially validated
- **Basis:** `requirements.txt` pins exact versions (NFR-03).
- **Impact if wrong:** Setup fails on some hosts.
- **How to validate:** Create a fresh virtual environment, install the requirements, and run each entry point, on each platform in use.
- **Evidence:**
  - 2026-12-11, Linux Mint: installed and all three entry points ran (`docs/development-log.md`).
  - 2026-12-21, PyPI metadata: NumPy 2.5.5 and SciPy 1.18.1 require Python ≥ 3.12 and publish CPython 3.12 wheels. sounddevice 0.5.6 requires ≥ 3.7, and soundfile 0.14.0 and python-osc 1.10.3 require ≥ 3.10. Python 3.12 is therefore the lowest version the pinned set supports. The Linux `sounddevice` wheel does not bundle PortAudio (KI-18).
  - Not checked on Windows or macOS.

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created with A-01 to A-09, drawn from the code, README, and development log. |
| 2026-12-21 | A-09: added PyPI evidence on Python version requirements; linked KI-17. |
| 2026-12-21 | Linked `main-design.md`. |
