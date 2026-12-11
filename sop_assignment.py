"""SOP step assignment rules and a small FastAPI adapter with mock dependencies."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


@dataclass
class Employee:
    id: str
    role: str
    active: bool = True
    on_leave: bool = False

    @property
    def eligible(self) -> bool:
        return self.active and not self.on_leave


@dataclass
class Step:
    id: str
    exec_role: str
    fixed_assignee_id: str | None = None
    depends_on: tuple[str, ...] = ()
    condition: Callable[[dict], bool] | None = None


@dataclass
class Todo:
    step_id: str
    assignee_id: str | None
    status: str = "pending"
    reason: str | None = None


@dataclass
class AssignmentContext:
    employees: dict[str, Employee]
    site_roles: dict[str, list[str]]
    supervisor_id: str
    owner_id: str | None = None
    todos: list[Todo] = field(default_factory=list)
    notifications: list[str] = field(default_factory=list)
    rotation_cursor: dict[str, int] = field(default_factory=dict)


def resolve_assignee(step: Step, ctx: AssignmentContext) -> tuple[str, bool]:
    fixed = ctx.employees.get(step.fixed_assignee_id or "")
    if fixed and fixed.eligible:
        return fixed.id, False
    owner = ctx.employees.get(ctx.owner_id or "")
    if owner and owner.eligible and owner.role == step.exec_role:
        return owner.id, False
    eligible = [ctx.employees[eid] for eid in ctx.site_roles.get(step.exec_role, [])
                if eid in ctx.employees and ctx.employees[eid].eligible]
    if eligible:
        counts = {e.id: sum(t.assignee_id == e.id and t.status == "pending" for t in ctx.todos)
                  for e in eligible}
        min_count = min(counts.values())
        tied = [e for e in eligible if counts[e.id] == min_count]
        key = step.exec_role
        cursor = ctx.rotation_cursor.get(key, 0)
        selected = tied[cursor % len(tied)]
        ctx.rotation_cursor[key] = cursor + 1
        return selected.id, False
    supervisor = ctx.employees.get(ctx.supervisor_id)
    if not supervisor or not supervisor.eligible:
        raise ValueError("eligible site supervisor is required for fallback")
    return supervisor.id, True


def dispatch_ready(steps: list[Step], ctx: AssignmentContext, facts: dict) -> list[Todo]:
    """Dispatch one dependency wave; callers invoke again after completing the wave."""
    by_id = {step.id: step for step in steps}
    if len(by_id) != len(steps):
        raise ValueError("step ids must be unique")
    emitted: list[Todo] = []
    for step in steps:
        if any(t.step_id == step.id for t in ctx.todos):
            continue
        if any(dep not in by_id for dep in step.depends_on):
            raise ValueError(f"unknown dependency for step {step.id}")
        prior = {t.step_id: t for t in ctx.todos}
        if any(dep not in prior or prior[dep].status not in ("completed", "skipped")
               for dep in step.depends_on):
            continue
        if step.condition is not None and not step.condition(facts):
            todo = Todo(step.id, None, "skipped", "不满足条件")
        else:
            assignee, fallback = resolve_assignee(step, ctx)
            todo = Todo(step.id, assignee, "pending", "unassigned_fallback" if fallback else None)
            ctx.notifications.append(assignee)  # notification interface stub
        ctx.todos.append(todo)
        emitted.append(todo)
    return emitted


class DispatchRequest(BaseModel):
    steps: list[dict]
    facts: dict = {}


app = FastAPI(title="SOP assignment")
_demo = AssignmentContext(
    employees={"manager": Employee("manager", "manager"), "worker": Employee("worker", "reviewer")},
    site_roles={"reviewer": ["worker"]}, supervisor_id="manager",
)


@app.post("/sop/dispatch")
def dispatch_endpoint(request: DispatchRequest):
    """Mock-backed endpoint; production IAM/CRM repositories plug into AssignmentContext."""
    try:
        steps = [Step(id=s["id"], exec_role=s["exec_role"],
                      fixed_assignee_id=s.get("fixed_assignee_id"),
                      depends_on=tuple(s.get("depends_on", []))) for s in request.steps]
        result = dispatch_ready(steps, _demo, request.facts)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"todos": [t.__dict__ for t in result]}
