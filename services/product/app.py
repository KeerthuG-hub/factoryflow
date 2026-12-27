"""Product specifications: bill of materials and the ordered production stages (routing)."""
import json

from fastapi import HTTPException
from pydantic import BaseModel, Field

from common.base import Database, create_app

app = create_app("product")
db = Database("product", "CREATE TABLE IF NOT EXISTS products(id TEXT PRIMARY KEY, spec TEXT NOT NULL);")


class Stage(BaseModel):
    name: str
    machine_type: str
    minutes: int = Field(gt=0, description="Minutes per unit")


class Product(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str
    bom: dict[str, float] = Field(min_length=1, description="material id -> quantity per unit")
    stages: list[Stage] = Field(min_length=1)


def stages(*rows):
    return [{"name": n, "machine_type": t, "minutes": m} for n, t, m in rows]


SEED = [
    {"id": "gear", "name": "Steel Gear", "bom": {"steel": 2},
     "stages": stages(("Cutting", "CUTTER", 4), ("Machining", "CNC", 9), ("Finishing", "PAINT", 3))},
    {"id": "bracket", "name": "Aluminium Bracket", "bom": {"aluminium": 1.5},
     "stages": stages(("Cutting", "CUTTER", 2), ("Pressing", "PRESS", 3), ("Painting", "PAINT", 2))},
    {"id": "motor", "name": "Electric Motor", "bom": {"steel": 3, "copper": 1.2, "bearing": 2},
     "stages": stages(("Cutting", "CUTTER", 5), ("Machining", "CNC", 12),
                      ("Assembly", "ASSEMBLY", 15), ("Painting", "PAINT", 4))},
]

with db.tx() as c:
    for p in SEED:
        c.execute("INSERT OR IGNORE INTO products VALUES (?, ?)", (p["id"], json.dumps(p)))


@app.get("/products")
def list_products():
    with db.tx() as c:
        return [json.loads(r["spec"]) for r in c.execute("SELECT spec FROM products ORDER BY id")]


@app.get("/products/{product_id}")
def get_product(product_id: str):
    with db.tx() as c:
        row = c.execute("SELECT spec FROM products WHERE id=?", (product_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown product")
    return json.loads(row["spec"])


@app.post("/products", status_code=201)
def add_product(product: Product):
    if any(q <= 0 for q in product.bom.values()):
        raise HTTPException(422, "Material quantities must be positive")
    with db.tx() as c:
        if c.execute("SELECT 1 FROM products WHERE id=?", (product.id,)).fetchone():
            raise HTTPException(409, "Product already exists")
        c.execute("INSERT INTO products VALUES (?, ?)", (product.id, product.model_dump_json()))
    return product
