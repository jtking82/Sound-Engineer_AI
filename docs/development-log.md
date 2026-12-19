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

## Second milestone: live mix assistant with dashboard

**Status:** Working against the simulated X32 and a fake room; not yet tested on the real console
**Branch:** `feature/live-dashboard`

### Goal

Listen to the room through a microphone, compare the sound with a balanced room, and help keep the house mix balanced on the X32 Compact, so the operator can focus on the stream mix. Volunteers use it from an iPad, phone or laptop browser, with three modes: Monitor, Suggest (a person approves each change) and Auto (small automatic changes within limits).

### Design decisions

- **Booth computer plus browser.** The Python program runs on the Linux Mint machine (or a Mac) and serves a web dashboard. iPads can't run the Python code, but any browser on the network can open the dashboard, so Windows works too.
- **Direct OSC connection to the X32.** The X32 accepts several network clients at once, so the X32-Mix iPad app keeps working, and each sees the other's changes. The client renews `/xremote` every 8 seconds to hear changes made elsewhere. It also asks for `/status`, because the X32 doesn't answer `/xremote`, and without a reply a quiet console would look disconnected.
- **Stream mix as a matrix.** The stream reaches OBS through an X32 matrix (Matrix 1 by default, `--stream-matrix` to change it). It's shown on the dashboard but not yet adjusted: the room mic hears the PA and the room, not the stream, so stream adjustments need the X32's own meters. YouTube's API reports stream health but can't read or change audio.
- **Only gain on existing EQ bands.** The assistant changes the Main fader and the gain of the Main EQ bands, picking the band nearest the problem. It never changes frequencies, Q, band types, channels, preamp gain, phantom power or routing.
- **People win.** A change made on the desk or the iPad becomes the new starting point for that control, and the assistant leaves the control alone for 2 minutes.

### What was built

- `mixer/`: OSC codec, X32 value conversions (the four-segment fader curve, EQ gain, frequency and Q scales), the X32 client and a simulated X32 Compact.
- `audio/bands.py`: level, peak, clipping and octave-band analysis. A full-scale 1 kHz sine reads −3.0 dB in the 1 kHz band, as expected for an RMS measurement.
- `audio/capture.py`: continuous capture from a microphone chosen by name or number (no more hardcoded `device=0`).
- `audio/synthetic.py`: a fake room (balanced, muddy, harsh, boomy, thin, loud, clipping, silent) that follows the simulated console's Main fader and EQ.
- `ai/advisor.py` and `ai/engine.py`: the suggestion rules, safety limits, modes, Hands off, undo and change log.
- `app/`: the command line, web server (with an optional PIN) and dashboard.

### Results

- 77 automated tests pass, covering the OSC codec, conversions, client and simulator (including iPad-style changes in both directions), audio analysis, every safety rule and the web API.
- End-to-end run with `--simulate`: a muddy room produced a suggestion to cut 250 Hz by 1.5 dB. After it was approved, Auto mode made one more 1.5 dB cut 10 seconds later, then reported "Sounds balanced" and stopped. Hands off returned to Monitor.

### Next development steps

1. Connect to the real X32 Compact in Monitor mode and check that fader and EQ readings match the console.
2. Try live capture with the built-in mic, then the UMIK-1, including its calibration file.
3. Read the X32's meters so the stream matrix can be balanced too.
4. Add feedback detection (narrow, growing peaks).
5. Tune the target curve and limits during a rehearsal before using Suggest or Auto in a service.
