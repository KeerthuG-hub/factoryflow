from fastapi.testclient import TestClient

from common.testing import load_service


def test_forced_results_and_no_reroll(tmp_path):
    api = TestClient(load_service("quality", tmp_path).app)
    body = {"order_id": "A", "stage": "Cutting", "attempt": 0, "units": 10, "force": "fail"}
    first = api.post("/inspections", json=body).json()
    assert first["result"] == "FAIL" and first["defective"] == 5
    again = api.post("/inspections", json=body | {"force": "pass"}).json()
    assert again["result"] == "FAIL"
    assert api.get("/stats").json()["first_pass_yield"] == 50.0
