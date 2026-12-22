# Church Sound AI — Decision Log

| Field | Value |
| --- | --- |
| Status | Living document; kept current with the project |
| Last updated | 2026-12-21 |
| Companion documents | [main-spec.md](main-spec.md), [main-design.md](main-design.md), [known-issues.md](known-issues.md), [assumption-log.md](assumption-log.md) |

This log records significant project decisions: what was decided, why, and what else was considered. It explains why the main spec looks the way it does.

## How to use this log

- **Recording a decision.** Add a row to the index with the next free `D-NN` ID. Then add a full entry below it. Record decisions that affect requirements, architecture, dependencies, hardware, safety, or process. Skip routine implementation choices.
- **Proposed decisions.** A decision that has not been confirmed by the project owner has the status `Proposed`. Work that depends on it should note that.
- **Changing a decision.** Do not edit an accepted decision's content. Add a new decision and set the old one's status to `Superseded by D-NN`.
- **Answering an open question.** When an open question in the main spec (§11) is answered, record the answer here and cite the `OQ-N` ID in the Context field.
- **Never delete or reuse an ID.**

### Status values

| Status | Meaning |
| --- | --- |
| `Proposed` | Suggested but not yet confirmed by the project owner |
| `Accepted` | In force |
| `Superseded by D-NN` | Replaced by a later decision |
| `Withdrawn` | Abandoned before or after acceptance |

## Index

| ID | Decision | Status | Date |
| --- | --- | --- | --- |
| D-01 | The system is advisory, and mixer access is read-only first | Accepted | 2026-12-11 |
| D-02 | Python with NumPy, SciPy, sounddevice, soundfile, and python-osc | Accepted | 2026-12-11 |
| D-03 | Integrate with the Behringer X32 Compact over OSC on Ethernet | Accepted | 2026-12-11 |
| D-04 | Use the miniDSP UMIK-1 for calibrated measurement | Accepted | 2026-12-11 |
| D-05 | Build in six phases, completed in order | Superseded by D-17 | 2026-12-11 |
| D-06 | Keep specs as tool-neutral Markdown under `specs/` | Accepted | 2026-12-21 |
| D-07 | Share agent instructions through `AGENTS.md`, imported by `CLAUDE.md` | Accepted | 2026-12-21 |
| D-08 | Spec structure: main folder, phase specs, feature folders | Accepted | 2026-12-21 |
| D-09 | Register requirement wording in the main spec; phase and feature specs add acceptance criteria | Proposed | 2026-12-21 |
| D-10 | Add a main design document to `specs/main/` | Accepted | 2026-12-21 |
| D-11 | Target layered architecture | Proposed | 2026-12-21 |
| D-12 | Phase child documents; the X32 ICD is `specs/phases/phase-4-x32-icd.md` | Accepted | 2026-12-21 |
| D-13 | Document X32 write interfaces in the ICD, each marked Disabled | Accepted | 2026-12-21 |
| D-14 | Enforce read-only access with an outgoing-message allowlist in the OSC transport | Proposed | 2026-12-21 |
| D-15 | Estimate per-channel contributions from X32 USB audio, OSC settings, and the room microphone | Proposed | 2026-12-21 |
| D-16 | X32 update strategy: startup snapshot, then `/xremote` and `/meters` subscriptions | Proposed | 2026-12-21 |
| D-17 | Phase order applies to implementation only; spec work may happen in any order | Accepted | 2026-12-21 |
| D-18 | Test X32 integration in three layers: a Python fake, the Maillot X32 emulator, and the real console | Accepted | 2026-12-21 |
| D-19 | Frequency bands: IEC 61260-1 octave bands for reports, third-octave bands on request | Proposed | 2026-12-21 |
| D-20 | Add matplotlib for the spectrum plot, rendering to PNG files only | Proposed | 2026-12-21 |
| D-21 | Use pytest as the test framework | Proposed | 2026-12-21 |
| D-22 | Make `audio/` and `app/` packages and run entry points with `python -m` | Proposed | 2026-12-21 |
| D-23 | Level references and spectrum method: 1.0 RMS reference, Hann-windowed Welch averaging | Proposed | 2026-12-21 |

## Decisions

### D-01 — The system is advisory, and mixer access is read-only first

- **Date:** 2026-12-11
- **Status:** Accepted
- **Context:** The software will run alongside live church services, where a wrong change to the mix is immediately audible to the congregation and the livestream.
- **Decision:** Analysis results are recommendations for the engineer. Mixer integration reads settings only. Any write capability waits until Phase 6 and requires bounds, logging, and human approval.
- **Alternatives considered:** Automatic mixing from the start. Rejected because of the risk to live services.
- **Consequences:** Design principles P-1 to P-6; FR-MIX-02, FR-MIX-04, FR-CTL-01 to FR-CTL-04.
- **Source:** `README.md`, "Safety and design principles".

### D-02 — Python with NumPy, SciPy, sounddevice, soundfile, and python-osc

- **Date:** 2026-12-11
- **Status:** Accepted
- **Context:** The project needs numerical analysis, audio capture and file I/O, and OSC networking.
- **Decision:** Use Python 3.12 with NumPy (FFT), SciPy (future signal processing), sounddevice (capture), soundfile (file I/O), and python-osc (X32). Pin exact versions.
- **Alternatives considered:** Not recorded.
- **Consequences:** `requirements.txt`; NFR-03. sounddevice requires PortAudio on the host.
- **Source:** `README.md`, "Technical approach"; `docs/development-log.md`.

### D-03 — Integrate with the Behringer X32 Compact over OSC on Ethernet

- **Date:** 2026-12-11
- **Status:** Accepted
- **Context:** The X32 Compact is the church's existing mixing console.
- **Decision:** Communicate with it over Ethernet using OSC.
- **Alternatives considered:** Not recorded.
- **Consequences:** Phase 4; FR-MIX-01 to FR-MIX-04; assumptions A-06 and A-07.
- **Source:** `README.md`, "Goals".

### D-04 — Use the miniDSP UMIK-1 for calibrated measurement

- **Date:** 2026-12-11
- **Status:** Accepted
- **Context:** Readings from the built-in laptop microphone are not calibrated and cannot be used as acoustic measurements (P-6).
- **Decision:** Use the miniDSP UMIK-1 USB measurement microphone and its calibration file for measurements.
- **Alternatives considered:** Not recorded.
- **Consequences:** Phase 3; FR-MEAS-01, FR-MEAS-02; assumptions A-03, A-04, A-05.
- **Source:** `README.md`, "Target environment".

### D-05 — Build in six phases, completed in order

- **Date:** 2026-12-11 (roadmap); order confirmed 2026-12-21
- **Status:** Superseded by D-17
- **Context:** The project is being built and learned incrementally, and later phases depend on earlier ones.
- **Decision:** Follow the six-phase roadmap. Do not start a phase until the previous phase's exit criteria are met, unless the project owner decides otherwise.
- **Alternatives considered:** None recorded.
- **Consequences:** Phase specs carry entry and exit criteria; agents work only on the current phase.
- **Source:** `README.md`, "Roadmap"; project owner, 2026-12-21.

### D-06 — Keep specs as tool-neutral Markdown under `specs/`

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** The project may be worked on with different AI coding tools and by people without them.
- **Decision:** Write specs as plain Markdown in `specs/`, with no tool-specific syntax or folders.
- **Alternatives considered:** Tool-specific spec folders (for example, `.kiro/specs/`). Rejected to avoid tying the project to one tool.
- **Consequences:** `specs/README.md` defines the conventions.
- **Source:** Project owner, 2026-12-21.

### D-07 — Share agent instructions through `AGENTS.md`, imported by `CLAUDE.md`

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** Instructions must work in both Kiro and Claude Code without keeping two copies in sync.
- **Decision:** Keep all agent instructions in a root `AGENTS.md`. Kiro loads it automatically. `CLAUDE.md` contains only `@AGENTS.md`, so Claude Code loads it on every version.
- **Alternatives considered:**
  - Separate `.kiro/steering/` and `CLAUDE.md` files: rejected because of duplication.
  - Symlinking `CLAUDE.md` to `AGENTS.md`: rejected because symlinks need extra privileges on Windows and may be checked out as plain text.
- **Consequences:** Claude-only instructions, if ever needed, go below the import in `CLAUDE.md`.
- **Source:** Project owner request, 2026-12-21.

### D-08 — Spec structure: main folder, phase specs, feature folders

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** The project needs a current description of the whole system as well as detailed plans for each phase.
- **Decision:**
  - `specs/main/` holds the main spec and its companion documents: known issues, this decision log, and the assumption log. They are kept current.
  - Each phase has one spec with Requirements, Design, and Tasks sections.
  - Features needing more detail get `specs/features/<feature_name>/` with `requirements.md`, `design.md`, and `tasks.md`.
- **Alternatives considered:** Known issues inside the main spec. Moved out to keep the main spec focused on requirements and current state.
- **Consequences:** `specs/README.md`; `AGENTS.md` "Specs" section.
- **Source:** Project owner, 2026-12-21.

### D-09 — Register requirement wording in the main spec; phase and feature specs add acceptance criteria

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** The main spec must stay current, and the phase specs hold each phase's requirements. Keeping full requirement wording in both places would duplicate it.
- **Decision:** Each requirement's ID, statement, and status live in the main spec. Phase and feature specs refer to the ID and add acceptance criteria and detail.
- **Alternatives considered:** Full wording in phase specs, with only a summary and status in the main spec.
- **Consequences:** New requirements are registered in the main spec first.
- **Source:** Proposed during spec restructuring, 2026-12-21.

### D-10 — Add a main design document to `specs/main/`

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** Architecture was a short section (§5) of the main spec. The project needs a fuller, maintained description of how the whole system is structured.
- **Decision:** Add `specs/main/main-design.md` as a high-level architecture document. Maintain it alongside the other `specs/main/` documents. Move the architecture content out of the main spec into it. This extends D-08, which defined the main folder's contents.
- **Alternatives considered:** Expanding §5 of the main spec. Not chosen, because a separate file keeps requirements and design apart.
- **Consequences:** Main spec §5 now summarises the design and links to it. Phase designs must stay consistent with the main design or update it.
- **Source:** Project owner, 2026-12-21.

### D-11 — Target layered architecture

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** The current build is three independent scripts that mix hardware access, analysis, and printing (KI-2, KI-5, KI-7, KI-13). Later phases add the X32, calibration, and recommendations, and need a structure to fit into.
- **Decision:** Organise the system into these layers, with dependencies pointing downward only:
  - Audio input and OSC transport at the bottom.
  - Analysis and mixer state above them.
  - Recommendation above those.
  - Presentation at the top.
  
  Analysis is pure functions on arrays. Measurements carry their unit and calibration state. Until Phase 6 there is no mixer write path, and the Phase 6 write path will be a separate module. Details are in `main-design.md` §4–5.
- **Alternatives considered:** Keeping independent scripts per task. This is simpler now, but it blocks reuse and testing and makes the read-only guarantee harder to check.
- **Consequences:** Phase 2 restructures `audio/` into importable input and analysis modules. Phase designs refine the layers.
- **Source:** Proposed while writing the main design, 2026-12-21.

### D-12 — Phase child documents; the X32 ICD is `specs/phases/phase-4-x32-icd.md`

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** The X32 interface needs a full interface control document (ICD). It belongs to Phase 4, but it describes the console's interface rather than one feature, so a feature folder does not fit it well.
- **Decision:** A phase spec may have child documents in `specs/phases/`, named `phase-N-<topic>.md` and linked from the phase spec's header and Design section. The X32 ICD is the first: `specs/phases/phase-4-x32-icd.md`. This extends D-08.
- **Alternatives considered:**
  - A feature spec, `specs/features/x32_osc_reader/`, with the ICD in its `design.md`.
  - A new `specs/interfaces/` folder.
- **Consequences:** `specs/README.md` and `AGENTS.md` describe child documents. Child documents follow the same rules as other specs: IDs are registered in the main spec, and each file has a revision history.
- **Source:** Project owner, 2026-12-21.

### D-13 — Document X32 write interfaces in the ICD, each marked Disabled

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** Read-only access is the safety measure for now, not a permanent limit. Writes may be added later as the project matures (Phase 6). The ICD should describe the whole interface once.
- **Decision:** The ICD documents write addresses as well as read addresses. Each write has the access class W (write) or WC (critical write: preamp gain, phantom power, input source, routing) and the state Disabled. Documenting a write does not enable it. Enabling one needs a later requirement, and critical writes also need the FR-CTL-03 safeguards. This is consistent with D-01, which makes access read-only first.
- **Alternatives considered:** Documenting reads only, which would leave later phases without a reference and give the allowlist nothing to reject by name.
- **Consequences:** FR-MIX-05. FR-MIX-04 still applies. The read-only transport does not load W or WC entries.
- **Source:** Project owner, 2026-12-21.

### D-14 — Enforce read-only access with an outgoing-message allowlist in the OSC transport

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** On the X32, a query and a write use the same address. A message with no arguments reads, and the same address with an argument writes. Leaving out "set" functions does not make the transport read-only.
- **Decision:** The transport checks every outgoing message against an allowlist held as data and taken from the ICD. A message is sent only if its address matches an enabled (Read or Subscribe) entry and its argument types match that entry exactly. Read entries allow no arguments. Rejected messages are logged and raise an error.
- **Alternatives considered:**
  - Code review alone. It does not stop a mistake at run time.
  - A blocklist of known write addresses. It fails open for any address nobody listed.
- **Consequences:** FR-MIX-06; ICD §4.2 and check V-1. The allowlist can be unit-tested without a console.
- **Source:** Proposed while writing the ICD, 2026-12-21.

### D-15 — Estimate per-channel contributions from X32 USB audio, OSC settings, and the room microphone

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation of the method)
- **Context:** The project owner wants per-channel metrics, because microphones alone cannot tell the channels apart, and wants to estimate each channel's contribution to the overall sound so recommendations can be more specific.
- **Decision:**
  - Capture per-channel audio from the X32 Compact's X-USB card as a multichannel PortAudio device. The engineer sets the card routing by hand, and the software reads it (FR-MIX-07).
  - Read each channel's processing settings over OSC and model the processing to estimate the processed signal (FR-CHAN-03).
  - Time-align the channels with the room microphone, correct for clock drift, and estimate per band how much of the microphone signal each channel explains. Report the unexplained part (FR-CHAN-04).
  - Phase 2 analysis functions accept multichannel arrays so the same code serves the microphone and the channels.
- **Alternatives considered:**
  - OSC meters only: per-channel levels with no spectrum.
  - Post-fader USB capture only: no processing model is needed, but the raw signal is lost, and it is needed to explain recommendations such as an EQ change.
- **Consequences:** FR-CHAN-01 to FR-CHAN-04; ICD §10; assumptions A-12 to A-16. Phase 4 covers capture and per-channel metrics. Phase 5 covers the model and the contribution estimates.
- **Source:** Goal from the project owner, 2026-12-21. Method proposed in reply.

### D-16 — X32 update strategy: startup snapshot, then `/xremote` and `/meters` subscriptions

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** The mixer snapshot must follow changes the engineer makes, without loading the console or the network (P-5, A-07).
- **Decision:** On connection, identify the console with `/xinfo`, then read a snapshot of the configured parameters by query or `/node`. After that, follow changes with `/xremote` and levels with `/meters`, renewing both every 8 s. If the firmware is not one the ICD has been verified against, continue but mark snapshots `firmware unverified`.
- **Alternatives considered:**
  - Polling only. It is simpler, but the load grows with the number of parameters.
  - Refusing to run on unverified firmware. Safer for data quality, but it blocks first contact with a new firmware. This is still open (ICD §13).
- **Consequences:** ICD §6; assumption A-11.
- **Source:** Proposed while writing the ICD, 2026-12-21.

### D-17 — Phase order applies to implementation only; spec work may happen in any order

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** D-05 said a phase is not started until the previous phase's exit criteria are met. It did not say whether that covered specs. The Phase 4 ICD was written while Phase 2 is current.
- **Decision:** Follow the six-phase roadmap for implementation. Do not implement a phase's work until the previous phase's exit criteria are met, unless the project owner decides otherwise. Requirements, designs, ICDs, and other spec work may be written for any phase at any time. This supersedes D-05.
- **Alternatives considered:** Keeping specs in phase order. This would block designing interfaces, such as the ICD, that affect earlier phases.
- **Consequences:** `AGENTS.md` and `specs/README.md` state the rule. Spec work for a later phase does not need to be recorded as an exception.
- **Source:** Project owner, 2026-12-21.

### D-18 — Test X32 integration in three layers: a Python fake, the Maillot X32 emulator, and the real console

- **Date:** 2026-12-21
- **Status:** Accepted
- **Context:** Phase 4 code must be tested before it reaches the church's console, and console time is limited to sessions outside services (P-4). P.-G. Maillot's open-source X32 emulator implements the full parameter tree, `/node`, and `/xremote`. Reading its source showed limits: it reports model `X32`, emulates firmware 4.06, sends all-zero meters, ignores `/renew`, and cannot simulate faults or USB audio.
- **Decision:**
  - **L1:** a small Python fake in `tests/`, with no third-party code, for every test run. It covers the allowlist, transport logic, faults, and timing.
  - **L2:** the Maillot emulator, run on demand as a separate program from a pinned commit or image digest, for end-to-end protocol tests.
  - **L3:** the real console, for the ICD checks that need hardware. Only L3 results verify ICD entries.
  - Only test helpers outside `mixer/` may write, and only to the fake or the emulator.
- **Alternatives considered:**
  - Fake only: misses protocol details a full parameter tree exposes.
  - Emulator only: cannot test faults, renewal, or meter values, and needs a build step on every run.
  - Real console only: too little access, and riskier.
- **Consequences:** `specs/phases/phase-4-integration-test-plan.md`; Phase 4 tasks 4.3, 4.11, and 4.12; assumption A-18. The emulator is GPL-3.0, so it is run as a separate program and not copied into the repository. It is not a Python dependency, so `requirements.txt` does not change.
- **Source:** Project owner, 2026-12-21, after an assessment of the emulator.

### D-19 — Frequency bands: IEC 61260-1 octave bands for reports, third-octave bands on request

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation; answers OQ-2 if accepted)
- **Context:** FR-FFT-08 needs band definitions (OQ-2). Bands should be familiar to a sound engineer and useful to Phase 5 recommendations.
- **Decision:** Compute band centres and edges with the base-10 formulas of IEC 61260-1. Reports use the 10 octave bands from 31.5 Hz to 16 kHz by default. The 31 third-octave bands from 20 Hz to 20 kHz are available on request. They are the bands of the X32's 31-band graphic EQ, so Phase 5 can refer to them directly. Bands are passed to the analysis as data, so other sets can be added later without changing the analysis code.
- **Alternatives considered:**
  - Third-octave only: finer, but 31 numbers are a lot to read during a rehearsal, and the lowest four bands hold only two or three bins at the default resolution.
  - Named ranges (sub, low, low-mid, and so on): easy to read, but they have no standard edges.
  - Bands aligned with the X32 parametric EQ: that EQ has no fixed bands, since each band's frequency is set by the engineer.
- **Consequences:** Phase 2 design §2.4; FR-FFT-08 acceptance criteria. When accepted, remove OQ-2 from the main spec.
- **Source:** Proposed while drafting the Phase 2 spec, 2026-12-21.

### D-20 — Add matplotlib for the spectrum plot, rendering to PNG files only

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** FR-FFT-10 needs a spectrum plot. No plotting library is in the stack (D-02), and new dependencies need the project owner's agreement.
- **Decision:** Add matplotlib, pinned to an exact version when it is added. Use its object-oriented `Figure` API and write PNG files, so no window or display is needed. Import it only in `app/plot.py`, the presentation layer.
- **Alternatives considered:**
  - A text-only plot in the terminal: no dependency, but too coarse to read a spectrum.
  - An interactive library such as Plotly: more capable, but heavier, and the user interface form is still open (OQ-3).
- **Consequences:** `requirements.txt` gains matplotlib and its dependencies. A-09 must be re-checked. Main design §8.
- **Source:** Proposed while drafting the Phase 2 spec, 2026-12-21.

### D-21 — Use pytest as the test framework

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** There are no automated tests (KI-16). The Phase 2 acceptance criteria are numerical checks on synthetic signals, which suit automated tests. The Phase 4 test plan also needs a framework.
- **Decision:** Use pytest, pinned to an exact version, with tests in `tests/`. Use its `capsys`, `monkeypatch`, and `tmp_path` fixtures to check output, replace `sounddevice` calls, and write temporary files.
- **Alternatives considered:** `unittest` from the standard library. It needs no dependency, but tests are longer to write and it has no equivalent of the fixtures above.
- **Consequences:** `requirements.txt` gains pytest. Closes KI-16 once the first tests are in place. The Phase 4 L1 tests (D-18) use the same framework.
- **Source:** Proposed while drafting the Phase 2 spec, 2026-12-21.

### D-22 — Make `audio/` and `app/` packages and run entry points with `python -m`

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** The CLI in `app/` must import the analysis code in `audio/` (KI-7). Running a file directly (`python app/main.py`) puts only `app/` on the import path, so that import fails.
- **Decision:** Add an empty `__init__.py` to `audio/` and `app/`. Run entry points from the repository root with `python -m app.main <command>`. Later packages (`mixer/`, `ai/`) follow the same pattern when they get code.
- **Alternatives considered:**
  - Editing `sys.path` in each script: fragile, and hides the structure.
  - A `pyproject.toml` with installed console scripts: cleaner commands, but adds packaging work this phase does not need. It can come later.
- **Consequences:** The run commands in `AGENTS.md`, `README.md`, and main spec §6 change. Closes KI-7.
- **Source:** Proposed while drafting the Phase 2 spec, 2026-12-21.

### D-23 — Level references and spectrum method: 1.0 RMS reference, Hann-windowed Welch averaging

- **Date:** 2026-12-21
- **Status:** Proposed (awaiting project owner confirmation)
- **Context:** FR-AUD-10 needs a dBFS convention, and FR-FFT-05 to FR-FFT-11 need spectral levels that are meaningful for real recordings. Phase 1's raw FFT magnitudes depend on the signal length and look like plausible SPL values (KI-11).
- **Decision:**
  - Peak dBFS is `20·log10(peak)`. RMS dBFS is `20·log10(rms)`, so a full-scale sine reads −3.01 dBFS RMS.
  - Spectra use Welch's method (`scipy.signal.welch`) with a Hann window, 50 % overlap, mean removal, and 16,384-sample segments by default.
  - Spectral and band levels use the same reference as RMS dBFS: a mean square of 1.0 reads 0 dB. They are labelled "dB rel. full scale (uncalibrated)".
- **Alternatives considered:**
  - AES17 RMS, where a full-scale sine reads 0 dBFS: common on hardware meters, but the +3.01 dB offset makes square waves and noise read above full scale.
  - A single FFT of the whole recording: finest resolution, but a noisy spectrum that changes from run to run.
  - Amplitude-referenced spectral levels, where a sine of amplitude A reads `20·log10(A)`: tones read their amplitude, but band levels would then need a different reference.
- **Consequences:** Phase 2 design §2.3 and §2.4. FR-FFT-03 wording and the main spec §6.3 reference result change when implemented. SciPy moves from reserved to in use.
- **Source:** Proposed while drafting the Phase 2 spec, 2026-12-21.

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created. Recorded D-01 to D-05 from the README and development log, and D-06 to D-09 from spec setup. |
| 2026-12-21 | Added D-10 (main design document) and D-11 (target layered architecture, proposed). Linked `main-design.md`. |
| 2026-12-21 | Added D-12 (phase child documents), D-13 (documented, disabled writes), D-14 to D-16 (proposed: allowlist, per-channel contributions, update strategy), and D-17 (phase order for implementation only), which supersedes D-05. |
| 2026-12-21 | Added D-18 (three-layer X32 integration testing). |
| 2026-12-21 | Added D-19 to D-23 (proposed) from the Phase 2 draft: frequency bands, matplotlib, pytest, packages and `python -m`, and level references. |
