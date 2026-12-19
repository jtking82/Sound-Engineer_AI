# Church Sound AI

An experimental Python project exploring how AI can assist with live church sound engineering.

## Project overview

Church Sound AI is being developed as an audio-analysis and sound-engineering assistant for a live church environment.

The long-term goal is to capture sound in the sanctuary, analyze audio characteristics, communicate with a digital mixing console, identify potential problems, and provide useful recommendations to the sound engineer.

The project will begin with monitoring and recommendations. It will not make automatic mixer changes during early development. Any future control capability will be introduced gradually, with testing, safeguards, and human approval.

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

## Technical approach

The initial implementation uses:

- **Python** for application development.
- **NumPy** for numerical calculations and FFT processing.
- **SciPy** for future signal-processing work.
- **SoundDevice** for audio capture.
- **SoundFile** for audio file handling.
- **python-osc** for planned X32 communication.
- **FastAPI** and **uvicorn** for the web dashboard served from the booth computer.
- **httpx** for read-only Planning Center access.

Planned architecture:

| Directory | Responsibility |
| --- | --- |
| `app/` | Main application and system inspection |
| `audio/` | Audio capture and signal analysis |
| `mixer/` | Planned X32 communication and mixer information |
| `ai/` | Planned analysis and recommendations |
| `dashboard/` | Web dashboard served from the booth computer |
| `planning_center/` | Read-only Planning Center Services access |
| `tests/` | Automated and manual tests |
| `docs/` | Development notes and project documentation |

## Current implementation

### Development environment

- [x] Created a Python virtual environment.
- [x] Installed the initial dependencies.
- [x] Created the project directory structure.
- [x] Inspected available audio input and output devices.

### Audio capture and signal levels

The microphone analyzer in `audio/analyzer.py` currently:

- Captures a five-second audio sample.
- Calculates peak level and RMS level.
- Counts samples at or above digital full scale.
- Calculates the percentage of clipped samples.
- Reports a basic signal status.

Initial testing used the development computer's built-in microphone. Linux audio controls were inspected and adjusted to reduce input clipping.

### Frequency analysis

The frequency analyzer in `audio/frequency_analyzer.py` currently:

- Generates a synthetic one-second audio signal containing 440 Hz and 1,000 Hz tones.
- Computes a real-valued Fast Fourier Transform (FFT).
- Calculates the corresponding frequency bins.
- Measures raw FFT magnitudes.
- Identifies the ten strongest frequency bins.
- Converts the raw magnitudes to relative logarithmic levels.

The test signal uses amplitudes of 0.7 at 440 Hz and 0.3 at 1,000 Hz. The analyzer correctly identifies both frequencies.

### Service order display (Planning Center)

The dashboard shows the order of service from Planning Center Services, so whoever is running sound can see at a glance where the service is and what's coming next.

- **Three-row window:** the previous item, the current item (larger and highlighted) and the next item.
- **Each row** shows its section from the plan (Worship Set, Message, Response Time, and so on) and the item's title. Songs also show their key. A key change shows as `C → D`.
- **Scrolling:** you can scroll through the whole order. The list returns to the current item 3 seconds after you stop touching it.
- **Services LIVE:** when someone is stepping through LIVE, the dashboard follows along on its own and the Previous / Next buttons are greyed out.
- **Without LIVE:** use **Previous / Next**. They only change this dashboard, never Services LIVE for the rest of the team.
- **Offline:** if the internet drops, the dashboard keeps showing the last saved copy of the plan and says when it was saved.

The dashboard only reads from Planning Center. It never changes plans, and it never reads people, rosters or assignments.

#### Setup on the booth computer

1. In Planning Center, create a **Personal Access Token** at <https://api.planningcenteronline.com/oauth/applications>. Use an account that can view the service plans.
2. Copy the example settings file and paste in the Application ID and Secret:

   ```bash
   cp .env.example .env
   ```

   `.env` is git-ignored. **Never commit it, paste it in chat, or share it.** Anyone with the token can read your Planning Center data.
3. Set `PCO_SERVICE_TYPE` in `.env` to the name of the service type to show, as it's spelled in Planning Center.
4. From the project folder, install and start:

   ```bash
   pip install -r requirements.txt
   python -m dashboard
   ```

5. On the iPad (or any computer on the same network), open `http://<booth-computer-IP>:8000`.

To try the screen without a token, run `python -m dashboard --demo`. It shows a made-up plan.

#### Privacy

No personal information and no credentials go into this repository. The test suite includes a guard (`tests/test_privacy.py`) that fails if:

- `.env` or the saved plan (`data/`) could be committed, or
- any file looks like it contains a key, token or email address.

Run `pytest` before every push.

## Project structure

```text
Sound-Engineer_AI/
├── app/
│   └── main.py
├── audio/
│   ├── analyzer.py
│   └── frequency_analyzer.py
├── ai/
├── dashboard/
│   ├── server.py
│   ├── settings.py
│   ├── state.py
│   ├── sync.py
│   └── static/
├── docs/
│   ├── development-log.md
│   └── superpowers/
├── mixer/
├── planning_center/
│   ├── cache.py
│   ├── client.py
│   ├── models.py
│   └── parse.py
├── tests/
├── .env.example
├── .gitignore
├── README.md
├── pytest.ini
└── requirements.txt
```

## Safety and design principles

1. **Read-only first:** Initial mixer integration will read settings and status rather than change them.
2. **Human approval:** Analysis results are recommendations, not automatic instructions to alter the live mix.
3. **Protect critical controls:** Preamp gain, phantom power, routing, and other critical settings require additional safeguards.
4. **Test outside live services:** New features must be validated in a controlled environment before live use.
5. **Preserve existing operations:** Development must not disrupt playback, livestream production, or the existing sound system.
6. **Document limitations:** Uncalibrated microphones and synthetic signals must not be represented as professional acoustic measurements.

## Current limitations

This project is experimental and under active development.

- Frequency analysis has so far been tested with generated audio, not calibrated sanctuary measurements.
- Microphone capture has been tested using the development computer's built-in microphone.
- The planned UMIK-1 has not yet been integrated.
- X32 Ethernet and OSC communication have not yet been implemented.
- Room-response analysis and AI-generated recommendations are future goals.
- The current FFT decibel values are relative raw-magnitude conversions. They are not calibrated dB SPL measurements or a calibrated dBFS spectrum.
- The Services LIVE following was built from Planning Center's API documentation. It still needs to be confirmed against a real LIVE session, outside a service.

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

- [ ] Apply FFT analysis to actual microphone recordings.
- [ ] Learn and implement frequency-band analysis.
- [ ] Calculate energy distribution across frequency ranges.
- [ ] Improve peak detection and ignore numerical noise.
- [ ] Add spectrum visualization.
- [ ] Explore noise and signal-quality measurements.

### Phase 3 — Measurement and room analysis

- [ ] Integrate the miniDSP UMIK-1.
- [ ] Investigate microphone calibration and measurement files.
- [ ] Generate controlled test signals.
- [ ] Measure sanctuary frequency response.
- [ ] Explore room resonances and acoustic issues.

### Phase 4 — X32 integration

- [ ] Establish network communication with the X32 Compact.
- [ ] Implement OSC communication.
- [ ] Read mixer settings and status.
- [ ] Document relevant mixer OSC addresses.
- [ ] Build a safe, read-only mixer interface.

### Phase 5 — Intelligent analysis

- [ ] Develop audio-condition detection.
- [ ] Identify potential feedback risks and frequency buildup.
- [ ] Correlate microphone measurements with mixer information.
- [ ] Generate practical sound-engineering recommendations.
- [ ] Develop an analysis and reporting interface.

### Phase 6 — Controlled automation

- [ ] Define strict adjustment boundaries.
- [ ] Implement human-approved adjustments.
- [ ] Add safeguards and change logging.
- [ ] Test in a controlled environment.
- [ ] Evaluate reliability before considering live deployment.

## Development philosophy

The project is being built incrementally. Each stage should produce something testable and documented while developing an understanding of the underlying audio engineering and software concepts.

The goal is a practical AI-assisted sound-engineering system that helps engineers understand audio conditions and make better-informed decisions.

**Project status:** Active development  
**Primary language:** Python  
**Development platform:** Linux Mint  
**Target mixer:** Behringer X32 Compact
