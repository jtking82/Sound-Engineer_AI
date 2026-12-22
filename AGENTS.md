# Agent Instructions — Church Sound AI

Instructions for AI coding agents working in this repository. Keep this file short and tool-neutral; it is shared by every agent.

## Project

Church Sound AI is an experimental Python assistant for live church sound engineering. It captures audio, measures level, clipping, and frequency content, and will later read state from a Behringer X32 Compact over OSC and give the engineer explainable recommendations. It is advisory only.

- Overview and roadmap: `README.md`
- Requirements and current state: `specs/main/main-spec.md`
- X32 interface (OSC and USB audio): `specs/phases/phase-4-x32-icd.md`
- Known issues, decisions, and assumptions: `specs/main/known-issues.md`, `decision-log.md`, `assumption-log.md`
- Per-phase specs: `specs/phases/phase-*.md`
- Development history: `docs/development-log.md`

Read the main spec before changing behaviour. Phase 1 is complete; Phase 2 (audio analysis of real recordings) is next.

## Safety rules (must follow)

These come from the project's design principles (main spec §4). Do not work around them, even if asked in passing. Stop and confirm with the user first.

1. **Never write to the mixer.** Code in `mixer/` must be read-only. Do not send OSC messages that set values on the X32 unless a spec requirement explicitly allows it and the user confirms. Write addresses in `specs/phases/phase-4-x32-icd.md` are documented but Disabled. On the X32, any parameter address sent with an argument is a write.
2. **Never touch critical controls.** Preamp gain, phantom power, and routing are off-limits for any write path.
3. **Do not play audio.** Do not run code that sends test signals to an output device without the user's explicit agreement. It could reach the sanctuary PA.
4. **Do not disturb live systems.** Leave the playback computer, OBS livestream, P16 monitors, and system audio settings alone.
5. **Label uncalibrated values.** Never call a reading dB SPL unless it comes from a calibrated microphone with its calibration file applied. FFT dB values in this project are relative.
6. **Recommendations are advisory.** Output must not be phrased or wired as an automatic instruction to change the mix.

## Layout

| Path | Contents |
| --- | --- |
| `app/main.py` | Audio device inspector (entry point) |
| `audio/analyzer.py` | Microphone capture, peak, RMS, clipping |
| `audio/frequency_analyzer.py` | Synthetic two-tone FFT (script, runs on import) |
| `mixer/` | Planned read-only X32 OSC interface (empty) |
| `ai/` | Planned condition detection and recommendations (empty) |
| `tests/` | Empty; no test framework chosen yet |
| `specs/` | Specifications |
| `docs/` | Development log |

The directories are not Python packages yet (no `__init__.py`). Modules are run as scripts.

## Commands

Run from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

python app/main.py                 # list audio devices
python audio/analyzer.py           # record 5 s from device 0 and report levels
python audio/frequency_analyzer.py # FFT of the synthetic 440 Hz + 1 kHz signal
```

`audio/analyzer.py` opens the microphone. Ask before running it.

## Environment

- Python 3.12. Primary development platform is Linux Mint (PipeWire/ALSA).
- Code should also run on Windows and macOS where practical. Do not hard-code device indices or OS-specific paths in new code.
- `sounddevice` needs PortAudio installed on the host.

## Code conventions

- Follow the style of the existing modules: plain functions with a one-line docstring, `snake_case`, f-strings, NumPy for numerical work.
- Audio is `float32` in the range −1.0 to 1.0; full scale is 1.0.
- New analysis code should be importable without side effects and should return results to the caller rather than only printing them (NFR-07, FR-AUD-09).
- Pin any new dependency to an exact version in `requirements.txt`, and ask before adding one.
- Do not commit recordings or generated audio (`*.wav`, `*.flac`, `*.mp3`, `recordings/`, `audio_output/`). They are gitignored.
- Never commit secrets. Mixer IP addresses or credentials belong in an untracked `.env`.

## Specs

Full conventions are in `specs/README.md`. The essentials:

```text
specs/
├── main/                        Living documents; keep all five current
│   ├── main-spec.md             Requirements and current state of the whole system
│   ├── main-design.md           High-level architecture: current and target
│   ├── known-issues.md          Defects, gaps, and code/spec mismatches (KI-N)
│   ├── decision-log.md          Significant decisions and their reasons (D-NN)
│   └── assumption-log.md        Assumptions and their validation status (A-NN)
├── phases/phase-N-<name>.md     Requirements, design, and tasks for one phase
├── phases/phase-N-<topic>.md    Child document of a phase (e.g. phase-4-x32-icd.md)
└── features/<feature_name>/     Detailed spec for one feature within a phase
    ├── requirements.md
    ├── design.md
    └── tasks.md
```

**Main spec.** Registers every requirement (ID, statement, status) and describes scope, principles, and roadmap as they are now. Keep it current in the same change as the code. Update it when a requirement's status changes, a requirement is added or withdrawn, entry points or function signatures in §6 change, or a phase changes state. Bump its "Last updated" field each time.

**Main design.** `specs/main/main-design.md` is the high-level architecture: system context, the current build, the target layers and dependency rules, data flow, cross-cutting concerns, deployment, and the technology stack. Keep it current in the same change as the code. Update it when modules, layers, interfaces between layers, data flow, external interfaces, deployment, or dependencies change, and when phase work closes a gap in its §9. Phase and feature designs must fit within it. If one needs to change the architecture, update the main design in the same change and record the decision. Bump its "Last updated" field each time.

**Known issues.** `specs/main/known-issues.md` is the only place issues are tracked. Each issue has a `KI-N` ID, the requirements it affects, the phase that will fix it (or `Unassigned`), and the date found. When you find a defect or a code/spec mismatch, add it there. When you fix one, move it to "Closed issues" with how it was fixed, in the same change as the fix. Cite the ID in the task that fixes it. Bump its "Last updated" field each time.

**Decision log.** `specs/main/decision-log.md` records decisions that affect requirements, architecture, dependencies, hardware, safety, or process. It does not record routine implementation choices. When you make or propose such a decision, add it as `Proposed` and ask the user to confirm it. Only the user can move a decision to `Accepted`. Never edit an accepted decision. Record a new one that supersedes it. When the user answers an open question (main spec §11), record the answer here and remove the question from the main spec.

**Assumption log.** `specs/main/assumption-log.md` tracks what the project takes as true without full proof, and how each item is validated. When a requirement or design depends on something unproven, add it as `Unvalidated`, with how to validate it and the phase that must do so. When you test or check an assumption, record the dated evidence and update its status and "Last checked" date. If an assumption is invalidated, open a known issue or propose a decision for it in the same change, and link them. Before closing a phase, confirm that every assumption assigned to it is `Validated` or has been dealt with.

**Phase specs.** Each has three sections: Requirements (IDs in scope, acceptance criteria, entry and exit criteria), Design, and Tasks (a checklist numbered `<phase>.<n>`, each task citing requirement IDs).

**Phases are implemented in order.** Implement only the current phase, which is the lowest-numbered phase that is not Complete. Do not implement work from a later phase until the current phase's exit criteria are met, unless the user explicitly says otherwise. Record that decision in both phase specs. Spec work for any phase may happen at any time (D-17).

**Phase child documents.** A phase may have child documents in `specs/phases/`, named `phase-N-<topic>.md`, for material such as an ICD (D-12). Link each from the phase spec's header and Design section.

**Feature specs.** When part of a phase needs more detail, create `specs/features/<feature_name>/` (lowercase, underscores) with `requirements.md`, `design.md`, and `tasks.md`. Each feature belongs to one phase. Link it from that phase spec's Design section, and add one phase task that points to the feature's `tasks.md` rather than copying its tasks.

**Rules for all specs:**

- Register new requirements in the main spec first. Phase and feature specs refer to them by ID and add acceptance criteria.
- Never renumber or reuse any ID (requirement, issue, decision, or assumption). Retire a requirement by setting its status to `Withdrawn`.
- Check off a task only after its code is in place and its acceptance criteria have been verified.
- If code and spec disagree, record it in `specs/main/known-issues.md` rather than quietly changing either.
- Add a revision-history row to every spec file you change.
- Record completed milestones and measured results in `docs/development-log.md`.

## Commits

Match the existing history: one logical change per commit, an imperative sentence-case subject with no prefix and no trailing period. For example: `Add microphone level and clipping analyzer`.
