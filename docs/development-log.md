# Development Log

## Initial milestone — Development environment and basic audio analysis

**Status:** Completed initial implementation  
**Platform:** Linux Mint  
**Language:** Python 3.12

### Environment setup

Created the project workspace and Python virtual environment. Installed the initial dependencies:

- python-osc
- NumPy
- SciPy
- SoundDevice
- SoundFile

Created the initial application directories: `app/`, `audio/`, `mixer/`, `ai/`, and `tests/`.

### Audio device inspection

Implemented `app/main.py` to enumerate audio devices, host APIs, input/output channel counts, default sample rates, and the current default input/output device.

The built-in analog audio device was identified as an available two-channel input. PipeWire and ALSA default devices also appeared in the device list as audio interfaces.

### Microphone capture and signal levels

Implemented `audio/analyzer.py` to capture five seconds of mono audio at 44.1 kHz and calculate:

- Peak absolute sample value.
- RMS level.
- Number of samples at or above full scale.
- Clipping percentage.

Initial tests showed clipping. Inspection of ALSA mixer controls identified the internal microphone boost and input level. Reducing those controls eliminated detected clipping in a subsequent test.

One successful test reported:

- Peak: 0.918268
- RMS: 0.030342
- Clipped samples: 0
- Clipping percentage: 0.0000%

These measurements are from the built-in microphone and are useful for software development. They are not calibrated acoustic measurements.

### Synthetic frequency analysis

Implemented `audio/frequency_analyzer.py` to generate a one-second signal at a 44.1 kHz sample rate containing two sine waves:

- 440 Hz at amplitude 0.7.
- 1,000 Hz at amplitude 0.3.

Applied NumPy's real FFT, calculated the frequency bins, measured the magnitudes, and displayed the ten largest components.

The expected frequency components were detected:

| Frequency | FFT magnitude |
| ---: | ---: |
| 440 Hz | 15,435 |
| 1,000 Hz | 6,615 |

Converted the raw magnitudes to a logarithmic scale using (20 \log_{10}(A)), with a small numerical floor to avoid taking the logarithm of zero.

The displayed values are relative raw FFT levels. They are not calibrated dB SPL or calibrated dBFS readings.

### Next development steps

1. Calculate and explain FFT frequency-bin resolution.
2. Implement frequency-band energy analysis.
3. Apply FFT analysis to captured microphone audio.
4. Improve peak detection so numerical noise is not reported as meaningful components.
5. Add visualization.
6. Later integrate the UMIK-1 measurement microphone and investigate calibration.
7. Begin read-only X32 OSC communication after the audio-analysis foundation is established.

## Milestone — Service order display (Planning Center)

**Status:** Built and tested with made-up data; waiting for a live check on the booth computer
**Design:** `docs/superpowers/specs/2026-12-19-service-order-display-design.md`
**Plan:** `docs/superpowers/plans/2026-12-19-service-order-display.md`

### What was built

- `planning_center/`: a read-only Planning Center Services client.
  - It picks today's plan, or the next upcoming one, for a service type chosen by name.
  - It reads the plan's items. Headers become section names, trailing colons are trimmed, and songs get their keys, including key changes.
  - It reads Services LIVE's current item.
  - It saves the last good plan to a git-ignored `data/` folder.
- `dashboard/`: a FastAPI server, started with `python -m dashboard`.
  - A background sync re-reads the plan every 5 minutes.
  - It polls LIVE every 2 seconds from 2 hours before the first service time until 1 hour after the last.
  - It holds the shared current position, so every screen agrees.
  - Demo mode (`--demo`) shows a made-up plan.
- The dashboard page:
  - A dark, three-row window (previous, current, next), with the current item shown as a bright "spotlight" row.
  - Free scrolling, returning to the current item 3 seconds after the last touch.
  - A plain-language status line, and Previous / Next buttons that are greyed out while following LIVE.

### Testing

- 93 automated tests (pytest) cover:
  - parsing, plan selection, the LIVE window, the client (with mocked HTTP) and the cache
  - current-item rules, offline handling, the API endpoints
  - a privacy guard that fails if credentials, emails, `.env` or the saved plan could be committed
- The page was checked in a headless browser at iPad, desktop and phone sizes:
  - the three-row window keeps its height
  - long titles are truncated
  - the current row stays centered
  - the list returns to the current item after 3 seconds, and not before

### Limitations and next steps

1. Run on the booth computer with a real Personal Access Token. Confirm that the plan, sections and keys match Planning Center.
2. Outside a service, step through Services LIVE on a plan and confirm the dashboard follows. Also confirm what LIVE returns when nobody is running it.
3. Items are read as one page of up to 100, which is far more than a normal plan has.
4. The live frequency spectrum, with blue / green / yellow / red level colors, is a separate, later piece.
