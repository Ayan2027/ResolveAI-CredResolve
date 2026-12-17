# Requirements checklist (Phase 1)

Source: *Assignment: Autonomous AI Product & Engineering Agent* (CredResolve, 2026-27) plus the
build brief. Each line maps a requirement to where it is implemented. Status is updated in
`IMPLEMENTATION_REPORT.md` after testing.

## A. Requirement gathering
| # | Requirement | Where |
|---|---|---|
| A1 | Understand intent | `agent/understanding.py` (intent + slot extraction) |
| A2 | Identify missing information | `agent/gathering.py` – slot schema per request type, `missing_slots()` |
| A3 | Contextual follow-up questions | `gathering.next_question()` (mock) / LLM structured output |
| A4 | Challenge assumptions / ambiguity | `gathering.challenges()` – e.g. "AI" as a solution, vague "incorrect" |
| A5 | Remember previous responses | `Request.context` JSON slots persisted per request |
| A6 | No redundant questions | asked-slot ledger in context; filled slots are never re-asked |
| A7 | Detect contradictions | `gathering.detect_contradictions()` – changed numbers / dates |
| A8 | Know when information is sufficient | `gathering.is_sufficient()` – required slots + confidence |
| A9 | No fixed questionnaire | next slot chosen by priority × what is already known |

## B. Classification
| B1 | Bug / New Feature / Enhancement / Config-Operational / Duplicate | `agent/classifier.py` |
| B2 | Confidence, explanation, evidence, alternatives | `Classification` schema |
| B3 | Revisit when evidence arrives | `classifier.reclassify()` called by investigator, history kept |
| B4 | Learn from incorrect classifications | feedback stored in KB, used as similar-case prior |

## C. Bug investigation & resolution
| C1 | Sandbox app: source, APIs, logs, DB, dashboard, seeded bugs | `sandbox/collections_app` |
| C2 | Tools: logs, API, DB, code search, compare, root cause | `tools/sandbox_tools.py` |
| C3 | Patch generation + apply only inside sandbox workspace | `tools/patching.py`, `sandbox/workspace.py` |
| C4 | Run tests, verify | `run_tests` tool (real pytest subprocess) |
| C5 | PR-style review report | `PullRequest` model + report generator |
| C6 | Failing tests ⇒ no success claim, re-think, recover, escalate | `agent/investigator.py` attempt loop |
| C7 | No unauthorised production changes | no production write path exists; approvals gate sandbox writes |

## D. Product requirements
| D1 | Business problem, users, workflow, pains, impact, solution, alternatives, deps, edge cases, AC, metrics | `agent/pm.py` PRD sections |
| D2 | Editable PRD, versions, preserve agreed decisions | `Prd`, `PrdVersion`, locked sections |
| D3 | Stakeholder approval | `Approval` (prd_approval) |
| D4 | Engineering tasks after approval | `pm.generate_tasks()` |

## E. Ownership / follow-up
| E1 | Statuses: open, investigating, waiting info, waiting approval, in progress, testing, resolved, escalated | `RequestStatus` |
| E2 | Owner, pending actions, blockers, decision history, last updated | `Request` + `DecisionEvent` |
| E3 | Status updates + feedback, follow-ups, validate fix, reopen | `/requests/{id}/status`, `/feedback`, `/confirm-resolution` |

## F. Knowledge & memory
| F1 | Store conversations, resolved issues, PRDs, rules, decisions, feedback, misclassifications, recurring problems | `KnowledgeItem` + domain tables |
| F2 | Similar issue retrieval (embeddings) | `knowledge/embeddings.py` (local hashed embeddings) + cosine search |
| F3 | Outdated / conflicting knowledge handled explicitly | `status`, `valid_to`, `superseded_by` – flagged in retrieval output |

## Technical expectations
Context across conversations · dynamic decisions · tool calling · persistent state · HITL · RBAC ·
observability (audit + tool-call logs with latency) · failure handling · evaluation · latency/cost
awareness (token/cost accounting per LLM call, mock mode = 0 cost).

## Mandatory scenarios
1. Ambiguous bug (dashboard numbers) – gather → investigate → fix → tests → report.
2. Ambiguous requirement (AI for agent productivity) – PM questioning → PRD → metrics → approval.
3. 7 PM calling – investigate rules/config before assuming bug → reclassify → explain.
4. Conflicting stakeholders – detect, show both, preserve agreed, request authorised resolution.
5. Failed fix – detect failure, analyse, revisit hypothesis, retry safely, escalate.

## Deliverables
App · source + commits · architecture docs · sandbox · eval framework + results · setup ·
demo script (video must be recorded by the candidate) · limitations.
