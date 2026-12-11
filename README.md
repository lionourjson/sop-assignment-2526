# SOP assignment

Python 3.11+ FastAPI implementation of SOP assignee resolution, dependency-ready dispatch, and a notification stub. Test identities and data are fictional and held in memory.

## Resolution order

1. Use a configured fixed assignee when the employee is active and not on leave.
2. Otherwise use the business object's owner when their role matches `exec_role` and they are eligible.
3. Otherwise select an eligible member at the site with the fewest pending todos. Ties rotate in site-role order.
4. If no eligible role member exists, assign the eligible site supervisor and mark `unassigned_fallback`.

Inactive employees and employees on leave are excluded at every selection step. Steps whose dependencies are all completed or skipped are emitted; independent ready steps are emitted together. A failed condition creates a skipped todo with reason `不满足条件`. Notifications are represented by an in-memory stub call after pending assignment.

## Interfaces and integration points

`POST /sop/dispatch` is a FastAPI route using an in-memory demo context. Replace that context with S2-IAM employee/site-role data and S2-CRM object-owner data through repositories; replace `ctx.notifications.append` with the notification interface. No third-party data-export SDK is used.

## Run and test

```sh
python -m pip install -e '.[test]'
uvicorn sop_assignment:app --reload
pytest -q
```
