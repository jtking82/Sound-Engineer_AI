from datetime import datetime, timezone

from planning_center.cache import load_order, save_order
from planning_center.models import ServiceOrder, ServiceRow

START = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)
ORDER = ServiceOrder(
    plan_id="5001",
    plan_title="Sample Sunday",
    series_title=None,
    service_times=((START, END),),
    rows=(
        ServiceRow("1002", "Pre-Service", "PRE-SERVICE LOOP", "item"),
        ServiceRow("1006", "WORSHIP SET", "Song Two", "song", "C", "D"),
    ),
)


def test_round_trip(tmp_path):
    path = tmp_path / "nested" / "cache.json"
    saved_at = datetime(2026, 12, 20, 14, 42, tzinfo=timezone.utc)
    save_order(ORDER, path, saved_at)
    assert load_order(path) == (ORDER, saved_at)


def test_missing_file_returns_none(tmp_path):
    assert load_order(tmp_path / "nope.json") is None


def test_corrupt_file_returns_none(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text("{not json")
    assert load_order(path) is None


def test_wrong_shape_returns_none(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text('{"order": {"rows": [{"bogus": 1}]}}')
    assert load_order(path) is None


def test_save_leaves_no_temp_file(tmp_path):
    path = tmp_path / "cache.json"
    save_order(ORDER, path, START)
    assert [p.name for p in tmp_path.iterdir()] == ["cache.json"]
