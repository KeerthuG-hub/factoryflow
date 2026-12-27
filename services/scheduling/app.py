"""Stateless scheduler: sequences open orders and projects a timeline on working machines."""
from pydantic import BaseModel

from common.base import create_app

app = create_app("scheduling")
RANK = {"HIGH": 0, "NORMAL": 1, "LOW": 2}


class Stage(BaseModel):
    name: str
    machine_type: str
    minutes: int


class Job(BaseModel):
    order_id: str
    priority: str
    due_in_hours: int
    quantity: int
    seq: int
    remaining: list[Stage]


class Machine(BaseModel):
    id: str
    type: str
    status: str


class Request(BaseModel):
    jobs: list[Job]
    machines: list[Machine]


@app.post("/schedule")
def schedule(req: Request):
    """Priority, then earliest due date, then first come. Each stage takes the earliest free machine."""
    free_at = {m.id: 0 for m in req.machines if m.status != "DOWN"}
    kind = {m.id: m.type for m in req.machines}
    plan = []
    for job in sorted(req.jobs, key=lambda j: (RANK.get(j.priority, 1), j.due_in_hours, j.seq)):
        ready, slots, blocked = 0, [], None
        for stage in job.remaining:
            options = [m for m in free_at if kind[m] == stage.machine_type]
            if not options:
                blocked = f"All {stage.machine_type} machines are down"
                break
            machine = min(options, key=lambda m: (max(free_at[m], ready), m))
            start = max(free_at[machine], ready)
            ready = start + stage.minutes * job.quantity
            free_at[machine] = ready
            slots.append({"stage": stage.name, "machine_id": machine, "start": start, "end": ready})
        plan.append({"order_id": job.order_id, "slots": slots, "blocked": blocked,
                     "finish": None if blocked else ready,
                     "late": bool(blocked) or ready > job.due_in_hours * 60})
    return plan
