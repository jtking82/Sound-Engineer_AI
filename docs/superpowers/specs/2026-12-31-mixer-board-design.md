# Mixer page that works like the board: design

**Status:** the design was played back to the user and approved in conversation on 2026-12-31 ("Design looks right"). This document writes it down.
**Builds on:** the Mixer page on `main`: `app/static/mixer.js` / `mixer.css`, `app/channel_bank.py`, `mixer/x32_channels.py`, `mixer/x32_meters.py`, `app/server.py`.

## Intent and why

Today's Mixer page shows the 32 channels in one long scrolling row, plus Main and Stream, with an EQ and compressor panel below. The user finds it clunky. They want it to look and work like their X32 Compact: eight faders at a time, layer buttons to switch between them, Mute, Solo and EQ on every channel, and the buses on their own layers.

**How this church uses its buses:** as groups of "like" channels, for example TRACKS, DRUMS or VOCALS. One bus fader moves the whole group, instead of moving each vocal channel separately.

## Goals

1. Layer buttons like the board's: **Ch 1–8, Ch 9–16, Ch 17–24, Ch 25–32, Buses 1–8, Buses 9–16**, plus ◀ ▶ to step between layers.
2. Eight strips at a time on a computer or iPad (four on a phone). Each strip has its name and colour from the board, a level meter, a fader, **Mute**, **Solo** and **Select**.
3. **Main and Stream always on the right**, like the board's main fader, each with a fader and Mute.
4. **Bus strips work like channel strips.** The fader moves the whole group, and each strip has Mute, Solo and Select.
5. **Select opens a panel under the faders**, like the board's screen:
   - **For a channel:** EQ (4 bands) and compressor, the preamp gain as today, and "Goes to", which lists the buses this channel feeds.
   - **For a bus:** EQ (6 bands), compressor, and "In this bus", which lists the channels feeding it.
6. **Every change made on this page is confirmed with the board.** If the board doesn't take a change, the page says so instead of quietly showing the value (see "The EQ and compressor bug" below).

## Non-goals

- Changing which channels go into a bus (routing and sends stay on the board).
- DCAs, aux inputs, FX returns, matrices other than the Stream matrix, and Main EQ.
- The assistant changing anything on buses. It never does.
- Monitor mixes, P16s, scenes and snippets.

## Anti-goals (would make this a failure even if it works)

- A change that looks applied on the page but never reached the board.
- A stray touch on an iPad muting the drums mid-song.
- Losing the protections the page has today: the PIN, Hands off, the preamp gain lock, the fader ceiling, and a hand change pausing the assistant on that channel.
- The page fighting the board: someone moves a fader on the board and the page snaps it back.

## Constraints and facts

**Console:** X32 Compact, OSC over UDP 10023. It has 32 channels, 16 buses and 6 matrices. The Compact's surface has 8 channel faders, which is why eight strips at a time matches the board.

**Bus addresses** (X32 OSC protocol document; confirm on the real board):
- `/bus/NN/config/name`, `/config/color`, `/mix/fader`, `/mix/on`.
- `/bus/NN/eq/on`, plus 6 bands `/bus/NN/eq/{1..6}/{type,f,g,q}` (same scales as channel EQ).
- Compressor `/bus/NN/dyn/...` (same parameters as channels).
- Bus levels come from `/meters/2`, the first 16 values. The app already receives this (`mixer/x32_meters.py`, `BUS_FIRST`).

**Channel to bus sends** (for "Goes to" and "In this bus"): `/ch/NN/mix/MM/on` (0/1) and `/ch/NN/mix/MM/level` (fader scale), MM = 01–16. A channel counts as feeding a bus when its send is on and its level is above −90 dB. These values are read only when a strip is selected: 16 sends for a channel, or 32 channels for a bus.

**Solo:** `/-stat/solosw/NN`, 0/1. NN is 01–32 for channels and 49–64 for buses 1–16. Solo only changes what goes to the board's headphones and monitor speaker. Confirm the numbering on the real board.

**Existing behaviour to keep:**
- The PIN is needed for every change. Hands off blocks every change from this page.
- The fader ceiling and the preamp gain lock (small steps, a read-back check) stay.
- Phantom power is never offered.
- A person's EQ change on this page counts as a hand change for that channel and its linked partner (`ChannelHelp.hand_change`). When someone picks a spectrum source, channel listening pauses (`listener.person_used_rta`).
- Changes made on the board or another device show up on the page (`/xremote`). Changes made on the page are rate-limited and the last one always gets through (`write()` / `flush()` in `mixer.js`).

## The EQ and compressor bug (fix first; it gates the build)

The user reports that on the real board, faders and mutes from the Mixer page work, but EQ and compressor changes "did nothing". Against the simulated X32 over a real UDP socket, all three arrive. The OSC bytes match the protocol document (`,f` floats for EQ and threshold, `,i` for switches and ratio). The real cause isn't known yet. The user has been given a board check script that, for each of fader, EQ gain and compressor threshold, sends a value and reads it back, and reads a channel's EQ and compressor switches and band types.

- If the board refuses EQ and compressor writes, find out why and fix it before the new page is built on the same path.
- If the board takes them, the cause is something on the board (EQ or compressor switched off, a filter-type band, or the board's screen showing another channel). The page must then make that visible: show when the EQ or compressor is switched off, as today, and label filter-type bands.
- Either way: after every EQ, compressor, fader, mute or solo change from this page, read the value back from the board (about 0.3 s later). If it differs, show "The board didn't take that change" with what was asked, and show the board's real value. The preamp gain already works this way.

## Approaches considered

1. **Rebuild the Mixer page in place, reusing its controls and backend (chosen).** Reuse the fader, slider, EQ curve and send queue from `mixer.js` and extend `ChannelBank` to buses. Trade-off: a large rewrite of `mixer.js` layout code.
2. **Send people to Behringer's X32-Mix app for manual mixing.** It's free and already board-like. But it would lose the assistant, Hands off, the PIN and the hand-change rules on one screen. Rejected; mentioned to the user.
3. **A new page next to the old one.** It keeps two mixer pages to maintain and confuses volunteers. Rejected.

## The design

### Layout

```
 [Ch 1-8] [Ch 9-16] [Ch 17-24] [Ch 25-32] [Buses 1-8] [Buses 9-16]     ◀  ▶
 ┌──────┬──────┬──────┬──────┬──────┬──────┬──────┬──────┐ ┌──────┬──────┐
 │  01  │  02  │ ...                    8 strips        │ │ MAIN │STREAM│
 │ name │ name │                                         │ │      │      │
 │meter │fader │                                         │ │fader │fader │
 │[MUTE]│[MUTE]│                                         │ │[MUTE]│[MUTE]│
 │[SOLO]│[SOLO]│                                         │ │      │      │
 │[ SEL]│[ SEL]│                                         │ │      │      │
 └──────┴──────┴──────┴──────┴──────┴──────┴──────┴──────┘ └──────┴──────┘
  Selected: Ch 5 Acoustic    [ EQ ]  [ Compressor ]  [ Goes to: VOCALS ]
```

- **Layers:** the chosen layer is remembered on that device (`localStorage`). ◀ ▶ step through the six layers, wrapping around. Swiping isn't required.
- **Strips:** a strip shows the console name, or a plain default such as "Ch 5" or "Bus 3" when the name is empty, and the board's colour. Each has a meter, a fader with its dB value, and Mute, Solo and Select buttons with clear on/off states that match the board's colours: mute red, solo yellow.
- **Phones:** below about 700 px wide, four strips at a time. The layer buttons then step in halves of a layer (Ch 1–4, Ch 5–8, …).
- **Main and Stream** are pinned on the right with fader and Mute only, as today.
- **Selected panel:**
  - Tabs **EQ**, **Compressor**, and **Goes to** (for a channel) or **In this bus** (for a bus). The preamp gain card stays on the channel EQ tab, as today.
  - The EQ curve and band buttons are as today, for 4 or 6 bands. Filter-type bands are labelled, and their gain is disabled, as today.
  - "Goes to" and "In this bus" are read-only lists of names, for example "Kick, Snare, Toms, OH L/R".
- **Spectrum:** it moves into the selected panel as a **Show spectrum** button. Pressing it points the board's analyser at the selected strip and counts as a person using the analyser, so channel listening pauses as today. It no longer takes the top of the page.
- **Selecting doesn't change the board.** Select in the app doesn't change which channel is selected on the board.

### Behaviour and safety

- **The same protections apply to buses:** the PIN, Hands off, and the fader ceiling.
- **Bus mutes need a second confirmation**, because muting a group mutes many channels at once (anti-goal: a stray touch muting the drums). Tapping Mute on a bus strip arms it, and the button reads "Tap again to mute". A second tap within 3 seconds mutes. Unmuting is one tap. Channel mutes stay one tap, as today.
- **Solo** is one tap. A **Clear solo** button appears in the layer bar while anything is soloed.
- **Every change is read back** from the board (see the bug section).
- **A person's EQ change on a channel** stays a hand change for that channel and its partner. Bus changes don't involve the assistant.
- **Changes made on the board appear on the page** within a second, and never snap back.
- **The activity log** records bus mutes and unmutes, and solo on and off, like channel mutes today.

### Backend

- `ChannelBank` is generalised to "strips". A strip is a channel or a bus, with its OSC base and its band count (4 or 6).
- Overview reads cover bus names, colours, faders and mutes, alongside the channels.
- Detail reads cover the 4 or 6 EQ bands and the compressor of the selected strip. "Goes to" and "In this bus" are fetched when that tab is opened.
- `set_param` accepts the target `"bus"` with fader, mute, `eq_on`, `eq{1..6}_{f,g,q}` and the `dyn_*` parameters. A new `solo` parameter works for channels and buses.
- `/api/channels` gains `buses` and `solo` in the overview, and `detail` for a selected bus. The server's `channel` action gains a sibling `bus` action, or a `target` field (builder's choice). PIN rules are as today.
- The simulator gains 16 named buses (for example TRACKS, DRUMS, VOCALS) with EQ, compressor and meters; channel sends; and the solo switches.

### Tests

- Backend: bus overview and detail; bus EQ writes reach the simulator; solo writes; sends lists; Hands off and PIN refuse bus changes; read-back detects a refused change. Add a simulator option that ignores writes to chosen addresses, to test the refused case.
- Page: a Playwright check at desktop, iPad and phone widths:
  - layers switch;
  - eight (or four) strips show;
  - Mute, Solo and Select work;
  - a bus mute needs two taps;
  - EQ on a bus reaches the simulator;
  - a refused change shows the message;
  - no console errors.

## Site visit checklist additions

1. Solo numbering: soloing Bus 3 in the app lights Bus 3's solo on the board.
2. Bus names and colours match the board.
3. "In this bus" for DRUMS lists the drum channels.
4. An EQ change from the app shows on the board's screen with that channel selected on the board.

## Left to the builder

- How much of `mixer.js` to keep versus rewrite, provided it reuses the fader, slider, EQ curve and send queue.
- The exact strip sizes, meter style and breakpoints, matched to the current look and dark mode.
- How the read-back is timed and batched, provided a refused change is reported within about a second.

## Calls made by the designer

- Main and Stream keep fader and Mute only (no Main EQ on this page).
- Bus mute needs two taps; channel mute stays one tap.
- Solo needs the PIN like every other change.
- Select in the app doesn't change the board's selected channel.
- The spectrum moves into the selected panel and points at the selected strip only when asked.
- Changing which channels go into a bus stays on the board ("Goes to" and "In this bus" are read-only).
- Phones show four strips and the layers step in halves.
- Every change from this page is read back from the board.
