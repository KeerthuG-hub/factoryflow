"""Workflow tests: the orchestrator wired to the real services, in-process."""
import pytest
from fastapi.testclient import TestClient

from common.testing import load_service


@pytest.fixture
def factory(tmp_path):
    names = ("product", "inventory", "machine", "quality", "scheduling")
    peers = {n: TestClient(load_service(n, tmp_path).app) for n in names}
    production = load_service("production", tmp_path)

    def fake_call(service, method, path, body=None):
        if service not in peers:
            raise production.Unavailable(f"{service} down")
        r = peers[service].request(method, path, json=body)
        return r.status_code, r.json()

    production.call = fake_call
    return TestClient(production.app), peers


def new(api, **kw):
    return api.post("/orders", json={"product_id": "bracket", "quantity": 10} | kw).json()


def run(api, order_id, force="pass"):
    for _ in range(40):
        order = api.post(f"/orders/{order_id}/advance?force={force}").json()
        if order["status"] not in ("READY", "IN_PROGRESS"):
            return order
    raise AssertionError("order never finished")


def material(peers, mid):
    return next(m for m in peers["inventory"].get("/materials").json() if m["id"] == mid)


def test_happy_path(factory):
    api, peers = factory
    done = run(api, new(api)["id"])
    assert done["status"] == "COMPLETED" and done["good_units"] == 10
    assert material(peers, "aluminium")["on_hand"] == 105
    assert all(m["status"] == "IDLE" for m in peers["machine"].get("/machines").json())


def test_failed_inspection_triggers_rework_of_defective_units_only(factory):
    api, _ = factory
    oid = new(api)["id"]
    for _ in range(2):
        api.post(f"/orders/{oid}/advance")
    order = api.post(f"/orders/{oid}/advance?force=fail").json()
    assert (order["attempt"], order["pending_units"], order["stage_index"]) == (1, 5, 0)
    assert run(api, oid)["good_units"] == 10


def test_rework_limit_scraps_units(factory):
    api, _ = factory
    order = run(api, new(api, quantity=1)["id"], force="fail")
    assert order["status"] == "SCRAPPED" and order["scrapped_units"] == 1


def test_waits_for_material_then_resumes(factory):
    api, peers = factory
    order = new(api, product_id="motor", quantity=40)  # needs 48 kg copper, 40 in stock
    assert order["status"] == "WAITING_MATERIAL" and "copper" in order["note"]
    for mid in ("copper", "bearing"):
        peers["inventory"].post(f"/materials/{mid}/restock", json={"quantity": 100})
    assert api.post(f"/orders/{order['id']}/advance").json()["status"] == "READY"


def test_breakdown_reallocates(factory):
    api, peers = factory
    oid = new(api)["id"]
    machine = api.post(f"/orders/{oid}/advance").json()["machine_id"]
    peers["machine"].post(f"/machines/{machine}/fail")
    assert api.post(f"/orders/{oid}/advance").json()["stage_state"] == "PENDING"
    assert api.post(f"/orders/{oid}/advance").json()["machine_id"] != machine


def test_dependency_outage_leaves_order_unchanged(factory):
    api, peers = factory
    oid = new(api)["id"]
    machine = peers.pop("machine")
    assert api.post(f"/orders/{oid}/advance").status_code == 503
    assert api.get("/orders").json()[0]["status"] == "READY"
    peers["machine"] = machine
    assert api.post(f"/orders/{oid}/advance").status_code == 200


def test_cancel_releases_material(factory):
    api, peers = factory
    oid = new(api)["id"]
    api.post(f"/orders/{oid}/cancel")
    assert material(peers, "aluminium")["available"] == 120


def test_reserves_again_if_inventory_lost_its_data(factory, tmp_path):
    api, peers = factory
    oid = new(api)["id"]
    (tmp_path / "fresh").mkdir()
    peers["inventory"] = TestClient(load_service("inventory", tmp_path / "fresh").app)
    assert run(api, oid)["status"] == "COMPLETED"
    assert material(peers, "aluminium")["on_hand"] == 105
