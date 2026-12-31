"""Uploading session logs to the private repository, against a fake GitHub on localhost."""

import base64
import gzip
import json
import os
import shutil
import socket
import subprocess
import threading
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tools import upload_logs
from tools.upload_logs import upload_pending

ROOT = Path(__file__).resolve().parents[1]
KEY = "test-key"
TODAY = date(2027, 3, 10)
FIRST, SECOND = "2027-03-07_091500", "2027-03-10_090000"


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1")


class FakeGitHub:
    def __init__(self):
        self.puts = []  # (path, headers, body)
        self.answers = []  # (status, message) for the next requests; 201 once used up
        self.delay = 0.0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.puts.append((self.path, dict(self.headers), body))
                time.sleep(fake.delay)
                status, message = fake.answers.pop(0) if fake.answers else (201, "")
                reply = json.dumps({"message": message}).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def github():
    fake = FakeGitHub()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "logs" / "sessions"
    path.mkdir(parents=True)
    return path


def session(folder, name, stop=True):
    lines = [{"v": 1, "type": "start"}] + ([{"v": 1, "type": "stop"}] if stop else [])
    path = folder / f"{name}.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def recorded(folder):
    path = folder / ".uploaded"
    return path.read_text().splitlines() if path.exists() else []


def run(folder, github, **kwargs):
    return upload_pending(folder, "o/r", KEY, api=github.url, today=lambda: TODAY, **kwargs)


def test_uploads_and_records(folder, github):
    files = [session(folder, SECOND), session(folder, FIRST)]
    assert run(folder, github) == "Uploaded 2 session logs."
    assert [put[0] for put in github.puts] == [  # oldest first
        f"/repos/o/r/contents/sessions/2027/03/{name}.jsonl.gz" for name in (FIRST, SECOND)]
    for (path, headers, body), file, name in zip(github.puts, files[::-1], (FIRST, SECOND)):
        assert headers["Authorization"] == f"Bearer {KEY}"
        assert headers["Accept"] == "application/vnd.github+json"
        assert body["message"] == f"Add session log {name}"
        assert gzip.decompress(base64.b64decode(body["content"])) == file.read_bytes()
    assert recorded(folder) == [f"{FIRST}.jsonl", f"{SECOND}.jsonl"]
    assert run(folder, github) == "No new session log to upload."
    assert len(github.puts) == 2


def test_one_file_message(folder, github):
    session(folder, FIRST)
    assert run(folder, github) == "Uploaded the session log."


def test_file_without_stop_line_is_uploaded(folder, github):
    session(folder, FIRST, stop=False)
    run(folder, github)
    assert recorded(folder) == [f"{FIRST}.jsonl"]


@pytest.mark.skipif(not Path("/proc/self/fd").exists(), reason="needs /proc")
def test_file_still_being_written_is_skipped(folder, github):
    path = session(folder, SECOND)
    session(folder, FIRST)
    with open(path, "a"):
        run(folder, github)
    assert recorded(folder) == [f"{FIRST}.jsonl"]


def test_offline_keeps_files_and_is_quick(folder):
    path = session(folder, "2026-01-01_090000")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    before = time.monotonic()
    line = upload_pending(folder, "o/r", KEY, api=f"http://127.0.0.1:{port}", timeout_s=2)
    assert time.monotonic() - before < 5
    assert line == "Couldn't upload the session log (no internet); it will be sent next time."
    assert path.exists() and recorded(folder) == []


def test_slow_internet_stops_at_the_time_limit(folder, github):
    session(folder, FIRST)
    github.delay = 3
    before = time.monotonic()
    line = run(folder, github, timeout_s=0.5)
    assert time.monotonic() - before < 2
    assert "Couldn't upload" in line and "next time" in line
    assert recorded(folder) == []


@pytest.mark.parametrize("status", [401, 403, 404])
def test_refused_key(folder, github, status):
    path = session(folder, FIRST)
    session(folder, SECOND)
    github.answers = [(status, "Bad credentials")]
    assert run(folder, github) == "The logs key was refused. Run ./setup.sh to enter a new one."
    assert path.exists() and recorded(folder) == [] and len(github.puts) == 1


@pytest.mark.parametrize("key", ["bad\nkey", "bad\u2019key"])
def test_a_mangled_key_is_never_printed(folder, github, key):
    session(folder, FIRST)
    line = upload_pending(folder, "o/r", key, api=github.url)
    assert line == "The logs key was refused. Run ./setup.sh to enter a new one."


def test_already_there_counts_as_uploaded(folder, github):
    session(folder, FIRST)
    github.answers = [(422, 'Invalid request.\n\n"sha" wasn\'t supplied.')]
    run(folder, github)
    assert recorded(folder) == [f"{FIRST}.jsonl"]


@pytest.mark.parametrize("status", [422, 500])
def test_one_rejected_file_does_not_hold_back_the_others(folder, github, status):
    session(folder, FIRST)
    session(folder, SECOND)
    github.answers = [(status, "Something else")]
    line = run(folder, github)
    assert line == "Couldn't upload the session log (GitHub problem); it will be sent next time."
    assert recorded(folder) == [f"{SECOND}.jsonl"]


def test_old_uploaded_files_are_deleted_but_not_unsent_ones(folder, github):
    old = str(TODAY - timedelta(days=61))
    sent = session(folder, f"{old}_090000")
    unsent = session(folder, f"{old}_100000")
    recent = session(folder, f"{TODAY - timedelta(days=60)}_090000")
    (folder / ".uploaded").write_text(f"{sent.name}\n{recent.name}\n")
    github.answers = [(500, "")]
    run(folder, github)
    assert not sent.exists()
    assert unsent.exists() and recent.exists()


def test_no_key_keeps_logs_here(folder):
    path = session(folder, FIRST)
    assert upload_pending(folder, "", "") == (
        "Session logs are kept on this computer. Run ./setup.sh to send them to the logs repository.")
    assert path.exists()


def test_main_reads_env_and_always_succeeds(tmp_path, folder, monkeypatch, capsys):
    (tmp_path / ".env").write_text(f"LOGS_REPO=o/r\nLOGS_TOKEN=old\nLOGS_TOKEN={KEY}\n")
    monkeypatch.setattr(upload_logs, "ROOT", tmp_path)
    seen = []
    monkeypatch.setattr(upload_logs, "upload_pending", lambda *args: seen.append(args) or "Done.")
    assert upload_logs.main() == 0
    assert seen == [(folder, "o/r", KEY)]
    assert capsys.readouterr().out == "Done.\n"

    def broken(*args):
        raise RuntimeError(KEY)

    monkeypatch.setattr(upload_logs, "upload_pending", broken)
    assert upload_logs.main() == 0
    out = capsys.readouterr().out
    assert "next time" in out and KEY not in out


# The two scripts, run for real in a copy of the folder with a pretend Python.

def script_copy(tmp_path, script):
    shutil.copy(ROOT / script, tmp_path / script)
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "activate").write_text(f'PATH="{tmp_path / "bin"}:$PATH"\n')
    (tmp_path / "bin").mkdir()
    fakes = {"uname": "echo Test", "python": 'echo "$*" >> calls\n[ "$2" != "app.main" ] || exit 3'}
    for name, body in fakes.items():
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / "bin" / name).chmod(0o755)

    def run_script(*args, answers=""):
        env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(tmp_path / script), *args], input=answers, env=env,
                              capture_output=True, text=True, timeout=30)

    return run_script


def test_start_uploads_after_the_app_and_keeps_its_exit_status(tmp_path):
    result = script_copy(tmp_path, "start.sh")()
    assert result.returncode == 3
    assert (tmp_path / "calls").read_text().splitlines() == ["-m app.main", "tools/upload_logs.py"]


def test_demo_does_not_upload(tmp_path):
    script_copy(tmp_path, "start.sh")("demo")
    assert (tmp_path / "calls").read_text().splitlines() == ["-m app.main --simulate"]


NO_SETTINGS = "\n\n\n\n"  # Enter at the four board questions


def test_setup_adds_the_logs_key_after_the_planning_center_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text("PCO_APP_ID=abc\nPCO_SECRET=def")  # no newline at the end
    setup = script_copy(tmp_path, "setup.sh")
    result = setup(answers=NO_SETTINGS + f"y\n{KEY}\n")
    assert result.returncode == 0, result.stderr
    assert env.read_text() == (
        f"PCO_APP_ID=abc\nPCO_SECRET=def\nLOGS_REPO=jtking82/sound-assistant-logs\nLOGS_TOKEN={KEY}\n")
    assert KEY not in result.stdout + result.stderr
    setup(answers=NO_SETTINGS + "\n")  # Enter keeps the key
    assert env.read_text().count("LOGS_TOKEN") == 1
    setup(answers=NO_SETTINGS + "y\nnewer-key\n")  # a refused key can be replaced
    assert env.read_text().endswith("LOGS_TOKEN=newer-key\n")


def test_setup_still_offers_planning_center_after_only_the_logs_key(tmp_path):
    env = tmp_path / ".env"
    setup = script_copy(tmp_path, "setup.sh")
    setup(answers=NO_SETTINGS + f"n\ny\n{KEY}\n")
    assert env.stat().st_mode & 0o777 == 0o600
    setup(answers=NO_SETTINGS + "y\nabc\ndef\n\n\n")
    assert "PCO_APP_ID=abc\nPCO_SECRET=def\n" in env.read_text()
    assert f"LOGS_TOKEN={KEY}\n" in env.read_text()
