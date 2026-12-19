import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from planning_center.models import PlanSummary
from planning_center.parse import (
    in_live_window,
    parse_live_current_item_id,
    parse_plans,
    select_plan,
)

FIXTURES = Path(__file__).parent / "fixtures"
ET = ZoneInfo("America/New_York")
UTC = timezone.utc


def load(name):
    return json.loads((FIXTURES / name).read_text())


def local(*args):
    return datetime(*args, tzinfo=ET)


def plan(plan_id, start, end):
    return PlanSummary(plan_id, None, None, start, ((start, end),))


# --- parse_plans -----------------------------------------------------------


def test_parse_plans_keeps_only_service_times():
    plans = parse_plans(load("plans.json"))
    assert [p.plan_id for p in plans] == ["5001", "5002"]
    first = plans[0]
    assert first.title == "Sample Sunday"
    assert first.series_title == "Sample Series"
    assert first.sort_date == datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
    assert first.service_times == (
        (datetime(2026, 12, 20, 15, 0, tzinfo=UTC), datetime(2026, 12, 20, 16, 0, tzinfo=UTC)),
    )
    assert len(plans[1].service_times) == 2


# --- select_plan -----------------------------------------------------------


def test_todays_plan_wins_even_after_it_ended():
    today = plan("today", local(2026, 12, 20, 10), local(2026, 12, 20, 11))
    later = plan("later", local(2026, 12, 24, 14), local(2026, 12, 24, 15))
    assert select_plan([later, today], local(2026, 12, 20, 18)).plan_id == "today"


def test_today_uses_local_date_not_utc_date():
    # 10:00 ET Dec 20 is Dec 20 in UTC too, but 23:00 ET Dec 20 is Dec 21 in UTC.
    today = plan("today", local(2026, 12, 20, 10), local(2026, 12, 20, 11))
    later = plan("later", local(2026, 12, 24, 14), local(2026, 12, 24, 15))
    assert select_plan([today, later], local(2026, 12, 20, 23)).plan_id == "today"


def test_two_plans_today_prefers_one_not_yet_ended():
    early = plan("early", local(2026, 12, 20, 9), local(2026, 12, 20, 10))
    late = plan("late", local(2026, 12, 20, 11), local(2026, 12, 20, 12))
    assert select_plan([early, late], local(2026, 12, 20, 8)).plan_id == "early"
    assert select_plan([early, late], local(2026, 12, 20, 10, 30)).plan_id == "late"
    assert select_plan([early, late], local(2026, 12, 20, 12, 30)).plan_id == "late"


def test_no_plan_today_picks_next_upcoming():
    past = plan("past", local(2026, 12, 20, 10), local(2026, 12, 20, 11))
    soon = plan("soon", local(2026, 12, 24, 14), local(2026, 12, 24, 15))
    far = plan("far", local(2026, 12, 27, 10), local(2026, 12, 27, 11))
    assert select_plan([far, past, soon], local(2026, 12, 21, 9)).plan_id == "soon"


def test_nothing_suitable_returns_none():
    past = plan("past", local(2026, 12, 20, 10), local(2026, 12, 20, 11))
    assert select_plan([], local(2026, 12, 21, 9)) is None
    assert select_plan([past], local(2026, 12, 21, 9)) is None


# --- LIVE ------------------------------------------------------------------


def test_live_running_gives_current_item_id():
    assert parse_live_current_item_id(load("live_running.json")) == "1011"


def test_live_idle_gives_none():
    assert parse_live_current_item_id(load("live_idle.json")) is None


def test_live_item_time_without_item_gives_none():
    payload = load("live_running.json")
    payload["included"][0]["relationships"] = {}
    assert parse_live_current_item_id(payload) is None


def test_live_empty_payload_gives_none():
    assert parse_live_current_item_id({}) is None


# --- in_live_window --------------------------------------------------------

TIMES = (
    (local(2026, 12, 24, 14), local(2026, 12, 24, 15, 30)),
    (local(2026, 12, 24, 16), local(2026, 12, 24, 17, 30)),
)


def test_window_opens_two_hours_before_first_service():
    first_start = TIMES[0][0]
    assert in_live_window(TIMES, first_start - timedelta(hours=1, minutes=59))
    assert not in_live_window(TIMES, first_start - timedelta(hours=2, minutes=1))


def test_window_closes_one_hour_after_last_service():
    last_end = TIMES[-1][1]
    assert in_live_window(TIMES, last_end + timedelta(minutes=59))
    assert not in_live_window(TIMES, last_end + timedelta(minutes=61))


def test_window_open_between_services():
    assert in_live_window(TIMES, local(2026, 12, 24, 15, 45))


def test_window_closed_without_service_times():
    assert not in_live_window((), local(2026, 12, 24, 15))
