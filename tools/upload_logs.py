"""Send finished session logs to the private logs repository.

start.sh runs this after the app closes. A file that can't be sent stays on the
booth computer and is sent the next time. The key comes from LOGS_TOKEN in .env
and is never printed.
"""

from __future__ import annotations

import base64
import glob
import gzip
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEEP_DAYS = 60
_NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})_\d{6}\.jsonl")

NO_KEY = "Session logs are kept on this computer. Run ./setup.sh to send them to the logs repository."
REFUSED = "The logs key was refused. Run ./setup.sh to enter a new one."
NOTHING = "No new session log to upload."
_LATER = "Couldn't upload the session log ({}); it will be sent next time."
OFFLINE = _LATER.format("no internet")
SLOW = _LATER.format("the internet is too slow")
GITHUB = _LATER.format("GitHub problem")
PROBLEM = _LATER.format("something went wrong")


def _recorded(folder: Path) -> set[str]:
    try:
        return set((folder / ".uploaded").read_text(encoding="utf-8").split())
    except FileNotFoundError:
        return set()


def _open_files() -> set[str]:
    """Every file some program has open (Linux only; elsewhere, none are known)."""
    paths = set()
    for link in glob.iglob("/proc/[0-9]*/fd/*"):
        try:
            paths.add(os.readlink(link))
        except OSError:
            pass
    return paths


def _put(api: str, repo: str, token: str, path: Path, timeout_s: float) -> None:
    name = path.stem
    year, month, _ = _NAME.fullmatch(path.name).groups()
    body = {"message": f"Add session log {name}",
            "content": base64.b64encode(gzip.compress(path.read_bytes())).decode("ascii")}
    request = urllib.request.Request(
        f"{api}/repos/{repo}/contents/sessions/{year}/{month}/{name}.jsonl.gz",
        data=json.dumps(body).encode(), method="PUT",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "sound-assistant"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s):
            pass
    except urllib.error.HTTPError as error:
        # An earlier upload got through but wasn't written down here.
        if error.code == 422:
            message = error.read().decode("utf-8", "replace")
            if "sha" in message and "supplied" in message:
                return
        raise


def _send(folder: Path, repo: str, token: str, api: str, deadline: float) -> str:
    done = _recorded(folder)
    waiting = sorted(p for p in folder.glob("*.jsonl") if _NAME.fullmatch(p.name) and p.name not in done)
    busy = _open_files() if waiting else set()
    sent, failed = 0, False
    for path in waiting:
        if str(path.resolve()) in busy:
            continue
        left = deadline - time.monotonic()
        if left <= 0:
            return SLOW
        try:
            _put(api, repo, token, path, left)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403, 404):  # 404: the key can't see the repository
                return REFUSED
            failed = True  # something about this file; the others may still go
            continue
        except ValueError:  # the key has characters that can't be sent
            return REFUSED
        except TimeoutError:
            return SLOW
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError):
            return OFFLINE
        with open(folder / ".uploaded", "a", encoding="utf-8") as record:
            record.write(path.name + "\n")
        sent += 1
    if failed:
        return GITHUB
    if not sent:
        return NOTHING
    return "Uploaded the session log." if sent == 1 else f"Uploaded {sent} session logs."


def _delete_old(folder: Path, today: date) -> None:
    """Uploaded files older than KEEP_DAYS. Files never uploaded are never deleted."""
    for name in _recorded(folder):
        match = _NAME.fullmatch(name)
        try:
            if match and date(*map(int, match.groups())) < today - timedelta(days=KEEP_DAYS):
                (folder / name).unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


def upload_pending(folder: Path, repo: str, token: str, api: str = "https://api.github.com",
                   timeout_s: float = 30.0, today=date.today) -> str:
    """Upload what hasn't been sent, oldest first. Returns the one line to print."""
    if not repo or not token:
        return NO_KEY
    folder = Path(folder)
    result = []

    def work() -> None:
        try:
            result.append(_send(folder, repo, token, api, time.monotonic() + timeout_s))
        except Exception:  # never show the details: they can hold the key
            result.append(PROBLEM)

    # A thread, because a socket timeout alone doesn't bound looking up the address or a trickle.
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(timeout_s)
    _delete_old(folder, today())
    return result[0] if result else SLOW


def main() -> int:
    try:
        sys.path.insert(0, str(ROOT))
        from app.pco_settings import read_env_file

        env = read_env_file(ROOT / ".env")
        line = upload_pending(ROOT / "logs" / "sessions", env.get("LOGS_REPO", ""), env.get("LOGS_TOKEN", ""))
    except KeyboardInterrupt:
        line = _LATER.format("stopped")
    except Exception:
        line = PROBLEM
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
