"""Machine availability: allocation, release, and simulated breakdown / repair."""
from fastapi import HTTPException
from pydantic import BaseModel

from common.base import Database, create_app

app = create_app("machine")
db = Database("machine", """
CREATE TABLE IF NOT EXISTS machines(
  id TEXT PRIMARY KEY, type TEXT, status TEXT DEFAULT 'IDLE', order_id TEXT);
""")

with db.tx() as c:
    c.executemany("INSERT OR IGNORE INTO machines(id,type) VALUES (?,?)", [
        ("CUT-1", "CUTTER"), ("CUT-2", "CUTTER"), ("CNC-1", "CNC"), ("CNC-2", "CNC"),
        ("PRS-1", "PRESS"), ("ASM-1", "ASSEMBLY"), ("ASM-2", "ASSEMBLY"), ("PNT-1", "PAINT")])


class Allocation(BaseModel):
    order_id: str
    type: str


@app.get("/machines")
def machines():
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM machines ORDER BY id")]


@app.post("/allocate")
def allocate(body: Allocation):
    with db.tx() as c:
        held = c.execute("SELECT id FROM machines WHERE order_id=? AND type=?",
                         (body.order_id, body.type)).fetchone()
        if held:
            return {"machine_id": held["id"]}
        free = c.execute("SELECT id FROM machines WHERE type=? AND status='IDLE' ORDER BY id",
                         (body.type,)).fetchone()
        if not free:
            raise HTTPException(409, f"No {body.type} machine is free")
        c.execute("UPDATE machines SET status='BUSY', order_id=? WHERE id=?", (body.order_id, free["id"]))
    return {"machine_id": free["id"]}


@app.get("/allocations/{order_id}")
def allocation(order_id: str):
    with db.tx() as c:
        row = c.execute("SELECT id FROM machines WHERE order_id=?", (order_id,)).fetchone()
    return {"machine_id": row["id"] if row else None}


@app.post("/release/{order_id}")
def release(order_id: str):
    with db.tx() as c:
        c.execute("UPDATE machines SET status='IDLE', order_id=NULL WHERE order_id=?", (order_id,))
    return {"ok": True}


def _set(machine_id: str, status: str, only_from: tuple):
    with db.tx() as c:
        row = c.execute("SELECT status FROM machines WHERE id=?", (machine_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown machine")
        if row["status"] in only_from:
            c.execute("UPDATE machines SET status=?, order_id=NULL WHERE id=?", (status, machine_id))
            return {"status": status}
    return {"status": row["status"]}


@app.post("/machines/{machine_id}/fail")
def fail(machine_id: str):
    return _set(machine_id, "DOWN", ("IDLE", "BUSY"))


@app.post("/machines/{machine_id}/repair")
def repair(machine_id: str):
    return _set(machine_id, "IDLE", ("DOWN",))
