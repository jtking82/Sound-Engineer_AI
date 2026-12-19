"""Keep the last good plan on the booth computer so the screen never goes blank.

The cache lives in a git-ignored folder (data/ by default) because item titles
can include names.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from planning_center.models import ServiceOrder


def save_order(order: ServiceOrder, path: Path, saved_at: datetime) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps({"saved_at": saved_at.isoformat(), "order": order.to_dict()}, indent=2),
        encoding="utf-8",
    )
    os.replace(temp, path)


def load_order(path: Path) -> tuple[ServiceOrder, datetime] | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return ServiceOrder.from_dict(data["order"]), datetime.fromisoformat(data["saved_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
