# Church Sound AI

An experimental Python project exploring how AI can assist with live church sound engineering.

## Project overview

Church Sound AI is being developed as an audio-analysis and sound-engineering assistant for a live church environment.

The long-term goal is to capture sound in the sanctuary, analyze audio characteristics, communicate with a digital mixing console, identify potential problems, and provide useful recommendations to the sound engineer.

The assistant starts in a monitoring mode, can suggest changes for a person to approve, and can make small automatic changes within strict limits when someone switches that on.

## Goals

- Capture audio from a measurement microphone.
- Measure signal levels and detect digital clipping.
- Analyze frequency content and energy across frequency bands.
- Explore acoustic measurements of the sanctuary.
- Communicate with a Behringer X32 Compact over Ethernet using OSC.
- Combine audio measurements with mixer information.
- Generate practical, explainable sound-engineering recommendations.
- Explore carefully bounded, human-approved mixer adjustments only after the analysis system is reliable.

## Target environment

Development is currently taking place on Linux Mint using Python.

The target church audio environment includes:

| Equipment | Role |
| --- | --- |
| Behringer X32 Compact | Digital mixing console |
| miniDSP UMIK-1 | Planned USB measurement microphone |
| P16 Personal Monitor System | Individual performer monitoring |
| OBS | Livestream production |
| Playback computer | Music stems and playback |
| Main PA system | Sanctuary sound reinforcement |

The sound environment includes vocals, acoustic guitar, bass, live drums, playback stems, and a livestream mix.

Development should not disrupt the existing playback computer, livestream, or live sound operations.

## Running the assistant

The assistant is a Python program that runs on one computer in the booth (Linux Mint or a Mac). It listens to a room microphone, talks to the X32 over the network, and serves a dashboard that any iPad, phone or laptop on the same network can open in a browser. Nothing needs installing on the iPad, and the X32-Mix app keeps working alongside it. Changes made from either one show up in both.

### The easy way

A printable step-by-step guide for volunteers is in [`docs/Sound-Assistant-Startup-Guide.pdf`](docs/Sound-Assistant-Startup-Guide.pdf). In short, on the booth computer:

```bash
./setup.sh        # once per computer: installs everything and saves the X32 address, PIN and mic
./start.sh        # every Sunday
./start.sh demo   # practise with a simulated X32 and room
```

Start the X32 first, then the booth computer, then open the dashboard on the iPad.

### Manual setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Linux Mint the microphone also needs PortAudio: `sudo apt install libportaudio2`.

### Try it without any hardware

```bash
python -m app.main --simulate
```

This starts a built-in simulated X32 Compact and a fake room. Open the address it prints (for example `http://192.168.1.20:8080`) on an iPad, or `http://localhost:8080` on the same computer. A **Simulation** panel lets you make the fake room muddy, harsh, boomy, thin, loud, clipping or silent and watch the assistant respond. The fake room follows the simulated console, so changes the assistant makes really do fix it.

### With the real X32 Compact

```bash
python -m app.main --x32 192.168.1.50 --mic UMIK --pin 2468
```

| Option | What it does |
| --- | --- |
| `--x32 ADDRESS` | The X32's IP address (on the console: Setup, Network). |
| `--mic NAME_OR_NUMBER` | The room microphone, by part of its name or its number. Leave it out to use the computer's default input. |
| `--list-devices` | Lists the audio devices, to find the microphone's name or number. |
| `--stream-matrix N` | The X32 matrix that feeds OBS for the stream (default 1). |
| `--target-level DB` | The room level to aim for. Easier: tap **Use this level as the target** on the dashboard once the room sounds right. |
| `--pin PIN` | Anyone can view the dashboard, but changing anything needs the PIN. Recommended on a shared church network. |
| `--port PORT` | Dashboard port (default 8080). |

The assistant always starts in **Monitor** mode.

### The dashboard

- **Monitor / Suggest / Auto:** Monitor only listens. Suggest proposes changes and waits for someone to tap **Approve**. Auto makes small changes on its own, and asks for confirmation before switching on.
- **Hands off:** always visible. It switches to Monitor and clears every suggestion.
- **Room balance:** eight bars showing whether each part of the sound (boom, bass, mud and so on up to sizzle) is above or below a balanced room. **Show numbers** lists the values.
- **Room level:** the room's level against the target.
- **Mix on the X32:** the Main and stream matrix faders and EQ, with how far each has moved from the starting point. **Undo all changes** puts everything back.
- **Activity:** every change, who or what made it, and why. The same record is saved to `logs/changes.jsonl`.

### What the assistant may change

Only the Main LR fader and the **gain** of the Main LR EQ bands. It never changes EQ frequencies, Q or band types, channel settings, preamp gain, phantom power or routing. It works with the EQ bands already set up on Main, picking the band nearest each problem. If no band is close enough, it says so instead.

Safety limits (in `ai/advisor.py`, `Settings`):

| Limit | Default |
| --- | --- |
| Largest single EQ cut / boost | 1.5 dB / 1.0 dB |
| Largest single fader move | 1.0 dB |
| Total EQ change on any band, from the starting point | 6 dB |
| Total fader change, from the starting point | 4 dB |
| Auto mode: time between moves of one control | 10 s |
| After a person moves a control on the desk or iPad | Left alone for 2 minutes; their setting becomes the new starting point |

The assistant also does nothing when the room is quiet (so it never pushes faders up between songs), while the room microphone is clipping, while Main is muted, or while it isn't connected to the X32.

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests use the simulated console and fake room, so they need no hardware.

## Technical approach

- **Python** for the assistant, with **NumPy** for the FFT analysis and **SoundDevice** for audio capture.
- A small built-in **OSC** encoder and decoder (`mixer/osc.py`) for the X32, which listens on UDP port 10023. The client renews `/xremote` so it hears changes made on the desk or in X32-Mix.
- The Python standard library's HTTP server for the dashboard, which is plain HTML and JavaScript with nothing loaded from the internet.

| Directory | Responsibility |
| --- | --- |
| `app/` | Command line, dashboard web server and page |
| `audio/` | Microphone capture, octave-band analysis, fake room |
| `mixer/` | X32 client, OSC, value conversions, simulated X32 |
| `ai/` | Suggestion rules, safety limits, modes and change log |
| `tests/` | Automated tests |
| `docs/` | Development notes |

`audio/analyzer.py` and `audio/frequency_analyzer.py` are the original first-milestone scripts, kept for reference.

## Project structure

```text
Sound-Engineer_AI/
├── app/
│   ├── main.py            # python -m app.main
│   ├── server.py          # dashboard web server and API
│   └── static/index.html  # the dashboard
├── audio/
│   ├── bands.py           # level, peak, clipping and octave bands
│   ├── capture.py         # microphone capture and device listing
│   ├── synthetic.py       # fake room for testing
│   ├── analyzer.py        # first-milestone script
│   └── frequency_analyzer.py
├── ai/
│   ├── advisor.py         # what to suggest, and the safety limits
│   └── engine.py          # modes, approvals, Auto, undo, change log
├── mixer/
│   ├── osc.py
│   ├── scales.py          # X32 fader / EQ value conversions
│   ├── targets.py         # Main LR and stream matrix addresses
│   ├── x32.py             # X32 client
│   └── simulator.py       # simulated X32 Compact
├── tests/
├── docs/development-log.md
├── requirements.txt
└── requirements-dev.txt
```

## Safety and design principles

1. **Monitor first:** the assistant starts in Monitor mode and never changes the console until someone chooses Suggest or Auto.
2. **Human approval by default:** Suggest mode needs a person to approve each change. Auto is opt-in, confirmed on screen, and always stoppable with Hands off.
3. **Protect critical controls:** preamp gain, phantom power, routing and channel settings are never touched.
4. **People win:** any change made on the desk or the iPad overrides the assistant.
5. **Test outside live services:** use the simulator and rehearsals before relying on Suggest or Auto during a service.
6. **Preserve existing operations:** the assistant must not disrupt playback, livestream production or the existing sound system.
7. **Document limitations:** uncalibrated microphones and synthetic signals must not be represented as professional acoustic measurements.

## Current limitations

This project is experimental and under active development.

- It has only been tested against the simulated X32 and the fake room, not yet the real X32 Compact or a room microphone in the sanctuary.
- Room levels are relative to the microphone's full scale, not calibrated dB SPL. UMIK-1 calibration files are not used yet.
- The stream matrix is shown on the dashboard but not yet adjusted. The room microphone is the wrong reference for the stream, which needs the X32's own meters (planned).
- The balance target is a gentle general-purpose curve, and the rules don't yet detect feedback.

## Roadmap

### Phase 1 — Foundation

- [x] Set up the Python development environment.
- [x] Inspect available audio devices.
- [x] Capture microphone audio.
- [x] Calculate peak and RMS levels.
- [x] Detect digital clipping.
- [x] Generate synthetic test audio.
- [x] Implement FFT frequency analysis.
- [x] Identify strongest frequency components.
- [x] Calculate relative logarithmic magnitude levels.

### Phase 2 — Audio analysis

- [ ] Apply FFT analysis to actual microphone recordings (live capture is written; not yet tried on real hardware).
- [x] Learn and implement frequency-band analysis (octave bands, 63 Hz to 8 kHz).
- [x] Calculate energy distribution across frequency ranges.
- [ ] Improve peak detection and ignore numerical noise.
- [x] Add spectrum visualization (room balance on the dashboard).
- [ ] Explore noise and signal-quality measurements.

### Phase 3 — Measurement and room analysis

- [ ] Integrate the miniDSP UMIK-1.
- [ ] Investigate microphone calibration and measurement files.
- [x] Generate controlled test signals (the fake room).
- [ ] Measure sanctuary frequency response.
- [ ] Explore room resonances and acoustic issues.

### Phase 4 — X32 integration

- [ ] Establish network communication with the real X32 Compact.
- [x] Implement OSC communication.
- [x] Read mixer settings and status (tested against the simulator).
- [x] Document relevant mixer OSC addresses (`mixer/targets.py`, `mixer/scales.py`).
- [x] Build a safe, read-only mixer interface (Monitor mode).

### Phase 5 — Intelligent analysis

- [x] Develop audio-condition detection (mud, harshness, boom, thinness, level, mic overload, silence).
- [ ] Identify potential feedback risks and frequency buildup (frequency buildup done; feedback detection not yet).
- [x] Correlate microphone measurements with mixer information.
- [x] Generate practical sound-engineering recommendations.
- [x] Develop an analysis and reporting interface (the dashboard).

### Phase 6 — Controlled automation

- [x] Define strict adjustment boundaries.
- [x] Implement human-approved adjustments (Suggest mode).
- [x] Add safeguards and change logging.
- [ ] Test in a controlled environment (done against the simulator; next, a rehearsal with the real console).
- [ ] Evaluate reliability before considering live deployment.

## Development philosophy

The project is being built incrementally. Each stage should produce something testable and documented while developing an understanding of the underlying audio engineering and software concepts.

The goal is a practical AI-assisted sound-engineering system that helps engineers understand audio conditions and make better-informed decisions.

**Project status:** Active development  
**Primary language:** Python  
**Development platform:** Linux Mint  
**Target mixer:** Behringer X32 Compact
