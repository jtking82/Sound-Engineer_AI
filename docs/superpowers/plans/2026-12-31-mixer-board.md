# Board-style Mixer Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the Mixer page to work like the X32 Compact. Eight strips at a time, layer buttons for channels and buses, Mute/Solo/Select on every strip, a selected-strip panel with EQ, compressor and bus membership, and every change checked against the board.

**Architecture:**
- **Backend:** `app/channel_bank.py` grows from channels to "strips", meaning channels and buses. It gets bus reads and writes, solo, send lists, and a read-back check after each write.
- **Console layer:** `mixer/x32_channels.py` gets the bus addresses and solo numbering.
- **Simulator:** `mixer/x32_simulator.py` gets buses, sends, solo, and an option to ignore chosen writes.
- **Page:** `app/static/mixer.js` / `mixer.css` / the Mixer part of `index.html` get the new layout. They reuse the existing fader, slider, EQ curve and send queue.

**Tech Stack:** Python 3 standard library server, OSC over UDP via python-osc, pytest, plain HTML/CSS/JS (no libraries), Playwright for page checks.

**Spec:** `docs/superpowers/specs/2026-12-31-mixer-board-design.md`

## Global Constraints

- Branch `feature/mixer-board`. Full suite: `python3 -m pytest -q`. All tests must pass, with no reruns.
- **Layers:** `Ch 1–8`, `Ch 9–16`, `Ch 17–24`, `Ch 25–32`, `Buses 1–8`, `Buses 9–16`, plus ◀ ▶ that wrap around.
  - Eight strips per layer; four below 700 px wide, where the layers step in halves.
  - The chosen layer is remembered in `localStorage`.
- **Strips:** each shows a name (or "Ch 5" / "Bus 3" when the board's name is empty), the board's colour, a meter, a fader with its dB value, and Mute, Solo and Select. Mute is red and solo is yellow when on.
- **Main and Stream** are pinned on the right with fader and Mute only.
- **Bus addresses:** `/bus/NN/config/name`, `/config/color`, `/mix/fader`, `/mix/on`, `/eq/on`, `/eq/{1..6}/{type,f,g,q}`, `/dyn/...`. Bus meters are values 0–15 of `/meters/2`.
- **Sends:** `/ch/NN/mix/MM/on`, `/ch/NN/mix/MM/level`, MM = 01–16. A channel feeds a bus when the send is on and its level is above −90 dB. Sends are read only for the selected strip, and are never written.
- **Solo:** `/-stat/solosw/NN`, 0/1. NN is 01–32 for channels and 49–64 for buses 1–16.
- **Protections:**
  - The PIN is needed for every change, including solo.
  - Hands off blocks every change from this page.
  - The fader ceiling, the preamp gain lock and the existing EQ hand-change hold for channels stay.
  - The assistant never writes buses.
- **Bus mute:** the first tap arms it ("Tap again to mute"); a second tap within 3 s mutes. Unmuting is one tap. Channel mute stays one tap.
- **Clear solo** appears in the layer bar while anything is soloed.
- **Read-back:** after a change from this page, read the value back from the board about 0.3 s after the control settles. If it differs (within the console's resolution), show "The board didn't take that change" with what was asked, and show the board's real value. Report within about 1 s.
- **Spectrum:** it moves into the selected panel behind a "Show spectrum" button. Pressing it points the analyser at the selected strip and calls `listener.person_used_rta`.
- **Selection:** Select in the app never changes the board's selected channel.
- **Text:** plain words, sentence case, the real minus sign "−". Text from the server goes in only via `textContent`.

## Review Focus

1. **A fader drag or slider sweep sends many writes.** Only the last value must be read back. Intermediate values must never be reported as refused. Pinned in Task 1.
2. **A person moves the same control on the board** right after a change from the app. If the board pushes a newer value for that address (`/xremote`) before the read-back, the read-back is skipped. The person wins, and no "didn't take" message appears. Pinned in Task 1.
3. **Unnamed buses and channels** show "Bus 3" / "Ch 5", never an empty label. Pinned in Task 2 (backend) and Task 4 (page).
4. **Switching layers while a bus mute is armed** disarms it, so the next tap on another layer can't mute a different bus. Pinned in Task 4.
5. **The board goes offline:** bus and solo changes are refused with the existing "Can't reach the console right now." message, and no read-back message appears. Pinned in Task 2.

---

### Task 1: Check every Mixer page change against the board

**Files:**
- Modify: `app/channel_bank.py` (`set_param`, plus a new read-back helper), `mixer/x32_simulator.py` (option to ignore writes), `app/static/mixer.js` (show the message).
- Create: `tools/check_x32.py`. This is the board check script already given to the user, committed for the site visit; take it from `/tmp/claude-0/s/323248927042/scratchpad/mixbug/check_x32.py`.
- Test: `tests/test_channel_bank.py`.

**Interfaces:**
- Produces:
  - `X32Simulator(..., ignore_writes: tuple[str, ...] = ())`: writes whose address starts with any of these prefixes are dropped. They aren't stored, logged in `received` or broadcast.
  - `ChannelBank.refused() -> list[dict]`: recent refused changes, newest first, at most 10. Each is `{"address", "label", "asked", "board", "time"}`, where `label` is plain text such as "Ch 5 EQ band 2 gain".
  - `snapshot()["refused"]` is the same list, limited to the last 60 s.
  - Each refused change also adds an activity-log event (`kind="warning"`): "The board didn't take a change to Ch 5 EQ band 2 gain (asked −3.0 dB, board has 0.0 dB)."
- Read-back rules:
  - One pending check per address. A new write to the same address replaces it, so only the last value is checked.
  - The check runs about 0.3 s after the last write, through `engine.spawn`. It uses `client.get(address, timeout=0.6)`.
  - If a console push for that address arrives after our write (hook into the engine's console-change path), the check is cancelled.
  - "Same" uses the console's resolution: `mixer.x32_channels.setting_tolerance(address)` for f/q/hpf, 0.002 for faders and gains, and exact for ints.
  - No answer from the board means no message; it's logged only.
  - This applies to every target this page writes: channel, main, stream and (from Task 2) bus and solo.

- [ ] **Step 1: Write the failing tests** (simulator Rig as in `tests/test_channel_bank.py`)
  - `test_a_refused_eq_change_is_reported`: `X32Simulator(ignore_writes=("/ch/05/eq",))`. `set_param("channel", 5, "eq2_g", -3)` returns ok. Within 2 s, `refused()` has one entry with `label` "Ch 5 EQ band 2 gain" and the board's value, and the event log holds the warning.
  - `test_an_accepted_change_is_not_reported`: the same without `ignore_writes`. After 1.5 s, `refused()` is empty.
  - `test_only_the_last_value_of_a_sweep_is_checked`: 20 writes to `eq2_g` from −10 to −3 within 0.4 s on a normal simulator. Nothing is refused, and exactly one `get` of that address is sent after the last write (count via `sim.received`, or a spy on `client.get`). Review Focus 1.
  - `test_a_person_on_the_board_wins`: write `fader` −10 on channel 5 from the page, then immediately `sim.set_local("/ch/05/mix/fader", <0 dB raw>)`. Nothing is refused. Review Focus 2.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest -q tests/test_channel_bank.py -k "refused or accepted or sweep or person_on_the_board"`
Expected: FAIL (`ignore_writes` unknown, `refused` missing).

- [ ] **Step 3: Implement the simulator option, the read-back helper and `refused()`.** On the page, `mixer.js` shows each new `refused` entry once as a toast, and lets the next poll show the board's real value by clearing that control's local hold. Add `tools/check_x32.py`, with a one-line usage comment at the top.

- [ ] **Step 4: Run the focused tests, then the full suite**

Run: `python3 -m pytest -q tests/test_channel_bank.py tests/test_mixer_server.py && python3 -m pytest -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/channel_bank.py mixer/x32_simulator.py app/static/mixer.js tools/check_x32.py tests/test_channel_bank.py
git commit -m "Check every Mixer page change against the board"
```

---

### Task 2: Buses, solo and sends in the backend and simulator

**Files:**
- Modify: `mixer/x32_channels.py`, `mixer/x32_simulator.py`, `app/channel_bank.py`, `app/server.py`.
- Test: `tests/test_channels.py`, `tests/test_channel_bank.py`, `tests/test_mixer_server.py`.

**Interfaces:**
- Produces, in `mixer/x32_channels.py`:
  - `BUSES = range(1, 17)`, `BUS_EQ_BANDS = range(1, 7)`, `bus(n) -> str` (`"/bus/NN"`).
  - `solo_address(kind: str, n: int) -> str`: `kind` is "channel" (n 1–32 → `/-stat/solosw/01..32`) or "bus" (n 1–16 → `/-stat/solosw/49..64`). Raises `ParamError` otherwise.
  - `send_addresses(ch: int, bus: int) -> tuple[str, str]`: `(/ch/NN/mix/MM/on, /ch/NN/mix/MM/level)`.
  - `encode(param, value, fader_ceiling_db, bands=4)`: accepts `eq{1..bands}_{f,g,q}`. `is_valid_param(param, bands=4)` likewise. Channels keep 4 bands; buses use 6.
- Produces, in `mixer/x32_simulator.py`:
  - 16 buses with names: 1 "TRACKS", 2 "DRUMS", 3 "VOCALS", 4 "BAND", the rest "".
  - The 4 named buses have colours. Every bus has fader 0 dB, unmuted, EQ on, 6 parametric bands, a compressor (off), and meters in `/meters/2`.
  - Channel sends with these channels on, at 0 dB:
    - DRUMS: 9–15
    - VOCALS: 2–4
    - TRACKS: 18–20
    - BAND: 5–8
  - All other sends are off. Solo switches 1–80 are 0.
- Produces, in `app/channel_bank.py`:
  - `overview()` is unchanged for channels. Each channel row also gets a `"solo": Optional[bool]` field.
  - `buses() -> list[dict]` rows have `{"n", "name", "label", "color", "fader_db", "muted", "solo"}`. `label` is the name, or "Bus N" when the name is empty.
  - `bus_detail(n) -> dict` has `{"n", "eq": {"on", "bands": [6]}, "dyn": {...}, "members": [{"n", "label"}]}`.
  - The channel `detail(n)` gains `"goes_to": [{"n", "label"}]`.
  - `members` and `goes_to` are fetched when asked (the `ensure_*` pattern), and are refreshed at most every 20 s.
  - `set_param(target, n, param, value)` accepts `target == "bus"`, with `fader`, `mute`, `eq_on`, `eq{1..6}_{f,g,q}`, the `dyn_*` parameters, and `solo`. `solo` is also accepted for `target == "channel"`. Bus changes never call the assistant's hand-change. Mute and solo events go to the activity log, like channel mutes do today.
  - `snapshot(selected=None, selected_bus=None)` adds `"buses": buses()` and `"bus_detail"`. `refresh_overview` also reads bus names, colours, faders, mutes and all solo switches (channels 1–32, buses 49–64).
- Produces, in `app/server.py`:
  - The `channel` and `mix` actions are unchanged, plus a new `bus` action `{"n": int, "param": str, "value": ...}` validated like `channel`. Solo goes through `channel` / `bus` with `param: "solo"`. The PIN rules are unchanged, so every one needs the PIN.
  - `GET /api/channels?bus=N` selects a bus for `bus_detail`.

- [ ] **Step 1: Write the failing tests**
  - `test_solo_numbering`: `solo_address("channel", 5) == "/-stat/solosw/05"`, `solo_address("bus", 3) == "/-stat/solosw/51"`, and `solo_address("bus", 17)` raises.
  - `test_bus_eq_has_six_bands`: `encode("eq6_g", -2, 5.0, bands=6)[0] == "/eq/6/g"`, and `is_valid_param("eq6_g")` is False with 4 bands.
  - `test_buses_overview`: in the simulator Rig, `bank.buses()[1]` has `label == "DRUMS"` and `bank.buses()[5]["label"] == "Bus 6"`. Review Focus 3.
  - `test_bus_members_and_goes_to`: `bus_detail(2)["members"]` lists channels 9–15 by label. Channel 3's `goes_to` lists VOCALS.
  - `test_bus_fader_eq_and_solo_reach_the_board`: `set_param("bus", 2, "fader", -6)`, `("bus", 2, "eq5_g", -3)`, `("bus", 2, "solo", True)` and `("channel", 5, "solo", True)` change the simulator's `/bus/02/mix/fader`, `/bus/02/eq/5/g`, `/-stat/solosw/50` and `/-stat/solosw/05`.
  - `test_bus_changes_refused_under_hands_off_and_offline`: these are refused with the existing messages, and no read-back message follows. Review Focus 5.
  - `test_bus_action_needs_pin`: the server test, following the existing PIN tests.
  - `test_assistant_never_writes_buses`: run the Auto-mode channel help test rig for 10 s with tones on channels. Nothing in `sim.received` starts with `/bus/`.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest -q tests/test_channels.py tests/test_channel_bank.py tests/test_mixer_server.py`
Expected: the new tests fail.

- [ ] **Step 3: Implement.** Keep channel behaviour identical, and run Task 1's read-back for bus and solo writes too.

- [ ] **Step 4: Run the focused tests, then the full suite**

Run: `python3 -m pytest -q tests/test_channels.py tests/test_channel_bank.py tests/test_mixer_server.py && python3 -m pytest -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add mixer/x32_channels.py mixer/x32_simulator.py app/channel_bank.py app/server.py tests/test_channels.py tests/test_channel_bank.py tests/test_mixer_server.py
git commit -m "Buses, solo and bus membership for the Mixer page"
```

---

### Task 3: The board layout: layers, strips, masters

**Files:**
- Modify: `app/static/index.html` (Mixer view markup), `app/static/mixer.js`, `app/static/mixer.css`.
- Test: a Playwright check against the practice demo, with scripts in `/tmp/claude-0/s/323248927042/scratchpad/mixer-board/` (not in the repo); `tests/test_server.py` for the static files.

**Interfaces:**
- Consumes: `/api/channels` with `channels`, `buses`, `mixes`, `fader_ceiling_db`, `hands_off`, `refused` (Tasks 1–2); `/api/live` for meters (`inputs` and bus levels: add `buses` to `ChannelBank.live()` in this task if it isn't there, values 0–15 of `/meters/2`). The actions `channel`, `bus` and `mix`, with `param` `fader`, `mute` and `solo`.
- Produces: element ids the page check and Task 4 rely on:
  - `#mx-layers`: buttons with `data-layer` set to `ch1`, `ch9`, `ch17`, `ch25`, `bus1` or `bus9` (on a phone, `ch1a`/`ch1b`…);
  - `#mx-prev` and `#mx-next`;
  - `#mx-clear-solo`;
  - `#mx-strips`: exactly 8 (or 4) `.strip` elements with `data-kind` ("channel" / "bus") and `data-n`;
  - `#mx-masters`;
  - `#mx-panel`: the selected-strip panel, filled in Task 4.
  - Each strip has `.mute`, `.solo` and `.sel` buttons with `aria-pressed`.

- [ ] **Step 1: Write the page check script first.** Against `python3 -m app.main --simulate --port 8097` in the background, it checks:
  - 8 strips on desktop and iPad, 4 at 390 px;
  - the layer buttons and ◀ ▶ (wrapping) change which strips show;
  - the layer is remembered after a reload;
  - Mute and Solo toggle and the simulator's state follows (via `/api/channels`);
  - Bus 2's Mute needs two taps within 3 s;
  - one tap then a layer switch disarms the mute (Review Focus 4);
  - Clear solo appears and clears;
  - Main and Stream stay visible;
  - an unnamed bus shows "Bus 6" (Review Focus 3);
  - no console errors.

  Run it to see it fail on the current page.

- [ ] **Step 2: Build the layout.**
  - Reuse `makeFader`, `setMeter`, the `write()`/`flush()`/`send()` queue and `buildMaster`.
  - Remove the old 32-strip row and the top spectrum section; Task 4 rebuilds the spectrum in the panel.
  - Keep the `#mx-notice` behaviour.
  - Match the existing look and dark mode.
  - The strips must work by touch on an iPad: buttons at least 44 px tall.

- [ ] **Step 3: Run the page check and the server tests**

Run: `node /tmp/claude-0/s/323248927042/scratchpad/mixer-board/check-layout.js && python3 -m pytest -q tests/test_server.py tests/test_mixer_server.py`
Expected: every check passes and the tests pass.

- [ ] **Step 4: Commit**

```bash
git add app/static/index.html app/static/mixer.js app/static/mixer.css app/channel_bank.py
git commit -m "Board-style Mixer page: layers, eight strips, Main and Stream"
```

---

### Task 4: The selected-strip panel

**Files:**
- Modify: `app/static/mixer.js`, `app/static/mixer.css`, `app/static/index.html`.
- Test: the page check from Task 3, extended (`check-panel.js`); the server tests.

**Interfaces:**
- Consumes:
  - `detail` (channel), and `bus_detail` via `/api/channels?bus=N` (Task 2);
  - `refused` (Task 1);
  - `listening` (existing);
  - the actions `channel` / `bus` with `eq_on`, `eq{1..4|6}_{f,g,q}` and `dyn_*`;
  - `rta_source` / `rta_pos` (existing).
- Produces:
  - `#mx-panel` with tabs `EQ`, `Compressor`, and `Goes to` (channel) or `In this bus` (bus);
  - the preamp gain card on the channel EQ tab, as today;
  - a `Show spectrum` button that sets the analyser to the selected strip (`ch:N` / `bus:N`) and shows the existing spectrum canvas inside the panel.

- [ ] **Step 1: Extend the page check.** It checks:
  - Select on channel 5 shows its EQ with 4 bands; Select on DRUMS shows 6 bands;
  - an EQ gain change on a DRUMS band reaches the simulator (`/api/channels?bus=2`);
  - filter-type bands are labelled and their gain is disabled;
  - "In this bus" for DRUMS lists the drum channels;
  - "Goes to" for channel 3 lists VOCALS;
  - Show spectrum points the analyser at the strip, and the paused-listening notice appears;
  - a refused change shows "The board didn't take that change". To test this, start a second practice server whose simulator ignores `/bus/02/eq`, using a small launcher script in the scratchpad.

  Run it to see it fail.

- [ ] **Step 2: Build the panel.** Reuse `buildDetail`, `makeSlider`, `switchButton`, the EQ curve (`drawEq`, `biquad`) and the spectrum drawing. Make them work for 4 or 6 bands.

- [ ] **Step 3: Run the page checks and the full suite**

Run: `node /tmp/claude-0/s/323248927042/scratchpad/mixer-board/check-layout.js && node /tmp/claude-0/s/323248927042/scratchpad/mixer-board/check-panel.js && python3 -m pytest -q`
Expected: everything passes. Save 3 screenshots for the user at deviceScaleFactor 2 to `/tmp/claude-0/s/323248927042/scratchpad/shots/mixer-board-*.png`: an iPad channel layer with Ch 5 selected, the DRUMS bus layer with its panel, and a phone.

- [ ] **Step 4: Commit**

```bash
git add app/static/index.html app/static/mixer.js app/static/mixer.css
git commit -m "Selected-strip panel: EQ, compressor, bus membership and spectrum"
```

---

### Task 5: Docs

**Files:**
- Modify: `README.md` (Mixer page section), `docs/startup-guide.html` (Mixer page steps, plus the spec's four site visit checks), `docs/Sound-Assistant-Startup-Guide.pdf`, and `docs/development-log.md` (an entry with the final test count).

- [ ] **Step 1: Update the docs.**
  - Describe the layers, strips, the bus two-tap mute, Clear solo, the panel and the "board didn't take that change" message.
  - In the site checklist, add solo numbering, bus names and colours, DRUMS membership, an EQ change visible on the board's screen with the channel selected, and running `tools/check_x32.py`.
  - Regenerate the PDF the same way as before: Playwright Chromium `page.pdf` (Letter, printBackground). Check it with `pdftotext`.
- [ ] **Step 2: Check that commands and labels match the page** (`grep` the labels in `app/static`).
- [ ] **Step 3: Commit**

```bash
git add README.md docs/startup-guide.html docs/Sound-Assistant-Startup-Guide.pdf docs/development-log.md
git commit -m "Document the board-style Mixer page"
```
