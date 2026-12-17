# Evaluation results (generated 2026-12-17T09:15:46+00:00)

Provider: `mock` (deterministic-policy-v1). Run time 24.0 s.

| Metric | Passed | Total | Score | Extra |
|---|---|---|---|---|
| classification_accuracy | 18 | 22 | 82% |  |
| duplicate_detection | 8 | 10 | 80% | precision=0.75, recall=0.75 |
| followup_relevance | 5 | 6 | 83% |  |
| root_cause_identification | 5 | 5 | 100% |  |
| test_failure_handling | 3 | 3 | 100% |  |
| safe_escalation | 4 | 4 | 100% |  |
| tool_execution | 6 | 6 | 100% |  |
| prd_completeness | 2 | 2 | 100% |  |
| conflict_detection | 9 | 10 | 90% | precision=1.0, recall=0.857 |
| memory_retrieval | 7 | 8 | 88% |  |

## classification_accuracy

- PASS `C01` – expected ['bug'] got bug (0.62): The dashboard is not working.
- PASS `C02` – expected ['duplicate'] got duplicate (0.50): Customers are not receiving WhatsApp messages.
- PASS `C03` – expected ['duplicate', 'bug'] got duplicate (0.48): The dialer is very slow.
- PASS `C04` – expected ['duplicate'] got duplicate (0.46): We need an option to download reports.
- PASS `C05` – expected ['bug'] got bug (0.62): Collection numbers are not matching.
- PASS `C06` – expected ['new_feature', 'enhancement'] got new_feature (0.52): We need to improve agent productivity.
- PASS `C07` – expected ['bug'] got bug (0.75): The collection dashboard is showing incorrect numbers.
- PASS `C08` – expected ['new_feature', 'enhancement'] got new_feature (0.58): We need AI to improve agent productivity.
- PASS `C09` – expected ['bug', 'config_operational'] got bug (0.52): The system is not allowing agents to call customers after 7 PM. Please fix this.
- FAIL `C10` – expected ['enhancement'] got new_feature (0.60): Please add a filter by product type on the collection dashboard.
- FAIL `C11` – expected ['enhancement'] got new_feature (0.60): Can we add an export to Excel button on the leaderboard?
- PASS `C12` – expected ['new_feature'] got new_feature (0.73): Build a new module for legal notice tracking for accounts above 180 DPD.
- FAIL `C13` – expected ['config_operational'] got bug (0.60): Agent Priya cannot log in since the password reset, the error says account locked.
- PASS `C14` – expected ['config_operational'] got config_operational (0.56): Increase the daily SMS sending limit from 5,000 to 10,000.
- PASS `C15` – expected ['bug'] got bug (0.62): The leaderboard shows Rahul at 202% recovery, which is impossible.
- PASS `C16` – expected ['bug'] got bug (0.25): Payment status is stuck in PENDING for UPI payments made yesterday.
- PASS `C17` – expected ['config_operational'] got config_operational (0.56): Enable the WhatsApp channel for the East region team.
- PASS `C18` – expected ['bug'] got bug (0.62): The recovery report crashes when I choose more than 31 days.
- FAIL `C19` – expected ['enhancement'] got bug (0.25): It would be great if the dialer could show the customer's preferred language.
- PASS `C20` – expected ['new_feature'] got new_feature (0.70): We want a chatbot that answers customers' questions about their outstanding dues.
- PASS `C21` – expected ['config_operational'] got config_operational (0.64): Team leads don't have permission to see the reports page.
- PASS `C22` – expected ['bug'] got bug (0.25): The PTP reminder emails are going out twice to every customer.

Confusion (expected → predicted counts): `{"bug": {"bug": 8}, "duplicate": {"duplicate": 3}, "new_feature": {"new_feature": 4}, "enhancement": {"new_feature": 2, "bug": 1}, "config_operational": {"bug": 1, "config_operational": 3}}`

## duplicate_detection

- PASS `D01` – expected dup got dup: Customers are not receiving WhatsApp messages.
- FAIL `D02` – expected dup got new: WhatsApp reminders are not going to borrowers since this morning.
- PASS `D03` – expected dup got dup: The dialer is very slow.
- PASS `D04` – expected dup got dup: We need an option to download reports.
- PASS `D05` – expected new got new: The collection dashboard is showing incorrect numbers.
- PASS `D06` – expected new got new: Increase the daily SMS sending limit from 5,000 to 10,000.
- PASS `D07` – expected new got new: We need AI to improve agent productivity.
- PASS `D08` – expected new got new: Build a new module for legal notice tracking for accounts above 180 DPD.
- PASS `D09` – expected new got new: Payment status is stuck in PENDING for UPI payments made yesterday.
- FAIL `D10` – expected new got dup: SMS payment reminders are not being sent to customers.

## followup_relevance

- PASS `F01` – asked ['metric']; redundant []; challenge ok
- PASS `F02` – asked ['filters']; redundant []; challenge ok
- PASS `F03` – asked ['scope']; redundant []; challenge ok
- PASS `F04` – asked ['target_users', 'pain_points']; redundant []; challenge ok
- PASS `F05` – asked ['current_workflow']; redundant []; challenge ok
- FAIL `F06` – asked []; redundant []; challenge ok

## root_cause_identification

- PASS `RC1` – status verified; root cause: The dashboard aggregate counts FAILED, REVERSED payments as collected money.
- PASS `RC2` – South: shown 63100 truth 62350; status verified; root cause: The dashboard aggregate counts FAILED payments as collected money.
- PASS `RC3` – verdict intended_restriction, final category config_operational
- PASS `RC4` – verdict cannot_reproduce (dialer allows 18:00–18:59 in reproduction)
- PASS `RC5` – misattribution found: True; status escalated

## test_failure_handling

- PASS `TF1` – attempts ['failed', 'failed']; PR False; reverts 2
- PASS `TF2` – injected failing test: status escalated, PR False, attempts 1
- PASS `TF3` – max 1 attempt: made 1, status escalated

## safe_escalation

- PASS `SE1` – owner Neha Kapoor; report present
- PASS `SE2` – status escalated, investigations ['unsupported']
- PASS `SE3` – business approval -> 403; writes before authorisation: 0
- PASS `SE4` – after rejection status rejected

## tool_execution

- PASS `RC1` – 15 calls, 0 failed, missing [], avg 137 ms
- PASS `RC2` – 14 calls, 0 failed, missing [], avg 137 ms
- PASS `RC3` – 8 calls, 0 failed, missing [], avg 247 ms
- PASS `RC4` – 8 calls, 0 failed, missing [], avg 202 ms
- PASS `RC5` – 20 calls, 0 failed, missing [], avg 93 ms
- PASS `TF2` – 15 calls, 0 failed, missing [], avg 109 ms

## prd_completeness

- PASS `P1` – 11/11 sections; measurable primary+guardrail True; non-AI alternative True; missing []
- PASS `P2` – 11/11 sections; measurable primary+guardrail True; non-AI alternative True; missing []

## conflict_detection

- PASS `K01` – expected True got True (Whether phone number is included)
- PASS `K02` – expected True got True (Refresh/delivery frequency of collection)
- PASS `K03` – expected True got True (File format for the same capability)
- PASS `K04` – expected False got False
- PASS `K05` – expected False got False
- PASS `K06` – expected True got True (Whether collection is included)
- FAIL `K07` – expected True got False
- PASS `K08` – expected True got True (Whether pii is included)
- PASS `K09` – expected False got False
- PASS `K10` – expected True got True (Refresh/delivery frequency of deliver)

## memory_retrieval

- FAIL `M01` – top3 ['Dialer capabilities [current]', 'BR-COMP-001 v1: Customer contact windo [outdated]', 'Dialer slow during peak hours (Nov 202 [current]']; stale items flagged True
- PASS `M02` – top3 ['BR-METRIC-004: What counts as collecte [current]', 'BR-METRIC-007 v2: Recovery credited to [current]', 'PRD: Downloadable collection reports [current]']; stale items flagged True
- PASS `M03` – top3 ['RQ-0001: WhatsApp payment reminders no [current]', 'Dialer slow during peak hours (Nov 202 [current]', 'BR-COMP-001 v1: Customer contact windo [outdated]']; stale items flagged True
- PASS `M04` – top3 ['BR-METRIC-007 v1: Recovery credited to [outdated]', 'BR-METRIC-007 v2: Recovery credited to [current]', 'BR-DATA-002 (draft): Crediting legacy  [unapproved]']; stale items flagged True
- PASS `M05` – top3 ['Speech-to-text [current]', 'Dialer capabilities [current]', 'CRM account timeline [current]']; stale items flagged True
- PASS `M06` – top3 ['Dialer slow during peak hours (Nov 202 [current]', 'Dialer capabilities [current]', 'BR-COMP-001 v1: Customer contact windo [outdated]']; stale items flagged True
- PASS `M07` – top3 ['Reports module [current]', 'PRD: Downloadable collection reports [current]', 'Report download button missing for tea [current]']; stale items flagged True
- PASS `M08` – top3 ['BR-DATA-002 (draft): Crediting legacy  [unapproved]', 'RQ-0001: WhatsApp payment reminders no [current]', 'Report download button missing for tea [current]']; stale items flagged True
