# Church Sound AI — Main Specification

| Field | Value |
| --- | --- |
| Status | Living document; kept current with the code |
| Last updated | 2026-12-21 |
| Project phase | Phase 1 (Foundation) complete; Phase 2 not started |
| Primary language | Python 3.12 |
| Development platform | Linux Mint |
| Target mixer | Behringer X32 Compact |
| Companion documents | [main-design.md](main-design.md), [known-issues.md](known-issues.md), [decision-log.md](decision-log.md), [assumption-log.md](assumption-log.md) |

## 1. Purpose

Church Sound AI is an experimental assistant for live church sound engineering. It captures audio, measures signal characteristics, and will eventually read mixer state from a Behringer X32 Compact and produce explainable recommendations for the human sound engineer.

The system is advisory. It does not change mixer settings. Any future control capability must be bounded, logged, and approved by a human before it takes effect.

## 2. Scope

### 2.1 In scope (current)

- Enumerating audio devices on the host computer.
- Capturing a short mono microphone recording and reporting peak level, RMS level, and digital clipping.
- FFT analysis of a synthetic two-tone test signal.

### 2.2 In scope (planned)

- FFT and frequency-band analysis of real recordings.
- Spectrum visualization.
- Measurement-microphone (miniDSP UMIK-1) integration and calibration.
- Room-response measurement of the sanctuary.
- Read-only communication with the X32 Compact over OSC.
- Per-channel audio capture from the X32 USB interface, and estimates of each channel's contribution to the room sound.
- Detection of audio conditions (feedback risk, frequency buildup) and generation of recommendations.
- Later, human-approved and bounded mixer adjustments.

### 2.3 Out of scope

- Unattended or automatic changes to the live mix.
- Control of the playback computer, OBS livestream, or P16 monitor system.
- Presenting uncalibrated readings as calibrated acoustic measurements (dB SPL).

## 3. Users and operating context

### 3.1 Users

| User | Need |
| --- | --- |
| Volunteer or staff sound engineer | Understand audio conditions during rehearsal and services; receive clear, explainable suggestions. |
| Developer | Build and verify features incrementally without affecting live operations. |

### 3.2 Target environment

| Equipment | Role | Integration status |
| --- | --- | --- |
| Behringer X32 Compact | Digital mixing console | Planned (OSC over Ethernet; multitrack audio over USB). Interface defined in [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md) |
| miniDSP UMIK-1 | USB measurement microphone | Planned |
| P16 Personal Monitor System | Performer monitoring | None planned |
| OBS | Livestream production | None planned |
| Playback computer | Music stems and playback | None planned |
| Main PA system | Sanctuary reinforcement | Indirect (measured via microphone) |

Sources in the room: vocals, acoustic guitar, bass, live drums, playback stems, and a livestream mix.

## 4. Design principles and constraints

These principles are binding on every requirement in this document.

| ID | Principle |
| --- | --- |
| P-1 | **Read-only first.** Mixer integration starts by reading settings and status only. |
| P-2 | **Human approval.** Analysis output is a recommendation, never an instruction applied automatically. |
| P-3 | **Protect critical controls.** Preamp gain, phantom power, and routing require extra safeguards beyond ordinary adjustments. |
| P-4 | **Test outside live services.** New features are validated in a controlled setting before any live use. |
| P-5 | **Preserve existing operations.** The software must not disrupt playback, livestream, or the PA. |
| P-6 | **State limitations.** Readings from uncalibrated microphones or synthetic signals are labelled as such. |

## 5. Architecture

The architecture is described in the companion document [main-design.md](main-design.md). It covers system context, the current and target structure, data flow, cross-cutting concerns, deployment, and the technology stack.

In summary, the system today is three independent scripts in `app/` and `audio/`. The target is a layered design: audio input, analysis, mixer state, recommendation, and presentation (proposed, D-11).

## 6. Functional requirements

### 6.1 System inspection (`app/main.py`)

| ID | Requirement | Status |
| --- | --- | --- |
| FR-SYS-01 | The system shall list every audio device reported by the host audio layer, showing index, name, host API name, maximum input channels, maximum output channels, and default sample rate. | Implemented |
| FR-SYS-02 | The system shall show the default input and output device indices. | Implemented |
| FR-SYS-03 | If no devices are reported, the system shall print "No audio devices detected." and stop. | Implemented |
| FR-SYS-04 | The report shall include a timestamp in `YYYY-MM-DD HH:MM:SS` format. | Implemented |

Entry point: `python app/main.py`. Function: `show_audio_devices() -> None`.

### 6.2 Microphone level analysis (`audio/analyzer.py`)

Function: `analyze_microphone(duration=5, sample_rate=44100) -> numpy.ndarray | None`.
Entry point: `python audio/analyzer.py`.

| ID | Requirement | Status |
| --- | --- | --- |
| FR-AUD-01 | The system shall record `duration` seconds of mono `float32` audio at `sample_rate` Hz. Defaults: 5 s, 44,100 Hz. | Implemented |
| FR-AUD-02 | The system shall compute peak level as `max(|x|)`. | Implemented |
| FR-AUD-03 | The system shall compute RMS level as `sqrt(mean(x²))`. | Implemented |
| FR-AUD-04 | The system shall count clipped samples as those with `|x| ≥ 1.0` and report the clipped percentage of total samples. | Implemented |
| FR-AUD-05 | The system shall classify the recording using the first matching rule in Table 6.2-A. | Implemented |
| FR-AUD-06 | On success the function shall return the recording as an array of shape `(duration × sample_rate, 1)`. | Implemented |
| FR-AUD-07 | On any capture error the system shall print `Audio capture failed: <error>` and return `None`. | Implemented |
| FR-AUD-08 | The user shall be able to select the input device. | Planned (device is fixed to index `0`; see KI-1) |
| FR-AUD-09 | The function shall return the computed metrics to the caller, not only print them. | Planned |
| FR-AUD-10 | The system shall report levels in dBFS in addition to linear values. | Planned |
| FR-AUD-11 | The system shall load a recording from an audio file for analysis, returning its samples as `float32` with its sample rate. | Planned |
| FR-AUD-12 | The system shall save a captured recording to an audio file without loss of sample values. | Planned |

**Table 6.2-A — Signal status rules (evaluated in order)**

| Order | Condition | Status text |
| --- | --- | --- |
| 1 | RMS < 0.001 | `TOO QUIET` |
| 2 | Clipping ≥ 1.0 % | `CRITICAL - Excessive clipping` |
| 3 | Clipping > 0 % | `WARNING - Clipping detected` |
| 4 | Otherwise | `CLEAN - No clipping detected` |

### 6.3 Frequency analysis (`audio/frequency_analyzer.py`)

The module is a top-level script with no callable functions. Entry point: `python audio/frequency_analyzer.py`.

| ID | Requirement | Status |
| --- | --- | --- |
| FR-FFT-01 | The system shall generate a 1.0 s test signal at 44,100 Hz: `0.7·sin(2π·440·t) + 0.3·sin(2π·1000·t)`. | Implemented |
| FR-FFT-02 | The system shall compute a real FFT (`numpy.fft.rfft`) and the matching bin frequencies (`rfftfreq`). | Implemented |
| FR-FFT-03 | The system shall compute raw magnitude `|X[k]|` and relative level `20·log10(max(|X[k]|, 1e-10))`. | Implemented |
| FR-FFT-04 | The system shall print the 10 bins with the largest magnitude in descending order, showing frequency (Hz), magnitude, and relative level (dB). | Implemented |
| FR-FFT-05 | The output shall state that dB values are relative and uncalibrated (P-6). | Partial (stated in a code comment, not in printed output) |
| FR-FFT-06 | The analyzer shall accept a captured recording as input instead of only the synthetic signal. | Planned |
| FR-FFT-07 | The system shall report frequency-bin resolution (`sample_rate / N`). | Planned |
| FR-FFT-08 | The system shall compute energy per frequency band. Band definitions are to be decided (see OQ-2). | Planned |
| FR-FFT-09 | Peak reporting shall ignore bins below a noise threshold so numerical noise is not shown as a component. | Planned |
| FR-FFT-10 | The system shall render a spectrum plot. | Planned |
| FR-FFT-11 | The system shall apply a window function before the FFT when analysing real recordings. | Planned |

**Reference result (verified).** With N = 44,100 samples, a sine of amplitude A at an integer frequency produces a bin magnitude of `A·N/2`:

| Frequency | Expected magnitude | Observed |
| ---: | ---: | ---: |
| 440 Hz | 0.7 × 22,050 = 15,435 | 15,435 |
| 1,000 Hz | 0.3 × 22,050 = 6,615 | 6,615 |

The remaining eight of the top-10 bins are numerical noise, which FR-FFT-09 addresses.

### 6.4 Measurement and room analysis

| ID | Requirement | Status |
| --- | --- | --- |
| FR-MEAS-01 | The system shall capture audio from the miniDSP UMIK-1. | Planned |
| FR-MEAS-02 | The system shall load and apply the UMIK-1 calibration file to produce calibrated readings. | Planned |
| FR-MEAS-03 | The system shall generate controlled test signals (for example, sweeps or pink noise) for room measurement. | Planned |
| FR-MEAS-04 | The system shall measure sanctuary frequency response and identify room resonances. | Planned |

### 6.5 Mixer integration (`mixer/`)

| ID | Requirement | Status |
| --- | --- | --- |
| FR-MIX-01 | The system shall connect to the X32 Compact over Ethernet using OSC. | Planned |
| FR-MIX-02 | The system shall read mixer settings and status without writing any value (P-1). | Planned |
| FR-MIX-03 | The project shall document the X32 OSC addresses it uses. | Partial (draft ICD, [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md); no entries verified on the console) |
| FR-MIX-04 | The mixer interface shall prevent writes unless a later, separate requirement explicitly enables them. | Planned |
| FR-MIX-05 | The ICD shall document each X32 write address the project may use, with its access class (write or critical write) and its state. Every write address shall be marked Disabled until a later requirement enables it (D-13). | Partial (draft ICD) |
| FR-MIX-06 | The OSC transport shall check every outgoing message against an allowlist of address and argument types taken from the ICD, and shall not send any message that is not listed as enabled (D-14). | Planned |
| FR-MIX-07 | The system shall read the routing that feeds the USB card outputs and report each capture channel's source and tap point. It shall not change routing (P-3). | Planned |

### 6.6 Analysis and recommendations (`ai/`)

| ID | Requirement | Status |
| --- | --- | --- |
| FR-AI-01 | The system shall detect audio conditions, including feedback risk and frequency buildup. | Planned |
| FR-AI-02 | The system shall correlate microphone measurements with mixer state. | Planned |
| FR-AI-03 | Each recommendation shall include the measurement that triggered it and a plain-language explanation. | Planned |
| FR-AI-04 | The system shall provide an interface for viewing analysis results and recommendations. | Planned |

### 6.7 Controlled automation

| ID | Requirement | Status |
| --- | --- | --- |
| FR-CTL-01 | Any mixer adjustment shall require explicit human approval before it is sent (P-2). | Planned |
| FR-CTL-02 | Adjustments shall be limited to predefined bounds per parameter. | Planned |
| FR-CTL-03 | Critical controls (preamp gain, phantom power, routing) shall need additional confirmation or be excluded (P-3). | Planned |
| FR-CTL-04 | Every adjustment shall be logged with time, parameter, old value, new value, and approver. | Planned |

### 6.8 Per-channel analysis

Microphones alone cannot tell the channels apart. These requirements combine per-channel audio from the X32 USB interface, the channel settings read over OSC, and the room microphone (D-15, proposed). The interface is defined in [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md) §10.

| ID | Requirement | Status |
| --- | --- | --- |
| FR-CHAN-01 | The system shall capture multichannel audio from the X32 USB interface and label each capture channel with its console source and tap point. It shall never send audio to the USB card inputs. | Planned |
| FR-CHAN-02 | The system shall compute the level and spectrum metrics of §6.2 and §6.3 for each captured channel, using the same analysis functions as for the microphone. | Planned |
| FR-CHAN-03 | The system shall estimate each channel's processed signal from its captured signal and the processing settings read over OSC (trim, high-pass, gate, EQ, compressor, fader, mute, pan). | Planned |
| FR-CHAN-04 | The system shall estimate, per frequency band, each channel's contribution to the sound measured by the room microphone, and report the part not explained by any channel. | Planned |

## 7. Non-functional requirements

| ID | Requirement | Status |
| --- | --- | --- |
| NFR-01 | Running any module shall not change system audio routing, mixer state, or other applications' audio (P-5). | Implemented for current modules (they only read devices and record) |
| NFR-02 | Uncalibrated values shall never be labelled dB SPL (P-6). | Implemented |
| NFR-03 | Dependencies shall be pinned to exact versions. | Partial (direct dependencies only; see KI-17) |
| NFR-04 | Recordings and generated audio (`*.wav`, `*.flac`, `*.mp3`, `recordings/`, `audio_output/`) shall not be committed. | Implemented via `.gitignore` |
| NFR-05 | Secrets and local environment files (`.env*`, `*.pem`, `*.key`) shall not be committed. | Implemented via `.gitignore` |
| NFR-06 | Each development stage shall produce something testable and documented. | Partial (documented in `docs/development-log.md`; no automated tests) |
| NFR-07 | Core analysis functions shall be importable and free of side effects at import time, so they can be unit-tested. | Planned (`frequency_analyzer.py` runs on import) |

## 8. Verification

| Area | Method | Result |
| --- | --- | --- |
| Device inspection | Manual run on Linux Mint | Listed built-in analog input, PipeWire, and ALSA devices |
| Level analysis | Manual run with built-in laptop microphone | After lowering ALSA mic boost: peak 0.918268, RMS 0.030342, 0 clipped samples |
| FFT analysis | Manual run with synthetic signal | 440 Hz and 1,000 Hz detected at the expected magnitudes (§6.3) |
| Automated tests | None | `tests/` is empty |

None of these results are calibrated acoustic measurements.

## 9. Known issues

Known issues are tracked in the companion document [known-issues.md](known-issues.md). Requirements in this spec refer to issues by their `KI-N` ID. Decisions and assumptions are recorded in [decision-log.md](decision-log.md) and [assumption-log.md](assumption-log.md).

## 10. Roadmap mapping

| Phase | Requirements | State | Phase spec |
| --- | --- | --- | --- |
| 1 — Foundation | FR-SYS-01–04, FR-AUD-01–07, FR-FFT-01–04 | Complete | [phase-1-foundation.md](../phases/phase-1-foundation.md) |
| 2 — Audio analysis | FR-AUD-08–12, FR-FFT-05–11, NFR-07 | Not started (spec drafted) | [phase-2-audio-analysis.md](../phases/phase-2-audio-analysis.md) |
| 3 — Measurement and room analysis | FR-MEAS-01–04 | Not started | [phase-3-measurement-room-analysis.md](../phases/phase-3-measurement-room-analysis.md) |
| 4 — X32 integration | FR-MIX-01–07, FR-CHAN-01–02 | Not started (spec and ICD drafted) | [phase-4-x32-integration.md](../phases/phase-4-x32-integration.md), [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md) |
| 5 — Intelligent analysis | FR-AI-01–04, FR-CHAN-03–04 | Not started | [phase-5-intelligent-analysis.md](../phases/phase-5-intelligent-analysis.md) |
| 6 — Controlled automation | FR-CTL-01–04 | Not started | [phase-6-controlled-automation.md](../phases/phase-6-controlled-automation.md) |

## 11. Open questions

| ID | Question |
| --- | --- |
| OQ-1 | What is the target platform for deployment in the sanctuary (the Linux development laptop, a dedicated machine, or another host)? |
| OQ-2 | Which frequency bands should FR-FFT-08 use (octave, third-octave, or custom bands aligned with the X32 EQ)? Proposed answer: D-19. |
| OQ-3 | What form should the user interface for FR-AI-04 take (terminal, desktop GUI, or web page)? |
| OQ-4 | Will "AI" in `ai/` mean rule-based detection, a trained model, an LLM, or a combination? |
| OQ-5 | Which X32 parameters are in scope for reading in Phase 4? A starting set is proposed in [phase-4-x32-icd.md](../phases/phase-4-x32-icd.md) §7. |
| OQ-6 | What is the X32 Compact's USB port connected to today (playback computer, OBS, or nothing), and what does each card channel carry? (A-12) |
| OQ-7 | How is the X32 Compact connected to the network (wired or Wi-Fi, direct or through a router), and does it have a fixed IP address? (A-17) |
| OQ-8 | Which firmware version is the church's X32 Compact running? (A-10) |

When a question is answered, record the answer in [decision-log.md](decision-log.md) and remove the question from this table, noting the decision ID in the revision history.

## 12. Glossary

| Term | Meaning |
| --- | --- |
| dBFS | Decibels relative to digital full scale (1.0 for `float32` audio). |
| dB SPL | Sound pressure level in decibels; requires a calibrated microphone. |
| FFT | Fast Fourier Transform; converts a time-domain signal into frequency components. |
| ICD | Interface control document; defines every message and signal exchanged with an external system. |
| OSC | Open Sound Control, the network protocol the X32 uses for remote control. |
| RMS | Root mean square; a measure of average signal level. |
| Tap point | The place in a console channel's processing chain (for example pre-EQ or post-fader) from which a signal is sent to an output. |
| X-USB | The X32 Compact's USB audio expansion card, with up to 32 channels in each direction. |
| Spectral leakage | Energy from one frequency spreading into neighbouring FFT bins when the signal does not fit the analysis window exactly. |

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Initial version, written from the code and documentation at commit `48fa8df`. |
| 2026-12-21 | Linked phase stub specs from §10; added NFR-07 to Phase 2. |
| 2026-12-21 | Marked as a living document with a "Last updated" field. Spec structure is defined in `specs/README.md`. |
| 2026-12-21 | Moved known issues from §9 to `known-issues.md`; §9 now links to it. |
| 2026-12-21 | Moved to `specs/main/` alongside its companion documents. Added links to the decision and assumption logs. |
| 2026-12-21 | Updated §10 links after the phase specs moved to `specs/phases/`. |
| 2026-12-21 | NFR-03 changed from Implemented to Partial; transitive dependencies are not pinned (KI-17). |
| 2026-12-21 | Moved architecture content (§5.1–5.3) to `main-design.md`; §5 now summarises and links to it. |
| 2026-12-21 | Added FR-MIX-05 to FR-MIX-07 and §6.8 per-channel analysis (FR-CHAN-01 to FR-CHAN-04). FR-MIX-03 is Partial with the draft ICD. Updated §2.2, §3.2, §10, and the glossary. Decisions D-12 to D-17. |
| 2026-12-21 | Added OQ-6 (USB port use), OQ-7 (console network), and OQ-8 (console firmware). |
| 2026-12-21 | Added FR-AUD-11 (load a recording from a file) and FR-AUD-12 (save a recording) for Phase 2. Phase 2 spec drafted; OQ-2 has a proposed answer in D-19. |
