# Channel EQ: decisions made during the build, and what's left

The build ran task by task with a review after each step, then a whole-branch review and one fix wave. The full suite was at 509 passed, twice in a row, with no reruns. Not yet tried on the real X32. The design is `docs/superpowers/specs/2026-12-23-channel-eq-design.md` and the plan is `2026-12-23-channel-eq.md`.

## Calls made on your behalf (in order), and what each costs if wrong

1. **Simulator links:** the simulator links only channels 7-8 (Keys L/R). The X32 only links odd/even pairs. *If wrong:* nothing.
2. **Test confirms:** test confirms mark every other channel as Leave alone, so the tests behave the same every run. *If wrong:* the tests are slightly less realistic.
3. **Test band setup:** tests that expect a cut near 125 Hz first turn band 1 into a normal EQ band. The simulator's band 1 starts as a low cut filter, which the app can't adjust. *If wrong:* nothing.
4. **"Flat" flag:** each channel row carries a "flat" flag, so the page knows when to offer Start fresh. *If wrong:* nothing.
5. **Two-word names:** two-word names are checked before single words. That way "Lead Gtr" is a guitar, "Bass Drum" a kick and "Bass Voc" a backing vocal. *If wrong:* a slightly more complex matcher.
6. **Channel list size:** the channel list only has entries for channels the board reports, so the app always passes all 32. *If wrong:* nothing.
7. **Linked pairs:** a linked pair only counts as confirmed if both channels' names still match. Linking two channels after setup asks again. *If wrong:* one more field in channels.json.
8. **What "flat" means:** a channel counts as flat as the design says, from levels and the low cut only. A starting EQ also turns off any leftover filter bands, so the result is exactly the starting EQ. *If wrong:* one extra change per such band, shown in the before/after list.
9. **Cuts first:** the judge looks for cuts first. A missing low end or top end, which the app can't boost, can't hide a real problem elsewhere. *If wrong:* nothing.
10. **Quiet channels:** a channel that was quiet on its last turn gets no suggestion. *If wrong:* nothing.
11. **Handing the analyser back:** if the board can't be reached when the app hands the analyser back, the app retries when it can. It doesn't retry if someone used the analyser in the meantime. *If wrong:* a little extra state.
12. **Mixer page polling:** while the app is borrowing the analyser, the Mixer page stops asking the board which channel the analyser is on. Otherwise late replies could look like a person and pause listening for 3 minutes. *If wrong:* the Mixer page shows the app's channel from its own state.
13. **Putting a value back:** putting a value back by hand to exactly what it was before now counts as a hand change, on Main too. *If wrong:* a very late reply from the board could pause a mix for 60 s.
14. **Parallel work (you asked for speed):** the screens and the docs were built in parallel, in separate copies, against a written data format, then merged. *If wrong:* small mismatches, which the live check would have caught.
15. **Undo button:** "Put everything back" shows whenever there is anything to undo, including a low-cut-only change. *If wrong:* nothing.
16. **Test isolation:** tests never read or write your real settings folder. *If wrong:* nothing.
17. **Board steps:** frequencies, Q and the low cut are sent in the board's own steps, using the step counts from the X32 protocol document. Comparisons allow half a step. *If wrong (the real board uses different steps):* starting EQs could read as "changed by hand", and Undo might not restore their frequencies exactly. This is on the site checklist.
18. **Frequency labels:** frequencies are labelled by the board step's roundest number, so the kick's 3.5 kHz shows as "3.6 kHz". *If wrong:* labels a few percent off.
19. **Main muted (reversed by call 21):** muting Main doesn't stop channel Auto. *Reversed:* see call 21.
20. **Review of the last fix-up pass:** the last fix-up pass was reviewed as part of the final whole-branch review, not on its own. *If wrong:* issues are found later, but still before merging.
21. **Main muted:** channel Auto now stops while Main is muted, like Main's own Auto. Suggestions still show. The reason: while Main is muted the singers' monitors may be the only thing hearing the channels. *If wrong:* no channel Auto during a soundcheck with Main muted.
22. **One final fix wave:** all the final review's findings, plus the small safety fixes, went into one fix pass. *If wrong:* a bigger final change to review, which was reviewed.

Also decided during the build:
- **Watch mode:** the app doesn't borrow the board's analyser in Watch, because Watch means nothing on the board changes.
- **Headline:** the status headline stays about the room.
- **Put everything back in Auto:** after "Put everything back" in Auto, the app switches to Suggest so it doesn't redo its changes.
- **Undo while offline:** "Put everything back" is refused while the board is offline, and the undo record is kept.

## Still open (small; none blocks use in Suggest mode)

**Check on the real board** (they're in the startup guide's site checklist):
- the analyser channel numbering and its 100 bands;
- the band centres;
- the step counts for frequency, Q and low cut;
- the P16 tap point;
- which channels the routing marks as playback;
- that picking the analyser on the desk pauses listening;
- that Hands off puts the analyser back.

**Channel names that fall back to Leave alone** (safe, a person picks the instrument):
- "E Gtr", "Ac Gtr", "A Gtr", "AcGt", "Kik", "FlTom", "OHead", "BVox", "LdVox", "Voc 1", "Lavalier";
- plurals like "Bass Drums".

**Channel names that guess wrong** (a person confirms every guess):
- "Pianotrk" guesses keys;
- "Lead Gtr Vox" guesses electric guitar.

**Hand-editing the instrument file** (`ai/instruments.json`) can break things:
- a malformed target or a duplicate id isn't caught;
- `phrases` aren't checked.

**Channel list:**
- Unlinking a pair can bring back an older saved choice for the second channel.
- Two small test gaps: no test for the pair-mismatch refusal or for removing a link after confirmation.

**Starting EQ:**
- It turns EQ on before zeroing the other bands, so stale settings may be audible for a moment.
- The Q range numbers are repeated in two files.

**Judging:**
- One test name is misleading: at the default settings every cut is exactly 2 dB.
- A reading with the wrong number of bands raises a raw error.

**Analyser borrowing:**
- A setting changed while offline, with a restore still pending, can cause an unnecessary 3-minute pause.
- Pre/post changed on the desk while offline is overwritten on reconnect.
- The simulator's pre-EQ reading also drops the low cut.
- A desk pick of a recently visited channel pauses correctly, but isn't kept as the new setting afterwards.
- One test comment reads oddly.
- One lost reply triggers the 30-second "can't read" pause.
- A spectrum picked in Watch isn't held if someone switches to Suggest within 3 minutes.

**Safety rules:**
- A very late reply from the board, or a lost Undo write, can pause a mix for 60 s. This errs on the side of holding.
- One internal bookkeeping difference can't happen today.

**Screens:**
- Screen readers may repeat the listening notice.
- The channel list has its own scroll area on iPad.
- The Start fresh toast ignores the server's message.
- The "Show all channels" toggles lack expanded/collapsed state.
- There are unused attributes.
- A channel heard once still shows "Not heard yet".

**Server and engine:**
- "05" is accepted as channel 5, so two entries for the same channel collapse into one.
- One server test checks only "ok".
- Pause/resume logs an event on every press.
- One redundant condition.
- Wording when no board is set up.
- A traceback in the log after changing the board's address.
- One timing detail could silently drop frames in a future fake-clock test.
