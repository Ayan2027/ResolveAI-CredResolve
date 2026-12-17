# API documentation

Base URL `http://localhost:8000`. Interactive OpenAPI docs: **`/docs`** (Swagger) and `/openapi.json`, both
generated from the code (44 operations). All endpoints except login, demo-users and health need
`Authorization: Bearer <token>`. Errors are returned as `{"detail": "..."}` with 401 (auth), 403 (role),
404, 409 (state conflict, e.g. already decided) or 422 (validation).

## Auth
| Method | Path | Notes |
|---|---|---|
| POST | `/api/auth/login` | `{email, password}` → `{token, user, permissions}` |
| GET | `/api/auth/me` | current user + permissions |
| GET | `/api/auth/demo-users` | demo accounts for the login page |

## Requests (conversation, classification, ownership)
| Method | Path | Notes |
|---|---|---|
| GET | `/api/requests?status=&category=&mine=&q=` | list |
| POST | `/api/requests` | `{description, title?}` → full detail; runs classification and the first agent turn |
| GET | `/api/requests/{id}` | detail: messages, classification history, investigations, approvals, PRDs, tasks, decision history, gathered context |
| POST | `/api/requests/{id}/messages` | `{content}` → agent processes the answer (may investigate / draft PRD) |
| POST | `/api/requests/{id}/status` | `{status, note}`; business users may only close, reopen or set waiting-for-information |
| POST | `/api/requests/{id}/assign` | `{owner_id}` (Engineer/Admin) |
| POST | `/api/requests/{id}/blockers` | `{blocker, remove?}` |
| POST | `/api/requests/{id}/reclassify` | `{category, reason}`: human correction, stored as learning feedback |
| POST | `/api/requests/{id}/confirm-resolution` | `{fixed, comment}`: requester validates; `fixed=false` reopens |
| POST | `/api/requests/{id}/investigate` | re-run investigation (Engineer/Admin) |

## Investigations, approvals, PRs, tasks
| Method | Path | Notes |
|---|---|---|
| GET | `/api/investigations` / `/api/investigations/{id}` | findings, hypotheses, steps, attempts, tool calls, PR, escalation report |
| GET | `/api/approvals?status=pending\|approved\|rejected\|all` | includes `can_decide` for the caller |
| POST | `/api/approvals/{id}/decide` | `{decision: approve\|reject, comment}`. Role-checked. Approving `sandbox_patch` runs the fix loop; `pull_request` marks it ready to merge; `prd` approves and generates tasks (blocked while conflicts are open). |
| GET | `/api/pull-requests` | review records |
| GET | `/api/tasks?status=` · PATCH `/api/tasks/{id}` | `{status?, assignee_id?, priority?}` (Engineer/Admin). All tasks done ⇒ request resolved, requester asked to validate. |
| GET | `/api/tool-calls/{id}` | raw arguments/result of one tool call |

## PRDs and requirements
| Method | Path | Notes |
|---|---|---|
| GET | `/api/prds` · `/api/prds/{id}` | sections, versions, requirements, conflicts, tasks, approvals |
| PUT | `/api/prds/{id}` | `{sections: {name: value}, note}` → new version; editing an approved PRD re-opens review |
| POST | `/api/prds/{id}/submit` | request stakeholder approval |
| POST | `/api/prds/{id}/requirements` | `{statement, stakeholder_name, stakeholder_role}` → conflict check |
| POST | `/api/conflicts/{id}/resolve` | `{decision: keep_existing\|accept_new\|merge, note, merged_statement?}` (Admin or PRD owner) |

## Knowledge, audit, platform
| Method | Path | Notes |
|---|---|---|
| GET | `/api/knowledge?q=&kind=` | semantic search (with `score`, `trust`, `flags`) or list |
| POST | `/api/knowledge` | add item; `supersedes_id` marks the old one outdated |
| PATCH | `/api/knowledge/{id}` | `{status}`; only Admins can make a business rule current |
| GET | `/api/audit?request_id=&category=&limit=` | Engineer/Admin |
| GET | `/api/dashboard/metrics` | totals, by status/category, avg resolution, tool and LLM usage |
| GET | `/api/notifications` · POST `/api/notifications/read` | in-app follow-ups |
| GET/PUT | `/api/admin/settings` | runtime policy (PUT: Admin) |
| GET | `/api/admin/users` · PATCH `/api/admin/users/{id}` | roles/active (PATCH: Admin) |
| POST | `/api/admin/reset-workspaces` | delete sandbox workspaces (Admin) |
| GET | `/api/admin/usage` | LLM token/cost log |
| GET | `/api/admin/evaluations/latest` · POST `/api/admin/evaluations/run` | evaluation results / run (Admin) |
| GET | `/api/sandbox/overview?date_from=&date_to=&region=` | what the unpatched sample dashboard shows |
| GET | `/api/health` | liveness + active AI provider |

## Example: Scenario 1 with curl

```bash
T=$(curl -s localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"ops@resolveai.dev","password":"demo1234"}' | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')
curl -s localhost:8000/api/requests -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"description":"The collection dashboard is showing incorrect numbers."}'
curl -s localhost:8000/api/requests/3/messages -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"content":"1 Dec to 7 Dec, all regions. It shows ₹4,55,700 but finance reconciliation says ₹4,25,000."}'
```

## Sandbox API (the app under investigation, called only through the `call_api` tool)
`GET /health`, `/api/dashboard/summary?from=&to=&region=`, `/api/leaderboard?from=&to=`,
`/api/dialer/can-call?at=ISO`, `/api/accounts/{id}`, `/openapi.json`.
