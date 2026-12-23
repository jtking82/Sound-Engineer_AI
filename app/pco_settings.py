"""Planning Center settings, read from the environment or a local .env file.

The Application ID and Secret live only in `.env` on the booth computer.
`.env` is git-ignored and must never be committed, pasted into chat or shared.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SERVICE_TYPE = "Weekend Experience"
PLACEHOLDERS = {"your-app-id-here", "your-secret-here"}


@dataclass(frozen=True)
class PcoSettings:
    app_id: str | None = field(default=None, repr=False)
    secret: str | None = field(default=None, repr=False)
    service_type: str = DEFAULT_SERVICE_TYPE
    cache_path: Path = REPO_ROOT / "data" / "service_order_cache.json"

    @property
    def configured(self) -> bool:
        values = (self.app_id, self.secret)
        return all(values) and not any(v in PLACEHOLDERS for v in values)


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=value lines. Comments and blank lines are skipped; matching quotes are removed."""
    values: dict[str, str] = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_pco_settings(env: Mapping[str, str] | None = None, env_file: Path | None = None) -> PcoSettings:
    """Real environment variables win over the .env file."""
    if env is None:
        merged = read_env_file(env_file if env_file is not None else REPO_ROOT / ".env")
        merged.update({k: v for k, v in os.environ.items() if k.startswith("PCO_")})
        env = merged
    return PcoSettings(
        app_id=(env.get("PCO_APP_ID") or "").strip() or None,
        secret=(env.get("PCO_SECRET") or "").strip() or None,
        service_type=(env.get("PCO_SERVICE_TYPE") or "").strip() or DEFAULT_SERVICE_TYPE,
    )
