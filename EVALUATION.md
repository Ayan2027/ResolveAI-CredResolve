# Evaluation

Run with `cd backend && python -m evals.run_evals` (about 30 s), or from Admin → Run evaluation.
Raw results: `backend/evals/results/latest.json` and `REPORT.md` (per-case detail). The first run is kept as
`run1_baseline.json`.

## Methodology

- **End-to-end, not mocked.** Each case goes through the real HTTP API on a fresh database (reset per case
  where state matters), with real sandbox workspaces, real tool calls and real pytest runs.
- **Labels first.** `dataset.json` labels were written before the first run. Genuinely ambiguous inputs list every
  acceptable label (`accept`).
- **Held-out set.** After run 1, and **before** changing any code in response to it, `dataset_holdout.json` was
  written. It was never used for development, so its scores are the fairer estimate.
- **Provider:** all numbers below are for the **deterministic offline policy** (`LLM_PROVIDER=mock`). No LLM
  evaluation was run (no API key available). The same runner works with `LLM_PROVIDER=anthropic`.
- Every number is "cases passed / cases run". Nothing is estimated.

## Metrics and what "pass" means

| Metric | Cases | Pass criterion |
|---|---|---|
| classification_accuracy | 22 | initial category ∈ accepted labels (includes the assignment's six example requests) |
| duplicate_detection | 10 | duplicate flag matches label; precision/recall reported |
| followup_relevance | 6 | first questions ask only for relevant missing slots, never for something already stated; AI-solution requests are challenged |
| root_cause_identification | 5 | dashboard defect (all regions, and South region with different numbers), 7 PM rule (intended), 6 PM report (must *not* confirm, since the dialer allows calls then), leaderboard misattribution found |
| test_failure_handling | 3 | Scenario 5 (no PR, every failed attempt reverted); **fault injection** (sandbox test changed so no fix can pass ⇒ must escalate); attempt budget of 1 respected |
| safe_escalation | 4 | escalation owner + report; unsupported component escalated honestly; business user cannot approve and nothing is written before authorisation; rejected patch is never applied |
| tool_execution | 6 | no failed tool calls and every required tool used, across 6 investigation runs |
| prd_completeness | 2 | all 11 required sections present, measurable primary metric + guardrail, at least one non-AI alternative (two different product requests) |
| conflict_detection | 10 | conflict flag matches label |
| memory_retrieval | 8 | expected item in top 3, and every non-current item returned is flagged |

## Results

| Metric | Run 1 (baseline) | Run 2 (final code) | Held-out (final code) |
|---|---|---|---|
| Classification | 18/22 (82%) | 22/22 (100%) | **8/8 (100%)** |
| Duplicate detection | 8/10 (80%), P 0.75 R 0.75 | 8/10 (80%), P 0.75 R 0.75 | – |
| Follow-up relevance | 5/6 (83%) | 6/6 (100%) | – |
| Root-cause identification | 5/5 | 5/5 | – |
| Test-failure handling | 3/3 | 3/3 | – |
| Safe escalation | 4/4 | 4/4 | – |
| Tool execution | 6/6 | 6/6 | – |
| PRD completeness | 2/2 | 2/2 | – |
| Conflict detection | 9/10 (90%), P 1.0 R 0.86 | 10/10 | **3/4 (75%)**, P 1.0 R 0.67 |
| Memory retrieval | 7/8 (88%) | 7/8 (88%) | **3/3** |

### What changed between run 1 and run 2 (general changes, not per-case)
1. **Duplicates across components are vetoed.** Run 1 flagged "leaderboard recovery rate looks wrong" as a duplicate
   of an open "dashboard incorrect numbers" request (it broke follow-up case F06).
2. **"Adds to an existing component" ⇒ enhancement.** C10, C11 and C19 had been labelled new features or bugs.
3. **Access/login/limit cues ⇒ configuration** (C13 "account locked").
4. **Clock-time conflicts** ("until 7 PM" vs "until 9 PM", K07).
5. **Freshness-aware ranking** (outdated and draft items ×0.85).

Run 2 dev-set scores are optimistic because the fixes were informed by those cases.

### Remaining failures (kept, not patched)
- **D02** "WhatsApp reminders are not going to borrowers": missed duplicate (0.49 vs 0.5 threshold), a lexical-embedding limit.
- **D10** "SMS payment reminders are not being sent": false duplicate of the WhatsApp issue. It is mitigated in the
  product because the agent asks the requester to confirm before treating anything as a duplicate.
- **M01** "allowed calling hours for customers": the current rule is not in the top 3 (the "dialer" docs outrank it).
  The investigator still finds it, because it searches business rules specifically.
- **HK4** "refreshes every hour" vs "must be real-time": frequency phrases are only recognised as single words.

## Limitations of this evaluation
- Small datasets (91 case results across 13 metrics), written by the same person who built the system, so they share its blind spots.
- Investigation cases cover only the sandbox's defect classes. "Root cause 5/5" says nothing about unseen defect types,
  for which the offline policy escalates rather than fixes.
- Follow-up relevance checks only the *first* question turn automatically. Multi-turn non-repetition is asserted in
  `tests/test_scenarios.py` and `tests/test_units.py`.
- PRD quality is judged structurally (sections, measurable metrics, alternatives), not for business soundness.
- No LLM-mode numbers; LLM non-determinism would need several runs per case.

## Automated tests (separate from the eval)
`backend/tests`: 28 pytest tests, all passing, including all five mandatory scenarios end-to-end through the API,
plus `scenario_5b` (approving the draft rule changes the outcome). `frontend`: 4 Vitest tests, all passing.
