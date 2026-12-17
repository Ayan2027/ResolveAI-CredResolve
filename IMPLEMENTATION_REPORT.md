# Final implementation report

## 1. Implemented and verified (by automated tests and/or a browser run)
- Natural-language request intake; requirement gathering with slot memory, no repeated questions, contradiction
  detection (earlier value kept until confirmed), assumption challenges, sufficiency detection.
- Classification into Bug / New Feature / Enhancement / Configuration-Operational / Duplicate, with confidence,
  explanation, evidence, alternatives and stored history; revised by investigation evidence; human corrections
  learned as a prior.
- Duplicate detection against resolved issues and open requests, confirmed with the requester.
- Sandbox app (Collectly): source, FastAPI endpoints, seeded SQLite, generated logs, calling-policy config, pytest suite,
  three seeded defects.
- Investigation tools: knowledge search, endpoint discovery, API calls, read-only SQL, log search, code search, file read,
  test runs, patch apply/revert. Every call is logged with latency.
- Hypothesis ranking, approval-gated patching in isolated workspaces, real test runs, regression detection,
  failure analysis, revert, re-hypothesis, escalation with report and an unapplied candidate patch.
- PR-style review records (diff, evidence, test summary, safety note) with Engineer/Admin review.
- Restriction investigation (rules → config → logs → reproduction) with outdated-rule handling.
- PRD generation (15 sections), versioning, editing, approval-locked versions, stakeholder approval, task generation.
- Requirement conflict detection; agreed requirements are never overwritten; authorised resolution (keep/accept/merge).
- Workflow: 9 statuses, owners, pending actions, blockers, decision history, status updates, reopen-on-failure,
  requester validation, automatic resolution when all tasks are done, in-app notifications.
- Knowledge base with freshness flags, supersession, draft rules, semantic search.
- RBAC (Admin / Engineer / Business) with a permission matrix and audit of denied attempts.
- Audit log; LLM usage and cost metering; dashboard metrics.
- Frontend: 13 routes (login, dashboard, new request, workspace, conversation, investigation report, workflow board/table,
  approvals, PRD list, PRD viewer/editor, tasks, knowledge base, audit, admin/settings incl. sample dashboard and eval runner).
- Evaluation framework with dataset, held-out set, runner and saved results.

## 2. Partially implemented
- **LLM mode:** provider, structured output, tool loop and LLM hooks in gathering/classification/hypotheses/PRD are
  written and plumbing-tested with a fake client, but **not exercised against the live Anthropic API**.
- **PostgreSQL / Docker:** configuration written, DDL compiled for Postgres, not run.
- **Follow-ups:** in-app notifications only (no email/Slack).
- **Fixing arbitrary bugs:** only the defect classes in the fix-pattern library are fixed offline; others are escalated.

## 3. Not implemented
- Real Git integration (branches/PR on GitHub), deployment, production integrations (by design).
- Demo video (script provided).
- Background job queue, SSO, migrations.

## 4. Test execution results (this build)
| Suite | Command | Result |
|---|---|---|
| Backend pytest | `cd backend && python -m pytest -q` | **28 passed** (also passed in a fresh virtualenv) |
| Sandbox's own tests | `cd sandbox/collections_app && python -m pytest -q` | 9 passed, **2 failed by design** (seeded defects) |
| Frontend Vitest | `cd frontend && npm test` | **4 passed** |
| Frontend type-check + build | `npm run build` | passes (also from `npm ci` in a clean copy) |
| Evaluation | `cd backend && python -m evals.run_evals` | see EVALUATION.md: 13 metrics, e.g. held-out classification 8/8, held-out conflicts 3/4, duplicates 8/10 |
| Browser run (Playwright + Chrome) | scenarios 1, 2 and 4 through the UI | completed without page errors |

## 5. Known limitations
See KNOWN_LIMITATIONS.md.

## 6. Commands
```bash
cd backend && pip install -r requirements.txt && uvicorn app.main:app --port 8000
cd frontend && npm ci && npm run dev      # http://localhost:5173, demo password demo1234
cd backend && python -m pytest -q && python -m evals.run_evals
```

## 7. Deliverable
`ResolveAI_CredResolve_Assignment.zip`: repository snapshot including `.git` history; excludes `node_modules`,
virtualenvs, caches, databases, sandbox workspaces, `.env` and build output.
