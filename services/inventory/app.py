"""Raw material stock with reserve -> consume / release semantics."""
import json

from fastapi import HTTPException
from pydantic import BaseModel, Field

from common.base import Database, create_app

app = create_app("inventory")
db = Database("inventory", """
CREATE TABLE IF NOT EXISTS materials(
  id TEXT PRIMARY KEY, name TEXT, unit TEXT, on_hand REAL, reserved REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS reservations(order_id TEXT PRIMARY KEY, items TEXT, status TEXT);
""")

with db.tx() as c:
    c.executemany("INSERT OR IGNORE INTO materials(id,name,unit,on_hand) VALUES (?,?,?,?)", [
        ("steel", "Steel rod", "kg", 200), ("aluminium", "Aluminium sheet", "kg", 120),
        ("copper", "Copper wire", "kg", 40), ("bearing", "Ball bearing", "pcs", 60)])


class Reservation(BaseModel):
    order_id: str
    items: dict[str, float]


class Restock(BaseModel):
    quantity: float = Field(gt=0, le=100000)


@app.get("/materials")
def materials():
    with db.tx() as c:
        return [dict(r) | {"available": round(r["on_hand"] - r["reserved"], 3)}
                for r in c.execute("SELECT * FROM materials ORDER BY id")]


@app.post("/materials/{material_id}/restock")
def restock(material_id: str, body: Restock):
    with db.tx() as c:
        cur = c.execute("UPDATE materials SET on_hand=on_hand+? WHERE id=?", (body.quantity, material_id))
        if not cur.rowcount:
            raise HTTPException(404, "Unknown material")
    return {"ok": True}


@app.post("/reservations")
def reserve(body: Reservation):
    """All-or-nothing and idempotent: retrying the same order never reserves twice."""
    with db.tx() as c:
        existing = c.execute("SELECT status FROM reservations WHERE order_id=?", (body.order_id,)).fetchone()
        if existing:
            return {"order_id": body.order_id, "status": existing["status"]}
        short = []
        for material, qty in body.items.items():
            row = c.execute("SELECT on_hand-reserved AS free FROM materials WHERE id=?", (material,)).fetchone()
            if not row or row["free"] + 1e-9 < qty:
                short.append(f"{material}: need {qty:g}, have {row['free'] if row else 0:g}")
        if short:
            raise HTTPException(409, "Short of " + "; ".join(short))
        for material, qty in body.items.items():
            c.execute("UPDATE materials SET reserved=reserved+? WHERE id=?", (qty, material))
        c.execute("INSERT INTO reservations VALUES (?,?,?)", (body.order_id, json.dumps(body.items), "RESERVED"))
    return {"order_id": body.order_id, "status": "RESERVED"}


def _close(order_id: str, new_status: str):
    with db.tx() as c:
        row = c.execute("SELECT * FROM reservations WHERE order_id=?", (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, "No reservation")
        if row["status"] == "RESERVED":  # repeat calls are harmless
            for material, qty in json.loads(row["items"]).items():
                used = qty if new_status == "CONSUMED" else 0
                c.execute("UPDATE materials SET reserved=reserved-?, on_hand=on_hand-? WHERE id=?",
                          (qty, used, material))
            c.execute("UPDATE reservations SET status=? WHERE order_id=?", (new_status, order_id))
            return {"status": new_status}
        return {"status": row["status"]}


@app.post("/reservations/{order_id}/consume")
def consume(order_id: str):
    return _close(order_id, "CONSUMED")


@app.post("/reservations/{order_id}/release")
def release(order_id: str):
    return _close(order_id, "RELEASED")
