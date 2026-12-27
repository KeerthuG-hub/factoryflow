from fastapi.testclient import TestClient

from common.testing import load_service

STAGE = {"name": "Press", "machine_type": "PRESS", "minutes": 10}


def job(order_id, priority, seq):
    return {"order_id": order_id, "priority": priority, "due_in_hours": 1, "quantity": 5,
            "seq": seq, "remaining": [STAGE]}


def test_priority_queueing_and_down_machines(tmp_path):
    api = TestClient(load_service("scheduling", tmp_path).app)
    press = {"id": "PRS-1", "type": "PRESS", "status": "IDLE"}
    plan = api.post("/schedule", json={"jobs": [job("low", "LOW", 0), job("high", "HIGH", 1)],
                                       "machines": [press]}).json()
    assert [p["order_id"] for p in plan] == ["high", "low"]
    assert plan[1]["slots"][0]["start"] == 50 and plan[1]["late"]
    down = api.post("/schedule", json={"jobs": [job("a", "LOW", 0)],
                                       "machines": [press | {"status": "DOWN"}]}).json()
    assert down[0]["blocked"]
