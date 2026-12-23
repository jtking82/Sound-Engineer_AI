import base64
import json
from pathlib import Path

import httpx
import pytest

from planning_center.client import PlanningCenterClient, PlanningCenterError

FIXTURES = Path(__file__).parent / "fixtures"
# Obviously fake, and short enough that the privacy guard doesn't flag them.
APP_ID = "fake-app-id"
SECRET = "fake-secret-value"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def make_client(handler):
    requests = []

    def recording_handler(request):
        requests.append(request)
        return handler(request)

    client = PlanningCenterClient(APP_ID, SECRET, transport=httpx.MockTransport(recording_handler))
    return client, requests


def ok(payload):
    return lambda request: httpx.Response(200, json=payload)


SERVICE_TYPES = {
    "data": [
        {"type": "ServiceType", "id": "11", "attributes": {"name": "Youth Service"}},
        {"type": "ServiceType", "id": "22", "attributes": {"name": "Weekend Experience"}},
    ]
}


def test_requests_are_get_with_basic_auth():
    client, requests = make_client(ok(SERVICE_TYPES))
    client.find_service_type_id("Weekend Experience")
    expected = "Basic " + base64.b64encode(f"{APP_ID}:{SECRET}".encode()).decode()
    assert all(r.method == "GET" for r in requests)
    assert all(r.headers["Authorization"] == expected for r in requests)


def test_find_service_type_matches_name_case_insensitively():
    client, requests = make_client(ok(SERVICE_TYPES))
    assert client.find_service_type_id("weekend experience") == "22"
    assert requests[0].url.path == "/services/v2/service_types"
    assert requests[0].url.params["per_page"] == "100"


def test_find_service_type_missing_returns_none():
    client, _ = make_client(ok(SERVICE_TYPES))
    assert client.find_service_type_id("Midweek Service") is None


def test_fetch_plans_merges_future_and_latest_past():
    plans = load("plans.json")
    future = {"data": [plans["data"][1]], "included": plans["included"]}
    past = {"data": [plans["data"][0]], "included": plans["included"]}

    def handler(request):
        return httpx.Response(200, json=future if request.url.params["filter"] == "future" else past)

    client, requests = make_client(handler)
    result = client.fetch_plans("22")
    assert sorted(p.plan_id for p in result) == ["5001", "5002"]
    params = sorted((dict(r.url.params) for r in requests), key=lambda p: p["filter"])
    assert params == [
        {"filter": "future", "order": "sort_date", "per_page": "5", "include": "plan_times"},
        {"filter": "past", "order": "-sort_date", "per_page": "1", "include": "plan_times"},
    ]
    assert all(r.url.path == "/services/v2/service_types/22/plans" for r in requests)


def test_fetch_items_includes_keys_and_item_times():
    client, requests = make_client(ok(load("plan_items.json")))
    payload = client.fetch_items("22", "5001")
    assert payload["data"]
    assert requests[0].url.path == "/services/v2/service_types/22/plans/5001/items"
    assert requests[0].url.params["include"] == "key,item_times"
    assert requests[0].url.params["per_page"] == "100"


def test_fetch_live_includes_current_and_next():
    client, requests = make_client(ok(load("live_running.json")))
    client.fetch_live("22", "5001")
    assert requests[0].url.path == "/services/v2/service_types/22/plans/5001/live"
    assert requests[0].url.params["include"] == "current_item_time,next_item_time"


def raise_for(status):
    client, _ = make_client(lambda request: httpx.Response(status, json={"errors": []}))
    with pytest.raises(PlanningCenterError) as info:
        client.find_service_type_id("Weekend Experience")
    return info.value


def test_rejected_token_is_not_offline():
    err = raise_for(401)
    assert err.status == 401
    assert err.offline is False
    assert "PCO_APP_ID and PCO_SECRET" in str(err)


def test_server_error_counts_as_offline():
    err = raise_for(503)
    assert err.status == 503
    assert err.offline is True


def test_rate_limit_message():
    err = raise_for(429)
    assert err.offline is False
    assert str(err) == "Planning Center is rate-limiting requests"


def test_network_failure_counts_as_offline():
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    client, _ = make_client(handler)
    with pytest.raises(PlanningCenterError) as info:
        client.fetch_live("22", "5001")
    assert info.value.offline is True
    assert info.value.status is None
    assert str(info.value) == "Can't reach Planning Center"


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500, 503])
def test_errors_never_contain_credentials(status):
    err = raise_for(status)
    for text in (str(err), repr(err)):
        assert SECRET not in text
        assert APP_ID not in text
