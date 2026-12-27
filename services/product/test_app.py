from fastapi.testclient import TestClient

from common.testing import load_service


def test_catalogue_and_validation(tmp_path):
    api = TestClient(load_service("product", tmp_path).app)
    assert {p["id"] for p in api.get("/products").json()} >= {"gear", "bracket", "motor"}
    assert api.get("/products/nope").status_code == 404
    bad = {"id": "x", "name": "X", "bom": {"steel": -1},
           "stages": [{"name": "Cut", "machine_type": "CUTTER", "minutes": 1}]}
    assert api.post("/products", json=bad).status_code == 422
