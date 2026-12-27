from fastapi.testclient import TestClient

from common.testing import load_service


def test_allocation_breakdown_and_repair(tmp_path):
    api = TestClient(load_service("machine", tmp_path).app)

    def take(oid):
        return api.post("/allocate", json={"order_id": oid, "type": "PRESS"})

    assert take("A").json() == {"machine_id": "PRS-1"}
    assert take("A").status_code == 200  # same order, same machine
    assert take("B").status_code == 409  # only one press
    api.post("/machines/PRS-1/fail")
    assert api.get("/allocations/A").json()["machine_id"] is None
    assert take("B").status_code == 409
    api.post("/machines/PRS-1/repair")
    assert take("B").status_code == 200


def test_internal_key_blocks_direct_access(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERNAL_KEY", "s3cret")
    api = TestClient(load_service("machine", tmp_path).app)
    assert api.get("/health").status_code == 200
    assert api.get("/machines").status_code == 403
    assert api.get("/machines", headers={"X-Internal-Key": "s3cret"}).status_code == 200
