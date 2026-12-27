from fastapi.testclient import TestClient

from common.testing import load_service


def steel(api):
    return next(m for m in api.get("/materials").json() if m["id"] == "steel")


def test_reserve_is_idempotent_and_all_or_nothing(tmp_path):
    api = TestClient(load_service("inventory", tmp_path).app)
    body = {"order_id": "A", "items": {"steel": 50}}
    api.post("/reservations", json=body)
    api.post("/reservations", json=body)
    assert steel(api)["available"] == 150
    short = api.post("/reservations", json={"order_id": "B", "items": {"steel": 10, "copper": 999}})
    assert short.status_code == 409 and steel(api)["available"] == 150


def test_consume_then_release_cannot_double_count(tmp_path):
    api = TestClient(load_service("inventory", tmp_path).app)
    api.post("/reservations", json={"order_id": "A", "items": {"steel": 50}})
    api.post("/reservations/A/consume")
    assert api.post("/reservations/A/release").json()["status"] == "CONSUMED"
    assert steel(api)["on_hand"] == 150 and steel(api)["reserved"] == 0
