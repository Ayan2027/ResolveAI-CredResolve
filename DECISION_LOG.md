# Decision log

Format: decision · options considered · chosen · why · trade-off.

### D1. Who decides that a fix worked?
- **Options:** (a) let the agent/LLM judge from the test output; (b) the harness decides from structured results.
- **Chosen:** (b). JUnit XML is parsed; success = every target test that was failing now passes **and** no test that
  passed at baseline now fails.
- **Why:** the assignment insists the AI must never fabricate successful tests. With (b) it can't, by construction.
- **Trade-off:** "target tests" are found by naming convention (`test_<module>.py`), which is a heuristic.

### D2. Offline mode: fake LLM vs deterministic policy
- **Rejected:** a mock that returns canned LLM-like text per scenario. That would be hardcoding the demo.
- **Chosen:** a deterministic *policy*: slot extractors, cue-based classification, differential diagnosis
  over real data, a fix-pattern library and failure analysis of real assertion values. It runs on any input
  and is labelled as a policy, not a model.
- **Trade-off:** it only fixes defect classes it has patterns for, and its language understanding is shallow.
  The provider seam lets Claude take over the open-ended parts.

### D3. Patch generation without an LLM
- **Options:** template patches per scenario (rejected: hardcoded); AST rewriting (heavy); regex-level transforms
  per *class* of defect, parameterised by discovered evidence.
- **Chosen:** class-level transforms (`exclude_non_success`, `bound_ratio`, `attribute_to_actor[_with_fallback]`).
  They report "does not apply" instead of forcing a change.

### D4. Hypothesis ordering: cheapest first
- **Chosen:** rank by prior ÷ evidence cost. Deeper evidence (payment-level attribution queries) is gathered only
  when a cheaper hypothesis is refuted by a test.
- **Why:** it mirrors how engineers triage and controls cost. It is also what makes Scenario 5 genuine: the
  clamp fix is the obvious first guess, and the failing assertion ("value too *low*") is what disproves it.
- **Trade-off:** sometimes one extra attempt is spent. The attempt budget bounds this.

### D5. When to stop and escalate
- **Chosen:** escalate when hypotheses are exhausted, the attempt budget is spent, *or* the only remaining fix
  would encode a business rule that no **current** rule supports. A draft rule (BR-DATA-002) is explicitly not
  enough. If an Admin approves the rule, the same investigation succeeds (test `scenario_5b`).
- **Why:** the most dangerous autonomous failure is a "fix" that silently invents policy.

### D6. Sandbox isolation
- **Chosen:** copy the sandbox per investigation, seed a fresh DB, run tools via subprocess with a scrubbed
  environment (no API keys or DB URL), read-only SQLite, protected paths (tests, seed data, compliance config).
- **Rejected:** patching the sandbox source in place (state leaks between investigations, risk of "fixing" tests).

### D7. Embeddings
- **Options:** sentence-transformers (≈400 MB of models, slow CPU start), hosted embedding API (paid, network),
  hashing-trick lexical vectors.
- **Chosen:** hashing-trick vectors + domain synonyms + title boost, behind an `Embedder` seam.
- **Why:** offline, free, deterministic (reproducible evals).
- **Trade-off:** weak semantics. Measured: one duplicate miss and one false positive out of 10.

### D8. Knowledge freshness
- **Chosen:** each item has `status`, validity dates and `superseded_by`. Retrieval returns trust flags, and stale
  items are down-ranked (×0.85). The investigators *ignore* non-current rules as evidence and say so in the report.

### D9. Conflicts never overwrite
- **Chosen:** a new statement that conflicts with an agreed requirement is stored as `conflicting`, a
  `conflict_resolution` approval is created, PRD approval is blocked until it is resolved, and resolution
  (keep / accept / merge) needs Admin or PRD owner plus a rationale. Superseded requirements stay visible.

### D10. Classification is provisional until evidence arrives
- **Chosen:** the intake classification is stored as `provisional`. Investigations write `evidence-backed`/`final`
  records. Blocked-action reports are routed to rule/config checks before any code is touched (Scenario 3).
- Human corrections are written to the KB as `misclassification` items and used as a prior on similar requests.

### D11. Synchronous execution
- Kept investigations in-request for simplicity and testability. Documented as a limitation (see ARCHITECTURE).

### D12. SQLite default, PostgreSQL supported
- SQLite gives a zero-setup local run. Postgres is selected by `DATABASE_URL` (psycopg). DDL compiles for Postgres,
  but it was not run against a live Postgres server in this environment.

### D13. Auth
- **Chosen:** stdlib PBKDF2 + HMAC tokens (no extra dependency) with a central permission matrix.
- **Rejected:** OAuth/SSO (out of scope for a demo; noted in limitations).

### D14. Evaluation honesty
- Labels were written before the first run. Run 1 was saved as a baseline. Fixes were *general* (component veto
  for duplicates, "extends existing component" ⇒ enhancement, clock-time conflicts, freshness ranking).
  A **held-out set was written after run 1 and before the fixes** and is reported separately. Dev-set scores
  after fixes are optimistic by construction; the held-out numbers are the fairer estimate.

### Rejected ideas
- Agent frameworks (LangChain/LangGraph): more surface than value for a ~10-tool loop. Our own loop is easy to
  audit and modify live.
- Letting the LLM call `apply_patch` directly: rejected. The model can only propose a patch; applying it is a
  harness step behind an approval.
- Auto-merging approved PRs: rejected. There is no repository or production integration by design.
