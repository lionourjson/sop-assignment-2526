import pytest
from fastapi.testclient import TestClient

from sop_assignment import (AssignmentContext, Employee, Step, Todo, app,
                            dispatch_ready, resolve_assignee)


def context():
    people = {name: Employee(name, role) for name, role in
              [("fixed", "other"), ("owner", "reviewer"), ("a", "reviewer"),
               ("b", "reviewer"), ("boss", "manager")]}
    return AssignmentContext(people, {"reviewer": ["a", "b"]}, "boss", "owner")


def test_four_resolution_paths():
    ctx = context()
    assert resolve_assignee(Step("1", "reviewer", "fixed"), ctx) == ("fixed", False)
    assert resolve_assignee(Step("2", "reviewer"), ctx) == ("owner", False)
    ctx.owner_id = None
    assert resolve_assignee(Step("3", "reviewer"), ctx)[0] in {"a", "b"}
    ctx.site_roles["reviewer"] = []
    assert resolve_assignee(Step("4", "reviewer"), ctx) == ("boss", True)


def test_inactive_and_on_leave_are_excluded():
    ctx = context()
    ctx.owner_id = "owner"
    ctx.employees["fixed"].active = False
    assert resolve_assignee(Step("x", "reviewer", "fixed"), ctx)[0] == "owner"
    ctx.owner_id = None
    ctx.employees["a"].on_leave = True
    ctx.employees["b"].active = False
    assert resolve_assignee(Step("y", "reviewer"), ctx) == ("boss", True)


def test_dependency_gates_third_step_and_independent_steps_run_together():
    ctx = context()
    steps = [Step("1", "reviewer"), Step("2", "reviewer"), Step("3", "reviewer", depends_on=("1", "2"))]
    assert {t.step_id for t in dispatch_ready(steps, ctx, {})} == {"1", "2"}
    assert dispatch_ready(steps, ctx, {}) == []
    ctx.todos[0].status = "completed"
    ctx.todos[1].status = "skipped"
    assert [t.step_id for t in dispatch_ready(steps, ctx, {})] == ["3"]


def test_false_condition_creates_skipped_with_reason():
    ctx = context()
    todo = dispatch_ready([Step("conditional", "reviewer", condition=lambda _: False)], ctx, {})[0]
    assert (todo.status, todo.reason, todo.assignee_id) == ("skipped", "不满足条件", None)
    assert ctx.notifications == []


def test_ten_assignments_balanced_within_one():
    ctx = context()
    ctx.owner_id = None
    for n in range(10):
        todo = dispatch_ready([Step(str(n), "reviewer")], ctx, {})[0]
        # Simulate ongoing pending work, which is the load used by the resolver.
    counts = [sum(t.assignee_id == person for t in ctx.todos) for person in ("a", "b")]
    assert max(counts) - min(counts) <= 1


def test_fastapi_dispatch_route():
    client = TestClient(app)
    response = client.post("/sop/dispatch", json={"steps": [{"id": "api", "exec_role": "reviewer"}]})
    assert response.status_code == 200
    assert response.json()["todos"][0]["status"] == "pending"
