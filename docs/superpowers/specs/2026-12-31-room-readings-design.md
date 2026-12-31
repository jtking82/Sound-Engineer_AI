# Room readings that match what the room needs: short design

**Status:** proposed to the user on 2026-12-31 and included in the order of work they approved. Size: a small change.

**Why:** with the UMIK-1 at the mix position, 5–6 ft up (a good setup), the Dashboard kept showing bands as way too loud or too quiet when the mix needed little or no change. The user also wants the boxes smaller.

**What the code does today:** `audio/bands.py` smooths octave bands over about 0.6 s, and `ai/advisor.py` then averages over 4 s (`slow_s`). It compares the result with a fixed pink-noise-style curve (`TARGET_DB`) relative to the median band, with a 5 dB tolerance. Four seconds of live music swings by many dB from bar to bar and song to song, and a pink-noise curve isn't what a good worship mix measures like. So the boxes light up constantly.

**Approaches:**
1. **Longer averaging, a target for a good live mix, and a wider "about right" zone (chosen).** Small, and keeps today's design.
2. **Learn the target from the room:** a "This sounds right" button stores the current long-term balance as the target. Most accurate for this room, but it needs a good mix first. Offered to the user as a later step.
3. **Judge per song section.** Too complex for now.

**The change:**
- The averaging window becomes about 30 s for both the display and the suggestions. It's set in Settings and checked in the simulation.
- `TARGET_DB` becomes a gentle downward tilt typical of a live mix, and can be set in the settings file. The values are the builder's starting point, to be tuned with a recording from the room.
- Tolerance becomes 6 dB for "too much" and 8 dB for "too little". The middle band of the display stays green within the tolerance.
- The boxes take up about half their current height on the Dashboard. Each box still means 2 dB, so the meaning doesn't change.
- Suggestions still need the problem to persist, now for 20 s instead of 10 s.

**Left to the builder:** the exact target values (to be tuned with a recording from the room), and how the longer average is shown while it fills.

**Not changed:** clipping and silence warnings, level warnings, the safety limits.
