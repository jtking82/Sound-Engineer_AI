# Phase 4 — X32 Integration

| Field | Value |
| --- | --- |
| Spec status | Draft |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Child documents | [phase-4-x32-icd.md](phase-4-x32-icd.md) (X32 interface control document), [phase-4-integration-test-plan.md](phase-4-integration-test-plan.md) (integration test plan) |
| Previous phase | [Phase 3](phase-3-measurement-room-analysis.md) |
| Next phase | [Phase 5](phase-5-intelligent-analysis.md) |

## Goal

Read settings, status, and meters from the Behringer X32 Compact over Ethernet using OSC, through an interface that cannot write to the mixer. Capture per-channel audio from the console's USB interface and compute per-channel metrics, so Phase 5 can estimate each channel's contribution to the room sound.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-MIX-01 | Connect to the X32 Compact over OSC |
| FR-MIX-02 | Read settings and status without writing |
| FR-MIX-03 | Document the OSC addresses used |
| FR-MIX-04 | Block writes unless a later requirement enables them |
| FR-MIX-05 | Document write addresses, each marked Disabled |
| FR-MIX-06 | Check every outgoing message against the ICD allowlist |
| FR-MIX-07 | Read and report USB card routing and tap points; never change routing |
| FR-CHAN-01 | Capture per-channel audio from the X32 USB interface |
| FR-CHAN-02 | Compute level and spectrum metrics for each captured channel |

### Entry criteria

- Phase 3 complete.
- Network access to the X32 Compact in a setting where it is not in live use (P-4).
- The USB port's current use is known (A-12), before any FR-CHAN work.

### Exit criteria (draft)

- Selected mixer parameters (OQ-5) can be read and displayed.
- The interface has been shown to send no write commands (ICD V-1 to V-3).
- Every ICD entry the code uses is marked Verified for the console's firmware.
- Per-channel audio can be captured from the X32 USB interface, and each capture channel's source and tap point are reported.
- Phase 2 level and spectrum metrics are reported for each captured channel.

### Constraints

- Read-only (P-1). Must not disturb the live mix, P16 monitors, or livestream feed (P-5).
- The engineer sets any routing for USB capture by hand. The software never changes routing (P-3, FR-MIX-07).
- The software never sends audio to the USB card inputs (ICD §10.4).

### Acceptance criteria (draft)

| ID | Criterion |
| --- | --- |
| FR-MIX-01 | With `X32_HOST` set in `.env`, `/xinfo` returns the console's model and firmware within the ICD timeout. |
| FR-MIX-02 | ICD checks V-2 and V-3 pass: a packet capture shows only R and S messages, and the console state is unchanged after a full session. |
| FR-MIX-03 | Every address the code uses appears in the ICD with type, range, conversion, and a Verified entry for the console's firmware. |
| FR-MIX-04, FR-MIX-06 | ICD check V-1 passes: every W, WC, and X entry, and every R address sent with arguments, is rejected without reaching the network. |
| FR-MIX-05 | Every write address that the code knows about is in the ICD with class W or WC and is not loaded into the read-only transport. |
| FR-MIX-07 | ICD check V-7 passes: the reported source and tap point of each card output match the console's routing screen. |
| FR-CHAN-01 | A capture from the X-USB device returns all configured channels at the console's sample rate, with each channel labelled by its console source, and overflows reported. |
| FR-CHAN-02 | For each captured channel, the system reports peak, RMS, dBFS, and band energy, computed by the same Phase 2 functions used for the microphone. |

## 2. Design

The interface to the console is defined in the child document [phase-4-x32-icd.md](phase-4-x32-icd.md). It covers OSC transport, the access classes and allowlist, the session and update strategy, the message catalogue, value conversions, meters, and the USB audio interface.

Summary of the design in the ICD:

- **Transport.** OSC over UDP port 10023, using python-osc. Console address from `.env`.
- **Safety.** Reading and writing share the same addresses, so the transport checks every outgoing message against an allowlist of address and argument types (D-14, proposed). Only Read and Subscribe entries are loaded. Write entries are documented and Disabled (D-13).
- **Updates.** Snapshot at startup, then `/xremote` for changes and `/meters` for levels, renewed every 8 s (D-16, proposed).
- **Per-channel audio.** The X-USB card is captured as a multichannel PortAudio device. Routing decides what each channel carries, and the software reads and reports it (D-15, proposed).

Testing is defined in the child document [phase-4-integration-test-plan.md](phase-4-integration-test-plan.md). It uses three layers (D-18): a Python fake in `tests/` for every test run, P.-G. Maillot's X32 emulator for on-demand protocol tests, and the real console for the ICD checks that need hardware. Only test helpers outside `mixer/` may write, and only to the fake or the emulator.

Module layout, to be refined when Phase 4 starts:

| Module | Layer (main design §4) | Responsibility |
| --- | --- | --- |
| `mixer/osc_transport.py` | OSC transport | Socket, encoding, allowlist check, request and reply matching |
| `mixer/icd.py` | OSC transport | The allowlist and conversions as data, checked against the ICD by tests |
| `mixer/state.py` | Mixer state | Snapshot of the selected parameters, with read times and staleness |
| `mixer/routing.py` | Mixer state | Card output sources and tap points (FR-MIX-07) |
| `audio/` capture | Audio input | Multichannel capture from the X-USB device (FR-CHAN-01) |

### Open questions

- OQ-5 (main spec): Which X32 parameters are in scope for reading? The ICD §7 proposes a starting set.
- OQ-6 (main spec): What is the X32 USB port connected to today?
- OQ-7 (main spec): How is the console connected to the network, and does it have a fixed IP?
- OQ-8 (main spec): Which firmware version is the console running?
- What should happen when the console's firmware is not in the verified list? (ICD §13)
- Which USB card layout will the engineer use? (ICD §10.3, A-12, A-13)

## 3. Tasks

Draft. Implementation tasks are not started until the entry criteria are met (D-17).

- [ ] 4.1 Record the console's firmware version, network path, and USB port use (OQ-6, OQ-7, OQ-8, A-10, A-12, A-17)
- [ ] 4.2 Verify each ICD entry the code will use against the console, and record the firmware (FR-MIX-03, A-10, ICD V-4, V-5)
- [ ] 4.3 Implement the allowlist and its tests against the Python fake (FR-MIX-04, FR-MIX-05, FR-MIX-06, ICD V-1, test plan §2)
- [ ] 4.4 Implement the OSC transport and console identification (FR-MIX-01)
- [ ] 4.5 Implement the mixer snapshot, `/xremote` updates, and meters (FR-MIX-02, D-16)
- [ ] 4.6 Run the read-only checks on the console outside a service (FR-MIX-02, A-06, ICD V-2, V-3)
- [ ] 4.7 Read and report card routing and tap points (FR-MIX-07, A-13, ICD V-7)
- [ ] 4.8 Capture per-channel audio from the X-USB device (FR-CHAN-01)
- [ ] 4.9 Report per-channel metrics with the Phase 2 analysis functions (FR-CHAN-02)
- [ ] 4.10 Run at the planned rates during a rehearsal with the engineer's agreement (A-07, ICD V-6)
- [ ] 4.11 Set up the X32 emulator from a pinned commit or image digest, document its prerequisites, and confirm the findings in test plan §3.3 (D-18, A-18)
- [ ] 4.12 Run the emulator tests in test plan §3.2 before the first console session (FR-MIX-01, FR-MIX-02, D-16)

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks; added Phase 3 to entry criteria. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
| 2026-12-21 | Draft. Added child ICD `phase-4-x32-icd.md` (D-12). Added FR-MIX-05 to FR-MIX-07 and FR-CHAN-01 to FR-CHAN-02, draft acceptance criteria, design summary, and draft tasks. |
| 2026-12-21 | Added OQ-6 to OQ-8 to the open questions and task 4.1. |
| 2026-12-21 | Added child document `phase-4-integration-test-plan.md` (D-18), a testing summary in Design, and tasks 4.11 and 4.12. Task 4.3 now uses the Python fake. |
