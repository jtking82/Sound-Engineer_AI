# Service Order Display Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A dashboard page, served by the booth computer, that shows the Planning Center order of service in a three-row window. The current item is highlighted and enlarged, and the window follows Services LIVE or manual Prev / Next.

**Architecture:**
- A `planning_center` package reads Planning Center (read-only, httpx) and turns its JSON:API payloads into small dataclasses.
- A `dashboard` package holds the shared state (thread-safe), a background sync thread (plan refresh and LIVE polling), and a FastAPI server.
- The server exposes `/api/service-order` and serves one static page (HTML/CSS/JS, no build step). The page polls about once a second.

**Tech Stack:** Python 3.12+, FastAPI, uvicorn, httpx, python-dotenv, pytest, Playwright (already in the workspace, for the visual check only).

**Spec:** `docs/superpowers/specs/2026-12-19-service-order-display-design.md`

## Global Constraints

- **Privacy (hard rule):** no personal information and no credential of any kind in any tracked file, commit message or log line. Credentials live only in `.env`. Fixtures are made-up data. The app never calls Planning Center people, roster or assignment endpoints.
- Planning Center access is read-only: only `GET` requests.
- No commits or pushes without the owner's explicit go-ahead. Work happens on a local branch `feature/service-order-display`.
- Status copy is exact:
  - `Following Services LIVE`
  - `Manual — use Prev / Next`
  - `Offline — showing plan saved at {h:mm AM/PM}`
  - `No upcoming {service type} plan found`
  - `Planning Center isn't set up yet — see README`
- Snap-back delay is exactly **3 seconds** after the last touch, scroll or wheel event.
- Key display is `G`, or `C → D` when the ending key differs. The arrow is U+2192 with spaces on both sides.
- Look: dark theme, system font, one accent color, touch targets ≥ 44 px, animations 200–300 ms.
- Leave existing files alone (`app/main.py`, `audio/*`) except README, dev log, `.gitignore` and `requirements.txt`.

## Review Focus

1. **Planning Center unreachable at startup with no cache:** the page loads and shows the error status. Nothing crashes, and Prev / Next are disabled. *(Task 6 test)*
2. **Plan edited mid-service** (item removed or reordered): the manual position follows the same item id, or stays in range if that item is gone. *(Task 5 test)*
3. **LIVE points at an item that isn't a row** (a header, or an excluded item): treat it as manual rather than crashing or highlighting nothing. *(Task 5 test)*
4. **A plan with no rows** (empty, or headers only): the status shows, `current_index` is `null`, and moving doesn't raise. *(Task 5 test)*
5. **A very long item title on an iPad-width screen:** it's truncated with an ellipsis and the three-row window keeps its height. *(Task 8 visual check)*

---

### Task 1: Privacy guard

**Files:**
- Create: `tests/test_privacy.py`
- Modify: `.gitignore` (add `data/`)

**Interfaces:**
- Produces: a test that later tasks keep green. It scans every file git would commit (`git ls-files --cached --others --exclude-standard`).

- [ ] **Step 1: Write the tests**
  - `test_env_and_cache_not_committable`: `.env` isn't in the list, and no path starts with `data/`.
  - `test_no_credentials_or_emails`: no committable text file matches any of these:
    - an email address `[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}`
    - a long hex run `\b[0-9a-f]{40,}\b`
    - a GitHub token `gh[pousr]_[A-Za-z0-9]{30,}`
    - a credential assignment `(?i)(secret|token|password|api[_-]?key)\s*[:=]\s*['"]?[A-Za-z0-9_\-]{20,}`

    Skip binary files. Report the file path and line number, never the matched text.
  - Skip with `pytest.skip` when not inside a git checkout.
- [ ] **Step 2: Run it, confirm it passes on the current repo**, then confirm it fails when a dummy `.env` is force-listed. Use a temporary `git add -f`, then `git rm --cached` and delete the file.
  Run: `pytest tests/test_privacy.py -v` → expected `2 passed`.
- [ ] **Step 3: Add `data/` to `.gitignore`** under "Local environment and secrets".

### Task 2: Models and item parsing

**Files:**
- Create: `planning_center/__init__.py`, `planning_center/models.py`, `planning_center/parse.py`
- Create: `tests/fixtures/plan_items.json` (made up, in the real JSON:API shape from the spec), `tests/test_parse_items.py`

**Interfaces:**
- Produces (`models.py`, frozen dataclasses):
  - `ServiceRow(item_id: str, section: str | None, title: str, kind: str, key_start: str | None = None, key_end: str | None = None)`, with the property `key_label -> str | None`.
  - `PlanSummary(plan_id: str, title: str | None, series_title: str | None, sort_date: datetime, service_times: tuple[tuple[datetime, datetime], ...])`
  - `ServiceOrder(plan_id: str, plan_title: str | None, series_title: str | None, service_times: tuple[tuple[datetime, datetime], ...], rows: tuple[ServiceRow, ...])`, with `to_dict() -> dict` and `ServiceOrder.from_dict(d: dict) -> ServiceOrder` (datetimes stored as ISO-8601).
- Produces (`parse.py`):
  - `clean_title(title: str | None) -> str`
  - `format_key(start: str | None, end: str | None) -> str | None`
  - `parse_items(payload: dict) -> tuple[ServiceRow, ...]`

The fixture should be a 12-item plan:
- `Pre-Service` header, `PRE-SERVICE LOOP`, `VIDEO COUNTDOWN`
- `WORSHIP SET` header, three songs: one in G, one with Key `starting_key: "C"`, `ending_key: "D"`, and one with no included Key but `key_name: "A"`
- `MESSAGE` header, `MESSAGE:`
- `RESPONSE TIME` header, one song, `BACK END HOST:`
- one item whose only ItemTime has `exclude: true`

Use generic song titles ("Song One", and so on) and IDs like `"1001"`.

- [ ] **Step 1: Write failing tests:**
  - `clean_title("MESSAGE:") == "MESSAGE"`
  - `clean_title("  BACK END HOST: ") == "BACK END HOST"`
  - `clean_title(None) == "Untitled item"`
  - `format_key("G", None) == "G"`, `format_key("C", "D") == "C → D"`, `format_key("G", "G") == "G"`, `format_key(None, None) is None`
  - From the fixture via `parse_items`:
    - Headers aren't rows; there are 8 rows.
    - Section labels carry forward, and the first rows' section is `"Pre-Service"`.
    - The key-change song has `key_label == "C → D"`, and the `key_name`-only song has `"A"`.
    - The excluded item is absent.
    - Kinds are kept (`"song"`, `"item"`).
  - `ServiceOrder.from_dict(order.to_dict()) == order`
- [ ] **Step 2: Run** `pytest tests/test_parse_items.py -v` → FAIL (module missing).
- [ ] **Step 3: Implement.**
  - Walk `data` in `sequence` order and look up Key and ItemTime objects from `included` by `(type, id)`.
  - Drop an item only when it has ItemTimes and all of them are excluded.
  - Use `starting_key` / `ending_key`, falling back to `key_name` (the key goes in `key_start`).
- [ ] **Step 4: Run** → PASS.

### Task 3: Plan selection, LIVE parsing, LIVE window

**Files:**
- Modify: `planning_center/parse.py`
- Create: `tests/fixtures/plans.json`, `tests/fixtures/live_running.json`, `tests/fixtures/live_idle.json`, `tests/test_parse_plans.py`

**Interfaces:**
- Produces:
  - `parse_plans(payload: dict) -> list[PlanSummary]`. Service times come from included `PlanTime` with `time_type == "service"`, as `(starts_at, ends_at)` UTC-aware.
  - `select_plan(plans: list[PlanSummary], now: datetime) -> PlanSummary | None`
  - `parse_live_current_item_id(payload: dict) -> str | None`
  - `in_live_window(service_times, now: datetime, before: timedelta = timedelta(hours=2), after: timedelta = timedelta(hours=1)) -> bool`

- [ ] **Step 1: Write failing tests**, with `now` always timezone-aware:
  - `select_plan`:
    - A plan with a service time on the same **local** date as `now` wins over a later plan, even after its service has ended.
    - With two plans today, the one whose last service hasn't ended wins, and otherwise the latest one.
    - With no plan today, the earliest plan with `sort_date >= now` wins.
    - With none at all, it returns `None`.
  - `parse_live_current_item_id`: `live_running.json` → the item id of the current ItemTime; `live_idle.json` (current_item_time data `null`) → `None`.
  - `in_live_window`: true 1h59m before the first service start, false at 2h01m, true 59m after the last end, false at 61m, and false for empty `service_times`.
- [ ] **Step 2: Run** `pytest tests/test_parse_plans.py -v` → FAIL.
- [ ] **Step 3: Implement.** "Local date" means `now.astimezone().date()` compared with each service start's `.astimezone().date()`.
- [ ] **Step 4: Run** → PASS.

### Task 4: Planning Center client and cache

**Files:**
- Create: `planning_center/client.py`, `planning_center/cache.py`, `tests/test_client.py`, `tests/test_cache.py`

**Interfaces:**
- Consumes: `parse_plans` (Task 3), `ServiceOrder` (Task 2).
- Produces:
  - `class PlanningCenterError(Exception)` with `__init__(self, message: str, status: int | None = None)` and the attribute `offline: bool` (true for network errors and 5xx).
  - `class PlanningCenterClient` with these members:
    - `__init__(self, app_id: str, secret: str, transport: httpx.BaseTransport | None = None, timeout: float = 10.0)`
    - `find_service_type_id(name) -> str | None`
    - `fetch_plans(service_type_id) -> list[PlanSummary]`
    - `fetch_items(service_type_id, plan_id) -> dict`
    - `fetch_live(service_type_id, plan_id) -> dict`
    - `close()`

    The base URL is `https://api.planningcenteronline.com/services/v2`, and auth is HTTP basic `(app_id, secret)`.
  - `save_order(order: ServiceOrder, path: Path, saved_at: datetime) -> None` (atomic write through a temp file plus `os.replace`, creating parent dirs) and `load_order(path: Path) -> tuple[ServiceOrder, datetime] | None`.

- [ ] **Step 1: Write failing tests** using `httpx.MockTransport`:
  - Only `GET` requests are sent, and every request carries basic auth.
  - `find_service_type_id("weekend experience")` matches `"Weekend Experience"` case-insensitively from `/service_types?per_page=100`, and returns `None` when absent.
  - `fetch_plans` merges two calls:
    - `filter=future&order=sort_date&per_page=5&include=plan_times`
    - `filter=past&order=-sort_date&per_page=1&include=plan_times`
  - `fetch_items` requests `include=key,item_times&per_page=100`.
  - `fetch_live` requests `include=current_item_time,next_item_time`.
  - Errors:
    - 401 raises `PlanningCenterError` with status 401 and `offline is False`.
    - 503 and `httpx.ConnectError` raise with `offline is True`.
    - **The secret and app id never appear in `str(err)` or `repr(err)`.**
  - Cache:
    - Round-trip returns an equal order and `saved_at`.
    - A missing file returns `None`, and a corrupt file returns `None` without raising.
- [ ] **Step 2: Run** `pytest tests/test_client.py tests/test_cache.py -v` → FAIL.
- [ ] **Step 3: Implement.** Error messages are plain and fixed:
  - 401/403: `"Planning Center rejected the access token — check PCO_APP_ID and PCO_SECRET in .env"`
  - 429: `"Planning Center is rate-limiting requests"`
  - Network: `"Can't reach Planning Center"`
  - Anything else: `"Planning Center returned an error ({status})"`
- [ ] **Step 4: Run** → PASS.

### Task 5: Shared service state

**Files:**
- Create: `dashboard/__init__.py`, `dashboard/state.py`, `tests/test_state.py`

**Interfaces:**
- Consumes: `ServiceOrder`, `ServiceRow`.
- Produces: `class ServiceState`, guarded by a `threading.Lock`, with these members:
  - `set_order(order: ServiceOrder) -> None`
  - `set_live_item(item_id: str | None) -> None`
  - `set_offline(saved_at: datetime | None) -> None`
  - `set_problem(message: str | None) -> None` (a problem also clears the order)
  - `move(step: int) -> bool`
  - `has_order() -> bool`
  - `snapshot() -> dict`

  The snapshot has exactly this shape:

```json
{"plan": {"title": "…", "series_title": "…", "starts_at": "ISO or null"},
 "rows": [{"id": "…", "section": "…", "title": "…", "kind": "song", "key": "C → D"}],
 "current_index": 0,
 "mode": "live",
 "status": {"level": "live", "text": "Following Services LIVE"}}
```

  `plan` is `null` and `rows` is `[]` when there's no order. `mode` is `live` or `manual`. `status.level` is one of `live`, `manual`, `offline` or `error`.

- [ ] **Step 1: Write failing tests:**
  - A new state has status `error` with no problem text set yet, so default to the not-set-up copy.
  - After `set_order`, the current index is 0 and the mode is manual with the exact manual copy.
  - `move(+1)` / `move(-1)` stay within range; a step past either end clamps and returns `True`.
  - `set_live_item(id of row 3)` sets mode `live` and current 3, and `move` returns `False` without changing anything.
  - `set_live_item(None)` after LIVE gives manual mode at index 3, the last LIVE item.
  - **Review Focus 3:** a LIVE id not in the rows gives manual mode and keeps the previous position.
  - **Review Focus 2:** `set_order` with the current item moved to another position keeps the same item id; with that item removed, the index is clamped.
  - **Review Focus 4:** an order with zero rows gives `current_index is None`, `move` returns `False`, and nothing raises.
  - `set_offline(datetime 2026-12-20 09:42 local)` gives level `offline` and text `Offline — showing plan saved at 9:42 AM`, and forces manual mode.
  - `set_problem("No upcoming Weekend Experience plan found")` gives level `error` with that text, and `plan` is `null`.
- [ ] **Step 2: Run** `pytest tests/test_state.py -v` → FAIL.
- [ ] **Step 3: Implement.** Format the hour without a leading zero in a portable way (`f"{t:%I}".lstrip("0")`, because `%-I` fails on Windows).
- [ ] **Step 4: Run** → PASS.

### Task 6: Background sync

**Files:**
- Create: `dashboard/sync.py`, `tests/test_sync.py`

**Interfaces:**
- Consumes:
  - `PlanningCenterClient` and `PlanningCenterError` (Task 4)
  - `select_plan`, `parse_items`, `parse_live_current_item_id`, `in_live_window` (Tasks 2–3)
  - `save_order` / `load_order` (Task 4)
  - `ServiceState` (Task 5)
- Produces: `class ServiceSync` with these members:
  - `__init__(self, client: PlanningCenterClient | None, state: ServiceState, cache_path: Path, service_type_name: str, now: Callable[[], datetime] = <aware UTC now>)`
  - `refresh_plan() -> None`
  - `poll_live() -> None`
  - `run_forever(stop: threading.Event, plan_every: float = 300.0, live_every: float = 2.0) -> None`

- [ ] **Step 1: Write failing tests** with a fake client object (same method names) and a `tmp_path` cache:
  - With no client: problem `Planning Center isn't set up yet — see README`. A cached plan, if one exists, is shown offline instead.
  - Service type not found: problem `No service type named {name} in Planning Center`.
  - No plan selected: problem `No upcoming {name} plan found`.
  - Success: the state has the order, the cache file is written, and offline is cleared.
  - **Review Focus 1:** an offline error with no cache gives the error-level status with the client's message, and `snapshot()` works.
  - An offline error with a cache, or with an order already loaded, gives the offline status and keeps the order.
  - `poll_live` outside the window doesn't call `fetch_live` and calls `set_live_item(None)`. Inside the window it passes the parsed id to the state. An offline error marks the state offline.
- [ ] **Step 2: Run** `pytest tests/test_sync.py -v` → FAIL.
- [ ] **Step 3: Implement.** `run_forever` calls `refresh_plan` immediately, then every `plan_every`, and calls `poll_live` every `live_every`. It sleeps with `stop.wait()`, catches and logs unexpected exceptions without the traceback locals, and never lets the thread die.
- [ ] **Step 4: Run** → PASS.

### Task 7: Settings and server

**Files:**
- Create: `dashboard/settings.py`, `dashboard/server.py`, `dashboard/__main__.py`, `dashboard/demo.py`, `.env.example`, `tests/test_settings.py`, `tests/test_server.py`
- Modify: `requirements.txt` (add `fastapi==0.168.3`, `uvicorn==0.58.0`, `httpx==0.29.0`, `python-dotenv==1.2.4`, `pytest==9.2.0`)

**Interfaces:**
- Consumes: `ServiceState`, `ServiceSync`, `PlanningCenterClient`.
- Produces:
  - `Settings` (frozen dataclass) with these fields:
    - `pco_app_id: str | None`, `pco_secret: str | None`, both with `repr=False`
    - `service_type: str = "Weekend Experience"`
    - `port: int = 8000`
    - `cache_path: Path = Path("data/service_order_cache.json")`
    - the property `configured -> bool`
  - `load_settings(env: Mapping[str, str] | None = None) -> Settings`. It reads `PCO_APP_ID`, `PCO_SECRET`, `PCO_SERVICE_TYPE` and `DASHBOARD_PORT`; with `None`, it runs `load_dotenv()` and then reads `os.environ`.
  - `create_app(state: ServiceState, sync: ServiceSync | None = None) -> FastAPI` with these routes:
    - `GET /api/service-order` → `state.snapshot()`
    - `POST /api/position` with JSON `{"action": "next" | "prev"}` → 200 and the snapshot; 409 `{"detail": "Following Services LIVE"}` when `move` returns False in live mode; 422 for any other action
    - `GET /` → `dashboard/static/index.html`, with `/static` mounted
    - A lifespan that starts `sync.run_forever` in a daemon thread and sets `stop` on shutdown.
  - `demo.demo_order() -> ServiceOrder` (the same made-up plan as the Task 2 fixture).
  - `python -m dashboard [--demo]` binds `0.0.0.0:{port}` with uvicorn. `--demo` uses `demo_order()` and no sync.
  - `.env.example` lines: `PCO_APP_ID=your-app-id-here`, `PCO_SECRET=your-secret-here`, `PCO_SERVICE_TYPE=Weekend Experience`, `DASHBOARD_PORT=8000`.

- [ ] **Step 1: Write failing tests:**
  - `load_settings({})` is not configured and has the defaults.
  - The env values are read, and the secret and app id are absent from `repr(settings)`.
  - With the `fastapi.testclient.TestClient`:
    - The GET shape matches the Task 5 snapshot.
    - Two `next` POSTs move to index 2.
    - In live mode a POST returns 409.
    - `{"action": "jump"}` returns 422.
    - `GET /` returns HTML containing `id="service-list"`.
- [ ] **Step 2: Run** `pytest tests/test_settings.py tests/test_server.py -v` → FAIL.
- [ ] **Step 3: Implement**, then run the whole suite: `pytest -q` → all pass, including `tests/test_privacy.py`.

### Task 8: Dashboard page

**Files:**
- Create: `dashboard/static/index.html`, `dashboard/static/style.css`, `dashboard/static/app.js`

**Interfaces:**
- Consumes: the `/api/service-order` snapshot and `POST /api/position` (Task 7).

The page has these parts:
- **Header:** plan title, series and local start time.
- **The window:** `#service-list`, a vertical scroll container exactly three rows tall (two normal rows plus the larger current row). It has a spacer at top and bottom so the first and last rows can sit in the center.
- **Each row:** a small section label, then the title, with the key right-aligned. Overflow is `text-overflow: ellipsis` on one line.
- **Current row:** larger type, accent background, `aria-current="true"`.
- **Status line:** a colored dot (`live` green, `manual` grey, `offline` amber, `error` red) plus the status text.
- **Prev / Next buttons:** at least 44 px, `disabled` when `mode === "live"` or there are no rows.

Behavior:
- Poll every 1000 ms and re-render only when the JSON text changes.
- **Snap back:**
  - `touchstart`, `touchmove`, `wheel`, `pointerdown`, `keydown` and non-programmatic `scroll` events restart a 3000 ms idle timer.
  - When it fires, smooth-scroll the current row to the center.
  - Programmatic scrolls set a flag that clears 150 ms after their last `scroll` event, so they don't count as user activity.
  - When the current item changes and the user is idle, center it right away. When the user is active, wait for the timer.

- [ ] **Step 1: Build the three files.**
- [ ] **Step 2: Visual check (Review Focus 5).**
  - Start `python -m dashboard --demo`, with the demo order temporarily given one 120-character title.
  - Use a scratch Playwright script outside the repo, with iPad-sized viewport 820×1180 and desktop 1440×900. Screenshot the default view, the view after clicking Next, and the view right after scrolling to the bottom.
  - Screenshot again after waiting 3.5 s and confirm the current row is centered again.
  - Confirm the long title is truncated and the window height doesn't change. Fix and repeat until clean.
- [ ] **Step 3: Remove the temporary long title.** Run `pytest -q` → all pass.

### Task 9: Docs and final checks

**Files:**
- Modify: `README.md` (new section "Service order display (Planning Center)", plus `dashboard/` and `planning_center/` in the structure table and tree), `docs/development-log.md` (new milestone entry)

- [ ] **Step 1: Write the README section:**
  - What it shows.
  - Setup: create a Personal Access Token at `https://api.planningcenteronline.com/oauth/applications`, then `cp .env.example .env` and paste in the Application ID and Secret. Say plainly that the token must never be committed or shared.
  - `pip install -r requirements.txt`, then `python -m dashboard`. Open `http://<booth-computer-ip>:8000` on the iPad.
  - `python -m dashboard --demo` to try it without a token.
  - How LIVE following and Prev / Next work.
  - No names, no church details.
- [ ] **Step 2: Write the dev log entry:** what was built, how it was tested, and the limits. LIVE parsing was built from Planning Center's docs and must be confirmed with a real LIVE session.
- [ ] **Step 3: Final verification:**
  - `pytest -q` → all pass.
  - `git status` and `git diff`: review every changed and new file for personal info or credentials.
  - `git check-ignore .env data/` reports both as ignored.
