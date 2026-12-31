"""What every dashboard screen should show right now.

Shared between the background sync thread and the web server, so every method
takes the lock. Rules for the current item:
  1. Services LIVE, when someone is running it and its item is in the list.
  2. Otherwise the manual position (Prev / Next), held here so every screen agrees.
  3. Before anything happens, the first item.
"""

from __future__ import annotations

import threading
from datetime import datetime

from planning_center.models import ServiceOrder

LIVE_TEXT = "Following Services LIVE"
MANUAL_TEXT = "Manual — use Prev / Next"
LOADING_TEXT = "Loading the plan from Planning Center…"
NOT_SET_UP_TEXT = "Planning Center isn't set up yet — see README"


def _clock(t: datetime) -> str:
    local = t.astimezone()
    hour = f"{local:%I}".lstrip("0") or "12"
    return f"{hour}:{local:%M %p}"


class ServiceState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._order: ServiceOrder | None = None
        self._manual_index = 0
        self._live_item_id: str | None = None
        self._offline_saved_at: datetime | None = None
        self._problem: str | None = None

    # --- updates -----------------------------------------------------------

    def set_order(self, order: ServiceOrder) -> None:
        with self._lock:
            same_plan = self._order is not None and self._order.plan_id == order.plan_id
            previous_id = self._current_item_id()
            self._order = order
            self._problem = None
            ids = [row.item_id for row in order.rows]
            if not same_plan:
                self._manual_index = 0
            elif previous_id in ids:
                self._manual_index = ids.index(previous_id)
            else:
                self._manual_index = max(0, min(self._manual_index, len(ids) - 1))
            if self._live_item_id not in ids:
                self._live_item_id = None

    def set_live_item(self, item_id: str | None) -> None:
        with self._lock:
            index = self._index_of(item_id)
            if index is None:
                self._live_item_id = None
                return
            self._live_item_id = item_id
            # Remember it, so manual mode picks up here if LIVE stops.
            self._manual_index = index

    def set_offline(self, saved_at: datetime | None) -> None:
        with self._lock:
            self._offline_saved_at = saved_at
            if saved_at is not None:
                self._live_item_id = None

    def set_problem(self, message: str | None) -> None:
        with self._lock:
            self._problem = message
            if message:
                self._order = None
                self._live_item_id = None
                self._manual_index = 0

    def move(self, step: int) -> bool:
        """Prev / Next. Refused (False) while following LIVE or with nothing to move through."""
        with self._lock:
            if not self._order or not self._order.rows or self._live_item_id is not None:
                return False
            last = len(self._order.rows) - 1
            self._manual_index = max(0, min(self._manual_index + step, last))
            return True

    # --- reads -------------------------------------------------------------

    def has_order(self) -> bool:
        with self._lock:
            return self._order is not None

    def snapshot(self) -> dict:
        with self._lock:
            order = self._order
            live = self._live_item_id is not None
            return {
                "plan": None
                if order is None
                else {
                    "title": order.plan_title,
                    "series_title": order.series_title,
                    "starts_at": order.service_times[0][0].isoformat()
                    if order.service_times
                    else None,
                },
                "rows": []
                if order is None
                else [
                    {
                        "id": row.item_id,
                        "section": row.section,
                        "title": row.title,
                        "kind": row.kind,
                        "key": row.key_label,
                    }
                    for row in order.rows
                ],
                "current_index": self._current_index(),
                "mode": "live" if live else "manual",
                "status": self._status(live),
            }

    def current(self) -> dict | None:
        """The current item, for the session log. ``position`` counts from 1."""
        with self._lock:
            index = self._current_index()
            if index is None:
                return None
            row = self._order.rows[index]
            return {"title": row.title, "kind": row.kind, "key": row.key_label, "position": index + 1}

    # --- helpers (call with the lock held) ---------------------------------

    def _index_of(self, item_id: str | None) -> int | None:
        if item_id is None or self._order is None:
            return None
        for index, row in enumerate(self._order.rows):
            if row.item_id == item_id:
                return index
        return None

    def _current_index(self) -> int | None:
        if self._order is None or not self._order.rows:
            return None
        live_index = self._index_of(self._live_item_id)
        return live_index if live_index is not None else self._manual_index

    def _current_item_id(self) -> str | None:
        index = self._current_index()
        return None if index is None else self._order.rows[index].item_id

    def _status(self, live: bool) -> dict:
        if self._order is None:
            if self._problem:
                return {"level": "error", "text": self._problem}
            return {"level": "manual", "text": LOADING_TEXT}
        if self._offline_saved_at is not None:
            return {
                "level": "offline",
                "text": f"Offline — showing plan saved at {_clock(self._offline_saved_at)}",
            }
        if live:
            return {"level": "live", "text": LIVE_TEXT}
        return {"level": "manual", "text": MANUAL_TEXT}
