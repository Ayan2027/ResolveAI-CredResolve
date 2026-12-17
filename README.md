# ResolveAI – Autonomous AI Product & Engineering Agent

CredResolve AI Engineer assignment (2026-27). Business and operations staff describe a problem in plain
language. ResolveAI then:

- works out what is missing and asks only for that;
- classifies the request, with a confidence, evidence and alternatives;
- investigates bugs with real tools against a sandbox application (logs, API, database, code);
- proposes a patch, applies it in an isolated workspace once an engineer authorises it, and runs the real
  test suite. A fix only counts as verified if the target tests pass with no regressions;
- writes a PRD for product requirements, gets stakeholder approval and generates engineering tasks;
- tracks status, owners, blockers, approvals and the full decision history until the requester confirms.

> **What is real and what is simulated.** The sandbox app, its API, database, logs and tests are real and
> really executed. Patches are really applied (inside a throwaway workspace only) and tests really run.
> "Pull requests" are review records inside ResolveAI. Nothing is pushed to Git, deployed or sent by
> email/Slack. Without an `ANTHROPIC_API_KEY` the agent runs a **deterministic offline policy**: rules and
> heuristics that reason over real tool results. Its output is never presented as LLM output.
> See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Quick start (local, no Docker)

Requirements: Python 3.11+ (tested on 3.13), Node 18+ (tested on 22).

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example ../.env                              # optional; defaults work
uvicorn app.main:app --port 8000                        # creates + seeds backend/var/resolveai.db

# 2. Frontend (second terminal)
cd frontend
npm ci
npm run dev                                             # http://localhost:5173 (proxies /api to :8000)
```

Open http://localhost:5173 and click a demo user (password for all: `demo1234`):

| User | Role | Use it for |
|---|---|---|
| Rohan Sharma (ops@resolveai.dev) | Business | Raise bugs (Scenarios 1, 3, 5) |
| Anita Rao (opshead@resolveai.dev) | Business | Product requirement + PRD approval (Scenario 2) |
| Farah Khan (compliance@resolveai.dev) | Business | Conflicting requirement (Scenario 4) |
| Neha Kapoor (engineer@resolveai.dev) | Engineer | Authorise sandbox patches, review PRs |
| Aarav Mehta (admin@resolveai.dev) | Admin | Resolve conflicts, approve rules, settings, run evals |

To start again from a clean state, stop the backend and delete `backend/var/`.

### Using Claude instead of the offline policy

```bash
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-5
```

The model then extracts facts, classifies, proposes extra hypotheses/patches and refines PRDs. The
harness still owns tool execution, approvals and the test verdict. The Anthropic integration is
unit-tested with a fake client but **was not run against the live API** during development (no key was
available).

## Docker (written, not executed here)

```bash
cp .env.example .env
docker compose up --build        # UI http://localhost:8080 · API http://localhost:8000/docs · PostgreSQL
```

No Docker daemon was available in the build environment, so the compose file has not been run. The
PostgreSQL schema was checked by compiling all 19 tables' DDL for the Postgres dialect with the psycopg driver.

## Tests and evaluation

```bash
cd backend && python -m pytest -q          # 28 tests: 5 scenarios end-to-end + safety/RBAC/knowledge/units
cd backend && python -m evals.run_evals    # writes evals/results/latest.json and REPORT.md
cd frontend && npm test                    # 4 component/flow tests
```

The evaluation can also be run from **Admin & settings → Run evaluation**. Results: [EVALUATION.md](EVALUATION.md).

## Repository layout

```
backend/
  app/agent/        orchestrator, gathering, classifier, investigator, pm (PRD), conflicts, nlu
  app/tools/        tool registry (logged, permission-checked) and fix-pattern library
  app/sandbox/      isolated workspace manager (copy, seed, path guards, pytest runner)
  app/knowledge/    local embeddings + retrieval with outdated/draft/conflict flags
  app/llm/          provider abstraction: mock, Anthropic (structured output + tool loop)
  app/routers/      REST API
  tests/            pytest suite      evals/  dataset, held-out set, runner, results
sandbox/collections_app/   "Collectly": the app under investigation (API, DB seed, logs, tests, seeded bugs)
frontend/          React + TypeScript + Tailwind UI
docs/              requirement checklist, sandbox defect list (hidden from the agent)
```

## Documentation

[ARCHITECTURE.md](ARCHITECTURE.md) · [DECISION_LOG.md](DECISION_LOG.md) · [API_DOCUMENTATION.md](API_DOCUMENTATION.md) ·
[EVALUATION.md](EVALUATION.md) · [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) · [DEMO_SCRIPT.md](DEMO_SCRIPT.md) ·
[IMPLEMENTATION_REPORT.md](IMPLEMENTATION_REPORT.md)

The demonstration video has **not** been recorded; `DEMO_SCRIPT.md` is the recording script.

A note on the commit history: the project was built in one AI-assisted session (with Claude), committed
phase by phase as each phase was completed and tested. The history is genuine, but it is compressed in time.
