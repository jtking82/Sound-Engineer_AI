"""Turn Planning Center JSON:API payloads into service-order data."""

from __future__ import annotations

from datetime import datetime, timedelta

from planning_center.models import PlanSummary, ServiceRow, ServiceTimes, format_key

__all__ = [
    "clean_title",
    "format_key",
    "in_live_window",
    "parse_items",
    "parse_live_current_item_id",
    "parse_plans",
    "select_plan",
]

UNTITLED = "Untitled item"


def clean_title(title: str | None) -> str:
    """Title as written in Planning Center, minus surrounding space and a trailing colon."""
    cleaned = (title or "").strip().rstrip(":").strip()
    return cleaned or UNTITLED


def _included_index(payload: dict) -> dict[tuple[str, str], dict]:
    return {(obj["type"], str(obj["id"])): obj for obj in payload.get("included", [])}


def _related(obj: dict, name: str):
    return ((obj.get("relationships") or {}).get(name) or {}).get("data")


def _excluded_everywhere(item: dict, index: dict) -> bool:
    refs = _related(item, "item_times") or []
    times = [index.get(("ItemTime", str(ref["id"]))) for ref in refs]
    times = [t for t in times if t is not None]
    return bool(times) and all(t["attributes"].get("exclude") for t in times)


def _key_for(item: dict, index: dict) -> tuple[str | None, str | None]:
    ref = _related(item, "key")
    if ref:
        key = index.get(("Key", str(ref["id"])))
        if key:
            attrs = key.get("attributes", {})
            if attrs.get("starting_key"):
                return attrs["starting_key"], attrs.get("ending_key")
    return item["attributes"].get("key_name") or None, None


def parse_items(payload: dict) -> tuple[ServiceRow, ...]:
    """Rows in plan order. Headers set the section for the rows after them."""
    index = _included_index(payload)
    items = sorted(payload.get("data", []), key=lambda i: i["attributes"].get("sequence") or 0)
    rows: list[ServiceRow] = []
    section: str | None = None
    for item in items:
        attrs = item["attributes"]
        kind = attrs.get("item_type") or "item"
        if kind == "header":
            section = clean_title(attrs.get("title"))
            continue
        if _excluded_everywhere(item, index):
            continue
        key_start, key_end = _key_for(item, index) if kind == "song" else (None, None)
        rows.append(
            ServiceRow(
                item_id=str(item["id"]),
                section=section,
                title=clean_title(attrs.get("title")),
                kind=kind,
                key_start=key_start,
                key_end=key_end,
            )
        )
    return tuple(rows)


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def parse_plans(payload: dict) -> list[PlanSummary]:
    """Plans with their service times (sound check and other times are left out)."""
    index = _included_index(payload)
    plans: list[PlanSummary] = []
    for obj in payload.get("data", []):
        attrs = obj["attributes"]
        times = []
        for ref in _related(obj, "plan_times") or []:
            plan_time = index.get(("PlanTime", str(ref["id"])))
            if not plan_time:
                continue
            pt = plan_time["attributes"]
            if pt.get("time_type") != "service" or not pt.get("starts_at"):
                continue
            start = _parse_time(pt["starts_at"])
            end = _parse_time(pt["ends_at"]) if pt.get("ends_at") else start
            times.append((start, end))
        plans.append(
            PlanSummary(
                plan_id=str(obj["id"]),
                title=attrs.get("title"),
                series_title=attrs.get("series_title"),
                sort_date=_parse_time(attrs["sort_date"]),
                service_times=tuple(sorted(times)),
            )
        )
    return plans


def _times(plan: PlanSummary) -> ServiceTimes:
    return plan.service_times or ((plan.sort_date, plan.sort_date),)


def select_plan(plans: list[PlanSummary], now: datetime) -> PlanSummary | None:
    """Today's plan (in now's own time zone) if there is one, else the next upcoming plan."""
    tz = now.tzinfo
    today = now.date()
    todays = sorted(
        (p for p in plans if any(s.astimezone(tz).date() == today for s, _ in _times(p))),
        key=lambda p: _times(p)[0][0],
    )
    if todays:
        not_ended = [p for p in todays if _times(p)[-1][1] >= now]
        return not_ended[0] if not_ended else todays[-1]
    upcoming = sorted((p for p in plans if p.sort_date >= now), key=lambda p: p.sort_date)
    return upcoming[0] if upcoming else None


def parse_live_current_item_id(payload: dict) -> str | None:
    """The item Services LIVE is on right now, or None when nobody is running LIVE."""
    live = payload.get("data")
    if not isinstance(live, dict):
        return None
    ref = _related(live, "current_item_time")
    if not ref:
        return None
    item_time = _included_index(payload).get(("ItemTime", str(ref["id"])))
    if not item_time:
        return None
    item_ref = _related(item_time, "item")
    return str(item_ref["id"]) if item_ref else None


def in_live_window(
    service_times: ServiceTimes,
    now: datetime,
    before: timedelta = timedelta(hours=2),
    after: timedelta = timedelta(hours=1),
) -> bool:
    if not service_times:
        return False
    first_start = min(start for start, _ in service_times)
    last_end = max(end for _, end in service_times)
    return first_start - before <= now <= last_end + after
