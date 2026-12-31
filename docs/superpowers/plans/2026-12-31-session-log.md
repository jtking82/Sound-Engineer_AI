# Session Log Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record each session (the sound, the suggestions, the changes) to a file on the booth computer, and upload it to the private `jtking82/sound-assistant-logs` repository when the app closes.

**Architecture:**
- **Recording:** a new `app/session_log.py` with a `SessionLog` class that writes JSON lines and flushes after each one. The engine holds one and calls it at the points listed below. A logging handler sends the app's warnings and errors to it.
- **Uploading:** a new `tools/upload_logs.py` uploads finished files through GitHub's REST API (Python standard library only). `start.sh` runs it after the app exits, and `setup.sh` asks once for the key.

**Tech Stack:** Python 3 standard library (`json`, `gzip`, `urllib.request`, `http.server` for the test fake), pytest, bash.

**Spec:** `docs/superpowers/specs/2026-12-31-session-log-design.md`. The format is also documented in the logs repository's `README.md`, which must stay in step with it.

## Global Constraints

- **Format:** version 1 exactly as the spec's table: file `logs/sessions/YYYY-MM-DD_HHMMSS.jsonl`; every line carries `v`, `t` and `type`. `t` is local ISO 8601 time with its UTC offset.
- **Sound lines** are written every 5 s.
- **Never recorded:** the PIN (`access_pin`), anything from `.env`, the upload key, or client IP addresses and device names.
- **Upload path:** `sessions/YYYY/MM/<name>.jsonl.gz`, through `PUT https://api.github.com/repos/{LOGS_REPO}/contents/{path}`, with `Authorization: Bearer {LOGS_TOKEN}` and `Accept: application/vnd.github+json`. Commit message: `Add session log <name>`.
- **Upload record:** uploaded names are recorded in `logs/sessions/.uploaded`, one per line.
- **Clean-up:** uploaded files older than 60 days are deleted. Files that were never uploaded are never deleted.
- **Upload time:** the upload takes at most about 30 s in total and prints one plain line.
- **`.env` keys:** `LOGS_REPO`, `LOGS_TOKEN`. `setup.sh` appends them without rewriting the existing Planning Center lines.
- **Practice mode** (`--simulate`) writes its session log into its throwaway folder, never `logs/sessions`. Tests never write to the repository's `logs/` folder (use `tmp_path`).
- **Branch:** run this plan on its own branch or worktree from `feature/mixer-board`, after that plan's Task 1 has landed (both touch `app/engine.py`).

## Review Focus

1. **The app is killed or the power is cut.** Everything up to that moment is in the file, and the next close uploads it, even without a `stop` line. Pinned in Task 1 (flush) and Task 2 (an upload without a stop line).
2. **No internet at the church.** The upload fails quietly within the time limit, the file stays, and the next close sends it. Pinned in Task 2.
3. **A wrong or expired key.** GitHub answers 401/403: print "The logs key was refused. Run ./setup.sh to enter a new one." and keep the file. Pinned in Task 2.
4. **A file of the same name already exists in the repository** (an upload that succeeded but wasn't recorded locally). Treat GitHub's 422 "sha wasn't supplied" answer as already uploaded and record it; don't fail every time. Pinned in Task 2.
5. **The log must not slow the app.** A disk-full or unwritable folder turns logging off with one warning event, and the app keeps running. Pinned in Task 1.

---

### Task 1: Record each session

**Files:**
- Create: `app/session_log.py`, `tests/test_session_log.py`
- Modify: `app/engine.py`, `app/channel_help.py` (visits and findings), `app/channel_bank.py` (Mixer page changes and refused changes), `app/server.py` (person actions), `app/main.py` (create and close the log; the practice-mode folder), `app/service_state.py` or the engine's service polling (current-item changes).

**Interfaces:**
- Produces:
  - `SessionLog(folder: Path, clock=time.time, now_iso=None)`. `.path` is the open file, or None if logging is off. `.record(type: str, **fields) -> None` is thread-safe and never raises. `.close(counts_extra: Optional[dict] = None)` writes the `stop` line with `duration_s` and per-type `counts`.
  - `SessionLog.disabled()` returns a no-op instance, so engine tests can pass `session_log=None`.
  - `install_log_handler(log: SessionLog) -> logging.Handler` sends WARNING and above from the app's loggers as `error` lines, with `where` being the logger name.
  - `Engine.__init__(..., session_log: Optional[SessionLog] = None)` stores the log (a no-op when None).
  - `Engine.tick` writes a `sound` line at most every 5 s, and `suggestion` lines by comparing the proposals' ids between ticks.
- Where each type is written:
  - `change` in `Engine._write` and the Mixer page's `ChannelBank.set_param`;
  - `refused` in the Mixer read-back;
  - `hand_change` in `Engine._on_console_change`, when the guard says a person changed it;
  - `action` in `Dashboard.perform`, for each person action, with secret fields left out;
  - `channel_visit` and `channel_finding` in `ChannelHelp`;
  - `service` when the current item changes;
  - `event` in `Engine._event`;
  - `start` and `stop` in `app/main.py`.

- [ ] **Step 1: Write the failing tests** in `tests/test_session_log.py`:
  - `test_lines_have_version_time_and_type`: record two lines and close. Every line parses as JSON with `v == 1`, `type`, and `t` matching `\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d.*[+-]\d\d:\d\d`. The last line is `stop`, with counts.
  - `test_each_line_is_on_disk_at_once`: after one `record`, read the file without closing; the line is there. Review Focus 1.
  - `test_unwritable_folder_turns_logging_off`: a folder path that is a file. `record` doesn't raise, and `.path is None`. Review Focus 5.
  - `test_engine_session_records_sound_suggestions_and_changes`: a real engine on the simulator (the Rig from `tests/test_engine.py`) in Suggest mode, with a "muddy" room and fast settings. Approve the 250 Hz suggestion. The log then has at least one `sound` line with 8 bands, a `suggestion` "shown" for `eq:250:cut`, a `change` with `origin == "approved"`, and an `action` with `what == "approve"`.
  - `test_no_secrets_in_the_log`: a settings PIN of "4321" and a Planning Center secret in the environment. After a session the file contains neither string.
  - `test_practice_mode_log_stays_out_of_the_repo`: following the existing simulate test in `tests/test_setup.py`, nothing new appears under the repository's `logs/sessions`.
- [ ] **Step 2: Run them to verify they fail.** `python3 -m pytest -q tests/test_session_log.py`. Expected: FAIL with `ModuleNotFoundError`.
- [ ] **Step 3: Implement** the module and the hooks. Keep the hooks one line each where possible. Recording must never take the engine lock for longer than writing a line.
- [ ] **Step 4: Run the focused tests, then the full suite.** `python3 -m pytest -q tests/test_session_log.py tests/test_engine.py tests/test_channel_help.py && python3 -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `app/session_log.py app/engine.py app/channel_help.py app/channel_bank.py app/server.py app/main.py app/service_state.py tests/test_session_log.py`, message "Record each session to a log file".

---

### Task 2: Upload logs to the private repository when the app closes

**Files:**
- Create: `tools/upload_logs.py`, `tests/test_upload_logs.py`
- Modify: `start.sh` (run the app without `exec`, then the upload), `setup.sh` (ask once for the key), `.env.example` (the two keys, empty), `README.md` and `docs/startup-guide.html` (one-time key setup, and what the upload message means; regenerate the PDF as before)

**Interfaces:**
- Produces:
  - `upload_pending(folder: Path, repo: str, token: str, api: str = "https://api.github.com", timeout_s: float = 30.0, today=date.today) -> str`, which returns the one line to print.
  - `main() -> int` reads `.env` from the project folder (both keys), calls `upload_pending`, prints the line, and always returns 0, so shutdown never looks like a failure.
- Rules: uploads the oldest files first. A file still being written is skipped; the current run has closed before `start.sh` calls this, so every file present can be uploaded. Clean-up is as in Global Constraints. With no key set, it prints "Session logs are kept on this computer. Run ./setup.sh to send them to the logs repository."

- [ ] **Step 1: Write the failing tests** with a fake GitHub (`http.server` on localhost, passed as `api`):
  - `test_uploads_and_records`: two session files produce two PUTs to `/repos/o/r/contents/sessions/YYYY/MM/<name>.jsonl.gz`. Each body has `message` and base64 `content` that gunzips back to the file. Both names are recorded in `.uploaded`, and a second run uploads nothing.
  - `test_file_without_stop_line_is_uploaded`: Review Focus 1.
  - `test_offline_keeps_files_and_is_quick`: point `api` at a closed port with `timeout_s=2`. It returns within 5 s with a "couldn't upload … next time" line, and nothing is recorded or deleted. Review Focus 2.
  - `test_refused_key`: the fake answers 401. The line mentions running `./setup.sh`, and the file is kept. Review Focus 3.
  - `test_already_there_counts_as_uploaded`: the fake answers 422. The name is recorded. Review Focus 4.
  - `test_old_uploaded_files_are_deleted_but_not_unsent_ones`: with a fake `today`, a 61-day-old uploaded file is deleted and a 61-day-old unsent one is kept.
- [ ] **Step 2: Run them to verify they fail.** `python3 -m pytest -q tests/test_upload_logs.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the tool and the script changes:
  - `start.sh`: `python -m app.main "$@"; status=$?; python tools/upload_logs.py; exit $status` (demo mode skips the upload).
  - `setup.sh`: if `.env` has no `LOGS_TOKEN`, it asks "Send session logs to the private logs repository? (y/N)". On yes, it explains how to make a fine-grained token with Contents read and write on `jtking82/sound-assistant-logs` only, reads the token hidden, and appends `LOGS_REPO=jtking82/sound-assistant-logs` and `LOGS_TOKEN=...` with `umask 177`.
  - Then update the docs.
- [ ] **Step 4: Run the tests and the full suite.** `python3 -m pytest -q tests/test_upload_logs.py tests/test_setup.py && python3 -m pytest -q`. Also check `bash -n start.sh setup.sh`. Expected: all pass.
- [ ] **Step 5: Commit** `tools/upload_logs.py tests/test_upload_logs.py start.sh setup.sh .env.example README.md docs/startup-guide.html docs/Sound-Assistant-Startup-Guide.pdf`, message "Upload session logs to the private logs repository".
