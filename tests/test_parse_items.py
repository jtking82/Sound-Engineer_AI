import json
from datetime import datetime, timezone
from pathlib import Path

from planning_center.models import ServiceOrder, ServiceRow
from planning_center.parse import clean_title, format_key, parse_items

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def test_clean_title_trims_trailing_colon():
    assert clean_title("MESSAGE:") == "MESSAGE"


def test_clean_title_trims_whitespace_and_colon():
    assert clean_title("  BACK END HOST: ") == "BACK END HOST"


def test_clean_title_missing():
    assert clean_title(None) == "Untitled item"
    assert clean_title("   ") == "Untitled item"


def test_format_key():
    assert format_key("G", None) == "G"
    assert format_key("C", "D") == "C → D"
    assert format_key("G", "G") == "G"
    assert format_key(None, None) is None


def test_headers_become_sections_not_rows():
    rows = parse_items(load("plan_items.json"))
    assert len(rows) == 8
    assert [r.title for r in rows] == [
        "PRE-SERVICE LOOP",
        "VIDEO COUNTDOWN",
        "Song One",
        "Song Two",
        "Song Three",
        "MESSAGE",
        "Song Four",
        "BACK END HOST",
    ]


def test_sections_carry_forward():
    rows = parse_items(load("plan_items.json"))
    assert [r.section for r in rows] == [
        "Pre-Service",
        "Pre-Service",
        "WORSHIP SET",
        "WORSHIP SET",
        "WORSHIP SET",
        "MESSAGE",
        "RESPONSE TIME",
        "RESPONSE TIME",
    ]


def test_items_before_first_header_have_no_section():
    payload = {
        "data": [
            {
                "type": "Item",
                "id": "1",
                "attributes": {"title": "Welcome", "item_type": "item", "sequence": 1},
                "relationships": {},
            }
        ],
        "included": [],
    }
    assert parse_items(payload)[0].section is None


def test_keys_and_key_changes():
    rows = {r.title: r for r in parse_items(load("plan_items.json"))}
    assert rows["Song One"].key_label == "G"
    assert rows["Song Two"].key_label == "C → D"
    assert rows["Song Three"].key_label == "A"  # key_name fallback
    assert rows["MESSAGE"].key_label is None


def test_item_excluded_from_every_service_time_is_dropped():
    titles = [r.title for r in parse_items(load("plan_items.json"))]
    assert "Other Service Video" not in titles


def test_kinds_are_kept():
    rows = {r.title: r for r in parse_items(load("plan_items.json"))}
    assert rows["Song One"].kind == "song"
    assert rows["BACK END HOST"].kind == "item"


def test_service_order_round_trips_through_dict():
    start = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)
    order = ServiceOrder(
        plan_id="9",
        plan_title="Sample",
        series_title="Series",
        service_times=((start, end),),
        rows=(ServiceRow("1", "WORSHIP SET", "Song One", "song", "C", "D"),),
    )
    assert ServiceOrder.from_dict(order.to_dict()) == order
