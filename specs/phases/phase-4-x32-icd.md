# Phase 4 — X32 Interface Control Document

| Field | Value |
| --- | --- |
| Spec status | Draft |
| Last updated | 2026-12-21 |
| Parent | [phase-4-x32-integration.md](phase-4-x32-integration.md) |
| Requirements | FR-MIX-01 to FR-MIX-07, FR-CHAN-01 |
| Decisions | D-03, D-12, D-13, D-14 (proposed), D-15 (proposed), D-16 (proposed) |
| Assumptions | A-06, A-07, A-10 to A-13, A-16, A-17 |

This document defines every interface between Church Sound AI and the Behringer X32 Compact: the OSC control interface over Ethernet and the USB multitrack audio interface. It lists each message the project may send or receive, what the message does, and whether the project is allowed to send it now.

It documents write messages as well as read messages, so the project has one reference for the whole interface. **Every write message is Disabled.** The only enabled messages are reads and subscriptions (§4).

Nothing in this draft has been checked against the church's console yet. Every catalogue entry has a "Verified" column, which stays `No` until task 4.2 checks it on the console and records the firmware version (A-10).

## 1. Scope

| Interface | Direction | Purpose | State |
| --- | --- | --- | --- |
| OSC over UDP (§5–§9) | Host ⇄ console | Read settings, subscribe to changes and meters | Read and subscribe: Enabled. Write: Disabled |
| USB audio, card outputs (§10) | Console → host | Capture per-channel audio (FR-CHAN-01) | Planned. Read-only by nature |
| USB audio, card inputs (§10.4) | Host → console | Would play audio into the console | Blocked (AGENTS.md safety rule 3) |

Out of scope: the P16 Ultranet output, AES50 ports, MIDI, the console's USB-stick recorder, and X32-Edit or other remote apps that may also be connected.

## 2. References

| Ref | Document | Use |
| --- | --- | --- |
| R-1 | P.-G. Maillot, [Unofficial X32/M32 OSC Remote Protocol](https://x32ram.com/wp-content/uploads/download-files/X32-OSC.pdf) | Main source for addresses, types, value ranges, and conversions. Unofficial. |
| R-2 | Behringer, X32 Compact user manual | Routing, tap points, and the X-USB card |
| R-3 | [OpenSound Control 1.0 specification](https://opensoundcontrol.stanford.edu/spec-1_0.html) | Message encoding |
| R-4 | python-osc 1.10.3 | Client library (D-02) |

Behringer does not publish a complete official OSC reference. R-1 is widely used, but it was written against particular firmware versions. Address names and value ranges have changed between firmware releases, so each entry must be checked on our console (A-10).

## 3. Interface overview

```text
┌───────────────────────────┐   Ethernet, UDP 10023   ┌───────────────────────────┐
│  Church Sound AI host     │ ───── OSC queries ────► │                           │
│                           │ ◄──── OSC replies ───── │   Behringer X32 Compact   │
│  mixer/  OSC transport    │ ◄──── pushed changes ── │                           │
│          (allowlist)      │ ◄──── meter blobs ───── │                           │
│                           │                         │                           │
│  audio/  multichannel     │ ◄──── USB audio ─────── │   X-USB card outputs      │
│          capture          │       (32 ch max)       │   (routed by the engineer)│
│                           │ ──╳── USB audio ──────► │   X-USB card inputs       │
└───────────────────────────┘       (blocked)         └───────────────────────────┘
```

## 4. Safety model

### 4.1 Access classes

Every entry in the message catalogue (§7) has exactly one access class.

| Class | Meaning | State now | What would enable it |
| --- | --- | --- | --- |
| **R** — Read | Query with no arguments. The console replies with the current value. | Enabled | — |
| **S** — Subscribe | Asks the console to push changes or meters to the host for a limited time. Changes no mix setting. | Enabled | — |
| **W** — Write | Sets a mix parameter, such as a fader, mute, or EQ band. | Disabled | A Phase 6 requirement that enables the specific entry, with approval, bounds, and logging (FR-CTL-01, FR-CTL-02, FR-CTL-04) |
| **WC** — Critical write | Sets preamp gain, phantom power, a channel's input source, or any routing (P-3). | Disabled | As for W, plus the extra safeguards of FR-CTL-03 |
| **X** — Blocked | Console actions and whole-state changes: scene and snippet load or save, library actions, preferences, screen and UI state, the text-set root command, and USB card inputs. | Blocked | A new decision. No current phase plans to enable these |

The W and WC entries are documented so that later phases have a reference and so the allowlist can reject them by name. Documenting a write does not enable it (D-13).

### 4.2 Why an allowlist is needed

On the X32, reading and writing use the same address. A message with no arguments is a query. The same address with an argument sets the value:

```text
/ch/01/mix/fader            → query; console replies "/ch/01/mix/fader ,f 0.75"
/ch/01/mix/fader ,f 0.5     → write; channel 1 fader moves to −10 dB
```

So the transport cannot be made read-only just by leaving out "set" functions. Any code that can send a message can write. FR-MIX-06 therefore requires the transport to check every outgoing message against an allowlist built from this document (D-14, proposed):

1. The address must match an entry whose class is enabled (R or S).
2. The argument type tags must match that entry's permitted tags exactly. For R entries this is the empty tag string.
3. Any message that fails either check is not sent. It is logged with its address and arguments, and the caller gets an error.

The allowlist is data, not scattered `if` statements, so a test can check it against this document. The read-only transport loads R and S entries only. W and WC entries are not loaded into it, and the Phase 6 write path is a separate module (main design §4.2).

### 4.3 Rules that apply to every phase

- The software never changes routing. The engineer sets the routing that feeds the USB card by hand, and the software only reads and checks it (FR-MIX-07).
- The software never sends audio to the USB card inputs.
- The software never loads, saves, or recalls scenes, snippets, or presets.
- The software never changes console preferences, network settings, or the screen the engineer is looking at.

## 5. OSC transport

| Item | Value | Verified |
| --- | --- | --- |
| Protocol | OSC 1.0 messages over UDP. No TCP, no bundles sent by the host. | No |
| Console port | UDP 10023 | No |
| Console address | From `X32_HOST` in the untracked `.env`. Never hard-coded or committed. | — |
| Port override | `X32_PORT`, default `10023` | — |
| Host port | Any free local port. The console replies to the source address and port of the request, so the host sends and receives on the same socket. | No |
| Encoding | Big-endian; strings null-terminated and padded to 4 bytes (R-3). Meter blobs differ (§9). | No |
| Types used | `i` int32, `f` float32, `s` string, `b` blob | No |
| Network | Same LAN as the console, preferably wired (A-17) | No |

### 5.1 Request and reply

OSC has no request IDs. A reply is matched to its query by address. The transport therefore allows only one outstanding query per address.

| Parameter | Proposed value | Notes |
| --- | --- | --- |
| Reply timeout | 200 ms | To be tuned on the console |
| Retries | 2, then report the parameter as unavailable | |
| Spacing between queries | At least 5 ms | Keeps load on the console low; checked by A-07 |
| Maximum queries in flight | 16 | |

These numbers are starting points, not measured values.

## 6. Session and update strategy

Proposed in D-16. The order is:

1. **Identify.** Send `/xinfo`. Check that the model is an X32 Compact and record the firmware version. If the firmware is not one this document has been verified against, continue, but mark every snapshot `firmware unverified`.
2. **Snapshot.** Query every R parameter in the configured parameter set (OQ-5), or read whole nodes with `/node`. Record the time of each read.
3. **Follow changes.** Send `/xremote`, and renew it every 8 s. The console pushes every parameter change to the host for about 10 s after each `/xremote` (A-11). The host applies pushed values to its snapshot.
4. **Meters.** Subscribe to the meter blocks in use (§9) and renew them every 8 s.
5. **Health check.** If nothing arrives for 3 s, send `/xinfo`. If that also fails, mark the snapshot stale and go back to step 1 when the console answers again.
6. **Stop.** Stop renewing. Subscriptions lapse on their own after about 10 s.

Polling alone is the fallback if `/xremote` proves unreliable. Polling adds network load in proportion to the number of parameters, which A-07 must check.

## 7. Message catalogue

Notation: `NN` is a two-digit index (`01`, `02`, …). `[a–b]` is the range of valid indices. Ranges and mappings come from R-1 and are unverified. Conversions are in §8.

### 7.1 Console identity and status

| Address | Send | Reply | Meaning | Class | Verified |
| --- | --- | --- | --- | --- | --- |
| `/info` | none | `,ssss` | Server version, server name, console model, firmware version | R | No |
| `/xinfo` | none | `,ssss` | Console IP address, console name, model, firmware version | R | No |
| `/status` | none | `,sss` | State (`active`), IP address, console name | R | No |

### 7.2 Subscriptions and bulk reads

| Address | Send | Meaning | Class | Verified |
| --- | --- | --- | --- | --- |
| `/xremote` | none | Console pushes all parameter changes to the host for about 10 s | S | No |
| `/node` | `,s` node path, for example `ch/01/mix` | Console replies with all values in that node as one text string, in display units | S | No |
| `/meters` | `,s` meter block, optionally `,si`/`,sii` with block arguments and a time factor | Console sends that meter block about every 50 ms for about 10 s | S | No |
| `/subscribe` | `,si` address, time factor | Console sends one parameter repeatedly for about 10 s | S | No |
| `/formatsubscribe`, `/batchsubscribe` | `,ssiii` | Grouped subscriptions (R-1) | S | No |
| `/renew` | `,s` name | Renews a subscription | S | No |
| `/unsubscribe` | none | Ends subscriptions | S | No |
| `/` | `,s` text command | Sets a value from text (for example `ch/01/mix/fader -10`) | X | No |

`/node` is listed as S because it takes an argument. It reads only. The root `/` command looks similar, but it writes, so it is Blocked.

### 7.3 Input channels `/ch/[01–32]/…`

The X32 Compact has 32 input channels, of which 16 are fed by its local preamps. The parameter set to read is decided by OQ-5. This table is the proposed starting set plus the critical items, for reference.

| Address suffix | Type | Range or values | Meaning | Class | Verified |
| --- | --- | --- | --- | --- | --- |
| `config/name` | `s` | up to 12 characters | Channel name | R, W | No |
| `config/color` | `i` | 0–15 | Scribble-strip colour | R, W | No |
| `config/source` | `i` | enum (R-1) | Input source for the channel | R, WC | No |
| `delay/on`, `delay/time` | `i`, `f` | off/on; 0.3–500 ms | Channel delay | R, W | No |
| `preamp/trim` | `f` | −18 to +18 dB | Digital trim | R, W | No |
| `preamp/invert` | `i` | off/on | Polarity | R, W | No |
| `preamp/hpon`, `preamp/hpf`, `preamp/hpslope` | `i`, `f`, `i` | off/on; 20–400 Hz (log); slope enum | High-pass filter | R, W | No |
| `gate/on`, `gate/mode`, `gate/thr`, `gate/range`, `gate/attack`, `gate/hold`, `gate/release`, `gate/keysrc` | mixed | R-1 | Gate or expander | R, W | No |
| `dyn/on`, `dyn/mode`, `dyn/det`, `dyn/env`, `dyn/thr`, `dyn/ratio`, `dyn/knee`, `dyn/mgain`, `dyn/attack`, `dyn/hold`, `dyn/release`, `dyn/pos`, `dyn/mix`, `dyn/auto`, `dyn/keysrc` | mixed | R-1 | Compressor or expander | R, W | No |
| `insert/on`, `insert/pos`, `insert/sel` | `i` | R-1 | Insert effect | R, W | No |
| `eq/on` | `i` | off/on | EQ enable | R, W | No |
| `eq/[1–4]/type` | `i` | LCut, LShv, PEQ, VEQ, HShv, HCut | EQ band type | R, W | No |
| `eq/[1–4]/f` | `f` | 20 Hz–20 kHz (log) | EQ band frequency | R, W | No |
| `eq/[1–4]/g` | `f` | −15 to +15 dB | EQ band gain | R, W | No |
| `eq/[1–4]/q` | `f` | 10 to 0.3 (log) | EQ band Q | R, W | No |
| `mix/on` | `i` | 0 = muted, 1 = on | Channel on (mute is the inverse) | R, W | No |
| `mix/fader` | `f` | −∞ to +10 dB (§8.1) | Channel fader | R, W | No |
| `mix/st` | `i` | off/on | Assigned to main LR | R, W | No |
| `mix/pan` | `f` | −100 to +100 | Pan | R, W | No |
| `mix/mono`, `mix/mlevel` | `i`, `f` | off/on; −∞ to +10 dB | Mono/centre send | R, W | No |
| `mix/[01–16]/on`, `mix/[01–16]/level`, `mix/[01–16]/pan`, `mix/[01–16]/type` | mixed | R-1 | Bus sends | R, W | No |
| `grp/dca`, `grp/mute` | `i` | bitmask | DCA and mute-group membership | R, W | No |

Aux inputs (`/auxin/[01–08]/…`) and FX returns (`/fxrtn/[01–08]/…`) use the same layout where the parameter exists (R-1).

### 7.4 Buses, main, DCA

| Address | Type | Meaning | Class | Verified |
| --- | --- | --- | --- | --- |
| `/main/st/mix/on`, `/main/st/mix/fader`, `/main/st/mix/pan` | `i`, `f`, `f` | Main LR on, fader, balance | R, W | No |
| `/main/st/eq/…`, `/main/st/dyn/…` | mixed | Main LR EQ and compressor | R, W | No |
| `/main/m/mix/on`, `/main/m/mix/fader` | `i`, `f` | Mono/centre bus | R, W | No |
| `/bus/[01–16]/mix/on`, `/bus/[01–16]/mix/fader` | `i`, `f` | Mix bus masters (monitor and FX sends) | R, W | No |
| `/bus/[01–16]/config/name` | `s` | Bus name | R, W | No |
| `/mtx/[01–06]/mix/on`, `/mtx/[01–06]/mix/fader` | `i`, `f` | Matrix outputs | R, W | No |
| `/dca/[1–8]/on`, `/dca/[1–8]/fader` | `i`, `f` | DCA groups | R, W | No |
| `/dca/[1–8]/config/name` | `s` | DCA name | R, W | No |

DCA indices have one digit, unlike channels and buses (R-1).

### 7.5 Preamps (critical)

The head amp index depends on where the channel's input comes from: local inputs, AES50 A, or AES50 B. The mapping from channel to head amp is read from `config/source` and the routing (R-1).

| Address | Type | Range | Meaning | Class | Verified |
| --- | --- | --- | --- | --- | --- |
| `/headamp/[000–127]/gain` | `f` | −12 to +60 dB (linear map) | Preamp gain | R, WC | No |
| `/headamp/[000–127]/phantom` | `i` | off/on | +48 V phantom power | R, WC | No |

### 7.6 Routing (critical)

Routing decides what feeds each output, including the USB card outputs the software captures. The software reads it to find each capture channel's source and tap point (FR-MIX-07). It never writes it.

| Address | Type | Meaning | Class | Verified |
| --- | --- | --- | --- | --- |
| `/config/routing/IN/<block>` | `i` | Source of each block of 8 input channels | R, WC | No |
| `/config/routing/CARD/<block>` | `i` | Source of each block of 8 USB card outputs (Local, AES50, Out, P16, …) | R, WC | No |
| `/config/routing/OUT/<block>` | `i` | Source of each block of physical outputs | R, WC | No |
| `/config/routing/AES50A/<block>`, `/config/routing/AES50B/<block>` | `i` | AES50 output sources | R, WC | No |
| `/config/routing/P16/<block>` | `i` | P16 (Ultranet) sources | R, WC | No |
| `/outputs/main/[01–16]/src` | `i` | Signal feeding internal output 1–16 | R, WC | No |
| `/outputs/main/[01–16]/pos` | `i` | Tap point of that output: input, pre-EQ, post-EQ, pre-fader, post-fader, some with mute applied | R, WC | No |
| `/outputs/p16/[01–16]/src`, `/outputs/p16/[01–16]/pos` | `i` | P16 output sources and tap points | R, WC | No |

The block names (for example `1-8` or `9-16`) and the enum values differ between firmware versions. Task 4.2 records the exact forms for our firmware (A-10).

### 7.7 Blocked commands

These are listed so the allowlist can reject them by name and so nobody adds them by accident. All are class X.

| Address or prefix | What it does |
| --- | --- |
| `/` with `,s` | Sets any parameter from a text command |
| `/load`, `/save`, `/copy`, `/delete` | Scene, snippet, preset, and library operations |
| `/-action/…` | Console actions, such as recalling a scene or clearing solo |
| `/-show/…` | Show and scene management |
| `/-libs/…` | Libraries |
| `/-prefs/…` | Console preferences, including network settings |
| `/-stat/…` | Screen, selection, and UI state (changes what the engineer sees on the console) |
| `/-usb/…` | USB-stick recorder and file operations |

Reading some `/-stat` or `/-prefs` values with no arguments is harmless, but none are needed now. They stay Blocked until a requirement needs one.

## 8. Value conversions

The console sends most continuous values as a float from 0.0 to 1.0. These conversions come from R-1 and are unverified. Each must be checked against the console's own display on our firmware before its results are used (task 4.2).

### 8.1 Fader level (`mix/fader`, `mix/level`, `mlevel`)

Four linear segments map the float `f` to dB:

| Range of `f` | dB |
| --- | --- |
| 0.5 ≤ f ≤ 1.0 | `40·f − 30` |
| 0.25 ≤ f < 0.5 | `80·f − 50` |
| 0.0625 ≤ f < 0.25 | `160·f − 70` |
| 0 < f < 0.0625 | `480·f − 90` |
| f = 0 | −∞ |

Check points: 1.0 → +10 dB, 0.75 → 0 dB, 0.5 → −10 dB, 0.25 → −30 dB, 0.0625 → −60 dB. The console stores faders in 1,024 steps, so a value read back may differ slightly from the one shown.

### 8.2 Other parameters

| Parameter | Conversion from `f` |
| --- | --- |
| EQ frequency | `20 · 1000^f` Hz (20 Hz to 20 kHz) |
| EQ gain | `30·f − 15` dB |
| EQ Q | log map from 10 (f = 0) to 0.3 (f = 1) |
| Head amp gain | `72·f − 12` dB (−12 to +60 dB) |
| Trim | `36·f − 18` dB |
| Pan | `200·f − 100` |
| High-pass frequency | log map, 20 Hz to 400 Hz |

Enums (EQ type, compressor ratio, tap point) are sent as integers. Their value tables are in R-1 and must be checked per firmware.

`/node` replies give values in display units (for example `-10.0` for a fader). Using `/node` for snapshots avoids most of these conversions, at the cost of parsing text (D-16).

## 9. Meters

Meter data arrives as an OSC blob. R-1 describes the blob as a 32-bit length followed by 32-bit floats, and notes that the floats are **little-endian**, unlike the rest of OSC. Values are linear, with 1.0 at the console's digital full scale. They are console meter values: relative to digital full scale, never dB SPL (P-6).

| Block | Contents (R-1, unverified) | Use |
| --- | --- | --- |
| `/meters/0` | Input channels, aux inputs, FX returns, bus masters, matrices | Overview levels |
| `/meters/1` | Input channel levels, gate gain reduction, and compressor gain reduction per channel | Per-channel level and dynamics activity (FR-CHAN-02, FR-CHAN-03) |
| `/meters/2` | Buses, matrices, main LR, mono | Output levels |

Other blocks exist (R-1). Task 4.2 records the exact value count, order, and tap point of each block we use. Updates arrive about every 50 ms, so meters show level over time but not spectrum. Per-channel spectrum needs the USB audio (§10).

## 10. USB audio interface (X-USB card)

The X32 Compact has an X-USB expansion card: a USB 2.0 audio interface with up to 32 channels in each direction (R-2). The host sees it as a multichannel audio device and captures it through PortAudio, like any other input (FR-CHAN-01).

### 10.1 Characteristics

| Item | Value | Verified |
| --- | --- | --- |
| Channels, console → host | Up to 32, in four blocks of 8 | No |
| Sample rate | Set by the console (44.1 kHz or 48 kHz). The host must capture at the console's rate. | No |
| Sample clock | The console's clock. It is independent of the UMIK-1's clock (A-16). | No |
| Host driver | Class-compliant on Linux and macOS. Windows needs the Behringer driver. | No |
| Port availability | Unknown. The USB port may already be used by the playback computer or OBS (A-12). | No |

### 10.2 What each capture channel carries

Each block of 8 card outputs is fed by a routing source (§7.6), which the engineer sets on the console. The useful sources are:

| Source | What the host receives | Use |
| --- | --- | --- |
| Local inputs 1–8, 9–16 | Raw preamp signals, before any channel processing | Raw channel signals for the processing model (FR-CHAN-03) |
| Outputs 1–8, 9–16 | Whatever feeds internal outputs 1–16, at the tap point set by `/outputs/main/NN/pos` | Channels at a chosen tap point, such as post-fader |
| Main LR (through an output) | The main mix | Reference for the contribution model (FR-CHAN-04) |

On the X32 Compact, outputs 1–8 are the physical XLR outputs, which feed the PA, monitors, or other equipment. Outputs 9–16 have no physical jacks on the Compact, so they could carry tapped channels to USB without touching the physical outputs. This must be confirmed on the console (A-13). Changing any of this is a routing change (WC), so the engineer decides and makes it by hand. The software reads the routing and tap points and reports what each capture channel carries.

### 10.3 Candidate layouts

For a 16-input console, one layout fills the 32 card outputs exactly:

| Card outputs | Source | Carries |
| --- | --- | --- |
| 1–8 | Local 1–8 | Raw inputs 1–8 |
| 9–16 | Local 9–16 | Raw inputs 9–16 |
| 17–24 | Outputs 9–16 | Eight channels, buses, or the main mix at a chosen tap point |
| 25–32 | Engineer's choice | For example, the existing playback or livestream feed, if the port is shared |

This is a proposal for discussion. The final layout depends on A-12 and A-13 and on what the USB port is already used for.

### 10.4 Card inputs (host → console)

Card inputs would let the host play audio into the console, and from there possibly into the PA. They are Blocked. The software opens the X-USB device for input only.

## 11. Error handling

| Condition | Behaviour |
| --- | --- |
| No reply to a query after retries | Mark the parameter unavailable in the snapshot. Do not invent a value. |
| No traffic for 3 s | Health check (§6, step 5). Mark the snapshot stale if it fails. |
| Console reboot or firmware change | Detected by `/xinfo`. Start again from §6, step 1, and record the new firmware. |
| Reply with an unexpected type or out-of-range value | Log it, mark the parameter unavailable, and open a known issue if it is repeatable. |
| Message rejected by the allowlist | Do not send it. Log the address and arguments, and raise an error to the caller. |
| USB capture overflow or underrun | Report it with the recording, as for microphone capture (KI-9). |
| USB device missing or at the wrong rate | Report it. Do not fall back to another device. |

## 12. Verification

| ID | Check | Method | Covers |
| --- | --- | --- | --- |
| V-1 | Every W, WC, and X entry, and every R address sent with arguments, is rejected | Unit tests on the allowlist, with no console | FR-MIX-04, FR-MIX-06 |
| V-2 | The host sends only R and S messages | Packet capture (for example Wireshark) during a test session | FR-MIX-02, FR-MIX-06 |
| V-3 | Reading changes no setting | Save a scene, run a full session, and compare the console state before and after | A-06 |
| V-4 | Each catalogued R entry replies with the documented type, and each conversion matches the console display | Run against the console and record the firmware. Set the "Verified" column. | FR-MIX-03, A-10 |
| V-5 | Subscriptions behave as documented | Measure the `/xremote` and `/meters` lifetime and update rate | A-11 |
| V-6 | Reading during a rehearsal does not disturb the mix, P16, or livestream | Run at the planned rates during a rehearsal, with the engineer watching | A-07 |
| V-7 | The routing and tap points the software reports match the console's routing screen | Compare with the console | FR-MIX-07, A-13 |

V-3 and V-6 need the console outside a service, with the engineer's agreement (P-4).

The [integration test plan](phase-4-integration-test-plan.md) §5 maps each check to the Python fake, the X32 emulator, and the real console. Only results on the real console count as verification.

## 13. Open items

| Item | Tracked as |
| --- | --- |
| Which parameters to read in Phase 4 | OQ-5 |
| Firmware version of the church's console | OQ-8, A-10 |
| Whether the USB port is free | OQ-6, A-12 |
| Whether routing can deliver the needed tap points without touching physical outputs | A-13 |
| Network path to the console | OQ-7, A-17 |
| Reply timeout, retries, and query spacing | §5.1; checked by A-07 |
| What to do when the firmware is not in the verified list (warn, as proposed in §6, or refuse) | D-16 (proposed) |

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created as a draft from R-1 and R-2. No entries verified on the console. |
| 2026-12-21 | Linked open items to OQ-6, OQ-7, and OQ-8. |
| 2026-12-21 | §12 links to the integration test plan. |
