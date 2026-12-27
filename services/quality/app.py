"""Quality inspection. Defects are simulated; `force` makes demos and tests repeatable."""
import math
import os
import random
from typing import Literal

from pydantic import BaseModel, Field

from common.base import Database, create_app

DEFECT_RATE = float(os.getenv("DEFECT_RATE", "0.08"))  # chance that any one unit is defective
ACCEPT_LIMIT = float(os.getenv("ACCEPT_LIMIT", "0.05"))  # a lot passes at or below this defect rate

app = create_app("quality")
db = Database("quality", """
CREATE TABLE IF NOT EXISTS inspections(
  order_id TEXT, stage TEXT, attempt INTEGER, units INTEGER, defective INTEGER, result TEXT,
  at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(order_id, stage, attempt));
""")


class Inspection(BaseModel):
    order_id: str
    stage: str
    attempt: int = Field(ge=0)
    units: int = Field(gt=0)
    force: Literal["pass", "fail"] | None = None


@app.post("/inspections")
def inspect(body: Inspection):
    """Idempotent per (order, stage, attempt), so a retry cannot re-roll the result."""
    key = (body.order_id, body.stage, body.attempt)
    with db.tx() as c:
        row = c.execute("SELECT * FROM inspections WHERE order_id=? AND stage=? AND attempt=?", key).fetchone()
        if row:
            return dict(row)
        if body.force == "pass":
            defective = 0
        elif body.force == "fail":
            defective = math.ceil(body.units / 2)
        else:
            defective = sum(random.random() < DEFECT_RATE for _ in range(body.units))
        result = "PASS" if defective / body.units <= ACCEPT_LIMIT else "FAIL"
        c.execute("INSERT INTO inspections(order_id,stage,attempt,units,defective,result) VALUES (?,?,?,?,?,?)",
                  (*key, body.units, defective, result))
    return {"order_id": body.order_id, "stage": body.stage, "attempt": body.attempt,
            "units": body.units, "defective": defective, "result": result}


@app.get("/inspections")
def inspections(limit: int = 30):
    with db.tx() as c:
        rows = c.execute("SELECT * FROM inspections ORDER BY rowid DESC LIMIT ?", (min(max(limit, 1), 200),))
        return [dict(r) for r in rows]


@app.get("/stats")
def stats():
    with db.tx() as c:
        row = c.execute("SELECT SUM(units) u, SUM(defective) d FROM inspections WHERE attempt=0").fetchone()
    yield_pct = round(100 * (1 - row["d"] / row["u"]), 1) if row["u"] else None
    return {"first_pass_yield": yield_pct}
