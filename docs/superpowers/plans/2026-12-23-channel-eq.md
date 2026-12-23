# Channel EQ Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each instrument and vocal channel on the X32 a starting EQ and small listening-based EQ adjustments, through the app's existing modes, safety guard, Undo all and Dashboard.

**Architecture:** The new pure logic lives in `ai/`: instrument data and name guessing, channel EQ state and presets, and judging an RTA reading. The app wiring lives in `app/`: the confirmed channel list, an RTA listener that borrows the console's analyser one channel at a time, and `ChannelHelp`, which turns both into `Suggestion`s. The engine feeds those suggestions into its existing proposal, apply and Auto path, so channels use the same `SafetyGuard`, change log and events as Main. The simulator gains low cut, links, and per-channel RTA readings shaped by each channel's EQ, so the whole loop runs in tests.

**Tech Stack:** Python 3 standard library plus NumPy, pytest, plain HTML/CSS/JS (no libraries), the existing OSC client and simulator.

**Spec:** `docs/superpowers/specs/2026-12-23-channel-eq-design.md`

## Global Constraints

- Branch `feature/channel-eq`. Run the whole suite with `python3 -m pytest -q` (about 2 minutes). The one known timing-sensitive test, `tests/test_engine.py::test_suggest_mode_waits_for_a_person`, may fail once; rerun it alone before treating it as broken.
- Modes are `monitor` (shown as Watch), `suggest`, `auto`. Nothing is written in `monitor`, and nothing at all while `guard.hands_off`.
- Every channel EQ gain write goes through `SafetyGuard`: 4 dB down / 2 dB up from the starting point, 1 dB per Auto move, 3 dB per approved move, 8 s between Auto moves of one control, Auto never boosts, and a 60 s hold after a hand change, per channel (`scope_of("/ch/05/eq/2/g") == "ch/05"`).
- The assistant never writes preamp gain, phantom power, faders, mutes, pan, routing, sends or dynamics on channels, and never writes anything to a Leave alone, playback or unconfirmed channel.
- Starting presets always need a person's approval, including in Auto.
- At most one Auto write per engine tick, across Main and channels together.
- The confirmed channel list is stored as `channels.json` in the same folder as `settings.json` (`app.settings.config_path().parent`), never in the repo.
- User-facing text: plain words, no all-caps, channel named as `Ch 5 Acoustic guitar` (number, then the confirmed instrument label).

## Review Focus

1. **Someone changes the RTA on the console's own screen while the app is borrowing it.** The app must treat this like the Mixer page spectrum: stop borrowing at once, not restore over the person's choice, and resume after the pause. Pinned in Task 6.
2. **The console drops off the network mid-visit and comes back.** If its RTA still points where the app left it, the app keeps the setting it saved originally. If the setting differs (the console rebooted, or someone changed it), the app saves the new one. It must never later "restore" its own borrowed channel. Pinned in Task 6.
3. **A channel is renamed during a service** (for example "Vocal 2" becomes "Guest"). That channel goes back to a guess, is unconfirmed and treated as Leave alone, and its pending suggestions disappear. Pinned in Task 3 and Task 8.
4. **Linked stereo pairs** (Keys L/R). The pair is one entry and the app writes the same value to both channels. A hand change on either channel holds both. Pinned in Task 7.
5. **Hands off pressed in the middle of a channel visit.** The console's RTA setting is restored straight away and no further writes happen. Pinned in Task 6.

---

### Task 1: Console addresses for band type, low cut, links and playback inputs

**Files:**
- Modify: `mixer/x32_channels.py`
- Modify: `mixer/x32_simulator.py`
- Test: `tests/test_channels.py`, `tests/test_x32.py`

**Interfaces:**
- Produces, in `mixer/x32_channels.py`:
  - `EQ_TYPE_LCUT, EQ_TYPE_LSHV, EQ_TYPE_PEQ, EQ_TYPE_VEQ, EQ_TYPE_HSHV, EQ_TYPE_HCUT = range(6)`
  - `LOWCUT_MIN_HZ, LOWCUT_MAX_HZ = 20.0, 400.0`
  - `lowcut_to_float(hz: float) -> float` and `float_to_lowcut(v: float) -> float`: logarithmic between the two limits, using `log_to_float` / `float_to_log`.
  - `CARD_ROUTING = range(16, 20)`: the `/config/routing/IN` values for Card 1-8 … 25-32.
  - `is_playback(source: Optional[int], routing: dict[int, int]) -> bool`: True when `1 <= source <= 32` and that source's block is routed from the card.
  - `CHLINK_ADDRESSES = [f"/config/chlink/{a}-{a + 1}" for a in range(1, 32, 2)]`
  - `eq_addresses(n: int) -> list[str]`: `eq/on`, the four bands' `type,f,g,q`, `preamp/hpon`, `preamp/hpf` under `ch(n)`, in that order.
  - `encode_setting(param: str, value) -> tuple[str, object]`: handles `eq{1-4}_type` (int 0-5), `lowcut_on` (int 0/1) and `lowcut_hz` (float), returning the tail below `/ch/NN` and the OSC value. It raises `ParamError` for anything else. **Do not** add these params to `is_valid_param`: the Mixer page must not gain these controls.
- Produces, in the simulator: state for `/ch/NN/preamp/hpon` (0) and `/ch/NN/preamp/hpf` (`lowcut_to_float(80)`) for every channel. Also `/config/chlink/*` with 7-8, 13-14 and 18-19 linked (1) and the rest 0.

- [ ] **Step 1: Write the failing tests** in `tests/test_channels.py`:

```python
def test_lowcut_scale_round_trips_and_hits_the_ends():
    assert xc.lowcut_to_float(20) == pytest.approx(0.0)
    assert xc.lowcut_to_float(400) == pytest.approx(1.0)
    assert xc.float_to_lowcut(xc.lowcut_to_float(100)) == pytest.approx(100, rel=1e-6)

def test_playback_comes_from_card_routing_only():
    routing = {0: 0, 1: 1, 2: 18, 3: 3}          # In17-24 from the card
    assert xc.is_playback(18, routing)
    assert not xc.is_playback(5, routing)
    assert not xc.is_playback(None, routing)
    assert not xc.is_playback(18, {0: 0, 1: 1})  # routing unknown: not playback

def test_encode_setting_type_and_lowcut():
    assert xc.encode_setting("eq2_type", 2) == ("/eq/2/type", 2)
    assert xc.encode_setting("lowcut_on", True) == ("/preamp/hpon", 1)
    tail, v = xc.encode_setting("lowcut_hz", 100)
    assert tail == "/preamp/hpf" and v == pytest.approx(xc.lowcut_to_float(100))
    with pytest.raises(xc.ParamError):
        xc.encode_setting("eq2_type", 6)
    assert not xc.is_valid_param("eq2_type") and not xc.is_valid_param("lowcut_on")

def test_eq_addresses_cover_the_strip():
    a = xc.eq_addresses(5)
    assert a[0] == "/ch/05/eq/on" and a[-2:] == ["/ch/05/preamp/hpon", "/ch/05/preamp/hpf"]
    assert len(a) == 1 + 16 + 2
```

In `tests/test_x32.py`, add `test_simulator_has_lowcut_and_links`: query `/ch/05/preamp/hpon` returns 0, `/config/chlink/7-8` returns 1, and `/config/chlink/1-2` returns 0.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_channels.py tests/test_x32.py -q`
Expected: FAIL with `AttributeError` on `lowcut_to_float`, and the simulator query returning nothing.

- [ ] **Step 3: Implement** the names above in `mixer/x32_channels.py` and the simulator state in `channel_state()`.

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_channels.py tests/test_x32.py tests/test_channel_bank.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add mixer/x32_channels.py mixer/x32_simulator.py tests/test_channels.py tests/test_x32.py
git commit -m "Add console addresses for band type, low cut, links and playback inputs"
```

---

### Task 2: Instrument data and guessing from channel names

**Files:**
- Create: `ai/instruments.json`, `ai/instruments.py`
- Test: `tests/test_instruments.py`

**Interfaces:**
- Produces, in `ai/instruments.py`:
  - `LEAVE_ALONE = "leave_alone"`
  - `@dataclass(frozen=True) class PresetBand: band: int; type: int; hz: float; gain_db: float; q: float`
  - `@dataclass(frozen=True) class Instrument: id: str; label: str; keywords: tuple[str, ...]; lowcut_hz: Optional[float]; bands: tuple[PresetBand, ...]; judge_from_hz: int; judge_to_hz: int; target_db: dict[int, float]`. `target_db` is keyed by the octave centres in `audio.bands.BAND_CENTERS` that fall within the judged range.
  - `load_instruments(path: Optional[Path] = None) -> dict[str, Instrument]`: reads `ai/instruments.json` by default and raises `ValueError` naming the instrument if any rule below is broken. The result always includes `LEAVE_ALONE` (label "Leave alone", no preset, no judging).
  - `guess_instrument(name: str, instruments: dict[str, Instrument]) -> str`: returns an instrument id.
- JSON ids, in this order, with these labels: `lead_vocal` "Lead vocal", `backing_vocal` "Backing vocal", `speaking` "Speaking mic", `acoustic_guitar` "Acoustic guitar", `electric_guitar` "Electric guitar", `bass` "Bass", `keys` "Keys", `kick` "Kick", `snare` "Snare", `toms` "Toms", `overheads` "Overheads". Leave-alone keywords sit in a top-level `"leave_alone_keywords"` list: `trk, track, tracks, stem, stems, click, playback, pb, loop, loops, mtx, fx`.
- Rules `load_instruments` enforces: at most 3 preset bands; band numbers 1-4 and unique; each `gain_db` between −4 and +2; `lowcut_hz` null or 20-400; `q` 0.3-10; `judge_from_hz < judge_to_hz`.
- Matching: tokens are `re.findall(r"[a-z]+", name.lower())`. A keyword matches a token if they are equal, or if the keyword has at least 4 letters and the token starts with it. Leave-alone keywords are checked first, then the instruments in file order. No match, or an empty name, gives `LEAVE_ALONE`.
- Preset and target values are the builder's choice (start gentle). Example: acoustic guitar with low cut 100 Hz, −2 dB at 250 Hz, +1.5 dB at 5 kHz.

- [ ] **Step 1: Write the failing tests**

```python
NAMES = [
    ("Pastor", "speaking"), ("Worship Ldr", "lead_vocal"), ("Vocal 2", "backing_vocal"),
    ("Acoustic", "acoustic_guitar"), ("AG", "acoustic_guitar"), ("Elec Gtr", "electric_guitar"),
    ("Bass DI", "bass"), ("Keys L", "keys"), ("Kick", "kick"), ("Snare", "snare"),
    ("Tom 1", "toms"), ("OH L", "overheads"), ("Lav 1", "speaking"),
    ("Hi-hat", "leave_alone"), ("Playback L", "leave_alone"), ("Click", "leave_alone"),
    ("Vox Trk", "leave_alone"), ("", "leave_alone"), ("Guest", "leave_alone"),
]

@pytest.mark.parametrize("name,kind", NAMES)
def test_guess_from_name(name, kind):
    assert guess_instrument(name, load_instruments()) == kind

def test_shipped_presets_obey_the_rules():
    inst = load_instruments()
    assert LEAVE_ALONE in inst and inst["acoustic_guitar"].label == "Acoustic guitar"
    for i in inst.values():
        assert len(i.bands) <= 3
        assert all(-4 <= b.gain_db <= 2 for b in i.bands)

def test_bad_preset_is_refused(tmp_path):
    # copy the shipped file, set one band's gain_db to +3, expect ValueError naming the instrument
    ...
```

The `...` stands for those three lines: load the JSON, set `acoustic_guitar`'s first band to `"gain_db": 3`, write it to `tmp_path`, then `pytest.raises(ValueError, match="Acoustic guitar")`.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_instruments.py -q`
Expected: FAIL with `ModuleNotFoundError: ai.instruments`.

- [ ] **Step 3: Write `ai/instruments.json` and implement `ai/instruments.py`**

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_instruments.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add ai/instruments.json ai/instruments.py tests/test_instruments.py
git commit -m "Add instrument presets and guessing from channel names"
```

---

### Task 3: The confirmed channel list

**Files:**
- Create: `app/channel_list.py`
- Test: `tests/test_channel_list.py`

**Interfaces:**
- Consumes: `guess_instrument`, `load_instruments`, `LEAVE_ALONE` (Task 2).
- Produces:
  - `channels_path() -> Path`: `config_path().parent / "channels.json"`.
  - `@dataclass class ChannelEntry: n: int; name: str; kind: str; guessed: str; confirmed: bool; playback: bool; partner: Optional[int]`. For a linked pair, the odd channel is the entry and `partner` is n+1. The even channel has no entry of its own.
  - `class ChannelList(path: Path, instruments: dict[str, Instrument])` with:
    - `update(names: dict[int, str], linked: set[int], playback: set[int]) -> bool`: `linked` holds the odd channel of each linked pair. Returns True if anything changed.
    - `entries() -> list[ChannelEntry]`
    - `entry_for(n: int) -> Optional[ChannelEntry]`: works for either channel of a pair.
    - `helped_kind(n: int) -> str`: the instrument id the app may act on, else `LEAVE_ALONE`. Playback, unconfirmed, and confirmed-as-Leave-alone channels all give `LEAVE_ALONE`.
    - `confirm(kinds: dict[int, str]) -> tuple[bool, str]`: sets a kind for each listed entry, marks every current entry confirmed, and saves. It refuses unknown ids or channel numbers and changing a playback channel, and changes nothing if any item is refused.
    - `needs_setup: bool`: True if any non-playback entry with a name is unconfirmed.
    - `members(n: int) -> list[int]`: `[n]`, or `[n, partner]` for a pair.
- File format: `{"version": 1, "channels": {"5": {"name": "Acoustic", "kind": "acoustic_guitar"}}}`, written atomically like `app/settings.save`. A saved entry only applies while the channel's current name equals the saved name. A missing or corrupt file means nothing is confirmed (log a warning, don't crash).
- Playback channels always have kind `LEAVE_ALONE`, `playback=True`, `confirmed=True`.

- [ ] **Step 1: Write the failing tests**

```python
def make(tmp_path):
    return ChannelList(tmp_path / "channels.json", load_instruments())

def test_guesses_and_needs_setup(tmp_path):
    cl = make(tmp_path)
    cl.update({5: "Acoustic", 7: "Keys L", 8: "Keys R", 18: "Playback L"}, linked={7}, playback={18})
    assert [e.n for e in cl.entries()] == [5, 7, 18]
    assert cl.entry_for(8).n == 7 and cl.members(7) == [7, 8]
    assert cl.needs_setup and cl.helped_kind(5) == LEAVE_ALONE      # not confirmed yet

def test_confirm_saves_and_reloads(tmp_path):
    cl = make(tmp_path); cl.update({5: "Acoustic"}, set(), set())
    assert cl.confirm({5: "acoustic_guitar"}) == (True, "")
    again = make(tmp_path); again.update({5: "Acoustic"}, set(), set())
    assert again.helped_kind(5) == "acoustic_guitar" and not again.needs_setup

def test_rename_drops_back_to_a_guess(tmp_path):   # Review Focus 3
    cl = make(tmp_path); cl.update({3: "Vocal 2"}, set(), set()); cl.confirm({3: "backing_vocal"})
    assert cl.update({3: "Guest"}, set(), set())
    e = cl.entry_for(3)
    assert not e.confirmed and e.kind == LEAVE_ALONE and cl.helped_kind(3) == LEAVE_ALONE

def test_playback_is_locked(tmp_path):
    cl = make(tmp_path); cl.update({18: "Lead Vox"}, set(), playback={18})
    assert cl.entry_for(18).kind == LEAVE_ALONE
    ok, msg = cl.confirm({18: "lead_vocal"})
    assert not ok and "playback" in msg.lower()

def test_corrupt_file_is_ignored(tmp_path):
    (tmp_path / "channels.json").write_text("{nope")
    cl = make(tmp_path); cl.update({5: "Acoustic"}, set(), set())
    assert cl.needs_setup
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_channel_list.py -q`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `app/channel_list.py`**

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_channel_list.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/channel_list.py tests/test_channel_list.py
git commit -m "Add the confirmed channel list"
```

---

### Task 4: Channel EQ state, flat detection and preset writes

**Files:**
- Create: `ai/channel_eq.py`
- Test: `tests/test_channel_eq.py`

**Interfaces:**
- Consumes: `Instrument`, `PresetBand` (Task 2), `xc.eq_addresses`, `xc.encode_setting`, `xc.float_to_lowcut`, `EQ_TYPES` (Task 1), `mixer.x32_values` gain, frequency and Q conversions.
- Produces:
  - `@dataclass class BandState: type: int; hz: float; gain_db: float; q: float`
  - `@dataclass class ChannelEq: eq_on: bool; bands: list[BandState]; lowcut_on: bool; lowcut_hz: float`
  - `read_channel_eq(n: int, raw: Callable[[str], Optional[float]]) -> Optional[ChannelEq]`: None if any address in `eq_addresses(n)` is unknown.
  - `is_flat(eq: ChannelEq) -> bool`: True when EQ is off, or when every band gain is within ±0.25 dB of 0 and the low cut is off.
  - `@dataclass class Write: address: str; raw: float | int; kind: str; before_raw: float | int; what: str; before: str; after: str`. `kind` is `"gain"` or `"setting"`; `what`, `before` and `after` are display text, for example `"Band 2"`, `"Flat"`, `"−2 dB at 250 Hz"`.
  - `preset_writes(n: int, current: ChannelEq, raw_now: Callable[[str], Optional[float]], inst: Instrument) -> list[Write]`. It produces:
    - `eq/on` → 1 if it is off.
    - Low cut on and frequency, if the preset has one.
    - For each preset band: its type, frequency, Q, then gain.
    - Every band 1-4 *not* in the preset gets its gain set to 0 dB, unless it is already within ±0.25 dB.
    - Writes whose raw value equals the current raw value are left out.
  - `describe_changes(writes: list[Write]) -> list[dict]`: one `{"what", "before", "after"}` per band or low cut, merging that band's type, frequency, Q and gain writes into one row.

- [ ] **Step 1: Write the failing tests.** Build raw-value dicts with the `x32_values` / `xc` encoders.

```python
def test_flat_rules():
    assert is_flat(eq(gains=[0, 0.25, -0.25, 0], lowcut_on=False))
    assert not is_flat(eq(gains=[0, -1, 0, 0], lowcut_on=False))
    assert not is_flat(eq(gains=[0, 0, 0, 0], lowcut_on=True))
    assert is_flat(eq(gains=[0, -6, 0, 0], lowcut_on=True, eq_on=False))   # EQ off counts as flat

def test_preset_writes_acoustic():
    inst = load_instruments()["acoustic_guitar"]
    raw = flat_raw(5)                         # helper: simulator-like flat strip on ch 5
    writes = preset_writes(5, read_channel_eq(5, raw.get), raw.get, inst)
    addrs = [w.address for w in writes]
    assert "/ch/05/preamp/hpon" in addrs and "/ch/05/preamp/hpf" in addrs
    assert all(a.startswith("/ch/05/") for a in addrs)
    assert {w.kind for w in writes if w.address.endswith("/g")} == {"gain"}
    rows = describe_changes(writes)
    assert rows[0] == {"what": "Low cut", "before": "Off", "after": "100 Hz"}

def test_unknown_value_means_no_reading():
    raw = flat_raw(5); del raw["/ch/05/preamp/hpf"]
    assert read_channel_eq(5, raw.get) is None
```

The `eq()` and `flat_raw()` helpers live in the test file. Assert the acoustic row text against whatever values the builder put in the JSON.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_channel_eq.py -q`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `ai/channel_eq.py`**

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_channel_eq.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add ai/channel_eq.py tests/test_channel_eq.py
git commit -m "Add channel EQ reading, flat detection and starting presets"
```

---

### Task 5: Judging a channel from RTA readings

**Files:**
- Create: `ai/channel_judge.py`
- Test: `tests/test_channel_judge.py`

**Interfaces:**
- Consumes: `Instrument` (Task 2), `mixer.x32_meters.RTA_FREQS`, `audio.bands.BAND_CENTERS`, `ai.advisor.TOO_MUCH` and `TOO_LITTLE`.
- Produces:
  - `group_rta(db: Sequence[float]) -> list[float]`: 8 values, one per `BAND_CENTERS` entry. Each is the power average (average of `10**(dB/10)`, back to dB) of the RTA bins within ±half an octave of that centre.
  - `@dataclass class ChannelFinding: centre_hz: int; delta_db: float; word: str; dev_db: float`
  - `class ChannelJudge(silence_db: float = -65.0, tolerance_db: float = 4.0, visits_needed: int = 2, memory: int = 6)` with:
    - `add(n: int, reading: list[float]) -> bool`: `reading` is a grouped 8-value list. Returns False and stores nothing when `max(reading) < silence_db` (a quiet visit). It keeps the last `memory` readings per channel.
    - `quiet(n: int) -> bool`: the last visit was quiet.
    - `finding(n: int, inst: Instrument) -> Optional[ChannelFinding]`: None until `visits_needed` readings exist. Average them (power average per band) and keep the bands within `judge_from_hz..judge_to_hz`. `dev = (level - median(level)) - (target - median(target))`. Take the largest absolute deviation:
      - Over `+tolerance`: cut. `delta = -min(max(dev - tolerance/2, 1.0), 2.0)`, word from `TOO_MUCH`.
      - Under `-(tolerance + 2)`: boost of `+1.0`, word from `TOO_LITTLE`, only for centres in `ai.advisor.BOOST_BANDS`.
      - Otherwise None.
    - `forget(n: int) -> None`: drop stored readings, used after any change to that channel.

- [ ] **Step 1: Write the failing tests**

```python
def test_group_rta_flat_input_gives_flat_output():
    assert group_rta([-40.0] * 100) == pytest.approx([-40.0] * 8, abs=0.01)

def test_boomy_kick_gets_a_cut_at_125():
    inst = fake_instrument(from_hz=63, to_hz=4000)          # flat target
    j = ChannelJudge()
    reading = [-40.0] * 8; reading[1] = -30.0               # +10 dB at 125 Hz
    j.add(9, reading); assert j.finding(9, inst) is None    # one visit is not enough
    j.add(9, reading)
    f = j.finding(9, inst)
    assert f.centre_hz == 125 and f.delta_db == pytest.approx(-2.0) and f.word == "Boomy"

def test_quiet_visit_is_skipped():
    j = ChannelJudge()
    assert not j.add(5, [-80.0] * 8) and j.quiet(5)

def test_bands_outside_the_range_are_not_judged():
    inst = fake_instrument(from_hz=63, to_hz=1000)
    j = ChannelJudge(); r = [-40.0] * 8; r[7] = -20.0       # 8 kHz way up, but out of range
    j.add(9, r); j.add(9, r)
    assert j.finding(9, inst) is None

def test_forget_resets():
    ...  # two boomy readings, forget(9), one more: finding is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_channel_judge.py -q`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `ai/channel_judge.py`**

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_channel_judge.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add ai/channel_judge.py tests/test_channel_judge.py
git commit -m "Judge channel balance from the console's analyser"
```

---

### Task 6: The RTA listener (borrowing the console's analyser)

**Files:**
- Create: `app/rta_listener.py`
- Modify: `mixer/x32_simulator.py` (per-channel RTA readings)
- Test: `tests/test_rta_listener.py`

**Interfaces:**
- Consumes: `RTA_SOURCE`, `RTA_POSITION` from `app/channel_bank.py`; `MeterFeed.frame(xm.RTA)`; `group_rta` (Task 5); `X32Client.get`, `.set`, `.online`.
- Produces `class RtaListener(get_client: Callable[[], Optional[X32Client]], get_feed: Callable[[], Optional[MeterFeed]], settle_s: float = 1.5, dwell_s: float = 4.0, resume_after_s: float = 180.0)` with:
  - `tick(now: float, channels: list[int]) -> Optional[tuple[int, list[float]]]`: `channels` are the leader channels to visit, in order. It returns `(n, grouped reading)` when a visit finishes and None otherwise. On the first visit it saves the console's current source and position (via `get`, timeout 0.5 s), and borrows nothing if either can't be read. It sets position 1, then source `1 + n`, ignores frames during `settle_s`, power-averages frames during `dwell_s`, then moves to the next channel. With no channels, it releases.
  - `pause(on: bool) -> None`: the Pause button. Pausing releases and restores.
  - `hands_off(on: bool) -> None`: `True` releases and restores at once, and then nothing is borrowed until `hands_off(False)`.
  - `person_used_rta(now: float) -> None`: someone chose a spectrum on the Mixer page or the console. It forgets the saved setting **without restoring**, and holds off until `now + resume_after_s`.
  - `console_reported(address: str, value: int, now: float) -> None`: a value for `RTA_SOURCE` or `RTA_POSITION` arrived from the console. If it differs from what the listener last set while borrowing, it calls `person_used_rta(now)`.
  - `release(restore: bool = True) -> None`: also called on engine stop.
  - `state(now: float) -> dict`: `{"listening": bool, "channel": Optional[int], "paused": Optional[str], "resume_in_s": Optional[int]}`. `paused` is one of `"button"`, `"spectrum"`, `"offline"`, `"hands_off"` or None.
- Reconnect rule (Review Focus 2): while borrowing, if `client.online` becomes False, stop sampling and keep the saved setting. On the next tick that is online, re-read the console's source:
  - If it equals the source the listener last set, carry on with the original saved setting.
  - Otherwise, save the console's current values as the new setting before borrowing again.
- Simulator change: for sources 2-33, the RTA reading is a flat −40 dB, plus `20*log10(amplitude/0.05)` for the channel level, plus `sim.channel_tone.get(n, {})` (a dict of octave centre → dB, spread ±half an octave), plus that channel's EQ response. Silent (unnamed) channels sit below −70 dB.
  - Add `channel_eq_response_db(state: dict, n: int, hz: float) -> float` to the simulator:
    - Peaking and vintage bands use `gain*exp(-(log2(f/fc)*q/2)**2)`.
    - Shelves use a logistic curve around `fc`.
    - The low cut, when `hpon` is on, gives −12 dB per octave below `hpf`.
  - Pre-EQ position (`pos` 0) leaves out the EQ response.
  - Main and Mono readings stay as they are. Check that `tests/test_channel_bank.py` still passes.

- [ ] **Step 1: Write the failing tests.** Use a real `X32Simulator` and `X32Client` with a `MeterFeed`, and the real clock with `settle_s=0.3, dwell_s=0.6, resume_after_s=2`.

```python
def test_visits_channels_and_restores(rig):
    sim, client, lst = rig
    sim.state["/-prefs/rta/source"] = 72; sim.state["/-prefs/rta/pos"] = 0
    got = run_until(lst, [5, 9], lambda r: r and r[0] == 9)
    assert sim.state["/-prefs/rta/source"] == 10 and sim.state["/-prefs/rta/pos"] == 1
    lst.release()
    assert wait_for(lambda: sim.state["/-prefs/rta/source"] == 72 and sim.state["/-prefs/rta/pos"] == 0)

def test_reading_follows_the_channel_tone(rig):
    sim, client, lst = rig
    sim.channel_tone[9] = {125: 10.0}
    n, reading = run_until(lst, [9], lambda r: r is not None)
    assert reading[1] - reading[3] > 6

def test_eq_cut_shows_up_in_the_reading(rig):
    ...  # tone +10 dB at 125 on ch 9; set ch 9 band 1 to PEQ 125 Hz -8 dB; next reading's 125 band is lower by > 4 dB

def test_person_on_console_wins(rig):             # Review Focus 1
    sim, client, lst = rig
    run_until(lst, [5], lambda r: lst.state(time.monotonic())["channel"] == 5)
    sim.set_local("/-prefs/rta/source", 72)       # someone presses RTA: Main on the desk
    assert wait_for(lambda: lst.state(time.monotonic())["paused"] == "spectrum")
    lst.release()
    assert sim.state["/-prefs/rta/source"] == 72  # not "restored" over the person

def test_reconnect_keeps_or_resaves(rig):         # Review Focus 2
    ...  # borrow ch 5 (saved = 72). Stop the client so online is False and tick once.
         # Case A: sim still at 6, reconnect, release -> source 72.
         # Case B: sim changed to 40 while offline, reconnect, release -> source 40.

def test_hands_off_restores_at_once(rig):         # Review Focus 5
    ...  # borrow ch 5; lst.hands_off(True); the source is back to the saved value with no further ticks
```

The `rig` fixture, `run_until(listener, channels, done)` (ticks every 0.05 s until `done(result)` or a 10 s timeout) and `wait_for` live in the test file. If `set_local` doesn't reach the client through `/xremote`, add a simulator call that pushes a console-side change to subscribers.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_rta_listener.py -q`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `app/rta_listener.py` and the simulator reading**

- [ ] **Step 4: Run them, plus the Mixer page tests, to verify they pass**

Run: `python3 -m pytest tests/test_rta_listener.py tests/test_channel_bank.py tests/test_mixer_server.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/rta_listener.py mixer/x32_simulator.py tests/test_rta_listener.py
git commit -m "Borrow the console's analyser one channel at a time"
```

---

### Task 7: Safety guard: remembering settings and hand changes on channels

**Files:**
- Modify: `ai/safety.py`
- Test: `tests/test_safety.py`

**Interfaces:**
- Produces on `SafetyGuard`:
  - `commit_setting(address: str, before_raw: float, new_raw: float, now: float) -> None`: records `before_raw` as the original (first time only) and `new_raw` as last-set, for non-gain controls. It does not touch `_baseline_db`.
  - `note_external_setting(address: str, raw: float, now: float) -> bool`: same contract as `note_external`, but exact for settings. Values within 1e-4 are equal, and the echo of our own `new_raw` is ignored. A person's change holds the scope for `external_hold_s` and becomes the original if one is recorded.
  - `manual_setting(address: str, raw: float, now: float) -> None`: the counterpart of `manual_override` for settings.
  - `hold(scope: str, now: float) -> None`: holds a scope directly. Task 8 uses it to hold a linked partner channel.
  - `take_reverts()` already returns every recorded original, so settings recorded by `commit_setting` are included. Keep that, and also clear the new last-set record.

- [ ] **Step 1: Write the failing tests**

```python
def test_settings_are_reverted():
    g = SafetyGuard()
    g.commit_setting("/ch/05/eq/2/type", 0, 2, now=0)
    g.commit_setting("/ch/05/eq/2/type", 2, 3, now=1)          # second write keeps the first original
    assert dict(g.take_reverts()) == {"/ch/05/eq/2/type": 0}

def test_person_changing_a_setting_holds_the_channel():
    g = SafetyGuard()
    g.commit_setting("/ch/05/preamp/hpf", 0.3, 0.5, now=0)
    assert not g.note_external_setting("/ch/05/preamp/hpf", 0.5, now=1)     # our own echo
    assert g.note_external_setting("/ch/05/preamp/hpf", 0.6, now=2)
    plan = g.plan("/ch/05/eq/1/g", "eq", 0.0, -1.0, Origin.AUTO, now=3)
    assert not plan.allowed and "by hand" in plan.reason
    assert dict(g.take_reverts())["/ch/05/preamp/hpf"] == 0.6              # person's value is the new start

def test_hold_for_a_partner_channel():
    g = SafetyGuard(); g.hold("ch/08", now=0)
    assert not g.plan("/ch/08/eq/1/g", "eq", 0.0, -1.0, Origin.AUTO, now=1).allowed
```

Note on the second test: `note_external_setting` must see a previous value before a change counts. Here the `commit_setting` last-set value serves as that previous value.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_safety.py -q`
Expected: FAIL with `AttributeError: commit_setting`.

- [ ] **Step 3: Implement the four methods**

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_safety.py tests/test_engine.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add ai/safety.py tests/test_safety.py
git commit -m "Guard remembers EQ settings and holds channels after hand changes"
```

---

### Task 8: ChannelHelp, and wiring it into the engine

**Files:**
- Create: `app/channel_help.py`
- Modify: `app/engine.py`, `app/channel_bank.py`
- Test: `tests/test_channel_help.py`

**Interfaces:**
- Consumes: everything from Tasks 1-7; `Suggestion`, `hz_text` from `ai/advisor.py`; `MixTarget`.
- Produces `class ChannelHelp(engine: Engine, path: Path, listener_overrides: Optional[dict] = None)` with:
  - `.channels: ChannelList`, `.listener: RtaListener`, `.judge: ChannelJudge`, `.instruments`.
  - `refresh() -> None`, called from `Engine._poll_loop` after `channels.refresh_overview()`:
    - Updates the list from the cached names, `CHLINK_ADDRESSES`, routing and `xc.is_playback`. Add `CHLINK_ADDRESSES` to the overview fetch in `ChannelBank.refresh_overview`.
    - Every 20 s, fetches `xc.eq_addresses(n)` for each helped channel and its partner.
  - `tick(now: float) -> None`, called from `Engine.tick` on every tick:
    - Visits helped leader channels that are not muted (`mix/on` = 1), with `listener.tick`.
    - Passes completed readings to `judge.add`.
    - Calls `listener.hands_off(guard.hands_off)` (the listener deals with going offline itself).
  - `findings(now: float) -> list[Suggestion]`:
    - **Preset offers:** `Suggestion(id=f"preset:{n}", kind="eq", severity="info", title=f"Ch {n} {label}: starting EQ available", detail=..., target=f"ch:{n}", param="preset")`. Offered for helped channels whose EQ reads flat, and for channels in the Start fresh list.
    - **Listening findings:** `Suggestion(id=f"ch{n}:{'cut' if d<0 else 'boost'}{hz}", kind="eq", severity="notice", title=f"Ch {n} {label}: too {word.lower()} around {hz_text(hz)}", ..., target=f"ch:{n}", param="eq", centre_hz=hz, delta_db=d)`.
    - Only channels where `channels.helped_kind(n) != LEAVE_ALONE`.
  - `channel_target(n: int) -> MixTarget`: `MixTarget(f"ch{n:02d}", f"Ch {n} {label}", xc.ch(n))`.
  - `may_write(address: str) -> bool`: False for any `/ch/NN/...` address whose channel's `helped_kind` is `LEAVE_ALONE`. True for addresses outside `/ch/`.
  - `preview(n: int) -> Optional[tuple[list[Write], list[dict]]]`: the preset writes for the leader and its partner, plus `describe_changes` for the leader.
  - `apply_preset(n: int, now: float) -> tuple[bool, str]`:
    - Refuses in `monitor` mode, under Hands off, when offline, for Leave alone channels, or when the EQ can't be read.
    - Checks every gain against `limits.eq_abs_min_db..eq_abs_max_db` before writing anything.
    - Writes each `Write` to the leader and its partner: settings via `client.set` + `guard.commit_setting`; gains via `client.set` + `guard.commit(address, before_db, before_raw, new_db, now)`. This keeps the starting point.
    - Then `judge.forget(n)`, removes `n` from the Start fresh list, and logs one event: `"You approved a starting EQ for Ch 5 Acoustic guitar: low cut 100 Hz, −2 dB at 250 Hz, +1.5 dB at 5 kHz."`
    - Never runs in Auto.
  - `offer_fresh(n: int) -> tuple[bool, str]`: adds `n` to the Start fresh list for 10 minutes.
  - `confirm(kinds: dict[int, str]) -> tuple[bool, str]` → `channels.confirm`, then drops pending suggestions for channels that are now Leave alone.
  - `on_console_change(address: str, raw: float, now: float) -> None`:
    - Channel EQ gains go to `guard.note_external`; other `eq_addresses` go to `note_external_setting`.
    - Either way, it also holds the partner's scope with `guard.hold` and calls `judge.forget`.
    - It logs "Someone changed the EQ on Ch 5 Acoustic guitar by hand. …paused for 60 seconds." only for helped channels.
    - `RTA_SOURCE`/`RTA_POSITION` go to `listener.console_reported`.
  - `snapshot(now: float) -> dict`: `{"needs_setup", "listening": listener.state(now), "kinds": [[id, label], …], "channels": [{"n", "partner", "name", "kind", "kind_label", "guessed", "confirmed", "playback", "status", "changes": [{"what", "delta_db"}]}]}`. `status` is one of `"listening"`, `"right"`, `"suggestion"`, `"quiet"`, `"leave_alone"`, `"playback"`.
- Engine changes (`app/engine.py`):
  - `Engine.__init__` gains `channels_file: Optional[Path] = None` (default `channels_path()`) and `listener_overrides: Optional[dict] = None`, and creates `self.channel_help`.
  - `tick()`: calls `channel_help.tick(now)` and appends `channel_help.findings(now)` to `findings`, even when the room mic is stale. In Auto, at most **one** write per tick, then `break`.
    - Main proposals keep the existing `_auto_allowed()` gate.
    - Channel proposals use `_channel_auto_allowed()` instead: online, not Hands off. It does not need the room mic.
  - `_attach_change`:
    - Resolves the target from `s.target`, `"main"` or `"ch:N"` (via `channel_help.channel_target`).
    - Labels a channel change as `f"{hz_text(hz)} on Ch {n} {label}"`.
    - For `param == "preset"`, sets `can_apply = mode != "monitor"`, `auto = False`, `button = "Apply starting EQ"` and `changes = describe_changes(...)`, with no plan.
  - `apply()`: routes `param == "preset"` to `channel_help.apply_preset`.
  - `_write`:
    - Refuses and logs a warning if `not channel_help.may_write(address)`.
    - For a channel gain, writes the same `new_raw` to the partner too, through its own `guard.commit`.
    - Then calls `channel_help.judge.forget(n)`.
  - `_on_console_change`: forwards `/ch/` addresses and the RTA addresses to `channel_help.on_console_change` before its existing Main/stream logic.
  - `set_hands_off(on)`: calls `channel_help.listener.hands_off(on)` straight away.
  - `stop()`: calls `channel_help.listener.release()`.
  - `revert_all()`: also calls `channel_help.judge.forget` for every channel.
  - `snapshot()`: adds `"channel_help": channel_help.snapshot(now)`.
  - New `Engine.confirm_channels(kinds)`, `Engine.set_channel_listening(on: bool)` and `Engine.offer_fresh(n)` delegate under `self._lock`.
- `ChannelBank` changes:
  - `set_param` for a channel: after writing an `eq*_g` param it calls `guard.manual_override(address, db, raw, now)`. For `eq*_f`, `eq*_q` and `eq_on` it calls `guard.manual_setting`. Either way it then calls `guard.hold` on the partner channel's scope.
  - `set_rta_source` and `set_rta_position` call `engine.channel_help.listener.person_used_rta(now)` before writing.
  - `snapshot()` adds `"listening": engine.channel_help.listener.state(now)`.

- [ ] **Step 1: Write the failing tests.** Copy the `Rig` pattern from `tests/test_channel_bank.py`: real `Engine`, `X32Simulator(routing=(0, 1, 18, 3))` so channels 17-24 are playback, `channels_file=tmp_path / "channels.json"`, `listener_overrides=dict(settle_s=0.3, dwell_s=0.6)`, and `min_interval_s=1.0`.

```python
def test_nothing_happens_until_the_list_is_confirmed(make_rig):
    rig = make_rig(mode="suggest")
    assert wait_for(lambda: rig.snap()["channel_help"]["needs_setup"])
    time.sleep(2)
    assert rig.writes("/ch/") == [] and rig.writes("/-prefs/rta") == []

def test_flat_channel_gets_a_preset_offer_and_apply_writes_it(make_rig):
    rig = make_rig(mode="suggest"); rig.confirm({5: "acoustic_guitar"})
    rig.flatten(5)                                        # helper: zero ch 5 gains on the sim
    assert wait_for(lambda: rig.suggestion("preset:5"))
    assert rig.suggestion("preset:5")["changes"][0]["what"] == "Low cut"
    assert rig.engine.apply("preset:5") == (True, "")
    assert rig.sim.state["/ch/05/preamp/hpon"] == 1

def test_preset_never_applies_in_auto(make_rig):
    rig = make_rig(mode="auto"); rig.confirm({5: "acoustic_guitar"}); rig.flatten(5)
    assert wait_for(lambda: rig.suggestion("preset:5"))
    time.sleep(2)
    assert rig.sim.state["/ch/05/preamp/hpon"] == 0

def test_boomy_kick_is_cut_in_auto_then_undo_puts_it_back(make_rig):
    rig = make_rig(mode="auto"); rig.confirm({9: "kick"})
    rig.sim.channel_tone[9] = {125: 12.0}
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) < -0.5, timeout=30)
    assert rig.engine.revert_all()[0]
    assert eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) == pytest.approx(0.0, abs=0.01)

def test_leave_alone_and_playback_are_never_written(make_rig):
    rig = make_rig(mode="auto"); rig.confirm({9: "kick"})
    rig.sim.channel_tone[18] = {125: 12.0}; rig.sim.channel_tone[9] = {125: 12.0}
    wait_for(lambda: rig.writes("/ch/09/eq"), timeout=30)
    assert rig.writes("/ch/18/") == [] and rig.writes("/ch/05/") == []

def test_linked_pair_writes_both_and_hand_change_holds_both(make_rig):   # Review Focus 4
    ...  # confirm {7: "keys"}, flatten 7 and 8, apply preset:7: ch 07 and ch 08 get the same values.
         # sim.set_local("/ch/08/eq/2/g", ...) from the console: a later Auto plan on /ch/07 is refused "by hand".

def test_rename_drops_pending_suggestions(make_rig):                     # Review Focus 3
    ...  # confirm {5: "acoustic_guitar"}, flatten 5, wait for preset:5; sim.set_local("/ch/05/config/name", "Guest")
         # wait: preset:5 is gone, and channel 5 status is "leave_alone"

def test_mixer_page_spectrum_pauses_listening(make_rig):
    rig = make_rig(mode="suggest"); rig.confirm({9: "kick"})
    assert wait_for(lambda: rig.snap()["channel_help"]["listening"]["listening"])
    assert rig.engine.channels.set_rta_source("main") == (True, "")
    assert wait_for(lambda: rig.snap()["channel_help"]["listening"]["paused"] == "spectrum")
    assert rig.sim.state["/-prefs/rta/source"] == 72

def test_one_auto_move_per_tick(make_rig):
    ...  # confirm {9: "kick", 10: "snare"}, tones on both; across the first two writes, write times differ by >= TICK_SECONDS
```

`Rig` helpers: `snap()`, `suggestion(id)`, `confirm(kinds)`, `flatten(n)`, `writes(prefix)`.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_channel_help.py -q`
Expected: FAIL with `ModuleNotFoundError: app.channel_help`.

- [ ] **Step 3: Implement `app/channel_help.py` and the engine and channel bank changes**

- [ ] **Step 4: Run the new tests and the whole suite**

Run: `python3 -m pytest tests/test_channel_help.py -q && python3 -m pytest -q`
Expected: all PASS (apart from the known timing-sensitive test, see Global Constraints).

- [ ] **Step 5: Commit**

```bash
git add app/channel_help.py app/engine.py app/channel_bank.py tests/test_channel_help.py
git commit -m "Channel EQ help: starting presets and listening, through the safety guard"
```

---

### Task 9: Server actions

**Files:**
- Modify: `app/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `Engine.confirm_channels`, `Engine.set_channel_listening`, `Engine.offer_fresh` (Task 8).
- Produces POST actions:
  - `channel_setup` `{"kinds": {"5": "acoustic_guitar", …}}`: keys are channel numbers as strings, values instrument ids. A non-dict body, non-numeric keys or non-string values get `(False, "That channel list was not valid.")`.
  - `channel_listen` `{"on": bool}`
  - `channel_fresh` `{"n": int}`, validated like `gain`.
- `is_safe_action`: `channel_listen` with `on is False` needs no PIN. The other two do.

- [ ] **Step 1: Write the failing tests**, following the existing server test style:
  - `test_channel_setup_needs_pin` (401 without the PIN, then ok with it).
  - `test_pausing_listening_needs_no_pin`.
  - `test_channel_setup_rejects_bad_body` (`{"kinds": [1, 2]}` gives `ok: false`).
  - `test_state_includes_channel_help` (`GET /api/state` has a `channel_help.channels` list).

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest tests/test_server.py -q`
Expected: the new tests FAIL with "Unknown action."

- [ ] **Step 3: Implement the three actions and the PIN rule**

- [ ] **Step 4: Run them to verify they pass**

Run: `python3 -m pytest tests/test_server.py tests/test_mixer_server.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/server.py tests/test_server.py
git commit -m "Add channel setup, listening and start fresh actions"
```

---

### Task 10: Dashboard and Mixer page

**Files:**
- Modify: `app/static/index.html`, `app/static/app.js`, `app/static/app.css`, `app/static/mixer.js`
- Test: browser check with Playwright against `./start.sh demo` (or `python -m app.main --simulate`); screenshots saved to the scratchpad.

**Interfaces:**
- Consumes: `state.channel_help` (Task 8), and the actions `channel_setup`, `channel_listen`, `channel_fresh` (Task 9). Also the `changes` rows on preset suggestions, and `listening` in `/api/channels`.
- Produces, on the Dashboard:
  - A **Channels** section after "How much should the app do?". Each row shows `Ch N`, the console name, the instrument label, a status word (Listening, Sounds right, Suggestion, Quiet, Leave alone, Playback) and the app's change ("−1.5 dB at 125 Hz").
  - A **Pause channel listening** / **Resume channel listening** button.
  - A **Set up channels** button.
  - A **Start fresh** button on rows whose channel isn't flat.
- A **Channel setup** dialog (`<dialog id="dlg-channels">`, like `dlg-pin`): one row per entry with a `<select>` of `kinds`. Playback rows are shown disabled with the label "Playback (always left alone)". A **Confirm** button sends `channel_setup`. It opens automatically once per page load while `needs_setup` is true.
- Suggestions with `changes` show a small before/after table under the title.
- Undo list: includes channel `changes` next to the existing mix changes.
- Mixer page: when `listening.paused == "spectrum"`, `#mx-notice` reads "Channel listening is paused while you use the spectrum. It starts again in N min." When `listening.channel` is set, it reads "The app is using the spectrum to listen to channel N."
- Wording follows the existing page: plain words, sentence case.

- [ ] **Step 1: Start the demo and record the current Dashboard**

Run: `python3 -m app.main --simulate --port 8090` in the background, then take a Playwright screenshot of `http://127.0.0.1:8090/`.
Expected: the page loads with no console errors.

- [ ] **Step 2: Build the Channels section, the setup dialog, the before/after table and the Mixer notice**

- [ ] **Step 3: Check it in the browser** with a Playwright script, at desktop width, iPad (`devices["iPad (gen 7)"]`) and phone width, in dark mode:
  - The setup dialog opens.
  - Picking "Kick" for channel 9 and confirming makes the dialog close and the Channels row show "Kick".
  - Setting `channel_tone` isn't reachable from the page, so post `channel_fresh` for channel 5 and check that the before/after table appears in "What to change".
  - Pause makes the button read Resume.
  - On the Mixer page, choosing Main in the spectrum picker shows the paused notice.
  - No errors in the page console.

Expected: every check passes; send the screenshots to the user.

- [ ] **Step 4: Run the whole suite**

Run: `python3 -m pytest -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/static/index.html app/static/app.js app/static/app.css app/static/mixer.js
git commit -m "Show channel EQ help on the Dashboard and Mixer page"
```

---

### Task 11: Documentation

**Files:**
- Modify: `README.md`, `docs/development-log.md`, `docs/startup-guide.html` (and regenerate `docs/Sound-Assistant-Startup-Guide.pdf` the same way it was made, if a generator is in the repo; otherwise leave the PDF and say so)

- [ ] **Step 1: Update the docs**
  - **README:** a "Channel EQ" section covering what it does, what it never touches, the one-time Channel setup, Pause channel listening, and that it is unverified on the real board.
  - **Development log:** an entry for this milestone with test counts.
  - **Startup guide:** a short "First time: confirm the channel list" step, plus the site visit checklist from the spec (RTA numbering, band centres, low cut scaling, P16 tap point, playback routing).

- [ ] **Step 2: Check that the links and commands in the changed docs are correct** (`grep -n "start.sh\|setup.sh" README.md docs/startup-guide.html`)

- [ ] **Step 3: Commit**

```bash
git add README.md docs/development-log.md docs/startup-guide.html
git commit -m "Document channel EQ help"
```

---

## Plan calls (not in the spec)

- Channel help does nothing for a channel until the channel list is confirmed: no listening, no offers, no writes. Unconfirmed channels are treated as Leave alone.
- Originals are recorded at each control's first write rather than for every channel at start-up. That is equivalent: before the first write, the console's value *is* the starting point, and a person's change updates it.
- A starting preset (flat or Start fresh) is checked against the guard's absolute limits but not its per-move and drift limits, because a person approved the full before/after. Its values still don't move the starting point, so Undo all brings back the old EQ, and later Auto moves stay limited relative to the old starting point.
- Channel Auto moves don't depend on the room mic, so channel help works before the UMIK-1 arrives. Main's moves keep their existing gate.
- Turning on Hands off hands the RTA back with one restoring write, the same way Undo all is allowed under Hands off.
- Linked pairs: the app writes both channels itself rather than relying on the console's link settings.
- "Playback" means routed from the USB card (`/config/routing/IN` values 16-19). This must be confirmed on the real board.
