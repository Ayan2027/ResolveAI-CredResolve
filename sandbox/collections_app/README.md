# Collectly sandbox

A small collections backend that ResolveAI investigates. It contains source code, an HTTP API,
an SQLite database, application logs, a calling-policy config and a pytest suite.

* `python data/seed.py` – rebuild `data/sandbox.db` and `logs/app.log` (deterministic).
* `python sandbox_cli.py api "/api/dashboard/summary?from=2026-12-01&to=2026-12-07"` – call the API.
* `python -m pytest` – run the test suite.

ResolveAI never edits this folder. Every investigation works on its own copy under
`backend/var/workspaces/<investigation>/`. The list of deliberately seeded defects is kept outside
this folder (`docs/SANDBOX_BUGS.md`) so the agent's code-search tool cannot read it.
