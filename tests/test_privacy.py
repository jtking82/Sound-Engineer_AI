"""Guard rail: nothing personal and no credentials may ever become committable.

Scans every file git would commit (tracked files plus new files that are not
ignored). Failures name the file and line only, never the matched text, so the
test output itself can't leak anything.
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

PATTERNS = {
    "email address": re.compile(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
    ),
    "long hex string (possible key or token)": re.compile(r"\b[0-9a-f]{40,}\b"),
    "GitHub token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "credential assignment": re.compile(
        r"(?i)(secret|token|password|api[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{20,}"
    ),
}


def committable_files() -> list[str]:
    try:
        result = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=REPO_ROOT,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not inside a git checkout")
    return [p for p in result.stdout.decode().split("\0") if p]


def test_env_and_cache_not_committable():
    files = committable_files()
    offenders = [p for p in files if p == ".env" or p.startswith("data/")]
    assert not offenders, f"These files must never be committed: {offenders}"


def test_no_credentials_or_emails():
    problems = []
    for rel_path in committable_files():
        path = REPO_ROOT / rel_path
        if not path.is_file():
            continue
        raw = path.read_bytes()
        if b"\0" in raw:
            continue  # binary file
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            for label, pattern in PATTERNS.items():
                if pattern.search(line):
                    problems.append(f"{rel_path}:{line_number} looks like a {label}")
    assert not problems, "Possible private data:\n" + "\n".join(problems)
