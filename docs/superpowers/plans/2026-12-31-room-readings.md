# Room Readings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Dashboard's room balance judge a live mix fairly: average over about 30 seconds, compare with a live-mix target, allow a wider "about right" zone, and show smaller boxes.

**Architecture:** The judging lives in `ai/advisor.py`, fed by `audio/bands.py`. Its numbers come from `app/settings.py` through `Engine._make_advisor`. The boxes are drawn by `renderLadder` in `app/static/app.js` and styled in `app/static/app.css`. Each part changes in place.

**Tech Stack:** Python 3, NumPy, pytest, plain JS/CSS, Playwright for the page check.

**Spec:** `docs/superpowers/specs/2026-12-31-room-readings-design.md`

## Global Constraints

- Branch `feature/mixer-board` (or a worktree branch from it). Full suite: `python3 -m pytest -q` (about 4 min, 509 tests at the start, all must pass).
- Averaging window: about 30 s. A new setting, `averaging_seconds`, defaults to `30.0` and is valid from 5 to 120. The exponential average's time constant is `averaging_seconds / 2`.
- Tolerance default `6.0` dB for "too much". "Too little" stays `tolerance + 2`, so 8 dB. Persistence default `20.0` s.
- New default `TARGET_DB = [3.0, 3.0, 2.0, 1.0, 0.0, -2.0, -4.5, -8.0]` for 63 Hz–8 kHz. It can be overridden by a new setting, `target_db`: 8 numbers, each from −15 to +15, or `null` for the default.
- Boxes: about half their current height. Each box still means 2 dB.
- Clipping, silence, level warnings and the safety limits don't change.

## Review Focus

1. **The booth computer's saved `settings.json` holds the old defaults** (`tolerance_db: 5.0`, `persist_seconds: 10.0`), because `save()` writes every field. Without a migration the new defaults never apply. Pinned in Task 1 (`settings_version`).
2. **A hand-edited `target_db`** that is wrong (7 numbers, text, out of range) must fall back to the default, not crash. Pinned in Task 1.
3. **After a silence (a prayer, between songs)** the average restarts. The page must say "Listening" until a full window has been heard again, not judge from a few seconds. Pinned in Task 1.
4. **A real, lasting problem must still be suggested** with the slower settings (the simulator's "muddy" room within about 60 s). Pinned in Task 1.
5. **The smaller boxes must still be readable** on a phone and in dark mode. Pinned in Task 2 (screenshots).

---

### Task 1: Judge over a longer window with a live-mix target

**Files:**
- Modify: `app/settings.py`, `ai/advisor.py`, `app/engine.py` (`_make_advisor` only)
- Test: `tests/test_advisor.py`, `tests/test_settings.py` (create it if there's no settings test file; check `tests/` first)

**Interfaces:**
- Produces:
  - `Settings.averaging_seconds: float = 30.0`.
  - `Settings.target_db: Optional[list[float]] = None`.
  - `Settings.settings_version: int = 2`.
  - The changed defaults: `tolerance_db = 6.0`, `persist_seconds = 20.0`.
  - `Advisor(..., slow_s=...)` is unchanged as a parameter; `_make_advisor` passes `slow_s=s.averaging_seconds / 2` and `target_db=s.target_db`.
  - `Analysis.settled` is True only after sound has been heard for `max(persist_s, 2 * slow_s)` seconds.
- Migration in `Settings.validate()` (or `from_dict`): a loaded file with no `settings_version`, or version below 2, gets `tolerance_db` 5.0 → 6.0 and `persist_seconds` 10.0 → 20.0, only when they equal those old defaults exactly. Then it is set to version 2. Other values are left alone.

- [ ] **Step 1: Write the failing tests**

```python
def test_new_defaults():
    s = Settings()
    assert (s.averaging_seconds, s.tolerance_db, s.persist_seconds) == (30.0, 6.0, 20.0)

def test_old_saved_defaults_are_moved_on():          # Review Focus 1
    s = Settings.from_dict({"tolerance_db": 5.0, "persist_seconds": 10.0}).validate()
    assert (s.tolerance_db, s.persist_seconds, s.settings_version) == (6.0, 20.0, 2)

def test_values_a_person_chose_are_kept():
    s = Settings.from_dict({"tolerance_db": 4.0, "persist_seconds": 15.0}).validate()
    assert (s.tolerance_db, s.persist_seconds) == (4.0, 15.0)

@pytest.mark.parametrize("bad", [[1] * 7, ["a"] * 8, [20] * 8, "flat"])
def test_bad_target_falls_back(bad):                  # Review Focus 2
    assert Settings.from_dict({"target_db": bad}).validate().target_db is None
```

In `tests/test_advisor.py`:
- `test_one_loud_bar_does_not_flag_a_band`: feed balanced frames for 30 s, then +10 dB at 125 Hz for 3 s, then balanced again. No band's `state` is ever "high", and there are no suggestions.
- `test_lasting_mud_is_still_suggested`: +10 dB at 250 Hz throughout gives an `eq:250:cut` suggestion within 60 s of simulated time and not before 20 s. Use the advisor directly with a fake clock, as the existing tests do.
- `test_listening_until_a_full_window_after_silence`: frames for 40 s (settled), then silence, then sound again. `settled` stays False for the first 29 s after sound returns and is True by 31 s. Review Focus 3.
- `test_default_target_is_the_live_mix_curve`: `Advisor().target_db == [3.0, 3.0, 2.0, 1.0, 0.0, -2.0, -4.5, -8.0]`.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m pytest -q tests/test_advisor.py tests/test_settings.py`
Expected: the new tests fail.

- [ ] **Step 3: Implement the settings, migration, advisor defaults and `_make_advisor` wiring.** `validate()` checks `averaging_seconds` from 5 to 120, and `target_db` as above. Existing tests that relied on the old 5 dB / 10 s defaults should pass the old values explicitly, rather than being weakened. List them in the report.

- [ ] **Step 4: Run the focused tests, then the full suite**

Run: `python3 -m pytest -q tests/test_advisor.py tests/test_settings.py tests/test_engine.py && python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add app/settings.py ai/advisor.py app/engine.py tests/test_advisor.py tests/test_settings.py
git commit -m "Judge the room over 30 seconds against a live-mix target"
```

---

### Task 2: Smaller boxes on the Dashboard

**Files:**
- Modify: `app/static/app.css` (`.ladder`, `.seg`, `.mid`, `.col .name`, `.col .word`), and `app/static/app.js` (`renderLadder`) only if the legend or colours need it.
- Test: a Playwright check in the practice demo, with scripts in `/tmp/claude-0/s/323248927042/scratchpad/ladder/` (not in the repo).

**Interfaces:**
- Consumes: `state.audio.tolerance_db` (now 6 by default), `state.audio.bands`.

- [ ] **Step 1: Screenshot the current Dashboard.** Run `python3 -m app.main --simulate --port 8096` in the background, then take a Playwright screenshot of the room balance section at desktop and iPad widths.

- [ ] **Step 2: Halve the box height.** Change `.seg` from 15 px to 7 px tall, and reduce its margins and the ladder padding to match. Each box still means 2 dB (`STEP_DB` unchanged). With `tolerance_db` 6, the first three boxes stay green.

- [ ] **Step 3: Check in the browser.** Screenshot at desktop, iPad (`devices["iPad (gen 7)"]`) and phone (390 px), in light and dark mode, with the "muddy" practice room. Check:
  - the boxes are about half as tall;
  - labels and words still fit;
  - nothing overlaps;
  - no console errors.

  This covers Review Focus 5. Save two screenshots for the user at deviceScaleFactor 2 to `/tmp/claude-0/s/323248927042/scratchpad/shots/ladder-*.png`.

- [ ] **Step 4: Run the server tests**

Run: `python3 -m pytest -q tests/test_server.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/static/app.css app/static/app.js
git commit -m "Smaller room balance boxes on the Dashboard"
```
