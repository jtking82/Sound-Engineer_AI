"""Read-only Planning Center Services API client.

Credentials are passed in from settings and handed straight to httpx's basic
auth. They are never stored on this object, logged, or put in error messages.
"""

from __future__ import annotations

import httpx

from planning_center.models import PlanSummary
from planning_center.parse import parse_plans

BASE_URL = "https://api.planningcenteronline.com/services/v2"


class PlanningCenterError(Exception):
    """A plain-language problem talking to Planning Center. Safe to show on screen."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        # Network failures and server errors mean "can't reach it right now".
        self.offline = status is None or status >= 500

    def __repr__(self) -> str:
        return f"PlanningCenterError({self.message!r}, status={self.status!r})"


def _error_for_status(status: int) -> PlanningCenterError:
    if status in (401, 403):
        message = (
            "Planning Center rejected the access token — "
            "check PCO_APP_ID and PCO_SECRET in .env"
        )
    elif status == 429:
        message = "Planning Center is rate-limiting requests"
    elif status >= 500:
        message = "Can't reach Planning Center"
    else:
        message = f"Planning Center returned an error ({status})"
    return PlanningCenterError(message, status)


class PlanningCenterClient:
    def __init__(
        self,
        app_id: str,
        secret: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ):
        self._http = httpx.Client(
            base_url=BASE_URL,
            auth=(app_id, secret),
            transport=transport,
            timeout=timeout,
            headers={"User-Agent": "Sound-Engineer_AI service order display"},
        )

    def __repr__(self) -> str:
        return "PlanningCenterClient()"

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            response = self._http.get(path, params=params)
        except httpx.HTTPError:
            raise PlanningCenterError("Can't reach Planning Center") from None
        if response.status_code >= 400:
            raise _error_for_status(response.status_code)
        try:
            return response.json()
        except ValueError:
            raise PlanningCenterError("Planning Center sent a response we couldn't read") from None

    def find_service_type_id(self, name: str) -> str | None:
        payload = self._get("/service_types", {"per_page": 100})
        wanted = name.strip().casefold()
        for service_type in payload.get("data", []):
            if (service_type["attributes"].get("name") or "").strip().casefold() == wanted:
                return str(service_type["id"])
        return None

    def fetch_plans(self, service_type_id: str) -> list[PlanSummary]:
        path = f"/service_types/{service_type_id}/plans"
        upcoming = self._get(
            path, {"filter": "future", "order": "sort_date", "per_page": 5, "include": "plan_times"}
        )
        latest_past = self._get(
            path, {"filter": "past", "order": "-sort_date", "per_page": 1, "include": "plan_times"}
        )
        plans: dict[str, PlanSummary] = {}
        for plan in parse_plans(latest_past) + parse_plans(upcoming):
            plans[plan.plan_id] = plan
        return list(plans.values())

    def fetch_items(self, service_type_id: str, plan_id: str) -> dict:
        return self._get(
            f"/service_types/{service_type_id}/plans/{plan_id}/items",
            {"include": "key,item_times", "per_page": 100},
        )

    def fetch_live(self, service_type_id: str, plan_id: str) -> dict:
        return self._get(
            f"/service_types/{service_type_id}/plans/{plan_id}/live",
            {"include": "current_item_time,next_item_time"},
        )

    def close(self) -> None:
        self._http.close()
