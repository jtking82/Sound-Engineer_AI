"""Dashboard settings, read from the environment or a local .env file.

The Planning Center credentials live only in .env on the booth computer.
.env is git-ignored and must never be committed or shared.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SERVICE_TYPE = "Weekend Experience"
DEFAULT_PORT = 8000
PLACEHOLDERS = {"your-app-id-here", "your-secret-here"}


@dataclass(frozen=True)
class Settings:
    pco_app_id: str | None = field(default=None, repr=False)
    pco_secret: str | None = field(default=None, repr=False)
    service_type: str = DEFAULT_SERVICE_TYPE
    port: int = DEFAULT_PORT
    cache_path: Path = REPO_ROOT / "data" / "service_order_cache.json"

    @property
    def configured(self) -> bool:
        values = (self.pco_app_id, self.pco_secret)
        return all(values) and not any(v in PLACEHOLDERS for v in values)


def _port(value: str | None) -> int:
    try:
        return int(value) if value else DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        load_dotenv(REPO_ROOT / ".env")
        env = os.environ
    return Settings(
        pco_app_id=(env.get("PCO_APP_ID") or "").strip() or None,
        pco_secret=(env.get("PCO_SECRET") or "").strip() or None,
        service_type=(env.get("PCO_SERVICE_TYPE") or "").strip() or DEFAULT_SERVICE_TYPE,
        port=_port(env.get("DASHBOARD_PORT")),
    )
