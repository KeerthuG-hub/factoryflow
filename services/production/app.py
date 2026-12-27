"""Production orders. This service orchestrates the workflow (an orchestration-style saga).

Order:  WAITING_MATERIAL -> READY -> IN_PROGRESS -> COMPLETED | SCRAPPED   (or CANCELLED)
Stage:  PENDING (needs machine) -> RUNNING -> QC -> next stage, or back to PENDING for rework

Every call to another service is idempotent, so a step that fails half way is safe to retry.
"""
import json
import os
import threading
import uuid
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field

from common.base import Database, create_app

MAX_REWORK = int(os.getenv("MAX_REWORK", "2"))
OPEN = ("WAITING_MATERIAL", "READY", "IN_PROGRESS")

app = create_app("production")
db = Database("production", """
CREATE TABLE IF NOT EXISTS orders(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, data TEXT);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT DEFAULT CURRENT_TIMESTAMP,
  order_id TEXT, type TEXT, message TEXT);
""")
lock = threading.Lock()  # one workflow step at a time; run a single replica of this service


class Unavailable(Exception):
    pass


def call(service: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict | list]:
    base = os.getenv(f"{service.upper()}_URL", f"http://{service}:8000")
    key = os.getenv("INTERNAL_KEY")
    try:
        r = httpx.request(method, base + path, json=body, timeout=float(os.getenv("HTTP_TIMEOUT", "3")),
                          headers={"X-Internal-Key": key} if key else None)
        if r.status_code >= 500 or r.status_code == 429:
            raise Unavailable(f"{service} service error {r.status_code}")
        return r.status_code, r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise Unavailable(f"{service} service unreachable") from e


def ok(service: str, method: str, path: str, body: dict | None = None):
    status, data = call(service, method, path, body)
    if status >= 400:
        raise Unavailable(f"{service} rejected the request: {data}")
    return data


def log(order_id: str, kind: str, message: str):
    with db.tx() as c:
        c.execute("INSERT INTO events(order_id,type,message) VALUES (?,?,?)", (order_id, kind, message))


def save(order: dict):
    with db.tx() as c:
        c.execute("UPDATE orders SET data=? WHERE id=?", (json.dumps(order), order["id"]))


def load(order_id: str) -> dict:
    with db.tx() as c:
        row = c.execute("SELECT data FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown order")
    return json.loads(row["data"])


def all_orders() -> list[dict]:
    with db.tx() as c:
        return [json.loads(r["data"]) for r in c.execute("SELECT data FROM orders ORDER BY seq DESC")]


class NewOrder(BaseModel):
    product_id: str = Field(pattern=r"^[a-z0-9-]+$")
    quantity: int = Field(ge=1, le=500)
    priority: Literal["HIGH", "NORMAL", "LOW"] = "NORMAL"
    due_in_hours: int = Field(default=24, ge=1, le=720)


def reserve(order: dict) -> bool:
    items = {m: round(q * order["quantity"], 3) for m, q in order["bom"].items()}
    status, data = call("inventory", "POST", "/reservations", {"order_id": order["id"], "items": items})
    if status == 409:
        order.update(status="WAITING_MATERIAL", note=data["detail"])
        return False
    if status >= 400:
        raise Unavailable(f"inventory rejected the request: {data}")
    order.update(status="READY", note="")
    return True


def consume(order: dict) -> bool:
    path = f"/reservations/{order['id']}/consume"
    status, data = call("inventory", "POST", path)
    if status == 404:  # inventory restarted and forgot the reservation (no disk on free hosting)
        if not reserve(order):
            return False
        ok("inventory", "POST", path)
    elif status >= 400:
        raise Unavailable(f"inventory rejected the request: {data}")
    order["consumed"] = True
    return True


def step(order: dict, force: str | None = None):
    """Move one open order forward by exactly one transition."""
    oid = order["id"]
    if order["status"] == "WAITING_MATERIAL":
        if reserve(order):
            log(oid, "MATERIAL", "Material now available and reserved")
        return

    stage = order["stages"][order["stage_index"]]
    if order["stage_state"] == "PENDING":
        status, data = call("machine", "POST", "/allocate", {"order_id": oid, "type": stage["machine_type"]})
        if status == 409:
            order["note"] = data["detail"]
            return
        if status >= 400:
            raise Unavailable(f"machine rejected the request: {data}")
        if not order.get("consumed") and not consume(order):
            ok("machine", "POST", f"/release/{oid}")
            return
        order.update(status="IN_PROGRESS", stage_state="RUNNING", machine_id=data["machine_id"], note="")
        log(oid, "STARTED", f"{stage['name']} started on {data['machine_id']}")

    elif order["stage_state"] == "RUNNING":
        if ok("machine", "GET", f"/allocations/{oid}")["machine_id"] is None:
            log(oid, "BREAKDOWN", f"{order['machine_id']} failed during {stage['name']}; reallocating")
            order.update(stage_state="PENDING", machine_id=None, note="Machine breakdown")
            return
        ok("machine", "POST", f"/release/{oid}")
        order.update(stage_state="QC", machine_id=None)
        log(oid, "FINISHED", f"{stage['name']} finished, awaiting inspection")

    else:  # QC
        inspect(order, stage, force)


def inspect(order: dict, stage: dict, force: str | None):
    oid, attempt, units = order["id"], order["attempt"], order["pending_units"]
    result = ok("quality", "POST", "/inspections", {
        "order_id": oid, "stage": stage["name"], "attempt": attempt, "units": units, "force": force})
    bad = result["defective"]

    if result["result"] == "FAIL" and attempt < MAX_REWORK:
        order.update(stage_state="PENDING", attempt=attempt + 1, pending_units=bad)
        log(oid, "REWORK", f"{stage['name']} failed: rework {bad} of {units} (attempt {attempt + 1})")
        return

    order["good_units"] -= bad
    order["scrapped_units"] += bad
    log(oid, "INSPECTED", f"{stage['name']}: {units - bad} accepted, {bad} scrapped")

    if order["good_units"] == 0:
        order.update(status="SCRAPPED", stage_state="DONE")
        log(oid, "SCRAPPED", "No usable units left")
        return
    order["stage_index"] += 1
    order.update(attempt=0, pending_units=order["good_units"], stage_state="PENDING")
    if order["stage_index"] == len(order["stages"]):
        order.update(status="COMPLETED", stage_state="DONE")
        log(oid, "COMPLETED", f"{order['good_units']} of {order['quantity']} units completed")


def advance_one(order_id: str, force: str | None = None) -> dict:
    order = load(order_id)
    if order["status"] not in OPEN:
        raise HTTPException(409, f"Order is already {order['status']}")
    try:
        step(order, force)
    except Unavailable as e:
        raise HTTPException(503, f"{e}. The order is unchanged; try again.") from e
    save(order)
    return order


@app.get("/orders")
def orders():
    return all_orders()


@app.post("/orders", status_code=201)
def create_order(body: NewOrder):
    with lock:
        try:
            status, product = call("product", "GET", f"/products/{body.product_id}")
            if status != 200:
                raise HTTPException(422, "Unknown product")
            order = body.model_dump() | {
                "id": f"PO-{uuid.uuid4().hex[:6].upper()}", "product_name": product["name"],
                "bom": product["bom"], "stages": product["stages"], "stage_index": 0,
                "stage_state": "PENDING", "attempt": 0, "pending_units": body.quantity,
                "good_units": body.quantity, "scrapped_units": 0, "machine_id": None, "note": "",
            }
            reserve(order)
        except Unavailable as e:
            raise HTTPException(503, str(e)) from e
        with db.tx() as c:
            c.execute("INSERT INTO orders(id,data) VALUES (?,?)", (order["id"], json.dumps(order)))
        log(order["id"], "CREATED", f"{body.quantity} x {product['name']} ({body.priority}): {order['status']}")
        return order


@app.post("/orders/{order_id}/advance")
def advance(order_id: str, force: Literal["pass", "fail"] | None = None):
    with lock:
        return advance_one(order_id, force)


@app.post("/orders/{order_id}/cancel")
def cancel(order_id: str):
    with lock:
        order = load(order_id)
        if order["status"] not in OPEN:
            raise HTTPException(409, f"Order is already {order['status']}")
        try:  # compensating actions: give back whatever the order still holds
            ok("machine", "POST", f"/release/{order_id}")
            call("inventory", "POST", f"/reservations/{order_id}/release")  # 404 if none was made
        except Unavailable as e:
            raise HTTPException(503, str(e)) from e
        order.update(status="CANCELLED", machine_id=None, note="")
        save(order)
        log(order_id, "CANCELLED", "Order cancelled; resources released")
        return order


def build_schedule() -> list[dict]:
    jobs = [{"order_id": o["id"], "priority": o["priority"], "due_in_hours": o["due_in_hours"],
             "quantity": o["good_units"], "seq": i, "remaining": o["stages"][o["stage_index"]:]}
            for i, o in enumerate(reversed(all_orders())) if o["status"] in OPEN]
    return ok("scheduling", "POST", "/schedule", {"jobs": jobs, "machines": ok("machine", "GET", "/machines")})


@app.get("/schedule")
def get_schedule():
    try:
        return build_schedule()
    except Unavailable as e:
        raise HTTPException(503, str(e)) from e


@app.post("/tick")
def tick():
    """One simulation tick: advance every open order once, in scheduled order."""
    with lock:
        try:
            sequence = [p["order_id"] for p in build_schedule()]
        except Unavailable:  # degrade gracefully: oldest first if the scheduler is down
            sequence = [o["id"] for o in reversed(all_orders()) if o["status"] in OPEN]
        errors = {}
        for order_id in sequence:
            try:
                advance_one(order_id)
            except HTTPException as e:
                errors[order_id] = e.detail
        return {"advanced": len(sequence) - len(errors), "errors": errors}


@app.get("/events")
def events(limit: int = 40):
    with db.tx() as c:
        rows = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (min(max(limit, 1), 200),))
        return [dict(r) for r in rows]
