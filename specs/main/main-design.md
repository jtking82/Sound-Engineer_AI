# Church Sound AI — Main Design

| Field | Value |
| --- | --- |
| Status | Living document; kept current with the code |
| Last updated | 2026-12-21 |
| Companion documents | [main-spec.md](main-spec.md), [known-issues.md](known-issues.md), [decision-log.md](decision-log.md), [assumption-log.md](assumption-log.md) |

This is the high-level architecture of the whole system. It shows how the system is built today and the target structure the phases are working towards. The main spec says *what* the system must do. This document says *how* it is organised to do it. Detailed design for each phase lives in that phase's spec, and must stay consistent with this document or update it.

## 1. Architectural drivers

These shape every design choice below.

| Driver | Source | Effect on the design |
| --- | --- | --- |
| Advisory only, read-only mixer access | P-1, P-2, D-01 | No write path to the mixer exists until Phase 6. Output takes the form of recommendations, never commands. |
| Protect critical controls | P-3 | Preamp gain, phantom power, and routing are excluded from any future write path by design, not only by policy. |
| Do not disturb live operations | P-5 | The system observes: it records audio and reads mixer state. It does not play audio or change system audio settings during normal operation. |
| State limitations | P-6, NFR-02 | Every level value carries its unit and calibration state through the system. |
| Explainable recommendations | FR-AI-03 | Each recommendation keeps a link to the measurements that produced it. |
| Testability | NFR-06, NFR-07 | Analysis is pure computation on arrays, separate from hardware I/O, so it can be tested with synthetic signals. |
| Portability | `AGENTS.md`, KI-1 | Devices are chosen by configuration or name, never by a hard-coded index. |

## 2. System context

```text
                     ┌──────────────────────────────┐
  Sound engineer ◄───┤                              │
  (reads reports,    │       Church Sound AI        │
   approves actions) │   (host computer, Python)    │
                     │                              │
                     └───▲───────────────▲───────▲──┘
                         │ audio         │ OSC   │ USB multitrack audio
                         │ (PortAudio)   │ UDP,  │ console → host only
                         │               │ read  │ (Phase 4)
                         │               │ only  │
                ┌────────┴──────┐   ┌────┴───────┴──────────┐
                │  Microphone   │   │ Behringer X32 Compact │
                │ built-in now; │   └───────────────────────┘
                │ UMIK-1 later  │
                └────────▲──────┘
                         │ sound in the room
                ┌────────┴────────┐
                │ Main PA, band,  │
                │ playback stems  │
                └─────────────────┘

  Not connected, and must not be disturbed: playback computer, OBS livestream, P16 monitors.
```

| External element | Interface | State |
| --- | --- | --- |
| Microphone (built-in) | Host audio stack through PortAudio (`sounddevice`) | In use for development |
| miniDSP UMIK-1 | USB audio through PortAudio, plus a calibration file | Planned, Phase 3 (A-04, A-05) |
| Behringer X32 Compact, control | OSC over UDP on Ethernet, read-only, defined in [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md) | Planned, Phase 4 (A-06, A-07, A-10, A-11, A-17) |
| Behringer X32 Compact, audio | X-USB card outputs captured through PortAudio, console to host only (ICD §10) | Planned, Phase 4 (A-12, A-13) |
| Sound engineer | Console output now; final interface undecided (OQ-3) | Console output only |
| Playback computer, OBS, P16 | None | Out of scope (main spec §2.3) |

## 3. Current architecture (as built)

Phase 1 delivered three independent scripts. They share no code and do not import one another.

| Directory | Responsibility | State |
| --- | --- | --- |
| `app/` | Entry point and system inspection | `main.py`: lists audio devices |
| `audio/` | Audio capture and signal analysis | `analyzer.py`: capture with level and clipping metrics. `frequency_analyzer.py`: FFT of a synthetic signal |
| `mixer/` | X32 communication and mixer state | Empty placeholder |
| `ai/` | Condition detection and recommendations | Empty placeholder |
| `tests/` | Automated and manual tests | Empty placeholder |
| `docs/` | Development log and notes | `development-log.md` |
| `specs/` | Specifications | Main folder, phase specs, feature specs |

```text
app/main.py ───────────────► sounddevice.query_devices() ──► console

audio/analyzer.py ─────────► sounddevice.rec(device=0) ──► peak / RMS / clipping ──► console
                                                          └► returns raw recording

audio/frequency_analyzer.py ► synthetic signal ──► numpy.fft.rfft ──► top-10 bins ──► console
                              (runs at import)
```

Characteristics of the current build:

- The directories are not Python packages (no `__init__.py`), so modules cannot import one another (KI-7).
- Results are printed rather than returned (KI-2), and `frequency_analyzer.py` runs when imported (KI-5).
- Hardware I/O and analysis are combined in the same function (`analyze_microphone`).

## 4. Target architecture

The target is a layered design. Each layer depends only on the layers below it. **Status: proposed (D-11).** Phase designs will refine it, and any change to the layering must be recorded here.

```text
┌───────────────────────────────────────────────────────────────┐
│ Presentation        app/     console now; UI per OQ-3          │
├───────────────────────────────────────────────────────────────┤
│ Recommendation      ai/      condition detection, evidence-    │
│                              linked recommendations (Phase 5)  │
├──────────────────────────────┬────────────────────────────────┤
│ Analysis            audio/   │ Mixer state        mixer/      │
│ levels, spectrum, bands,     │ read-only snapshot of X32      │
│ calibration (pure functions) │ parameters (Phase 4)           │
├──────────────────────────────┼────────────────────────────────┤
│ Audio input         audio/   │ OSC transport      mixer/      │
│ device selection, capture,   │ python-osc client, no write    │
│ overflow detection           │ methods exposed                │
└──────────────────────────────┴────────────────────────────────┘
        ▲ PortAudio                       ▲ UDP/Ethernet
     microphone                        X32 Compact
```

### 4.1 Components

| Component | Location | Responsibility | Introduced |
| --- | --- | --- | --- |
| Audio input | `audio/` | Choose a device by configuration or name. Capture audio and report capture problems such as overflows (KI-9). Load and save recordings as audio files (FR-AUD-11, FR-AUD-12). Return the samples with their sample rate and source. Multichannel capture from the X32 USB card, input only (FR-CHAN-01). | Exists in part; reworked in Phase 2; multichannel in Phase 4 |
| Analysis | `audio/` | Pure functions from samples to measurements: peak, RMS, dBFS, clipping, spectrum, band energy. No hardware access and no printing. Accepts `(samples, channels)` arrays and returns results per channel (D-15). | Phase 1 (partial), Phase 2 |
| Channel processing model | `audio/` | Pure functions that apply a model of an X32 channel's processing (trim, high-pass, gate, EQ, compressor, fader, mute, pan) to a raw channel signal. Settings are passed in as plain values (FR-CHAN-03, A-14). | Phase 5 |
| Calibration | `audio/` | Load a microphone calibration file and apply it. Mark results as calibrated only when it has been applied. | Phase 3 |
| Test-signal generation | `audio/` | Generate controlled signals for room measurement. Playback only with the engineer's agreement (P-4, P-5). | Phase 3 |
| OSC transport | `mixer/` | Send OSC queries and subscriptions and receive replies from the X32. Exposes no method that sets a value, and checks every outgoing message against the ICD allowlist, because reads and writes share addresses (FR-MIX-04, FR-MIX-06, D-14). | Phase 4 |
| Mixer state | `mixer/` | Turn OSC replies and pushed changes into a read-only snapshot of selected parameters (OQ-5, D-16). Report the source and tap point of each USB capture channel (FR-MIX-07). | Phase 4 |
| Contribution estimation | `ai/` | Time-align modelled channel signals with the room microphone and estimate each channel's contribution per band, with the unexplained remainder (FR-CHAN-04, A-15, A-16). | Phase 5 |
| Recommendation | `ai/` | Detect conditions from measurements and the mixer snapshot. Produce recommendations, each linked to its evidence. The approach is undecided (OQ-4). | Phase 5 |
| Presentation | `app/` | Entry points and output for the engineer, including the spectrum plot written to a file (FR-FFT-10). | Exists (console); plot in Phase 2; Phase 5 decides the final form |
| Controlled adjustment | `mixer/` (separate module) | Bounded, approved, logged writes. Critical controls excluded. Built only after FR-MIX-04 is explicitly superseded. | Phase 6 |

### 4.2 Dependency rules

- Analysis does not import audio input, the mixer, or presentation code. It takes arrays and returns values.
- The channel processing model takes settings as plain values. It does not import `mixer/`; the caller passes snapshot values in.
- The recommendation layer reads measurements and mixer snapshots. It does not talk to hardware directly.
- Presentation coordinates the other layers and is the only layer that prints.
- Until Phase 6, the codebase contains no code path that writes to the mixer. The Phase 6 write path is a separate module, so the read-only modules stay read-only.

## 5. Data flow (target)

```text
Microphone ──► Audio input ──► room samples ──────► Analysis ──► room measurements ─────────┐
                                    │                                                        │
X32 USB ─────► Audio input ──► channel samples ───► Analysis ──► channel measurements ──────┤
                                    │                                                        │
                                    ▼                                                        │
                          Channel processing model ──► Contribution estimation ──► contributions ─┤
                                    ▲                   (also uses room samples)             │
                                    │                                                        ▼
X32 OSC ─────► OSC transport ─► Mixer state ──► mixer snapshot ──────────────────────► Recommendation
                                                                                             │
                                                         recommendations + evidence ◄────────┘
                                                                     │
                                                                     ▼
                                                        Presentation ──► engineer
```

Today only the first part of the top row exists: microphone, capture, and level analysis, ending in printed output.

### 5.1 Key data concepts

These are the kinds of data passed between layers. Their exact fields are defined in phase designs.

| Concept | Carries | Produced by |
| --- | --- | --- |
| Recording | Samples (`float32`, −1.0 to 1.0), sample rate, device, capture problems | Audio input |
| Measurement | Value, unit (linear, dBFS, relative dB, or dB SPL), calibration state | Analysis |
| Channel recording | Samples for each X32 capture channel, sample rate, and each channel's console source and tap point | Audio input, labelled from mixer state |
| Mixer snapshot | Selected X32 parameter values, with the time they were read, staleness, and whether the firmware is verified | Mixer state |
| Contribution estimate | Per channel and band, the estimated share of the room microphone signal, the unexplained remainder, and the alignment used | Contribution estimation |
| Recommendation | Condition found, suggested action, supporting measurements and snapshot values | Recommendation |

Every measurement carries its unit and calibration state, so the presentation layer cannot show an uncalibrated value as dB SPL (P-6, NFR-02, KI-11).

## 6. Cross-cutting concerns

| Concern | Approach |
| --- | --- |
| Safety | No mixer write path before Phase 6; critical controls are never writable (P-1 to P-3). Write messages are documented in the ICD as Disabled (D-13), and the OSC transport sends only allowlisted reads and subscriptions (D-14). The software never changes routing and never sends audio to the X32 USB card inputs. Audio playback happens only in Phase 3 test-signal work, with agreement. |
| Error handling | Capture errors, analysis errors, and capture quality problems (overflows) are reported separately (KI-9, KI-13). Analysis is never run on a failed capture without a warning. |
| Configuration | Input device, sample rate, and mixer address come from configuration. Mixer addresses and any credentials go in an untracked `.env`. |
| Logging | Phase 6 logs every adjustment (FR-CTL-04). Earlier phases log to the console. |
| Testing | Analysis is tested with synthetic signals of known content. Hardware-dependent code is kept thin so most logic is testable without devices. Mixer code is tested in three layers: a Python fake, the Maillot X32 emulator run as a separate program, and the real console (D-18, [phase-4-integration-test-plan.md](../phases/phase-4-integration-test-plan.md)). Only test helpers outside `mixer/` write, and only to the fake or emulator. No framework is chosen yet (KI-16). |
| Portability | No hard-coded device indices or OS paths. Linux needs the system PortAudio library (KI-18). |

## 7. Deployment

| Aspect | Current | Target |
| --- | --- | --- |
| Host | Linux Mint development laptop | Undecided (OQ-1) |
| Runtime | Python 3.12 virtual environment | Same, unless OQ-1 requires otherwise |
| Audio | Built-in microphone through PipeWire/ALSA | UMIK-1 over USB (Phase 3) |
| Network | None | Same LAN as the X32 Compact (Phase 4; A-07, A-17) |
| Console audio | None | USB connection to the X32 Compact's X-USB card, if the port is free (Phase 4; A-12) |

## 8. Technology stack

Pinned in `requirements.txt` (D-02, NFR-03).

| Package | Version | Layer | Use |
| --- | --- | --- | --- |
| numpy | 2.5.5 | Analysis | Numerical work and FFT |
| scipy | 1.18.1 | Analysis | Reserved for future signal processing (unused) |
| sounddevice | 0.5.6 | Audio input | Device enumeration and capture (PortAudio) |
| soundfile | 0.14.0 | Audio input | Reserved for audio file I/O (unused) |
| python-osc | 1.10.3 | OSC transport | Reserved for X32 communication (unused) |

## 9. Gaps between current and target

Phase assignments for these issues are kept in [known-issues.md](known-issues.md) and are not repeated here.

| Gap | Tracked as |
| --- | --- |
| Modules cannot import one another | KI-7 |
| Capture and analysis combined; results printed, not returned | KI-2, KI-13 |
| FFT script runs on import and analyses only synthetic data | KI-5 |
| Device fixed to index 0 | KI-1 |
| Capture overflows ignored | KI-9 |
| Measurements carry no unit or calibration state | KI-11 |
| No tests | KI-16 |
| `mixer/` and `ai/` empty | Main spec §6.5, §6.6 (Phases 4 and 5) |

## 10. Related records

- **Decisions:** D-01 (advisory, read-only), D-02 (technology stack), D-03 (X32 over OSC), D-04 (UMIK-1), D-11 (target layering, proposed), D-13 (documented, disabled writes), D-14 (allowlist, proposed), D-15 (per-channel contributions, proposed), D-16 (X32 update strategy, proposed), D-19 to D-23 (Phase 2 bands, plotting, tests, packages, and level references, proposed).
- **Assumptions:** A-01 to A-07, A-10 to A-17.
- **Interfaces:** [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md).
- **Open questions:** OQ-1 (host), OQ-3 (user interface), OQ-4 (recommendation approach), OQ-5 (X32 parameters).

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created. Moved module layout, data flow, and dependencies from main spec §5. Added context, target layering (proposed, D-11), cross-cutting concerns, deployment, and gap analysis. |
| 2026-12-21 | Added the X32 USB audio interface and the ICD to the context, the channel processing model and contribution estimation components, the allowlist, channel data concepts, and the console audio deployment row (D-13 to D-16). |
| 2026-12-21 | Testing row now describes the three-layer mixer test approach (D-18). |
| 2026-12-21 | Audio input now covers loading and saving recordings, and presentation covers the spectrum plot, from the Phase 2 draft. Linked D-19 to D-23. |
