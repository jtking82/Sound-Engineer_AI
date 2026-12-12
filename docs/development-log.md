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
