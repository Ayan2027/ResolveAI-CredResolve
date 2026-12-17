# Architecture

## Overview

```mermaid
flowchart LR
    subgraph UI["Frontend (React + TS + Tailwind)"]
        P1[Dashboard / Workflow] --- P2[Conversation] --- P3[Investigation report] --- P4[PRD editor] --- P5[Approvals / Audit / KB / Admin]
    end
    UI -- REST + bearer token --> API

    subgraph API["Backend (FastAPI)"]
        R[Routers + RBAC] --> O[Orchestrator]
        O --> G[Gathering<br/>slots, questions,<br/>contradictions]
        O --> C[Classifier<br/>cues + duplicates +<br/>feedback prior]
        O --> I[Investigator<br/>evidence → hypotheses →<br/>patch → tests → verdict]
        O --> PM[PM agent<br/>PRD, versions, tasks]
        PM --> CF[Conflict detector]
        I --> T[Tool registry<br/>logged, timed,<br/>permission-checked]
        G & C & I & PM -. optional .-> L[LLM provider<br/>Mock | Anthropic]
    end

    T --> WS[(Sandbox workspace<br/>copy of Collectly:<br/>code, API, SQLite, logs, pytest)]
    T --> KB[(Knowledge base<br/>embeddings + freshness)]
    API --> DB[(App DB: SQLite / PostgreSQL<br/>requests, messages, classifications,<br/>investigations, tool calls, PRDs,<br/>approvals, tasks, audit, usage)]
    SRC[[sandbox/collections_app<br/>read-only source]] -- copied per investigation --> WS
```

There is no path from ResolveAI to production. The only write target is a per-investigation copy of the sandbox.

## Request lifecycle

```mermaid
stateDiagram-v2
    [*] --> open
    open --> waiting_for_information: missing facts
    waiting_for_information --> waiting_for_information: answer (slots updated, contradictions flagged)
    waiting_for_information --> under_investigation: sufficient (bug / blocked action)
    waiting_for_information --> waiting_for_approval: sufficient (product requirement → PRD)
    under_investigation --> waiting_for_approval: patch proposed (needs Engineer/Admin)
    under_investigation --> resolved: intended behaviour (e.g. compliance rule)
    under_investigation --> escalated: unsupported / no safe fix
    waiting_for_approval --> testing: patch authorised
    testing --> waiting_for_approval: tests pass → PR review
    testing --> escalated: tests fail, hypotheses exhausted or business decision needed
    waiting_for_approval --> in_progress: PRD approved → tasks
    in_progress --> resolved: all tasks done
    waiting_for_approval --> resolved: PR approved
    resolved --> closed: requester confirms
    resolved --> open: requester says not fixed (reopen)
```

## Components

| Module | Responsibility | Key design point |
|---|---|---|
| `agent/gathering.py` | Slot schema per resolution path (data mismatch, blocked action, generic bug, product requirement). Every message runs through every extractor. | Questions are chosen by priority among *missing* slots, so the order adapts to what was said. An asked-ledger stops repeat questions (after two asks a slot is marked unknown). A changed value creates a contradiction instead of an overwrite. |
| `agent/classifier.py` | Five categories with confidence, evidence and alternatives. Combines lexical cues, duplicate search and human-correction prior. | Stored as a history. Provisional at intake, "evidence-backed"/"final" after investigation. |
| `agent/investigator.py` | Evidence gathering, hypothesis ranking (prior / cost), approval gate, fix loop, failure analysis, escalation. | Success is decided by the harness from pytest results (target tests fixed **and** no regressions). Neither the policy nor an LLM can declare it. |
| `tools/registry.py` | 10 tools: `search_knowledge`, `discover_endpoints`, `call_api`, `query_db`, `read_logs`, `search_code`, `read_file`, `run_tests`, `apply_patch`, `revert_patches`. | Each call is stored with args, result, latency and ok flag, and audited. Write tools refuse to run without authorisation. |
| `sandbox/workspace.py` | Copies the sandbox, seeds a fresh DB/log, runs pytest (JUnit XML parsing), applies and reverts patches. | Path-escape protection; tests/, data/ and the compliance calling policy are read-only; read-only SQLite (`mode=ro`); SELECT-only, single statement. |
| `tools/fix_patterns.py` | Offline patch generation for defect *classes* (missing status filter, unbounded ratio, wrong attribution column, with or without fallback). | Patterns are parameterised by evidence (aliases and columns discovered from code and schema). With an LLM, model-written patches go through the same harness. |
| `agent/pm.py` | PRD sections from gathered facts + KB capabilities, alternatives (AI and non-AI), challenged assumptions, Given/When/Then AC, metrics with baselines and guardrails, tasks. | Versioned. Editing an approved PRD creates a new version that needs re-approval; the approved version is retained. |
| `agent/conflicts.py` | Parses requirements (entities, polarity, frequency, format, clock time); compares new vs agreed/proposed. | A conflicting statement is stored as `conflicting`; the agreed one is untouched until an Admin/PRD owner decides keep / accept / merge, with rationale. |
| `knowledge/` | Hashing-trick embeddings (512-d, unigrams + bigrams + domain synonyms), cosine search, title-boosted. | Items carry `status` (current/outdated/draft/disputed), validity dates, `superseded_by`. Retrieval returns trust flags; stale items are down-ranked and must not be used as truth. |
| `llm/` | `LLMProvider` interface; `MockProvider`; `AnthropicProvider` (forced-tool structured output, bounded tool loop, retries, token/cost metering). | Agent modules check `provider.is_mock` and fall back to deterministic policy on any LLM error, recording why. |
| `security.py` | PBKDF2 password hashing, HMAC-signed bearer tokens, permission matrix. | `production.write` maps to no role, the agent included. |

## Data model (main tables)

`users`, `requests` (status, category, context JSON of slots/asked/contradictions, pending actions, blockers, owner),
`messages`, `classifications` (history), `investigations` (hypotheses, findings, steps, attempts, state),
`tool_calls`, `pull_requests`, `prds` + `prd_versions`, `requirements`, `conflicts`, `approvals`
(kind, required roles, proposed → approved/rejected), `tasks`, `knowledge`, `audit_logs`, `feedback`,
`notifications`, `llm_usage`, `settings`.

## Human-in-the-loop and safety

| Action | Who | Enforced in |
|---|---|---|
| Read-only investigation tools | Agent, on behalf of any requester | tool registry |
| Apply patch / run fix loop in sandbox | Engineer or Admin approval (`sandbox_patch`) | approval + `ToolContext.sandbox_write_authorised` |
| Edit tests, seed data, compliance config | Nobody (protected paths) | `Workspace.assert_writable` |
| Approve PR (ready to merge) | Engineer / Admin | approvals |
| Merge / deploy | Not possible from ResolveAI | no integration exists |
| Approve PRD | Business stakeholder / Admin | approvals; blocked while conflicts are open |
| Resolve requirement conflict | Admin or PRD owner | `/api/conflicts/{id}/resolve` |
| Make a business rule current | Admin | knowledge router |
| Change settings / roles | Admin | `require_permission` |

Proposed, approved and executed actions are kept distinct: approvals start `pending`, decisions are recorded with
decider, time and comment, and the executed effects appear as tool calls and audit entries.

## Observability, latency and cost

- Every tool call stores its latency; the dashboard shows tool counts, failures and average latency.
- Each LLM call records tokens, cost (configurable per-MTok prices) and latency in `llm_usage`. Mock mode costs 0.
- Cost control: cheap hypotheses are tested before expensive evidence is gathered (prior/cost ranking), tool
  results are truncated before storage and before being sent to an LLM, and the fix loop has an attempt budget
  (`max_fix_attempts`).
- Typical timings in this environment: a full Scenario 1 run (investigation plus authorised fix loop) takes a few
  seconds (15 tool calls, about 3 s of tool time). The longest tool calls are subprocess-based API calls and pytest runs (~0.4–0.5 s each).

## Why investigations are synchronous

Investigations run inside the HTTP request (a few seconds). That keeps the system easy to test and reason
about for a demo. A production version would move `investigator.start` and `run_fix_loop` to a job queue;
the code already persists all state needed to resume (`investigation.state`).
