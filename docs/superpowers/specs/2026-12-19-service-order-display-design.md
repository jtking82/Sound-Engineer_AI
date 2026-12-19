# Service Order Display — Design

**Date:** 2026-12-19
**Status:** Draft, waiting for the project owner's approval
**Area:** Dashboard / Planning Center integration

## Intent

Volunteers running sound need to see where the service is and what's coming next. Right now that means opening Planning Center or asking the producer. The Sound-Engineer_AI dashboard will show the order of service from Planning Center Services. The current item is highlighted and enlarged, and the items just before and after it are visible. Each song shows its key, since subtle pitch correction may be added later and will need to know it.

This is display only. The app doesn't change the mix, the plan, or Services LIVE.

## Goals

- Show the order of service for today's plan of a chosen service type, or the next upcoming plan. The default service type is **Weekend Experience**.
- Show a **three-row window**: the previous item, the **current item** (highlighted and larger), and the next item.
- Give each row the **section name** from the plan's headers (WORSHIP SET, MESSAGE, RESPONSE TIME, and so on) plus the **item title**. A song also shows its **key**, and a key change shows as `C → D`.
- Let the user **scroll** through the whole order. **3 seconds** after the last touch or scroll, the list scrolls back so the current item is centered again.
- Follow **Services LIVE** automatically when someone is running it. Otherwise, let the user move the current item with **Prev / Next** buttons on the dashboard.
- Work in Safari on iPad and in browsers on Mac and Linux.
- Keep showing the last saved plan if the internet drops.

## Non-goals (for this piece)

- Controlling Services LIVE. Prev / Next only change this app's screens.
- Writing anything to Planning Center.
- Band roster, BPM, delay suggestions, timers or countdowns.
- Any mixer interaction, and pitch correction itself. The key is only displayed, for later use.
- A login on the dashboard. It's read-only and lives on the church network. *(Claude's call.)*

## Anti-goals (failure even if it "works")

- It disrupts live operations, for example by moving LIVE for other people's screens, or by breaking other parts of the app when Planning Center is unreachable.
- It ever shows a **blank screen** mid-service.
- It confuses a volunteer: settings clutter on the main screen, or unclear wording about what the app is doing.
- **Any personal information, login credential, API key or token ends up on GitHub**, whether in code, docs, tests, logs, commit messages or history. See "Privacy and secrets".

## Constraints

- Python app on the booth computer (Linux Mint for development, Mac as well). The iPad opens the dashboard in a browser over the local network.
- Planning Center access is **read-only**. It uses a Planning Center Personal Access Token (Application ID + Secret) that lives only in `.env` on the booth computer. See "Privacy and secrets".
- Planning Center rate-limits API calls. Polling LIVE every ~2 seconds, and only around service times, stays far below the limit.
- The project principles in the README apply: read-only first, preserve existing operations, test outside live services.

## Privacy and secrets (hard rule)

Nothing that identifies a person, and no credential of any kind, is ever committed or pushed to GitHub. That covers names, emails, phone numbers, Planning Center person IDs, tokens, API keys, passwords and secrets.

- **Credentials:** the Planning Center Application ID and Secret live only in `.env` on the booth computer. `.env` is git-ignored. The committed `.env.example` holds placeholders only, like `PCO_APP_ID=your-app-id-here`.
- **No people data at all:** the app never requests Planning Center people, rosters or assignments. It reads only the plan, its items, keys and LIVE status.
- **Item text:** item titles can sometimes hold a name (for example, a speaker written into a `MESSAGE:` title). That text appears only on the local dashboard and in the local cache. It's never written into tracked files.
- **Local cache:** the saved plan goes in a git-ignored folder (for example `data/`). It's never committed.
- **Test fixtures:** made-up data that follows the real plan structure, with generic item titles and no real IDs, names or notes.
- **Logs and errors:** never print the token, the Secret or the `Authorization` header. Error messages show the HTTP status and a plain explanation only.
- **Guard rails:**
  - An automated test fails if `.env` or the cache folder is tracked, or if any tracked file contains something that looks like a credential or an email address.
  - Before every push, review the full diff and run the same scan. Push only when it's clean.
- **Docs:** no names or church contact details. Refer to people by role ("the project owner", "the sound engineer").

## Look and feel (whole dashboard)

The project is still early, so the look doesn't need polish yet. It should still feel **clean and modern** everywhere:

- Dark theme for a dim booth, with high-contrast text.
- The system font (San Francisco on iPad and Mac, the system sans-serif on Linux).
- Generous spacing, rounded panels, thin subtle borders, no clutter.
- One accent color, used for the current item and other active states.
- Large touch targets (at least 44 px) for volunteers on the iPad.
- Smooth, short animations (about 200–300 ms) for scrolling and changes, never flashy.

**Frequency spectrum colors.** This applies when the live spectrum is built, which is a later piece. Color bars by level as a smooth gradient:

| Level | Color |
| --- | --- |
| Quiet | Blue |
| Good range | Green |
| Getting a bit too hot | Yellow |
| At or close to clipping | Red |

The level thresholds are settings, tuned once real measurement-mic data exists. Suggested starting points, in dBFS: blue below −40, green −40 to −12, yellow −12 to −3, red −3 and above. *(Claude's call.)*

## What the screen looks like

The visible area is exactly three rows tall.

```
THE SERVANT · Sun Dec 20 · 10:00 AM
─────────────────────────────────────
  WORSHIP SET
  Manger Throne                    G
┌───────────────────────────────────┐
│ RESPONSE TIME                     │
│ FALL LIKE RAIN               Key G│   ← current: larger, highlighted
└───────────────────────────────────┘
  RESPONSE TIME
  Back End Host
─────────────────────────────────────
● Following Services LIVE
[ ◀ Prev ]                [ Next ▶ ]
```

- **Row content:** a small section label, then the title, with the key on the right for songs.
- **Ends of the list:** before the first item, the top row is empty. After the last item, the bottom row is empty.
- **Scrolling:** drag on iPad, or use the wheel or trackpad on a computer. The current row keeps its highlight wherever it is in the list.
- **Snap back:** 3 seconds after the last touch, scroll, or wheel event, the list smooth-scrolls to center the current row. Every new touch restarts the 3-second timer.
- **Current item changes while the user is scrolled away:** the view doesn't jump. It snaps to the new current item once 3 seconds pass with no touch. If the user isn't scrolling, the list smooth-scrolls to the new current item right away.
- **Status line** (plain language, one line):
  - `● Following Services LIVE`
  - `Manual — use Prev / Next`
  - `Offline — showing plan saved at 9:42 AM`
  - `No upcoming Weekend Experience plan found`
  - `Planning Center isn't set up yet — see README`
- **Prev / Next:** greyed out while following LIVE, and active when LIVE isn't running. Having two sources at once would confuse a volunteer. *(Claude's call.)*
- For now this panel is the whole dashboard page. It becomes one panel when the Mixer section arrives later.

## How the current item is decided

1. **LIVE is running** (someone started it and an item is current): use LIVE's current item.
2. **Otherwise:** use the manual position, which the **server** holds. That way the iPad and booth computer show the same thing, and a page reload keeps the position.
3. **Nothing yet** (before service, no taps): the current item is the first non-header item.
4. Prev / Next stop at the first and last items.
5. If LIVE starts partway through, the app switches to following it. If LIVE stops, the app goes back to manual, starting from the last LIVE item.

## Planning Center data

Observed in the church's Planning Center account on 2026-12-19.

- **Service types:** the account has several, such as Weekend Experience and Youth Service. The service type is chosen in settings **by name**, so no IDs are stored in the repo.
- **Plan selection:** if a plan of the service type has a service time today, use it. Otherwise use the next upcoming plan. Plan times come from the API in UTC. Display them in the booth computer's local time.
- **Items:** `GET /services/v2/service_types/{st}/plans/{plan}/items?include=key,item_times`, in `sequence` order.
  - `item_type: header` means a **section label**. A header isn't a row; it sets the section for the rows after it. Items before the first header have no section.
  - `song`, `item` and `media` are rows.
  - Titles are shown as written in Planning Center, with a trailing colon trimmed (`MESSAGE:` → `MESSAGE`, `BACK END HOST:` → `BACK END HOST`).
- **Key:** from the included `Key`, as `starting_key` and `ending_key`. Show `G`, or `C → D` when `ending_key` is set and different. Fall back to the item's `key_name` if no Key is included. Key changes really do appear in plans, for example a song going from C to D.
- **LIVE:** `GET /services/v2/service_types/{st}/plans/{plan}/live?include=current_item_time,next_item_time`. The current `ItemTime` points to its `item`. The builder must check the payload against the real API (on the booth computer, with the owner's token) for the case where nobody is running LIVE. The expected behaviour is that no current item time means manual mode.
- **Several service times:** some plans have more than one. Each item has one `ItemTime` per service time, and `exclude: true` means the item is skipped for that time.
- **Refresh:** re-fetch the plan items every ~5 minutes to catch last-minute edits. Poll LIVE every ~2 seconds from about 2 hours before the first service time until 1 hour after the last.
- **Cache:** save the last good parsed plan to a local, git-ignored data file. If Planning Center can't be reached, show the cached plan with the Offline status.

## Approaches considered

**How the screen gets updates:**

| Approach | Trade-off | Decision |
| --- | --- | --- |
| Browser polls the Python app's JSON endpoint every ~1 s | Simplest, and recovers on its own after Wi-Fi blips or the iPad waking up | **Chosen** *(Claude's call)* |
| Server pushes updates (Server-Sent Events / WebSocket) | Instant, but more moving parts and reconnection quirks in iPad Safari | Not now |
| Browser calls Planning Center directly | Puts the token on every device, multiplies API calls, no cache | Rejected |

**How the app knows the current item:**

| Approach | Trade-off | Decision |
| --- | --- | --- |
| Services LIVE, with manual Prev / Next as backup | Hands-free when LIVE is run; still works when it isn't | **Chosen** |
| Playback MIDI cues | Needs Playback subscription features and cue setup | Owner chose Planning Center |
| Estimate from planned item lengths | Drifts as soon as anything runs long | Rejected |

**Web framework:** FastAPI + uvicorn, plus a plain HTML/CSS/JS page with no build step. FastAPI's async model suits the audio and OSC loops coming later. *(Claude's call.)*

## Parts

- **Planning Center module:** API client using HTTP basic auth with the token, plan selection, parsing items into a simple service-order model (section, title, kind, key start/end, item id), reading LIVE, and the disk cache.
- **Dashboard server:** FastAPI app.
  - `GET /api/service-order`: plan info, rows, current index, mode (live / manual / offline) and status text.
  - `POST /api/position` with `next` or `prev`: refused while following LIVE.
  - Serves the static page.
- **Dashboard page:** the three-row window, scrolling, snap-back, status line and buttons.
- **Settings:** `PCO_APP_ID`, `PCO_SECRET`, `PCO_SERVICE_TYPE` (default `Weekend Experience`) in `.env`.
- **Docs:** README section on creating the Planning Center token and starting the dashboard, plus a development-log entry.

## Testing

- **Automated (pytest):** parsing (headers become sections, trailing-colon trim, key and key-change display), plan selection by date, current-item rules (LIVE / manual / none / LIVE starting and stopping), Prev / Next bounds, cache fallback, API endpoints with Planning Center mocked, and the privacy guard test (no tracked `.env` or cache, and nothing credential- or email-like in tracked files). Fixtures are made-up data following the real plan structure.
- **Visual check:** load the page in a browser at iPad size. Check the three-row window, the highlight, scrolling, and snap-back after 3 seconds.
- **Live check (project owner, outside a service):** run it on the booth computer with the real token. Step through LIVE on a plan and confirm the dashboard follows.

## Left to the builder

- Exact file and module names, port (default 8000), and polling intervals within the ranges above.
- Styling details within the brief: dark, high contrast, current row clearly larger.
- How to handle excluded items when the service time in progress is unclear. Default to showing all items.
- Starting the dashboard automatically at boot is out of scope for now.
