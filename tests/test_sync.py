import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.service_state import NOT_SET_UP_TEXT, ServiceState
from app.service_sync import ServiceSync
from planning_center.cache import load_order, save_order
from planning_center.client import PlanningCenterError
from planning_center.models import PlanSummary, ServiceOrder, ServiceRow

FIXTURES = Path(__file__).parent / "fixtures"
ET = ZoneInfo("America/New_York")
SERVICE_START = datetime(2026, 12, 20, 10, 0, tzinfo=ET)
SERVICE_END = datetime(2026, 12, 20, 11, 0, tzinfo=ET)
PLAN = PlanSummary(
    "5001", "Sample Sunday", "Sample Series", SERVICE_START, ((SERVICE_START, SERVICE_END),)
)


def load(name):
    return json.loads((FIXTURES / name).read_text())


class FakeClient:
    def __init__(self):
        self.service_type_id = "22"
        self.plans = [PLAN]
        self.items = load("plan_items.json")
        self.live = load("live_running.json")
        self.error = None
        self.live_error = None
        self.live_calls = 0

    def _maybe_fail(self):
        if self.error:
            raise self.error

    def find_service_type_id(self, name):
        self._maybe_fail()
        return self.service_type_id

    def fetch_plans(self, service_type_id):
        self._maybe_fail()
        return self.plans

    def fetch_items(self, service_type_id, plan_id):
        self._maybe_fail()
        return self.items

    def fetch_live(self, service_type_id, plan_id):
        self.live_calls += 1
        if self.live_error:
            raise self.live_error
        return self.live


def make_sync(tmp_path, client="fake", at=SERVICE_START - timedelta(minutes=30)):
    if client == "fake":
        client = FakeClient()
    state = ServiceState()
    clock = {"now": at}
    sync = ServiceSync(
        client, state, tmp_path / "data" / "cache.json", "Weekend Experience", now=lambda: clock["now"]
    )
    return sync, state, client, clock


def cached_order():
    return ServiceOrder(
        "4000", "Cached", None, ((SERVICE_START, SERVICE_END),),
        (ServiceRow("1", "WORSHIP SET", "Cached Song", "song", "G"),),
    )


OFFLINE = PlanningCenterError("Can't reach Planning Center")


# --- refresh_plan ----------------------------------------------------------


def test_without_a_client_says_not_set_up(tmp_path):
    sync, state, _, _ = make_sync(tmp_path, client=None)
    sync.refresh_plan()
    assert state.snapshot()["status"] == {"level": "error", "text": NOT_SET_UP_TEXT}


def test_without_a_client_shows_cached_plan_offline(tmp_path):
    sync, state, _, _ = make_sync(tmp_path, client=None)
    save_order(cached_order(), tmp_path / "data" / "cache.json", SERVICE_START)
    sync.refresh_plan()
    snap = state.snapshot()
    assert snap["status"]["level"] == "offline"
    assert snap["rows"][0]["title"] == "Cached Song"


def test_unknown_service_type(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    client.service_type_id = None
    sync.refresh_plan()
    assert state.snapshot()["status"] == {
        "level": "error",
        "text": "No service type named Weekend Experience in Planning Center",
    }


def test_no_upcoming_plan(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    client.plans = []
    sync.refresh_plan()
    assert state.snapshot()["status"] == {
        "level": "error",
        "text": "No upcoming Weekend Experience plan found",
    }


def test_successful_refresh_loads_and_caches(tmp_path):
    sync, state, _, clock = make_sync(tmp_path)
    sync.refresh_plan()
    snap = state.snapshot()
    assert snap["plan"]["title"] == "Sample Sunday"
    assert len(snap["rows"]) == 8
    assert snap["status"]["level"] == "manual"
    cached = load_order(tmp_path / "data" / "cache.json")
    assert cached[0].plan_id == "5001"
    assert cached[1] == clock["now"]


def test_offline_with_no_cache_shows_error_and_snapshot_works(tmp_path):  # Review Focus 1
    sync, state, client, _ = make_sync(tmp_path)
    client.error = OFFLINE
    sync.refresh_plan()
    snap = state.snapshot()
    assert snap["status"] == {"level": "error", "text": "Can't reach Planning Center"}
    assert snap["rows"] == [] and snap["current_index"] is None


def test_offline_with_cache_shows_cached_plan(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    save_order(cached_order(), tmp_path / "data" / "cache.json", SERVICE_START)
    client.error = OFFLINE
    sync.refresh_plan()
    snap = state.snapshot()
    assert snap["status"]["level"] == "offline"
    assert snap["rows"][0]["title"] == "Cached Song"


def test_offline_after_a_good_refresh_keeps_the_plan(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    sync.refresh_plan()
    client.error = OFFLINE
    sync.refresh_plan()
    snap = state.snapshot()
    assert snap["status"]["level"] == "offline"
    assert len(snap["rows"]) == 8


def test_recovering_clears_offline(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    client.error = OFFLINE
    save_order(cached_order(), tmp_path / "data" / "cache.json", SERVICE_START)
    sync.refresh_plan()
    client.error = None
    sync.refresh_plan()
    assert state.snapshot()["status"]["level"] == "manual"


# --- poll_live -------------------------------------------------------------


def test_live_not_polled_outside_service_window(tmp_path):
    sync, state, client, clock = make_sync(tmp_path)
    sync.refresh_plan()
    clock["now"] = SERVICE_START - timedelta(hours=3)
    sync.poll_live()
    assert client.live_calls == 0
    assert state.snapshot()["mode"] == "manual"


def test_live_followed_inside_service_window(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    sync.refresh_plan()
    sync.poll_live()
    snap = state.snapshot()
    assert client.live_calls == 1
    assert snap["mode"] == "live"
    assert snap["rows"][snap["current_index"]]["title"] == "Song Four"


def test_live_window_closing_returns_to_manual(tmp_path):
    sync, state, client, clock = make_sync(tmp_path)
    sync.refresh_plan()
    sync.poll_live()
    clock["now"] = SERVICE_END + timedelta(hours=2)
    sync.poll_live()
    assert state.snapshot()["mode"] == "manual"


def test_live_offline_error_marks_offline(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    sync.refresh_plan()
    client.live_error = OFFLINE
    sync.poll_live()
    snap = state.snapshot()
    assert snap["status"]["level"] == "offline"
    assert snap["mode"] == "manual"


def test_live_success_clears_offline(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    sync.refresh_plan()
    client.live_error = OFFLINE
    sync.poll_live()
    client.live_error = None
    sync.poll_live()
    assert state.snapshot()["status"]["level"] == "live"


def test_live_not_polled_without_a_plan(tmp_path):
    sync, _, client, _ = make_sync(tmp_path)
    client.plans = []
    sync.refresh_plan()
    sync.poll_live()
    assert client.live_calls == 0


# --- run_forever -----------------------------------------------------------


def test_run_forever_survives_unexpected_errors_and_stops(tmp_path):
    sync, state, client, _ = make_sync(tmp_path)
    calls = {"n": 0}
    real_refresh = sync.refresh_plan

    def flaky_refresh():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        real_refresh()

    sync.refresh_plan = flaky_refresh
    stop = threading.Event()
    thread = threading.Thread(
        target=sync.run_forever,
        args=(stop,),
        kwargs={"plan_every": 0.05, "live_every": 0.01, "retry_every": 0.05},
    )
    thread.start()
    deadline = datetime.now() + timedelta(seconds=2)
    while calls["n"] < 2 and datetime.now() < deadline:
        threading.Event().wait(0.01)
    stop.set()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert calls["n"] >= 2
    assert state.has_order()


def test_failed_refresh_retries_soon_instead_of_waiting_the_full_interval(tmp_path):
    # e.g. the booth computer boots before the Wi-Fi is up
    sync, state, client, _ = make_sync(tmp_path)
    client.error = OFFLINE
    calls = {"n": 0}
    real_refresh = sync.refresh_plan

    def counting_refresh():
        calls["n"] += 1
        if calls["n"] == 2:
            client.error = None  # network is back
        return real_refresh()

    sync.refresh_plan = counting_refresh
    stop = threading.Event()
    thread = threading.Thread(
        target=sync.run_forever,
        args=(stop,),
        kwargs={"plan_every": 60, "live_every": 0.01, "retry_every": 0.05},
    )
    thread.start()
    deadline = datetime.now() + timedelta(seconds=2)
    while not state.has_order() and datetime.now() < deadline:
        threading.Event().wait(0.01)
    stop.set()
    thread.join(timeout=2)
    assert state.has_order()
    assert state.snapshot()["status"]["level"] in ("manual", "live")  # no longer offline
