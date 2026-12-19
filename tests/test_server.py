import threading

from fastapi.testclient import TestClient

from dashboard.demo import demo_order
from dashboard.server import create_app
from dashboard.state import ServiceState


def client_for(state):
    return TestClient(create_app(state))


def loaded_state():
    state = ServiceState()
    state.set_order(demo_order())
    return state


def test_get_service_order_returns_snapshot():
    state = loaded_state()
    response = client_for(state).get("/api/service-order")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"plan", "rows", "current_index", "mode", "status"}
    assert body == state.snapshot()


def test_next_twice_moves_to_third_row():
    client = client_for(loaded_state())
    client.post("/api/position", json={"action": "next"})
    response = client.post("/api/position", json={"action": "next"})
    assert response.status_code == 200
    assert response.json()["current_index"] == 2


def test_prev_moves_back():
    client = client_for(loaded_state())
    client.post("/api/position", json={"action": "next"})
    assert client.post("/api/position", json={"action": "prev"}).json()["current_index"] == 0


def test_position_refused_while_following_live():
    state = loaded_state()
    state.set_live_item(demo_order().rows[3].item_id)
    response = client_for(state).post("/api/position", json={"action": "next"})
    assert response.status_code == 409
    assert response.json() == {"detail": "Following Services LIVE"}


def test_position_with_nothing_loaded_is_a_harmless_no_op():
    response = client_for(ServiceState()).post("/api/position", json={"action": "next"})
    assert response.status_code == 200
    assert response.json()["current_index"] is None


def test_unknown_action_rejected():
    response = client_for(loaded_state()).post("/api/position", json={"action": "jump"})
    assert response.status_code == 422


def test_dashboard_page_served():
    response = client_for(loaded_state()).get("/")
    assert response.status_code == 200
    assert 'id="service-list"' in response.text


def test_sync_runs_in_background_and_stops_on_shutdown():
    started = threading.Event()
    stopped = threading.Event()

    class FakeSync:
        def run_forever(self, stop):
            started.set()
            stop.wait(5)
            stopped.set()

    with TestClient(create_app(ServiceState(), FakeSync())):
        assert started.wait(2)
    assert stopped.wait(2)
