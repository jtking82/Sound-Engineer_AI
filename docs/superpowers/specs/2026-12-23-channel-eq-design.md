# Channel EQ for each instrument and vocal: design

**Status:** approved in conversation on 2026-12-23. The approach and design were played back and approved first, then five adjustments to fit the merged app on `main` were approved the same day. This document writes both down.
**Builds on:** the live mix assistant on `main`: `app/engine.py`, `app/channel_bank.py` (Mixer page controls), `ai/safety.py` (safety guard), `ai/advisor.py`, `mixer/x32_meters.py` (meter and RTA feed), `mixer/x32_channels.py`, `mixer/x32_simulator.py`.

## Intent and why

The assistant already keeps the Main mix balanced from a room microphone, and the Mixer page already lets a person adjust any channel's EQ by hand. The church wants the assistant's help on each instrument and vocal channel too. Then the operator spends less attention on the house mix and more on the livestream, and volunteers get a consistent, clean sound week to week without touching EQ themselves.

The room mic hears everything blended, so it can't say which instrument causes a problem. The X32 Compact's only expansion slot (the USB card) carries the playback computer's stems, so channels can't be sent to the booth computer as audio. Instead the assistant borrows the console's own real-time analyser (RTA) over the network, points it at one channel at a time, and reads that channel's spectrum. The app already receives the RTA data (`MeterFeed`, `/meters/15`).

## Goals

1. Know what each channel is: read channel names from the console, guess an instrument type, and let a volunteer confirm the list once.
2. Offer a starting EQ for an instrument when its channel EQ is flat.
3. Listen to each channel in turn through the console RTA and propose small EQ adjustments when a channel sounds off for its instrument.
4. Use the existing modes (Watch, Suggest, Auto), Hands off, safety guard, Undo all and change log, so channels behave exactly like the Main mix does today.
5. Show it all on the Dashboard in a way a volunteer can read at a glance.

## Non-goals

- Pitch correction (on hold; see the reminder set for 2026-12-30 about the church's Scarlett interface).
- Guided ring-out / feedback detection (a separate feature after this one).
- Stems / playback channels, monitor (P16) mixes, dynamics, gates, preamp gain, faders, mutes, routing, sends.
- Continuous per-channel audio capture (not possible while the USB card carries the stems).
- Changing how the Mixer page's own hand controls work, beyond what's listed under "Mixer page".

## Anti-goals (would make this a failure even if it works)

- Overwriting EQ someone has dialed in, without a person approving it.
- The assistant fighting the operator: re-applying something a person just undid on the board, the iPad, or the Mixer page.
- The assistant and the Mixer page fighting over the console's RTA.
- Leaving the console's RTA pointed somewhere unexpected after the assistant stops.
- Changing what singers hear in their monitors without anyone knowing (see "P16 check").
- A setup step volunteers can't follow.

## Constraints and facts

**Console:** Behringer X32 Compact, OSC over UDP 10023 (existing `mixer/x32_client.py`). 32 input channel strips with four EQ bands each.

**RTA over OSC** (from the community X32 OSC protocol document and open-source projects that read it; one states it was verified on a real X32 Rack, firmware 2.07):
- `/-prefs/rta/source` (int): 0 none, 1 Monitor, 2–33 = Ch 01–32, 34–41 Aux 1–8, 42–49 FX returns, 50–65 Bus 1–16, 66–71 Matrix 1–6, 72 Main, 73 Mono. Already handled by `parse_rta_source` and `rta_label` in `app/channel_bank.py`.
- `/-prefs/rta/pos` (int): 0 = before EQ, 1 = after EQ.
- Data: `/meters/15`, already subscribed and decoded by `MeterFeed` (`mixer/x32_meters.py`): 100 log-spaced bands from 20 Hz to about 18.66 kHz (`RTA_FREQS`), in dB. Exact band centres must be confirmed on the real board with a test tone.
- The console has one RTA. While the assistant borrows it, the RTA view on the console screen follows the assistant. The assistant saves the console's source and position before borrowing and restores them when it stops listening, pauses, or exits.

**Channel addresses** (X32 OSC document; confirm scaling on the real board):
- Name `/ch/NN/config/name`, input source `/ch/NN/config/source`, mute `/ch/NN/mix/on`, link pairs `/config/chlink/1-2`, `/config/chlink/3-4`, ….
- EQ on `/ch/NN/eq/on`; four bands `/ch/NN/eq/{1..4}/{type,f,g,q}`. Frequency, gain and Q encoding already exist in `mixer/x32_channels.py`; band type (0 Low cut, 1 Low shelf, 2 Parametric, 3 Vintage, 4 High shelf, 5 High cut) does not yet.
- Low cut `/ch/NN/preamp/hpon` (0/1) and `/ch/NN/preamp/hpf` (float, 20–400 Hz, logarithmic). Not yet handled anywhere.
- Input routing (`/config/routing/IN/...`, read by `preamp_route`) says whether a channel's input comes from a local preamp or from the USB card.

**Existing behaviour to keep** (`app/engine.py`, `ai/safety.py`):
- The modes are Watch (`monitor`), Suggest and Auto. The app never starts in Auto. Hands off blocks every write.
- Safety guard limits: an EQ band moves at most 4 dB down or 2 dB up from where the app first found it. Each move is at most 1 dB in Auto or 3 dB when approved, with at least 8 s between automatic moves of the same control. Auto never boosts (`auto_boost` off).
- A person's change pauses automatic changes to that whole mix for 60 s, and becomes the new starting point. The guard keys this by mix (`scope_of`), so `/ch/05/...` is naturally its own scope.
- Auto switches itself back to Suggest after 12 automatic changes in 10 minutes.
- A dismissed suggestion stays hidden for 5 minutes. Change log in `logs/changes.jsonl`.

## Approaches considered

1. **Network only, using the console's RTA (chosen).** No new hardware. Starting EQ plus listening to one channel at a time. Trade-off: each channel is re-checked about once a minute, not continuously. It also relies on the RTA addresses above, which need confirming on the real board.
2. **Starting EQ only, no listening.** Simplest, but can't react to how an instrument actually sounds on a given week.
3. **Per-channel audio to the booth computer.** Continuous and precise, but needs the USB card (taken by the stems) or extra hardware. Rejected for now.

## The design

### Channel list

- On start, and when names change, the assistant reads all 32 channel names and guesses a type from each: Lead vocal, Backing vocal, Speaking mic, Acoustic guitar, Electric guitar, Bass, Keys, Kick, Snare, Toms, Overheads, or Leave alone.
- Name matching is case-insensitive keyword matching (e.g. "vox", "vocal", "ld" → vocal; "ag", "acoustic" → acoustic guitar; "kick", "kik", "bd" → kick; "trk", "track", "stem", "click", "playback" → Leave alone). Unnamed or unrecognised channels default to Leave alone.
- **Channels whose input comes from the USB card (the playback stems) are always Leave alone**, decided from the console's input routing, whatever their name. A volunteer can't change that on the setup screen.
- A volunteer confirms or corrects the list once on a **Channel setup** screen. The confirmed list is saved locally next to the app's settings (in the same config folder as `settings.json`, never committed), keyed by channel number and name. If a channel's name changes on the console, that channel goes back to a fresh guess and is flagged for confirmation.
- Linked stereo pairs (for example keys L/R) are one entry.
- **Leave alone is enforced in the engine**, not just hidden in the page: the assistant never writes to such a channel.

### Help 1: starting EQ (flat channels only)

- A channel counts as flat when its four band gains are all within ±0.25 dB of 0 and its low cut is off (or its EQ is switched off).
- Each instrument type has a gentle starting preset: a low cut and up to three bands (example: Acoustic guitar: low cut 100 Hz, −2 dB at 250 Hz, +1.5 dB at 5 kHz). Presets live in one editable data file in the repo.
- It appears as a suggestion with the full list of changes. **It always needs a person to approve it, including in Auto.** Applying it may set band type, frequency, Q and gain, and turn the low cut and EQ on. This is the only time the assistant changes anything other than band gain.
- A channel that already has EQ is never offered a starting preset unprompted. Its row has a **Start fresh** button that shows the current EQ next to the preset (before and after) and needs confirming.
- The app needs two new write paths for this: band type and low cut (on and frequency). They are used only by starting presets and by Undo all.

### Help 2: small adjustments from listening

- The assistant cycles the RTA through the channels that are not Leave alone and not muted. For each channel it sets the source, waits briefly for the reading to settle, then listens for a few seconds, after EQ (`pos` 1) so it hears the result of its own changes.
- Channels that are silent during their turn are skipped and not judged.
- Readings from a channel's visits are averaged, so one loud chord doesn't trigger a change.
- Each instrument type has a target balance over the frequency range that matters for it (a kick isn't judged on 10 kHz). The 100 RTA bands are grouped into wider bands for comparison, relative to the channel's own median like the room analysis today, so only the balance matters.
- When a channel is off by more than the tolerance, the proposal adjusts the **gain** of the existing EQ band nearest the problem, exactly as the Main mix does now, through the same safety guard and limits. If no band is near enough, or the EQ is off, it says so instead.
- Auto makes at most one change at a time across the whole console (Main and channels together), then lets that channel be heard again before judging it.
- Suggest and Auto follow the one global mode.

### Safety

- On start the assistant saves every channel's full EQ: EQ on/off, the four bands' type/frequency/gain/Q, and low cut on/frequency. This is each control's **starting point**. A person's change on the board, the iPad, or the Mixer page updates it; the assistant's own changes never do.
- **Undo all** restores every channel control the assistant changed (type, frequency, Q, gain, EQ on, low cut) and Main to its starting point. This also removes applied starting presets. Today the guard only remembers band gains and faders, so it is extended to remember these too.
- A starting preset does not move the starting point, so its gains count toward the guard's 4 dB down / 2 dB up limit for that band.
- A person's change to a channel's EQ counts as a hand change for that channel (60 s pause, new starting point). Today the engine only notices hand changes on Main and the stream, so it is extended to notice them on channels too. That covers changes arriving from the console and changes made on the Mixer page.
- If the console drops off the network while the RTA is borrowed, the assistant saves the console's RTA setting again when it reconnects, before borrowing it, and restores it as usual when it stops.
- Hands off stops channel changes too.
- **Pause channel listening** on the Dashboard hands the RTA back to the console straight away (restoring its previous setting) for anyone who wants to use it on the desk.
- Never touched: preamp gain, phantom power, faders, mutes, routing, sends, dynamics, Leave alone channels.

### Mixer page

- When someone picks a spectrum source or before/after EQ on the Mixer page, channel listening pauses at once and the Mixer page and Dashboard say so ("Channel listening is paused while you use the spectrum"). The person's choice stands; the assistant doesn't restore its own setting over it.
- Listening resumes by itself a few minutes after the last spectrum change on the Mixer page, saving the console's RTA setting again first. The Pause button and Hands off also keep it paused.
- A person's channel EQ change on the Mixer page is a hand change (see Safety).

### P16 check (on site)

Depending on where the X32 takes the Ultranet feed for the P16 personal monitors (before or after channel EQ), channel EQ changes may also change what performers hear. This is checked on the real board during the site visit and noted in the startup guide. No code depends on it.

### Dashboard

- New **Channels** card: one row per channel: number, name, instrument, status (Listening, Sounds right, Suggestion, Quiet, Leave alone, Playback), and how far its EQ has moved from the starting point. Suggestions appear in the existing Suggestions list with the channel named ("Ch 5 Acoustic guitar: too boomy around 200 Hz").
- **Channel setup** screen: the guessed list with a type picker per channel and a Confirm button. Shown automatically while the list is unconfirmed. Playback channels show as locked to Leave alone.
- **Start fresh** with before/after, and **Pause channel listening**.

### Simulator and tests

- The simulator (`mixer/x32_simulator.py`) already has 32 named channels with four-band EQ, input routing, the RTA preferences and `/meters/15` replies per channel. Extend it with low cut, channel links, band type writes, and RTA readings shaped by that channel's EQ (so a cut the assistant makes shows up in the next reading, a closed loop like the simulated room today).
- Unit tests for: name guessing, USB-card channels locked to Leave alone, flat detection, band grouping, proposal rules and limits, Leave alone enforcement, RTA save/restore (including after a reconnect), the Mixer page pausing listening, hand changes on channels, and Undo all removing presets.

### Site visit checklist (with the new mic)

1. RTA source numbering: pointing the RTA at Ch 5 from the app shows Ch 5 on the console.
2. RTA band centres: play a test tone into a channel and check which band peaks.
3. Low cut frequency scaling.
4. P16 feed: before or after EQ.
5. Channel names, the guessed instrument list, and which channels the routing marks as playback.

## Left to the builder

- The exact preset values and target balance per instrument (start gentle; keep them in the data file).
- Dwell and settle times, the silence threshold, how readings are averaged across visits, and how long after a Mixer page spectrum change listening resumes.
- How the 100 bands are grouped.
- Module layout, as long as it reuses the existing safety guard, advisor rules and change log rather than duplicating them.

## Calls made by the designer

- One global mode for Main and channels (simpler for volunteers).
- Starting presets always need approval, even in Auto.
- Measuring after EQ, so the assistant hears its own changes.
- One Auto move at a time across Main and channels together.
- Unrecognised channel names default to Leave alone.
- A Pause channel listening control, so the console's RTA can be taken back at any time.
- Starting presets don't move the starting point; Undo all removes them; their gains count toward the guard's limits.
- After a network drop, the console's RTA setting is saved again on reconnect before it is borrowed.
- Channels use the merged app's existing safety guard limits rather than separate numbers.

Approved adjustments for the merged app (2026-12-23): hand changes on channels are noticed, including from the Mixer page; the Mixer page spectrum pauses channel listening; USB-card channels are always Leave alone; channels use the existing guard limits and mode names; band type and low cut writes are added and Undo all restores them.
