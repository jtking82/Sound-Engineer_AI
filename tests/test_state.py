from datetime import datetime, timezone

from app.service_state import LOADING_TEXT, MANUAL_TEXT, ServiceState
from planning_center.models import ServiceOrder, ServiceRow

START = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)


def make_order(*ids, plan_id="5001"):
    rows = tuple(
        ServiceRow(i, "WORSHIP SET", f"Item {i}", "song", "C", "D" if i == "c" else None)
        for i in ids
    )
    return ServiceOrder(plan_id, "Sample Sunday", "Sample Series", ((START, END),), rows)


def loaded(*ids):
    state = ServiceState()
    state.set_order(make_order(*ids))
    return state


def test_new_state_is_loading():
    snap = ServiceState().snapshot()
    assert snap["plan"] is None
    assert snap["rows"] == []
    assert snap["current_index"] is None
    assert snap["status"] == {"level": "manual", "text": LOADING_TEXT}


def test_loaded_order_starts_manual_at_first_row():
    snap = loaded("a", "b", "c").snapshot()
    assert snap["current_index"] == 0
    assert snap["mode"] == "manual"
    assert snap["status"] == {"level": "manual", "text": MANUAL_TEXT}
    assert snap["status"]["text"] == "Manual — use Prev / Next"


def test_snapshot_shape():
    snap = loaded("a", "c").snapshot()
    assert snap["plan"] == {
        "title": "Sample Sunday",
        "series_title": "Sample Series",
        "starts_at": START.isoformat(),
    }
    assert snap["rows"][1] == {
        "id": "c",
        "section": "WORSHIP SET",
        "title": "Item c",
        "kind": "song",
        "key": "C → D",
    }


def test_move_steps_and_clamps():
    state = loaded("a", "b", "c")
    assert state.move(+1) is True
    assert state.snapshot()["current_index"] == 1
    assert state.move(+5) is True
    assert state.snapshot()["current_index"] == 2
    assert state.move(-1) is True
    assert state.move(-9) is True
    assert state.snapshot()["current_index"] == 0


def test_live_item_takes_over_and_blocks_moves():
    state = loaded("a", "b", "c", "d")
    state.set_live_item("d")
    snap = state.snapshot()
    assert snap["mode"] == "live"
    assert snap["current_index"] == 3
    assert snap["status"] == {"level": "live", "text": "Following Services LIVE"}
    assert state.move(-1) is False
    assert state.snapshot()["current_index"] == 3


def test_live_stopping_continues_manually_from_last_live_item():
    state = loaded("a", "b", "c", "d")
    state.set_live_item("d")
    state.set_live_item(None)
    snap = state.snapshot()
    assert snap["mode"] == "manual"
    assert snap["current_index"] == 3


def test_live_item_not_in_rows_falls_back_to_manual():  # Review Focus 3
    state = loaded("a", "b", "c")
    state.move(+1)
    state.set_live_item("header-or-excluded")
    snap = state.snapshot()
    assert snap["mode"] == "manual"
    assert snap["current_index"] == 1


def test_reordered_plan_keeps_the_same_item():  # Review Focus 2
    state = loaded("a", "b", "c")
    state.move(+1)  # on "b"
    state.set_order(make_order("b", "a", "c"))
    assert state.snapshot()["current_index"] == 0


def test_removed_item_clamps_position():  # Review Focus 2
    state = loaded("a", "b", "c")
    state.move(+2)  # on "c"
    state.set_order(make_order("a", "b"))
    assert state.snapshot()["current_index"] == 1


def test_plan_with_no_rows():  # Review Focus 4
    state = ServiceState()
    state.set_order(make_order())
    snap = state.snapshot()
    assert snap["rows"] == []
    assert snap["current_index"] is None
    assert state.move(+1) is False
    state.set_live_item("a")
    assert state.snapshot()["current_index"] is None


def test_offline_status_and_forces_manual():
    state = loaded("a", "b", "c")
    state.set_live_item("c")
    saved_at = datetime(2026, 12, 20, 9, 42).astimezone()
    state.set_offline(saved_at)
    snap = state.snapshot()
    assert snap["status"] == {
        "level": "offline",
        "text": "Offline — showing plan saved at 9:42 AM",
    }
    assert snap["mode"] == "manual"
    assert snap["current_index"] == 2
    state.set_offline(None)
    assert state.snapshot()["status"]["level"] == "manual"


def test_afternoon_time_format():
    state = loaded("a")
    state.set_offline(datetime(2026, 12, 20, 16, 5).astimezone())
    assert state.snapshot()["status"]["text"].endswith("saved at 4:05 PM")


def test_problem_clears_order_and_shows_error():
    state = loaded("a", "b")
    state.set_problem("No upcoming Weekend Experience plan found")
    snap = state.snapshot()
    assert snap["plan"] is None
    assert snap["rows"] == []
    assert snap["status"] == {
        "level": "error",
        "text": "No upcoming Weekend Experience plan found",
    }
    assert state.has_order() is False


def test_switching_to_a_different_plan_starts_at_the_top():
    state = loaded("a", "b", "c")
    state.move(+2)
    state.set_order(make_order("x", "y", "z", plan_id="5002"))
    assert state.snapshot()["current_index"] == 0
