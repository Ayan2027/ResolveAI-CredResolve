# Seeded sandbox defects (hidden from the agent's tools)

| ID | Where | Defect | Visible symptom | Test that catches it |
|---|---|---|---|---|
| SB-1 | `collectly/services/dashboard.py::collection_summary` | Sums every payment row; FAILED and REVERSED payments are not excluded | Dashboard "collected" for 1–7 Dec shows 4,55,700 instead of 4,25,000 | `test_summary_counts_only_successful_payments` |
| SB-2 | `collectly/services/leaderboard.py::agent_recovery` | Credits payments to the account's *current* owner instead of the agent who collected them | After the 8 Dec reallocation Rahul (AG02) shows 202% recovery, Priya (AG01) is understated | `test_recovery_rate_for_reassigned_accounts` |
| SB-3 (data) | `payments` table | Five legacy-import payments have `collected_by = NULL` and no allocation history | Any "credit by collector" fix drops 10,000 from leaderboard totals | `test_leaderboard_reconciles_with_payments` |

Non-defect: the dialer blocks calls from 19:00 IST. That is the configured compliance window
(`config/calling_policy.json`, rule BR-COMP-001), not a bug.
