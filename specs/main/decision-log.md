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
| D-05 | Build in six phases, completed in order | Accepted | 2026-12-11 |
| D-06 | Keep specs as tool-neutral Markdown under `specs/` | Accepted | 2026-12-21 |
| D-07 | Share agent instructions through `AGENTS.md`, imported by `CLAUDE.md` | Accepted | 2026-12-21 |
| D-08 | Spec structure: main folder, phase specs, feature folders | Accepted | 2026-12-21 |
| D-09 | Register requirement wording in the main spec; phase and feature specs add acceptance criteria | Proposed | 2026-12-21 |
| D-10 | Add a main design document to `specs/main/` | Accepted | 2026-12-21 |
| D-11 | Target layered architecture | Proposed | 2026-12-21 |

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
- **Status:** Accepted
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

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created. Recorded D-01 to D-05 from the README and development log, and D-06 to D-09 from spec setup. |
| 2026-12-21 | Added D-10 (main design document) and D-11 (target layered architecture, proposed). Linked `main-design.md`. |
