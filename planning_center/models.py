"""Small data types for a plan's order of service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

ServiceTimes = tuple[tuple[datetime, datetime], ...]


def format_key(start: str | None, end: str | None) -> str | None:
    """`G`, or `C → D` when the song ends in a different key."""
    if not start:
        return None
    if end and end != start:
        return f"{start} → {end}"
    return start


@dataclass(frozen=True)
class ServiceRow:
    """One visible line in the order of service (headers are not rows)."""

    item_id: str
    section: str | None
    title: str
    kind: str
    key_start: str | None = None
    key_end: str | None = None

    @property
    def key_label(self) -> str | None:
        return format_key(self.key_start, self.key_end)


@dataclass(frozen=True)
class PlanSummary:
    plan_id: str
    title: str | None
    series_title: str | None
    sort_date: datetime
    service_times: ServiceTimes


@dataclass(frozen=True)
class ServiceOrder:
    plan_id: str
    plan_title: str | None
    series_title: str | None
    service_times: ServiceTimes
    rows: tuple[ServiceRow, ...]

    def to_dict(self) -> dict:
        return {
            "plan_id": self.plan_id,
            "plan_title": self.plan_title,
            "series_title": self.series_title,
            "service_times": [
                [start.isoformat(), end.isoformat()] for start, end in self.service_times
            ],
            "rows": [
                {
                    "item_id": r.item_id,
                    "section": r.section,
                    "title": r.title,
                    "kind": r.kind,
                    "key_start": r.key_start,
                    "key_end": r.key_end,
                }
                for r in self.rows
            ],
        }

    @classmethod
    def from_dict(cls, d: dict) -> ServiceOrder:
        return cls(
            plan_id=str(d["plan_id"]),
            plan_title=d.get("plan_title"),
            series_title=d.get("series_title"),
            service_times=tuple(
                (datetime.fromisoformat(start), datetime.fromisoformat(end))
                for start, end in d.get("service_times", [])
            ),
            rows=tuple(ServiceRow(**row) for row in d.get("rows", [])),
        )
