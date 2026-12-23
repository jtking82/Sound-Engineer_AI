"""Background loop that keeps the shared state in step with Planning Center.

- Re-reads the plan every few minutes, so last-minute edits show up.
- Polls Services LIVE every couple of seconds, but only around service times.
- Falls back to the saved copy of the plan when Planning Center can't be reached.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from app.service_state import NOT_SET_UP_TEXT, ServiceState
from planning_center.cache import load_order, save_order
from planning_center.client import PlanningCenterClient, PlanningCenterError
from planning_center.models import ServiceOrder
from planning_center.parse import (
    in_live_window,
    parse_items,
    parse_live_current_item_id,
    select_plan,
)

log = logging.getLogger(__name__)


def _local_now() -> datetime:
    return datetime.now(timezone.utc).astimezone()


class ServiceSync:
    def __init__(
        self,
        client: PlanningCenterClient | None,
        state: ServiceState,
        cache_path: Path,
        service_type_name: str,
        now: Callable[[], datetime] = _local_now,
    ):
        self._client = client
        self._state = state
        self._cache_path = Path(cache_path)
        self._name = service_type_name
        self._now = now
        self._service_type_id: str | None = None
        self._order: ServiceOrder | None = None  # last plan read from Planning Center itself
        self._fetched_at: datetime | None = None

    # --- plan --------------------------------------------------------------

    def refresh_plan(self) -> bool:
        """Re-read the plan. True when Planning Center answered (even with "no plan")."""
        if self._client is None:
            if not self._show_cached():
                self._state.set_problem(NOT_SET_UP_TEXT)
            return True  # nothing to retry until settings change
        try:
            if self._service_type_id is None:
                self._service_type_id = self._client.find_service_type_id(self._name)
                if self._service_type_id is None:
                    self._forget_plan(f"No service type named {self._name} in Planning Center")
                    return True
            plan = select_plan(self._client.fetch_plans(self._service_type_id), self._now())
            if plan is None:
                self._forget_plan(f"No upcoming {self._name} plan found")
                return True
            rows = parse_items(self._client.fetch_items(self._service_type_id, plan.plan_id))
        except PlanningCenterError as err:
            self._handle_error(err)
            return False

        order = ServiceOrder(plan.plan_id, plan.title, plan.series_title, plan.service_times, rows)
        fetched_at = self._now()
        self._order, self._fetched_at = order, fetched_at
        self._state.set_order(order)
        self._state.set_offline(None)
        try:
            save_order(order, self._cache_path, fetched_at)
        except OSError:
            log.warning("Couldn't save the plan to %s", self._cache_path)
        return True

    def _forget_plan(self, message: str) -> None:
        self._order = None
        self._state.set_problem(message)

    def _show_cached(self) -> bool:
        cached = load_order(self._cache_path)
        if cached is None:
            return False
        order, saved_at = cached
        self._state.set_order(order)
        self._state.set_offline(saved_at)
        return True

    def _handle_error(self, err: PlanningCenterError) -> None:
        log.warning("Planning Center: %s", err.message)
        if self._state.has_order():
            # Never blank the screen: keep what's showing and say it may be stale.
            self._state.set_offline(self._fetched_at or self._now())
        elif not self._show_cached():
            self._state.set_problem(err.message)

    # --- LIVE --------------------------------------------------------------

    def poll_live(self) -> None:
        order = self._order
        if self._client is None or order is None or self._service_type_id is None:
            return
        if not in_live_window(order.service_times, self._now()):
            self._state.set_live_item(None)
            return
        try:
            payload = self._client.fetch_live(self._service_type_id, order.plan_id)
        except PlanningCenterError as err:
            self._state.set_live_item(None)
            if err.offline:
                self._state.set_offline(self._fetched_at or self._now())
            return
        self._state.set_offline(None)
        self._state.set_live_item(parse_live_current_item_id(payload))

    # --- loop --------------------------------------------------------------

    def run_forever(
        self,
        stop: threading.Event,
        plan_every: float = 300.0,
        live_every: float = 2.0,
        retry_every: float = 30.0,
    ) -> None:
        """Refresh the plan every `plan_every` seconds, or every `retry_every` after a failure."""
        next_plan = 0.0
        while not stop.is_set():
            if time.monotonic() >= next_plan:
                ok = self._safely(self.refresh_plan)
                next_plan = time.monotonic() + (plan_every if ok else retry_every)
            self._safely(self.poll_live)
            stop.wait(live_every)

    @staticmethod
    def _safely(step: Callable[[], object]) -> bool:
        try:
            return step() is not False
        except Exception as exc:  # keep the loop alive no matter what
            log.error("Service order sync step failed: %s", type(exc).__name__)
            return False
