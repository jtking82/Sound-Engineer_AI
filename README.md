# Church Sound AI

An experimental Python project exploring how AI can assist with live church sound engineering.

## Project overview

Church Sound AI is being developed as an audio-analysis and sound-engineering assistant for a live church environment.

The long-term goal is to capture sound in the sanctuary, analyze audio characteristics, communicate with a digital mixing console, identify potential problems, and provide useful recommendations to the sound engineer.

The app runs on a computer in the booth (Linux, Mac or Windows) and serves a web page. Open that page on an iPad or any other browser on the church network. It has two parts:

- **Dashboard.** Listens to the room microphone, shows whether the room sounds balanced, and works in three modes: *Watch* (only shows what it hears), *Suggest* (you tap to apply each change) and *Auto* (small changes inside strict limits: the main and stream mixes, and [channel EQ](#channel-eq)).
- **[Mixer](#mixer-page).** Laid out like the console: channels and buses eight at a time, with faders, mute, solo, meters, EQ and compressor, plus a spectrum like the console's own. The X32 iPad app and the console itself keep working at the same time.

## Goals

- Capture audio from a measurement microphone.
- Measure signal levels and detect digital clipping.
- Analyze frequency content and energy across frequency bands.
- Explore acoustic measurements of the sanctuary.
- Communicate with a Behringer X32 Compact over Ethernet using OSC.
- Combine audio measurements with mixer information.
- Generate practical, explainable sound-engineering recommendations.
- Explore carefully bounded, human-approved mixer adjustments only after the analysis system is reliable.

## Running it

### The easy way (booth computer)

A printable step-by-step guide for volunteers is in [`docs/Sound-Assistant-Startup-Guide.pdf`](docs/Sound-Assistant-Startup-Guide.pdf). In short:

```bash
./setup.sh        # once per computer: installs everything and saves the X32 address, PIN and mic
./start.sh        # every Sunday
./start.sh demo   # practise with a pretend X32 and room
```

Start the X32 first, then the booth computer, then open the address it prints on the iPad. Run this only on the church's private network, and set a PIN so only people who know it can change anything.

### By hand

```bash
pip install -r requirements.txt
python -m app.main --simulate    # practice room: pretend X32 and pretend room, no hardware needed
python -m app.main               # real microphone and real X32
python -m app.main --devices     # list audio devices
pip install -r requirements-dev.txt && python -m pytest    # run the tests
```

| Option (saved, so only needed once) | What it does |
| --- | --- |
| `--x32 ADDRESS` | The X32's IP address (on the console: Setup, Network). |
| `--mic NAME_OR_NUMBER` | The room microphone, by part of its name or its number. |
| `--pin PIN` | PIN needed to make changes from the page (at least 4 characters). |
| `--stream-matrix N` | The X32 matrix that feeds OBS, 1 to 6. |
| `--save-settings` | Save the options above and exit. |
| `--port PORT` | Page port (default 8080). |

All of these can also be changed in Settings on the page. On Linux the microphone needs PortAudio: `sudo apt install libportaudio2`.

Everything the app does is also written, one line per event, to `logs/changes.jsonl` while it runs.

### Session logs

Each time the app runs it also records the session (what the room sounded like, what was suggested and what changed) to a file in `logs/sessions/`. So the app can be improved from real services, `./start.sh` can send that file to the private `jtking82/sound-assistant-logs` repository when the app closes. `./start.sh demo` sends nothing.

**One-time key setup.** Run `./setup.sh` and answer `y` to "Send session logs to the private logs repository?". Make the key at github.com: Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token. Set Expiration to the longest offered: fine-grained tokens expire, and if uploads stop, run `./setup.sh` to enter a new key. For Repository access choose "Only select repositories" and `jtking82/sound-assistant-logs`; under Permissions set Contents to "Read and write". Paste the token when asked (typing is hidden). It is saved in `.env` on the booth computer only.

Stop the app with Ctrl+C and one line says what happened:

| Message | Meaning |
| --- | --- |
| Uploaded the session log. | Done. |
| Uploaded N session logs. | Done. Earlier ones that were waiting went too. |
| No new session log to upload. | Nothing was waiting. |
| Couldn't upload the session log (...); it will be sent next time. | No internet, a slow connection or a GitHub problem. The file is kept. |
| The logs key was refused. Run ./setup.sh to enter a new one. | The token is wrong or has expired. The file is kept. |
| Session logs are kept on this computer. ... | No key is set up. |

Files that have been sent are deleted from the booth computer after 60 days. Files that haven't been sent are never deleted.

## Room readings

The Dashboard judges about the last 30 seconds of sound, not the last moment, and compares it with the balance of a typical live mix (more low end, a softer top). So one loud hit or a quiet bar does not light it up.

- After the sound starts, the headline says **Listening** until it has heard a full 30 seconds, and the boxes stay dark with no words. No tone advice comes before that.
- A pitch range counts as about right until it is more than 6 dB too loud or 8 dB too quiet; then a word appears under its column. Each small box is 2 dB: above the line up to three boxes are green, the fourth amber and the fifth red; below the line, where more is allowed, four are green and the fifth amber.
- A tone problem has to last 20 seconds before it is suggested. The **Too loud** warning, when the loudness is calibrated, takes 3 seconds.

The target balance has not been tuned on this room yet. It can be changed with `target_db` in the settings file.

## Mixer page

**Layers**, as on the console: **Ch 1–8**, **Ch 9–16**, **Ch 17–24**, **Ch 25–32**, **Buses 1–8** and **Buses 9–16**, with ◀ and ▶ to step through them. Eight strips show at a time; on a phone it is four, and each layer comes in two halves. The device remembers the layer. **Main** and **Stream** stay on the right, with a fader and Mute.

**Buses** are for groups of like channels, such as DRUMS, VOCALS or TRACKS: one fader moves the whole group.

**Each strip** has the name and colour from the console, a meter, a fader, **Mute**, **Solo** and **Select**.

- Only the fader's knob moves it, so a stray touch can't. Double-tap the knob for 0 dB.
- A channel mutes with one tap. A bus takes two: the button reads **Tap again to mute**, and the second tap must come within 3 seconds. Unmuting is one tap.
- Solo changes only the console's headphones and monitor speaker. **Clear solo** appears while anything is soloed.

**Select** opens a panel under the faders. It does not change which channel is selected on the console.

| Tab or button | What is there |
| --- | --- |
| **EQ** | Curve and bands: 4 on a channel, 6 on a bus. A channel also has its preamp gain (locked until **Unlock gain to change it**). |
| **Compressor** | On or off, threshold, ratio, attack, release, knee and makeup gain. |
| **Goes to** (channel) | The buses this channel is sent to. Read only. |
| **In this bus** (bus) | The channels sent to this bus. Read only. |
| **Show spectrum** | Points the console's analyser at the selected strip. This pauses the assistant's channel listening. |

**Every change is checked.** A moment after a fader, mute, solo, EQ or compressor change, the app reads the value back. If the console has something else, the page says **The board didn't take that change**, with what was asked and what the console has, and shows the console's value. That message goes away after a few seconds; it is also kept under **What happened** on the Dashboard.

The PIN and **Hands off** cover everything on this page. Which channels go into a bus is still set on the console, and the assistant never changes a bus.

## Channel EQ

The assistant can also help with the EQ on each instrument and vocal channel.

**First time: confirm the channel list.** The assistant reads the channel names from the X32 and guesses what each one is (lead vocal, kick, bass and so on). Check the guesses in **Channel setup**, correct any that are wrong and tap **Confirm**. It needs the PIN if one is set. The list is saved on the booth computer. If a channel is renamed on the console, it is left alone until someone confirms it again. Channels that come from the playback computer (the USB card) are always left alone.

**Starting EQ.** A channel with no EQ yet can be offered a gentle starting EQ for its instrument. Someone has to approve it, even in Auto. A channel that already has EQ is only offered one if you tap **Start fresh**, which shows before and after first.

**Listening.** The console's own analyser (RTA) looks at one channel at a time, and the assistant suggests small changes, usually cuts, when a channel sounds off for its instrument. There is one mode for Main and channels: Watch, Suggest or Auto, and **Hands off** stops both. Watch does not listen to channels at all. Auto does not boost unless that is turned on in Settings. While Main is muted, Auto changes nothing by itself, on Main or channels; channel suggestions still show in Suggest. **Put everything back** restores channels too, including any starting EQ; if Auto was on, the app switches to Suggest so it doesn't redo the same changes. If someone changes a channel's EQ by hand, the assistant holds off on that channel for a minute and starts from the new setting. This does not need the room microphone.

**Using the analyser yourself.** While the assistant listens, the RTA on the console follows it. Tap **Pause channel listening** to get your setting back straight away. Tapping **Show spectrum** on the Mixer page, or choosing a spectrum on the console, pauses listening too, and it starts again 3 minutes later.

**Never touched:** preamp gain, phantom power, faders, mutes, pan, routing, sends, dynamics, and any channel that is set to Leave alone, comes from playback or is not confirmed.

**Not yet verified on the real board.** This has only been tested against the simulated console. Before relying on it, work through the site visit checklist in the [startup guide](docs/Sound-Assistant-Startup-Guide.pdf).

## Order of service from Planning Center

The Dashboard shows the order of service above the practice-room buttons: the previous item, the current one (large) and the next one, with the song key (for example `C → D` when it changes). Scroll it to look ahead; it glides back to the current item after 3 seconds. In practice mode (`./start.sh demo`) it shows a made-up plan, so nothing needs to be set up to try it.

The app only **reads** the plan. It never reads people, rosters or assignments, and never writes to Planning Center.

To connect it for real, on the booth computer only:

1. Sign in to Planning Center and create a Personal Access Token at <https://api.planningcenteronline.com/oauth/applications>. You get an Application ID and a Secret.
2. Copy `.env.example` to `.env` and fill in `PCO_APP_ID` and `PCO_SECRET`. Set `PCO_SERVICE_TYPE` if your service type is not named `Weekend Experience`.
3. Run `./start.sh`. The line under the order says what it is doing: "Following Services LIVE", "Manual — use Prev / Next", or "Offline — showing plan saved at ...".

`.env` and the saved copy of the plan in `data/` are git-ignored, and a test fails if either could ever be committed. Never paste the ID or Secret into chat, an issue or a commit. If one leaks, delete the token on the Planning Center page above and make a new one.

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

Planned architecture:

| Directory | Responsibility |
| --- | --- |
| `app/` | Engine, web server, settings, the Mixer's channel bank, and the web page (`app/static/`) |
| `audio/` | Microphone capture, octave-band analysis, synthetic rooms for testing |
| `mixer/` | X32 OSC client, value conversions, channel and meter decoding, and a simulated console |
| `ai/` | The advisor and channel EQ rules (what to change) and the safety guard (what it may change) |
| `tests/` | Automated tests, all run against the simulated console |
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

## Project structure

```text
Sound-Engineer_AI/
├── app/        engine.py, server.py, channel_bank.py, settings.py, main.py, static/ (the web page)
├── audio/      analyzer.py, frequency_analyzer.py (original experiments), bands.py, sources.py
├── ai/         advisor.py, safety.py
├── tools/      upload_logs.py (session logs), check_x32.py (site visit check)
├── mixer/      x32_client.py, x32_values.py, x32_channels.py, x32_meters.py, x32_simulator.py
├── tests/
├── docs/       development-log.md, Sound-Assistant-Startup-Guide.pdf (source: startup-guide.html)
├── setup.sh, start.sh
└── requirements.txt, requirements-dev.txt
```

## Safety and design principles

1. **Nothing happens by surprise.** Watch only listens. Suggest changes only what you tap. Auto is never remembered between sessions: the app always starts in Suggest.
2. **Hard limits.** Automatic steps are 1 dB. Automatic EQ cuts are limited to 4 dB and boosts to 2 dB. Automatic volume changes are limited to 6 dB down and 2 dB up. Faders can never be raised above +5 dB from the page. At most 12 automatic changes in 10 minutes.
3. **People win.** Touching any control on the main or stream mix, or a channel's EQ, pauses automatic changes to that mix or channel for a minute. While Main is muted, Auto changes nothing by itself, on the mixes or on channels. **Hands off** stops every change, from every screen, at once.
4. **Critical controls are fenced.** Preamp gain is locked until someone unlocks it (it needs the PIN if one is set), moves only in 1 to 3 dB steps, never more than 12 dB from where it started, and locks again after 5 minutes. Phantom power and routing are not offered at all. Channel EQ help never changes preamp gain. Inputs routed from a card or USB get no gain control.
5. **Everything is logged** in plain words, and automatic changes can be undone in one tap.
6. **Test outside live services.** Everything is developed against a simulated console. See the limitations below before using it on a real one.
7. **Document limitations.** Uncalibrated microphones and synthetic signals must not be represented as professional acoustic measurements.

## Current limitations

This project is experimental. **The X32 side is tested against a simulated console written from the unofficial X32 OSC documentation, and has had only a first try on a real desk.** In that try, faders and mutes from the Mixer page worked, but EQ and compressor changes did not seem to do anything, and the cause is not yet known. Run `tools/check_x32.py` on the desk (see the [startup guide](docs/Sound-Assistant-Startup-Guide.pdf), Part F), and try the app with Hands off on, then on a non-critical channel, before relying on it in a service.

Things most likely to need adjusting on real hardware:

- **Spectrum feed.** The layout of the console's RTA data (`/meters/15`) is taken from documentation that its own authors flag as unverified. It is also not confirmed whether the console sends it while the RTA screen is closed, or whether it follows the source chosen in `/-prefs/rta/source`. The spectrum on the Mixer page says when it is still waiting.
- **Channel EQ.** The RTA source numbering and band centres, the low cut scale, and whether channel EQ changes what performers hear in the P16 monitors all need checking on the real desk.
- **Buses and solo.** The bus addresses and the solo switch numbers come from the documentation. Check them on the real desk.
- **Meter request format.** The documentation shows several forms of the `/meters` request. The app tries each in turn until the console answers.
- **Compressor gain reduction.** The scale of the console's gain-reduction meter is not documented. The app assumes a linear gain where 1.0 means no reduction.
- **EQ Q scale** and the **channel to preamp mapping** (local inputs, AES50 stage boxes) are derived from the documentation, not from a real desk.
- Gate, low cut, pan and EQ filter types are shown or left out of the Mixer for now. Only the controls listed above can be changed.
- The target tone curve is an untuned starting point. Without a calibration offset, levels are relative, not dB SPL, and the loudness limit is off.
- YouTube cannot be read or changed by the app. The stream mix is adjusted on the console's matrix that feeds OBS.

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
- [x] Learn and implement frequency-band analysis (octave bands).
- [ ] Calculate energy distribution across frequency ranges.
- [ ] Improve peak detection and ignore numerical noise.
- [x] Add spectrum visualization (Mixer page, from the console's own spectrum).
- [ ] Explore noise and signal-quality measurements.

### Phase 3 — Measurement and room analysis

- [ ] Integrate the miniDSP UMIK-1.
- [ ] Investigate microphone calibration and measurement files.
- [ ] Generate controlled test signals.
- [ ] Measure sanctuary frequency response.
- [ ] Explore room resonances and acoustic issues.

### Phase 4 — X32 integration

- [x] Implement OSC communication (against a simulated console; real-console check still to do).
- [x] Read mixer settings, status, meters and spectrum.
- [x] Document relevant mixer OSC addresses (in the code comments of `mixer/`).
- [ ] Establish network communication with the real X32 Compact and verify the items under Current limitations.

### Phase 5 — Intelligent analysis

- [ ] Develop audio-condition detection.
- [ ] Identify potential feedback risks and frequency buildup.
- [ ] Correlate microphone measurements with mixer information.
- [x] Generate practical sound-engineering recommendations (the advisor).
- [x] Develop an analysis and reporting interface (the dashboard).

### Phase 6 — Controlled automation

- [x] Define strict adjustment boundaries.
- [x] Implement human-approved adjustments.
- [x] Add safeguards and change logging.
- [x] Test in a controlled environment (simulated console).
- [ ] Evaluate reliability before considering live deployment.

## Development philosophy

The project is being built incrementally. Each stage should produce something testable and documented while developing an understanding of the underlying audio engineering and software concepts.

The goal is a practical AI-assisted sound-engineering system that helps engineers understand audio conditions and make better-informed decisions.

**Project status:** Active development  
**Primary language:** Python  
**Development platform:** Linux Mint  
**Target mixer:** Behringer X32 Compact
