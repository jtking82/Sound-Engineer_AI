# Church Sound AI — Known Issues

| Field | Value |
| --- | --- |
| Status | Living document; kept current with the code |
| Last updated | 2026-12-21 |
| Companion documents | [main-spec.md](main-spec.md), [main-design.md](main-design.md), [decision-log.md](decision-log.md), [assumption-log.md](assumption-log.md) |

This document tracks defects, gaps, and places where the code and the specs disagree. Requirements and their status live in the main spec. This document records what is wrong or missing and which phase will fix it.

## How to use this document

- **Adding an issue.** Add a row to "Open issues" with the next free `KI-N` ID. Record what is wrong, the requirements it affects, the phase that will fix it (or `Unassigned`), and the date found.
- **Assigning an issue.** When a phase or feature takes on an issue, set its Phase column. Cite the issue ID in the task that fixes it, for example `- [ ] 2.1 Make the input device selectable (FR-AUD-08, KI-1)`.
- **Closing an issue.** Move its row to "Closed issues". Set the status to `Resolved` (fixed and verified) or `Won't fix` (accepted as-is), and record how it was fixed or why it was accepted.
- **Never delete or reuse an ID.**

## Open issues

| ID | Issue | Affects | Phase | Found |
| --- | --- | --- | --- | --- |
| KI-1 | `analyze_microphone` hard-codes `device=0`. Index 0 is not guaranteed to be an input device, and the index differs across hosts and operating systems. | FR-AUD-08 | 2 | 2026-12-21 |
| KI-2 | Metrics are printed but not returned, so other modules cannot consume them. | FR-AUD-09 | 2 | 2026-12-21 |
| KI-3 | The status rules check `TOO QUIET` before clipping, so a recording with low RMS but some clipped samples is reported as `TOO QUIET`. | FR-AUD-05 | 2 | 2026-12-21 |
| KI-4 | Clipping uses `\|x\| ≥ 1.0`. Some drivers or converters saturate slightly below full scale, which this test would miss. | FR-AUD-04 | Unassigned | 2026-12-21 |
| KI-5 | `frequency_analyzer.py` runs at import time and only analyses the synthetic signal. | FR-FFT-06, NFR-07 | 2 | 2026-12-21 |
| KI-6 | FFT magnitudes are not normalised and no window is applied. Results are correct for the synthetic signal (integer frequencies, 1 s length) but real recordings will show spectral leakage. | FR-FFT-11 | 2 | 2026-12-21 |
| KI-7 | Modules are not packages, so cross-module imports (for example, `app` calling `audio`) are not set up. | Architecture (main design §3) | 2 | 2026-12-21 |
| KI-8 | `show_audio_devices` does not handle errors from the audio layer (for example, PortAudio not installed). | FR-SYS-01 | Unassigned | 2026-12-21 |
| KI-9 | `analyze_microphone` ignores the return value of `sd.wait()`. That value reports input overflows, which mean samples were dropped. A recording with gaps is analysed and reported as valid. | FR-AUD-01 | 2 | 2026-12-21 |
| KI-10 | `frequency_analyzer.py` builds its time axis with `np.linspace(0, duration, sample_rate, ...)`, so it always generates `sample_rate` samples whatever the duration. Any duration other than 1.0 s changes the real sample rate, while `rfftfreq` still assumes `sample_rate`, so every reported frequency is wrong. The sample count should be `int(sample_rate * duration)`. | FR-FFT-01, FR-FFT-02 | 2 | 2026-12-21 |
| KI-11 | Printed FFT levels are labelled only "dB", with no note that they are relative and uncalibrated. Because the magnitudes are not normalised, the test tones print as about 83.8 dB and 76.4 dB, which look like plausible SPL readings. This conflicts with principle P-6. | FR-FFT-05, P-6 | 2 | 2026-12-21 |
| KI-12 | The signal status does not consider headroom. Any recording with no samples at full scale is `CLEAN`, including the logged test with a peak of 0.918 (about −0.7 dBFS). For an advisory tool, this can tell the engineer that a dangerously hot input is fine. | FR-AUD-05 | Unassigned | 2026-12-21 |
| KI-13 | The single `try` block in `analyze_microphone` covers both capture and analysis. A bug in the analysis code, or an empty recording, is reported as "Audio capture failed", which hides the real cause. | FR-AUD-07 | 2 | 2026-12-21 |
| KI-14 | RMS is calculated without removing any DC offset. An input with a DC offset reads a higher RMS than its actual audio content, which can also keep a silent input from being reported as `TOO QUIET`. | FR-AUD-03 | Unassigned | 2026-12-21 |
| KI-15 | The top-10 list always prints 10 bins. For the test signal, eight of them are numerical noise but are presented as frequency components. | FR-FFT-04, FR-FFT-09 | 2 | 2026-12-21 |
| KI-16 | There are no automated tests and no test framework, so a regression such as KI-10 would go unnoticed. The `tests/` folder holds only a placeholder. | NFR-06 | 2 | 2026-12-21 |
| KI-17 | The environment is not fully reproducible. Only direct dependencies are pinned, and their own dependencies (`cffi`, `pycparser`, `typing-extensions`) are not, so NFR-03 is only partly met. The required Python version is not declared in the repository either, even though NumPy 2.5.5 and SciPy 1.18.1 require Python 3.12 or later. | NFR-03, D-02 | Unassigned | 2026-12-21 |
| KI-18 | `README.md` is out of date. It has no setup or run instructions. It does not mention that Linux needs a system PortAudio library, since the Linux `sounddevice` wheel does not bundle one. Its project-structure diagram omits `specs/`, `AGENTS.md`, and `CLAUDE.md`. | Documentation | Unassigned | 2026-12-21 |

## Closed issues

| ID | Issue | Status | Resolution or reason | Closed |
| --- | --- | --- | --- | --- |
| _None yet_ | | | | |

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Created by moving KI-1 to KI-8 out of main spec §9. Added Phase and Found columns. |
| 2026-12-21 | Moved to `specs/main/`. Linked the decision and assumption logs. |
| 2026-12-21 | Added KI-9 to KI-18 from a second review of the code, dependencies, and documentation. |
| 2026-12-21 | KI-17: updated wording after NFR-03 was changed to Partial in the main spec. |
| 2026-12-21 | Linked `main-design.md`; KI-7 now points to its §3. |
| 2026-12-21 | Assigned KI-9, KI-10, KI-13, and KI-16 to Phase 2, whose draft rewrites the code they affect. |
