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
| A-01 | Device index 0 is a usable input device | Partially validated | Phase 2 | FR-AUD-08, KI-1 | 2026-12-21 |
| A-02 | Captured `float32` samples reach ±1.0 when the input clips | Partially validated | Phase 3 | FR-AUD-04, KI-4 | 2026-12-11 |
| A-03 | 44,100 Hz mono capture is supported by the target input devices | Partially validated | Phase 3 | FR-AUD-01, FR-MEAS-01 | 2026-12-11 |
| A-04 | The UMIK-1 works through PortAudio on Linux Mint without extra drivers | Unvalidated | Phase 3 | FR-MEAS-01, D-04 | — |
| A-05 | The UMIK-1 calibration file can be applied as a per-frequency magnitude correction | Unvalidated | Phase 3 | FR-MEAS-02, D-04 | — |
| A-06 | The X32 Compact can be queried over OSC without changing any setting | Unvalidated | Phase 4 | FR-MIX-01, FR-MIX-02, D-03 | — |
| A-07 | Polling the X32 from a development computer will not disturb the live mix, P16 monitors, or livestream | Unvalidated | Phase 4 | P-5, FR-MIX-02, D-03 | — |
| A-08 | The built-in laptop microphone is adequate for developing level and clipping logic | Validated | — | FR-AUD-01–05, P-6 | 2026-12-11 |
| A-09 | The pinned dependency versions install and run on Python 3.12 | Partially validated | Phase 2 | NFR-03, D-02, KI-17 | 2026-12-21 |
| A-10 | The OSC addresses, types, and conversions in the unofficial protocol document apply to the church console's firmware | Unvalidated | Phase 4 | FR-MIX-03, ICD §7–§9 | — |
| A-11 | `/xremote` and `/meters` subscriptions last about 10 s, meters update about every 50 ms, and subscribing changes no setting | Unvalidated | Phase 4 | D-16, ICD §6, §9 | — |
| A-12 | The X32 USB port can be used by the analysis host without displacing the playback computer or OBS | Unvalidated | Phase 4 | FR-CHAN-01, P-5, D-15 | — |
| A-13 | Card-output routing can deliver raw inputs and tapped channels to USB without changing the physical outputs | Unvalidated | Phase 4 | FR-CHAN-01, FR-MIX-07, ICD §10 | — |
| A-14 | X32 channel processing can be modelled from its OSC settings closely enough to estimate the processed signal | Unvalidated | Phase 5 | FR-CHAN-03, D-15 | — |
| A-15 | Per-band regression against the room microphone can separate channel contributions, with live acoustic sources present | Unvalidated | Phase 5 | FR-CHAN-04, D-15 | — |
| A-16 | Drift between the X32 USB sample clock and the room microphone's clock can be measured and corrected | Unvalidated | Phase 5 | FR-CHAN-04, D-15 | — |
| A-17 | The development host can reach the X32 Compact on a wired LAN at a known address | Unvalidated | Phase 4 | FR-MIX-01, ICD §5 | — |
| A-18 | The Maillot X32 emulator behaves like a real X32 for the messages the transport uses, within the limits listed in the test plan | Partially validated | Phase 4 | D-18, test plan §3 | 2026-12-21 |

## Assumptions

### A-01 — Device index 0 is a usable input device

- **Status:** Partially validated
- **Basis:** `audio/analyzer.py` records from `device=0`.
- **Impact if wrong:** Capture fails or records from the wrong device.
- **How to validate:** Run capture on each target host and operating system.
- **Evidence:**
  - 2026-12-11, Linux Mint development machine: capture with `device=0` succeeded (`docs/development-log.md`).
  - 2026-12-21, Windows development machine: `python app/main.py` lists device 0 as "Microsoft Sound Mapper - Input" (MME, 2 input channels). It is an input, but it is a mapper to the system default rather than a named microphone. No recording was made.
  - Device numbering is host-specific, so this is not expected to hold in general. Tracked as KI-1.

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
  - 2026-12-21, Windows, Python 3.12.10: `requirements.txt` installed into a fresh virtual environment from wheels. pip resolved the unpinned dependencies to cffi 2.1.1, pycparser 3.12, and typing-extensions 4.16.0 (KI-17). The Windows `soundfile` wheel bundles libsndfile 1.2.2. `python app/main.py` and `python audio/frequency_analyzer.py` ran, and `pythonosc` and `soundfile` import. `audio/analyzer.py` was not run, because it opens the microphone. The same install and runs also succeeded on Python 3.15.3.
  - Not checked on macOS. Microphone capture not yet checked on Windows.

### A-10 — The unofficial OSC protocol document applies to the church console's firmware

- **Status:** Unvalidated
- **Basis:** The ICD's catalogue and conversions come from P.-G. Maillot's unofficial X32/M32 OSC protocol document. Behringer does not publish a complete reference.
- **Impact if wrong:** Reads return errors or values with a different meaning, and the snapshot is wrong. A wrong address could also fall outside the allowlist and be rejected.
- **How to validate:** Record the console's firmware with `/xinfo`. Query each catalogued entry the code uses, and compare values and conversions with the console display (ICD V-4).
- **Evidence:** None yet. The firmware version is not known (OQ-8).

### A-11 — Subscriptions behave as documented and change no setting

- **Status:** Unvalidated
- **Basis:** ICD §6 and §9, from the unofficial protocol document.
- **Impact if wrong:** Renewal timing is wrong and updates are lost, or the update strategy (D-16) must change to polling.
- **How to validate:** Measure how long pushes continue after one `/xremote` and one `/meters` request, and the meter update interval. Confirm no setting changed (ICD V-5, V-3).
- **Evidence:** None yet.

### A-12 — The X32 USB port is available to the analysis host

- **Status:** Unvalidated
- **Basis:** Per-channel capture (FR-CHAN-01) needs the X-USB card connected to the analysis host.
- **Impact if wrong:** The port is already used by the playback computer or OBS. Per-channel capture would then need a shared host, another interface (for example AES50 or a second card), or OSC meters only.
- **How to validate:** Ask the engineer what the USB port is connected to today and what each card channel carries.
- **Evidence:** None yet. Open question OQ-6.

### A-13 — Card routing can deliver the needed signals without touching physical outputs

- **Status:** Unvalidated
- **Basis:** ICD §10.2: local inputs give raw signals, and outputs 9–16, which have no physical jacks on the X32 Compact, can carry tapped channels.
- **Impact if wrong:** Fewer channels can be captured, or capture needs routing that affects the PA or monitors, which is not acceptable (P-5).
- **How to validate:** With the engineer, inspect the routing screen and confirm the card blocks and tap points available on the console's firmware (ICD V-7).
- **Evidence:** None yet.

### A-14 — X32 channel processing can be modelled from its OSC settings

- **Status:** Unvalidated
- **Basis:** FR-CHAN-03 estimates processed signals from raw signals and settings.
- **Impact if wrong:** Contribution estimates are biased. Capture would need post-fader taps instead, which loses the raw signal.
- **How to validate:** Capture the same channel raw and post-fader at the same time. Compare the modelled signal with the post-fader capture, per band and over time. The required accuracy is still to be set (Phase 5 open question).
- **Evidence:** None yet.

### A-15 — Per-band regression can separate channel contributions in the room

- **Status:** Unvalidated
- **Basis:** FR-CHAN-04 estimates each channel's share of the microphone signal.
- **Impact if wrong:** Channels with similar content (for example two vocals, or bleed between drum mics) cannot be told apart, and live acoustic sources are wrongly assigned to PA channels.
- **How to validate:** Start with controlled tests outside services: one source at a time, then known mixtures. Then test during a rehearsal and compare estimates with the engineer's judgement.
- **Evidence:** None yet.

### A-16 — Clock drift between the X32 USB audio and the room microphone can be corrected

- **Status:** Unvalidated
- **Basis:** The console and the UMIK-1 each run on their own sample clock, so the two recordings drift apart over time.
- **Impact if wrong:** Time alignment degrades over a recording, and the contribution estimate degrades with it.
- **How to validate:** Record both for several minutes, measure the offset at the start and end by cross-correlation, and check that resampling removes it.
- **Evidence:** None yet.

### A-17 — The development host can reach the X32 Compact on a wired LAN

- **Status:** Unvalidated
- **Basis:** ICD §5 assumes the host and console are on the same LAN, at an address set in `.env`.
- **Impact if wrong:** The host needs a router, Wi-Fi, or a direct cable, which affects latency, packet loss, and possibly the other remote apps connected to the console.
- **How to validate:** Confirm the console's network settings and how it is connected today, then send `/xinfo` from the host.
- **Evidence:** None yet. Open question OQ-7.

### A-18 — The X32 emulator behaves like a real X32 for the messages the transport uses

- **Status:** Partially validated
- **Basis:** Layer L2 of the integration test plan uses P.-G. Maillot's emulator to test the protocol before the real console (D-18).
- **Impact if wrong:** Emulator tests pass, but the code fails on the console. This would show up in the first L3 session, which still runs every check.
- **How to validate:** Run the emulator (task 4.11) and confirm the limits in test plan §3.3. After the first L3 session, compare the emulator's replies with the console's for each message the transport uses.
- **Evidence:**
  - 2026-12-21, reading `X32.c` (emulator v0.88) and the project's issues. It implements the full parameter tree, `/node`, `/info`, `/xinfo`, `/status`, and `/xremote` for up to 4 clients. It reports model `X32` and firmware 4.06. Meter blobs have the expected lengths but all values are zero. `/renew` is a stub. A user reported `/subscribe` and `/formatsubscribe` not working (issue #42). Not yet run.

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created with A-01 to A-09, drawn from the code, README, and development log. |
| 2026-12-21 | A-09: added PyPI evidence on Python version requirements; linked KI-17. |
| 2026-12-21 | Linked `main-design.md`. |
| 2026-12-21 | Added A-10 to A-17 for the X32 ICD and per-channel analysis. |
| 2026-12-21 | Linked A-10, A-12, and A-17 to open questions OQ-8, OQ-6, and OQ-7. |
| 2026-12-21 | Added A-18 (X32 emulator fidelity), partially validated from its source code. |
| 2026-12-21 | A-01 and A-09: added evidence from the Windows development machine (Python 3.12.10, also 3.15.3). |
