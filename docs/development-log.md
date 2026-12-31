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


## Live dashboard and Mixer

**Status:** Implemented and tested against a simulated X32; not yet run on a real console  
**Branch:** `feature/live-dashboard`

### What was added

- A booth web app (standard-library HTTP server, plain HTML, CSS and JavaScript, works offline) that an iPad can open.
- A Dashboard that listens to the room microphone, compares octave bands with a target curve, and runs in Watch, Suggest or Auto mode through a safety guard with hard limits.
- An OSC client for the X32 (`/xremote` keep-alive, change notifications) and an in-memory simulated console that speaks real OSC, so everything can be tested without hardware.
- A Mixer page: 32 channel strips (name, colour, fader, mute, meter, compressor reduction), main and stream strips, a 100-bin spectrum with peak hold, and a detail panel for the selected channel with preamp gain, a four-band EQ curve with draggable points, and compressor controls.

### Decisions

- Python engine on a booth computer plus a web page, because it has to run on Linux, Mac and iPad.
- Auto mode is never remembered between sessions.
- Preamp gain is locked by default, limited in step and in total drift, and resolved through the console's input routing. Phantom power is not offered.
- Channel fader moves made by people are not treated as external changes to the main mix, so they do not pause Auto.
- Meter data (`/meters/...` blobs) is handled separately from settings so it can never be mistaken for a parameter.

### Protocol notes

Taken from the unofficial X32 OSC protocol document and checked against its worked examples:

- Meters: `/meters/1` is 96 floats (32 inputs, 32 gate reductions, 32 dynamics reductions). `/meters/2` is 49 floats (16 buses, 6 matrices, main L, main R, mono, then dynamics). Floats are little-endian linear amplitude.
- `/meters/15` is 100 little-endian int16 values; dB is value / 256, over 100 log-spaced bins from 20 Hz to 18.66 kHz.
- Preamp gain is `/headamp/000-127/gain` from -12 to +60 dB in 0.5 dB steps (0-31 local, 32-79 AES50-A, 80-127 AES50-B).

### Not verified on real hardware

RTA layout and whether it needs the RTA screen open, the gain-reduction scale, the EQ Q direction, the preamp mapping, and the meter request form. See the README.

### Next steps

1. Run against the real X32 with Hands off on and compare each value with the console's screen.
2. Add gate and low-cut controls to the Mixer.
3. Calibrate the UMIK-1 and tune the target curve in the room.

### Merged from the first version of the dashboard

An earlier, smaller version of the same app existed on GitHub as `feature/live-dashboard`. It was compared with this one. This version already did everything it did, and the console value conversions were identical in both (the old version's scale tests pass unchanged against this one). What was kept from it:

- `setup.sh` and `start.sh`, and the printable startup guide (rewritten for the current screens, with the source in `docs/startup-guide.html`).
- A record of every event in `logs/changes.jsonl`.
- No automatic changes while Main is muted.
- `pyproject.toml` so `pytest` works from the project folder.

Its keep-alive fix (ask the console for `/status` so a quiet console still looks connected) was not needed: this version already sends `/info` every 8 seconds and the console answers it. The old tip was kept as the branch `archive/live-dashboard-v1` before `feature/live-dashboard` was replaced; it can be deleted once nothing more is needed from it.

### Order of service on the Dashboard

Brought the read-only Planning Center code from `feature/service-order-display` into the booth app instead of running a second server: `planning_center/` (client, parsing, offline cache), `app/service_state.py`, `app/service_sync.py` and `app/service_demo.py`, plus `app/pco_settings.py` for `.env`. The panel is `app/static/service.js` and `service.css`; endpoints are `GET /api/service` and `POST /api/service_step` (Previous/Next, refused while following Services LIVE, no PIN needed because it only moves a marker on the screens). The practice-room buttons moved below it. Added `httpx` to the requirements.

Checked read-only against the real Planning Center: the next plan's headers, items, songs and keys parse as the code expects. Not yet checked: Services LIVE, which needs the booth computer's own token.

## Channel EQ help

**Status:** Implemented and tested against a simulated X32; not yet verified on the real board  
**Branch:** `feature/channel-eq`  
**Tests:** 509 passing (`python -m pytest`)

### What was added

- A one-time Channel setup: the app guesses each channel's instrument from its name and a person confirms the list. Channels fed from the USB card (playback) are always left alone.
- A starting EQ (low cut and up to three bands) offered for flat channels, always needing approval. Start fresh offers it for a channel that already has EQ, with before and after.
- Listening to one channel at a time through the console's own analyser (RTA), then suggesting small EQ changes through the existing modes, safety guard and change log.
- Pause channel listening, a Channels section on the Dashboard, and Put everything back covering channels.
- Low cut, channel links and EQ-shaped RTA readings in the simulator, so the whole loop runs in tests.

### Decisions

- Network only: the USB card carries the playback stems, so channels cannot be sent to the booth computer as audio.
- The console has one RTA, so the app saves its setting, borrows it and restores it. Using the spectrum on the Mixer page or the console pauses listening.
- Never touched: preamp gain, phantom power, faders, mutes, pan, routing, sends and dynamics. Channel EQ does not need the room microphone.

### Still to check on site

RTA source numbering and band centres, low cut scaling, where the P16 feed is taken, and which channels the routing marks as playback. The checklist is in the startup guide.

## Board-style Mixer page, fairer room readings and session logs

**Status:** Implemented and tested against a simulated X32; on the real board only the earlier Mixer page has had a first try
**Branch:** `feature/mixer-board`
**Tests:** 610 passing (`python -m pytest`)

### What was added

- A Mixer page laid out like the console: four channel layers and two bus layers, eight strips each (four on a phone), Mute, Solo and Select, Main and Stream on the right, and a panel for the selected strip with EQ, compressor, "Goes to" or "In this bus", and Show spectrum.
- Buses as groups: faders, mute (two taps), solo, EQ and compressor. The assistant never changes a bus.
- Every fader, mute, solo, EQ and compressor change from the page is read back; a refused one is reported and the console's value shown.
- Room readings averaged over about 30 seconds against a live-mix target, a wider "about right" zone (6 dB too much, 8 dB too little), "Listening" until a full window has been heard, 20 seconds before a suggestion, and smaller boxes on the Dashboard.
- A record of each session, uploaded to the private `jtking82/sound-assistant-logs` repository when the app closes.
- `tools/check_x32.py`, to find out on site whether the console takes fader, EQ and compressor changes.

### Decisions

- Which channels go into a bus stays on the console.
- Select on the page does not change the console's selected channel.
- Logs go to a private repository because the code repository is public.

### Still to check on site

- On the real board, faders and mutes from the page worked; EQ and compressor changes did not seem to. The cause is not yet known: run `tools/check_x32.py`.
- Bus addresses, solo numbering, whether the console reports solo changes, and whether it echoes the app's own writes back (which would stop refused changes being reported).
- The room's target balance, which has not been tuned with a recording from the room.

The checklist is in the startup guide, Part F.
