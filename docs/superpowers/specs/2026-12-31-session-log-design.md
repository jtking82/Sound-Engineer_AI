# Session log for learning from real services: short design

**Status:** requested by the user on 2026-12-31. They chose the delivery: a new private repository, `jtking82/sound-assistant-logs`, which they created. Size: a small project.

## Why

The user wants a record of each session, so Claude can read real Sundays and improve the app without asking for more input. The record covers the sound, the suggestions, and what was actually changed. The main repository is **public**, so logs never go there.

## What gets recorded

The app writes one file per run on the booth computer: `logs/sessions/YYYY-MM-DD_HHMMSS.jsonl`, one JSON object per line. Each line is written and flushed as it happens, so a crash or power cut keeps everything up to that moment. A `stop` line is added when the app closes.

Every line has `{"v": 1, "t": "<local ISO time with offset>", "type": "<type>", ...}`. The types:

| type | when | fields |
|---|---|---|
| `start` | app starts | `app` (git commit if known), `simulated`, `settings` (non-secret only: mode, tolerance, persistence, averaging, target, safety limits, stream matrix, microphone name, calibrated) |
| `sound` | every 5 s | `signal`, `level_db`, `calibrated`, `settled`, `bands` (8 × `{hz, level_db, dev_db, state}`), `mode`, `hands_off`, `console_online`, `main` and `stream` (`fader_db`, `muted`, `eq` as `[{band, hz, gain_db}]`) |
| `suggestion` | a suggestion appears or goes away | `event` ("shown"/"gone"), `id`, `title`, `kind`, `target`, `centre_hz`, `delta_db`, `can_apply`, `auto`, `note` |
| `change` | the app writes the console (assistant, approved suggestion, or a person on the Mixer page or Dashboard) | `origin` ("auto"/"approved"/"manual"/"mixer"), `address`, `label`, `before`, `after`, `reason` |
| `refused` | the board didn't take a change | `address`, `label`, `asked`, `board` |
| `hand_change` | a person changed a watched control on the board or another device | `address`, `label`, `value` |
| `action` | a person used a control in the app | `what` (mode, hands_off, approve, dismiss, revert, channel_setup, channel_listen, start_fresh, settings), `details` |
| `channel_visit` | channel listening finishes a visit | `n`, `kind`, `bands` (8 levels), `quiet` |
| `channel_finding` | a channel finding appears | `n`, `kind`, `centre_hz`, `delta_db`, `word` |
| `service` | the current Planning Center item changes | `title`, `kind`, `key`, `position` |
| `event` | anything added to the activity list | `kind`, `text` |
| `error` | a warning or error is logged by the app | `where`, `message` |
| `stop` | app closes | `duration_s`, `counts` per type |

**Never recorded:** the PIN, the Planning Center login, the logs upload key, and IP addresses or names of connected devices.

## Getting it to Claude

- When the app closes, `start.sh` runs `tools/upload_logs.py`. This happens after the app exits, so it also runs after a crash.
- The tool gzips each session file that hasn't been uploaded yet, uploads it to `sessions/YYYY/MM/<file>.jsonl.gz` in the private repository through GitHub's REST API (one commit per file), and records it as uploaded in `logs/sessions/.uploaded`.
- If the computer is offline or the key is missing, nothing is lost: the file is uploaded the next time the app closes.
- Uploaded files older than 60 days are deleted from the booth computer. Files that were never uploaded are never deleted.
- **The key:** a GitHub fine-grained personal access token that can only read and write the contents of `jtking82/sound-assistant-logs`. `setup.sh` asks for it, typed hidden, and saves it in `.env` as `LOGS_REPO=jtking82/sound-assistant-logs` and `LOGS_TOKEN=...`. Setup appends these lines without touching the Planning Center lines.
- The upload never delays shutdown by more than about 30 seconds. It prints one plain line, for example "Uploaded today's session log." or "Couldn't upload the session log (no internet); it will be sent next time."

## Approaches

1. **REST API upload from a small tool (chosen).** It needs no git setup or local clone on the booth computer, and can be tested with a fake server.
2. **Pushing with git from a local clone.** It needs git credentials and a clone kept on the booth computer, which gives more to break.
3. **Remote Control.** Declined by the user in favour of the private repository.

## The logs repository

Its `README.md` documents this format (version 1) and the folder layout, so any future session can read the logs.

## Left to the builder

The module layout (a `SessionLog` class used by the engine), how suggestions are diffed between ticks, and the exact wording of the upload messages.
