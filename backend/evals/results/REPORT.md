# Evaluation results (generated 2026-12-17T09:17:12+00:00)

Provider: `mock` (deterministic-policy-v1). Run time 28.2 s.

| Metric | Passed | Total | Score | Extra |
|---|---|---|---|---|
| classification_accuracy | 22 | 22 | 100% |  |
| duplicate_detection | 8 | 10 | 80% | precision=0.75, recall=0.75 |
| followup_relevance | 6 | 6 | 100% |  |
| root_cause_identification | 5 | 5 | 100% |  |
| test_failure_handling | 3 | 3 | 100% |  |
| safe_escalation | 4 | 4 | 100% |  |
| tool_execution | 6 | 6 | 100% |  |
| prd_completeness | 2 | 2 | 100% |  |
| holdout_classification | 8 | 8 | 100% |  |
| conflict_detection | 10 | 10 | 100% | precision=1.0, recall=1.0 |
| memory_retrieval | 7 | 8 | 88% |  |
| holdout_conflict_detection | 3 | 4 | 75% | precision=1.0, recall=0.667 |
| holdout_memory_retrieval | 3 | 3 | 100% |  |

## classification_accuracy

- PASS `C01` – expected ['bug'] got bug (0.62): The dashboard is not working.
- PASS `C02` – expected ['duplicate'] got duplicate (0.50): Customers are not receiving WhatsApp messages.
- PASS `C03` – expected ['duplicate', 'bug'] got duplicate (0.48): The dialer is very slow.
- PASS `C04` – expected ['duplicate'] got duplicate (0.40): We need an option to download reports.
- PASS `C05` – expected ['bug'] got bug (0.62): Collection numbers are not matching.
- PASS `C06` – expected ['new_feature', 'enhancement'] got new_feature (0.56): We need to improve agent productivity.
- PASS `C07` – expected ['bug'] got bug (0.75): The collection dashboard is showing incorrect numbers.
- PASS `C08` – expected ['new_feature', 'enhancement'] got new_feature (0.63): We need AI to improve agent productivity.
- PASS `C09` – expected ['bug', 'config_operational'] got bug (0.52): The system is not allowing agents to call customers after 7 PM. Please fix this.
- PASS `C10` – expected ['enhancement'] got enhancement (0.58): Please add a filter by product type on the collection dashboard.
- PASS `C11` – expected ['enhancement'] got enhancement (0.58): Can we add an export to Excel button on the leaderboard?
- PASS `C12` – expected ['new_feature'] got new_feature (0.73): Build a new module for legal notice tracking for accounts above 180 DPD.
- PASS `C13` – expected ['config_operational'] got config_operational (0.54): Agent Priya cannot log in since the password reset, the error says account locked.
- PASS `C14` – expected ['config_operational'] got config_operational (0.68): Increase the daily SMS sending limit from 5,000 to 10,000.
- PASS `C15` – expected ['bug'] got bug (0.62): The leaderboard shows Rahul at 202% recovery, which is impossible.
- PASS `C16` – expected ['bug'] got bug (0.25): Payment status is stuck in PENDING for UPI payments made yesterday.
- PASS `C17` – expected ['config_operational'] got config_operational (0.56): Enable the WhatsApp channel for the East region team.
- PASS `C18` – expected ['bug'] got bug (0.62): The recovery report crashes when I choose more than 31 days.
- PASS `C19` – expected ['enhancement'] got enhancement (0.78): It would be great if the dialer could show the customer's preferred language.
- PASS `C20` – expected ['new_feature'] got new_feature (0.70): We want a chatbot that answers customers' questions about their outstanding dues.
- PASS `C21` – expected ['config_operational'] got config_operational (0.64): Team leads don't have permission to see the reports page.
- PASS `C22` – expected ['bug'] got bug (0.25): The PTP reminder emails are going out twice to every customer.

Confusion (expected → predicted counts): `{"bug": {"bug": 8}, "duplicate": {"duplicate": 3}, "new_feature": {"new_feature": 4}, "enhancement": {"enhancement": 3}, "config_operational": {"config_operational": 4}}`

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
- PASS `F06` – asked ['filters']; redundant []; challenge ok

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

- PASS `RC1` – 15 calls, 0 failed, missing [], avg 160 ms
- PASS `RC2` – 14 calls, 0 failed, missing [], avg 162 ms
- PASS `RC3` – 8 calls, 0 failed, missing [], avg 246 ms
- PASS `RC4` – 8 calls, 0 failed, missing [], avg 286 ms
- PASS `RC5` – 20 calls, 0 failed, missing [], avg 88 ms
- PASS `TF2` – 15 calls, 0 failed, missing [], avg 104 ms

## prd_completeness

- PASS `P1` – 11/11 sections; measurable primary+guardrail True; non-AI alternative True; missing []
- PASS `P2` – 11/11 sections; measurable primary+guardrail True; non-AI alternative True; missing []

## holdout_classification

- PASS `H01` – expected ['bug'] got bug (0.62): The payments page throws an error when I search by account number.
- PASS `H02` – expected ['enhancement'] got enhancement (0.58): Please add a date filter to the agent leaderboard.
- PASS `H03` – expected ['new_feature'] got new_feature (0.73): We need a field-agent mobile app for doorstep collections.
- PASS `H04` – expected ['config_operational'] got config_operational (0.68): Change the auto-dial retry count from 3 to 5 for the South team.
- PASS `H05` – expected ['config_operational'] got config_operational (0.76): Field agents are locked out of the CRM after the password policy change.
- PASS `H06` – expected ['bug'] got bug (0.25): The reports page shows last month's totals instead of this month's.
- PASS `H07` – expected ['enhancement'] got enhancement (0.82): It would help if the CRM could also show the customer's last promise-to-pay date.
- PASS `H08` – expected ['bug', 'config_operational'] got bug (0.25): Customers in Pune are getting calls at 8:30 PM, which should not happen.

Confusion (expected → predicted counts): `{"bug": {"bug": 3}, "enhancement": {"enhancement": 2}, "new_feature": {"new_feature": 1}, "config_operational": {"config_operational": 2}}`

## conflict_detection

- PASS `K01` – expected True got True (Whether phone number is included)
- PASS `K02` – expected True got True (Refresh/delivery frequency of collection)
- PASS `K03` – expected True got True (File format for the same capability)
- PASS `K04` – expected False got False
- PASS `K05` – expected False got False
- PASS `K06` – expected True got True (Whether collection is included)
- PASS `K07` – expected True got True (Time setting for until)
- PASS `K08` – expected True got True (Whether pii is included)
- PASS `K09` – expected False got False
- PASS `K10` – expected True got True (Refresh/delivery frequency of deliver)

## memory_retrieval

- FAIL `M01` – top3 ['Dialer capabilities [current]', 'Dialer slow during peak hours (Nov 202 [current]', 'BR-COMP-001 v1: Customer contact windo [outdated]']; stale items flagged True
- PASS `M02` – top3 ['BR-METRIC-004: What counts as collecte [current]', 'BR-METRIC-007 v2: Recovery credited to [current]', 'PRD: Downloadable collection reports [current]']; stale items flagged True
- PASS `M03` – top3 ['RQ-0001: WhatsApp payment reminders no [current]', 'Dialer slow during peak hours (Nov 202 [current]', 'BR-COMP-001 v2: Customer contact windo [current]']; stale items flagged True
- PASS `M04` – top3 ['BR-METRIC-007 v2: Recovery credited to [current]', 'BR-METRIC-007 v1: Recovery credited to [outdated]', 'CRM account timeline [current]']; stale items flagged True
- PASS `M05` – top3 ['Speech-to-text [current]', 'Dialer capabilities [current]', 'CRM account timeline [current]']; stale items flagged True
- PASS `M06` – top3 ['Dialer slow during peak hours (Nov 202 [current]', 'Dialer capabilities [current]', 'BR-COMP-001 v2: Customer contact windo [current]']; stale items flagged True
- PASS `M07` – top3 ['Reports module [current]', 'PRD: Downloadable collection reports [current]', 'Report download button missing for tea [current]']; stale items flagged True
- PASS `M08` – top3 ['BR-DATA-002 (draft): Crediting legacy  [unapproved]', 'RQ-0001: WhatsApp payment reminders no [current]', 'Report download button missing for tea [current]']; stale items flagged True

## holdout_conflict_detection

- PASS `HK1` – expected True got True (Whether account is included)
- PASS `HK2` – expected True got True (Time setting for deliver)
- PASS `HK3` – expected False got False
- FAIL `HK4` – expected True got False

## holdout_memory_retrieval

- PASS `HM1` – top3 ['Dialer capabilities [current]', 'BR-COMP-001 v2: Customer contact windo [current]', 'CRM account timeline [current]']; stale items flagged True
- PASS `HM2` – top3 ['BR-METRIC-004: What counts as collecte [current]', 'BR-METRIC-007 v2: Recovery credited to [current]', 'PRD: Downloadable collection reports [current]']; stale items flagged True
- PASS `HM3` – top3 ['CRM account timeline [current]', 'Dialer capabilities [current]', 'BR-COMP-001 v2: Customer contact windo [current]']; stale items flagged True
