# Known limitations and unresolved problems

## Simulated or not executed
- **No live LLM run.** The Anthropic provider (structured output, tool loop, retries, cost metering) is implemented
  and unit-tested with a fake client, but it was never called against the real API (no key was available).
  All demo behaviour and evaluation numbers come from the deterministic offline policy.
- **Pull requests are internal review records.** Nothing is pushed to GitHub/GitLab, merged or deployed. "Approve PR"
  means "ready to merge by a human".
- **Notifications are in-app only.** There is no email or Slack integration; "follow-ups" are notifications plus status
  and pending-action updates.
- **Docker / docker-compose and PostgreSQL were not run** (no Docker daemon in the build environment). The Postgres
  DDL compiles and the psycopg driver loads; everything was executed on SQLite.
- **The demo video has not been recorded.** `DEMO_SCRIPT.md` is the script.

## Offline policy limits (mock mode)
- **Language understanding is rule-based.** Regex extractors handle dates, Indian amounts (₹4,55,700, 4.2 lakh),
  regions, times and counts. Unusual phrasings fall back to "freeform answer to the last question" or to asking again
  (at most twice, then the slot is marked unknown).
- **Patch generation covers a few defect classes** (missing status filter, unbounded ratio, attribution column). Other
  bugs are investigated (evidence is still collected) but escalated, not fixed.
- **Component routing is fixed.** Only `dashboard`, `leaderboard` and `dialer` have sandbox integrations; WhatsApp,
  CRM, reports etc. are escalated as "no authorised tooling".
- **Embeddings are lexical** (hashing trick plus a small synonym table): see the duplicate miss and false positive in
  EVALUATION.md.
- **PRD content is assembled** from the requester's facts plus a small library of solution themes (after-call work,
  context lookup, dialling efficiency, guidance). For a domain outside these, the alternatives are generic.
- **Conflict detection** handles polarity, frequency words, formats and clock times. It does not understand numeric
  ranges ("up to 10k rows" vs "50k rows") or "every hour" vs "real-time".

## Engineering limits
- Investigations run synchronously inside the HTTP request (a few seconds). Concurrent heavy use needs a job queue.
- Target tests are found by file-naming convention (`tests/test_<module>.py`).
- Auth is demo-grade: HMAC tokens with no revocation and a public demo-user list. There is no SSO and no rate limiting.
  `SECRET_KEY` must be changed outside a demo.
- All authenticated users can read every request (a transparent internal workspace); write actions are role-checked.
- No database migrations tool (tables are created on start). Alembic would be needed for schema evolution.
- The sandbox runs Python code from the workspace in a subprocess. It is isolated by directory and environment, not
  by a container or seccomp. That is acceptable for this trusted sample app, not for arbitrary code.
- The frontend polls notifications every 15 s; there are no websockets.

## Open product questions
- Who owns the duplicate-vs-recurring distinction? A resolved issue that happens again is offered as a duplicate and
  the requester decides.
- Escalation always goes to the first active engineer. Real routing would use on-call schedules and component owners.
