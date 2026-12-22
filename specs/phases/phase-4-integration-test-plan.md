# Phase 4 — Integration Test Plan

| Field | Value |
| --- | --- |
| Spec status | Draft |
| Last updated | 2026-12-21 |
| Parent | [phase-4-x32-integration.md](phase-4-x32-integration.md) |
| Related | [phase-4-x32-icd.md](phase-4-x32-icd.md) §12 (checks V-1 to V-7) |
| Requirements | FR-MIX-01 to FR-MIX-07, FR-CHAN-01, FR-CHAN-02 |
| Decisions | D-12, D-14 (proposed), D-16 (proposed), D-18 |
| Assumptions | A-06, A-07, A-10, A-11, A-18 |

This plan describes how Phase 4 code is tested before and during contact with the church's X32 Compact. It uses three test layers. Each one covers what the layers before it cannot, and the real console is always the final check.

## 1. Test layers

| Layer | Target | Runs | Purpose |
| --- | --- | --- | --- |
| **L1 — Python fake** | A small fake X32 in `tests/`, written for this project | Every test run, on any host, with no network or console | Allowlist, transport logic, error handling, and timing, including faults the other layers cannot produce |
| **L2 — X32 emulator** | P.-G. Maillot's X32 emulator, run as a separate program | On demand, on a development host | End-to-end protocol behaviour against a full X32 parameter tree |
| **L3 — Real console** | The church's X32 Compact, outside services (P-4) | Scheduled sessions with the engineer | The only source of truth for addresses, conversions, firmware behaviour, and effects on live systems |

A pass at L1 or L2 never marks an ICD entry Verified. Only L3 does (ICD check V-4).

## 2. L1 — Python fake

### 2.1 Description

A minimal UDP server in `tests/` that speaks enough OSC to answer the messages the transport sends. It holds a small parameter table in memory, records every message it receives, and can be told to misbehave. It contains no third-party X32 code.

The test framework is not chosen yet (KI-16). The fake is written so any framework can start and stop it.

### 2.2 What L1 covers

| Area | Test cases | Covers |
| --- | --- | --- |
| Allowlist | Every W, WC, and X entry in the ICD is rejected. Every R address sent with an argument is rejected. Unknown addresses are rejected. Rejected messages never reach the socket. | ICD V-1; FR-MIX-04, FR-MIX-05, FR-MIX-06 |
| Allowlist against the ICD | The allowlist data matches the ICD catalogue: same addresses, classes, and type tags | FR-MIX-03, FR-MIX-05 |
| Request and reply | Replies are matched by address; one outstanding query per address; spacing and in-flight limits hold | ICD §5.1 |
| Timeouts and retries | Dropped replies, slow replies, and replies after the timeout | ICD §5.1, §11 |
| Bad replies | Wrong type tag, out-of-range value, malformed packet | ICD §11 |
| Identity | Expected model and firmware; unexpected firmware gives `firmware unverified`; wrong model is reported | ICD §6 step 1; D-16 |
| Subscription timing | `/xremote` and `/meters` are renewed every 8 s; pushes stop when renewal stops | ICD §6; D-16 |
| Staleness and recovery | No traffic for 3 s; fake "reboots" with a new firmware string | ICD §6 step 5, §11 |
| Meter parsing | Blobs with known non-zero values, little-endian floats, and the expected value counts | ICD §9 |
| Conversions | Fader, EQ, gain, and other conversions against the formulas in ICD §8, including the check points in §8.1 | ICD §8 |

The fake's own meter values and conversions come from the ICD, so L1 checks that the code matches the ICD, not that the ICD matches the console.

## 3. L2 — X32 emulator

### 3.1 Source

| Item | Value |
| --- | --- |
| Project | [pmaillot/X32-Behringer](https://github.com/pmaillot/X32-Behringer), program `X32` (source `X32.c` and its headers) |
| Version | Emulator v0.88, emulating firmware 4.06. `X32.c` last changed February 2024. |
| Licence | GPL-3.0. Run it as a separate program. Do not copy its code into this repository. |
| Build | From a pinned commit, with gcc on Linux or MinGW on Windows. Alternatively the third-party Docker image [lillian-alicia/x32-emulator-docker](https://github.com/lillian-alicia/x32-emulator-docker), pinned by digest. |
| Port | UDP 10023 on the test host. Point `X32_HOST` at the emulator. |
| Not a Python dependency | `requirements.txt` does not change. The build tool or Docker is a test-setup prerequisite, recorded in the test instructions when L2 is set up (task 4.11). |

Findings recorded on 2026-12-21 from reading `X32.c` and the project's issues. They are not yet confirmed by running it (A-18).

### 3.2 What L2 covers

| Area | Test | Covers |
| --- | --- | --- |
| Identity | `/info`, `/xinfo`, and `/status` replies are parsed | FR-MIX-01 |
| Snapshot | A full snapshot of the configured parameter set by query, and by `/node`, with values parsed and converted | FR-MIX-02, D-16 |
| Text replies | `/node` text parsing against a full parameter tree | ICD §7.2, §8.2 |
| Change following | A test helper, acting as a second client, changes a value. The transport receives the `/xremote` push and the snapshot updates. | D-16 |
| Meter framing | `/meters/0`, `/meters/1`, and `/meters/2` replies have the expected blob length and value count | ICD §9 |
| Only reads and subscriptions sent | The emulator's verbose log (`-v 1`) shows only R and S messages from the transport during a full session | Emulator equivalent of ICD V-2 |
| No state change | Run `/shutdown` from the test helper to save state before and after a full session, and compare the two state files | Emulator equivalent of ICD V-3 |
| Allowlist end to end | Calls that should be rejected leave no trace in the emulator log or state | FR-MIX-04, FR-MIX-06 |

### 3.3 Known limits of the emulator

| Limit | Effect on testing | Where it is covered instead |
| --- | --- | --- |
| Reports model `X32`, not the X32 Compact | The model check in ICD §6 fails. Tests run with an explicit test-only setting that accepts the emulator's model. The setting is off by default. | L1 for the model check |
| Emulates firmware 4.06 only, and omits some commands newer than firmware 2.14 | Says nothing about the church console's firmware | L3, ICD V-4 (A-10, OQ-8) |
| Meter blobs are all zeros | Meter values cannot be tested | L1 (framing and values), L3 |
| `/renew` is ignored | Renewal cannot be tested. Subscriptions lapse after about 10 s regardless. | L1 |
| `/subscribe` and `/formatsubscribe` are unreliable (issue #42) | Not used by D-16, so not tested | — |
| No fault simulation | Cannot test dropped, slow, or bad replies, or reboots | L1 |
| No USB audio | Nothing for FR-CHAN-01 or FR-CHAN-02 | L3 |
| Single developer, little maintenance | Any fix needed is ours to make, outside this repository | — |

### 3.4 Rule for test helpers

Only test helpers outside `mixer/` may send writes, and only to the emulator or the fake. They use them to set up state and to trigger `/xremote` pushes. Helpers refuse to run unless `X32_HOST` is a loopback address or an address listed as a test target in the test configuration. This keeps `mixer/` read-only (FR-MIX-04) and makes it hard to point a test helper at the real console by mistake.

## 4. L3 — Real console

L3 runs the ICD checks that need the hardware. Each session needs the console outside a service and the engineer's agreement (P-4). Save a scene before every session.

| Check | Session | Notes |
| --- | --- | --- |
| V-4 address and conversion check | First session | Record the firmware (OQ-8). Sets the "Verified" column in the ICD. |
| V-5 subscription behaviour | First session | Measures the `/xremote` and `/meters` lifetime and meter interval (A-11) |
| V-2 packet capture | Every session | Wireshark or tcpdump on the host. Only R and S messages from the host. |
| V-3 no state change | Every session | Compare console state before and after (A-06) |
| V-7 routing and tap points | When USB capture is set up | Compare with the console routing screen (A-13) |
| FR-CHAN-01, FR-CHAN-02 | When USB capture is set up | Requires the USB port (OQ-6, A-12) |
| V-6 rehearsal load | Last, after the others pass | During a rehearsal at the planned rates (A-07) |

## 5. Mapping to ICD checks

| ICD check | L1 fake | L2 emulator | L3 console |
| --- | --- | --- | --- |
| V-1 allowlist rejects writes | Primary | End-to-end confirmation | — |
| V-2 only R and S sent | Message record | Verbose log | Packet capture (authoritative) |
| V-3 reading changes no setting | — | State-file comparison | Scene comparison (authoritative) |
| V-4 addresses and conversions | Against the ICD only | Against the emulator only | Authoritative |
| V-5 subscription behaviour | Renewal logic | Lifetime without renewal | Authoritative |
| V-6 rehearsal load | — | — | Only here |
| V-7 routing and tap points | Parsing | Parsing against emulator routing values | Authoritative |

## 6. Entry and exit

- L1 tests are written alongside the code they test (tasks 4.3 to 4.5).
- L2 runs before the first L3 session, so known protocol bugs are fixed before the console is used.
- L3 runs only after L1 and L2 pass on the same code.
- Phase 4 exit criteria (phase spec §1) are met only by L3 results.

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created as a draft: three test layers, emulator assessment and limits, test-helper rule, and mapping to ICD checks (D-18). |
