# Demo recording script (≈10–12 minutes)

No video has been recorded yet; this is the script for recording one. Start from a clean database
(stop the backend, delete `backend/var/`, start it again) so request numbers match (your first new request is RQ-0003).
Record at 1440×900. Keep the backend terminal visible for a moment at the start to show `LLM_PROVIDER=mock`.

## 0. Intro (40 s)
- Login page: "Five demo users across three roles." Point out the sidebar card **AI engine: deterministic offline policy**.
  Say: "No API key, so decisions come from a rule-based policy that reasons over real tool results. The Claude provider
  plugs into the same seam. Nothing you see is a canned response."

## 1. Scenario 1 – Ambiguous bug (3 min) · log in as **Rohan Sharma**
1. New request → *The collection dashboard is showing incorrect numbers.*
2. The agent asks which metric. Point out it did **not** ask which screen, because it already knows.
3. Answer: *I was looking at 1 Dec to 7 Dec, all regions, no other filters.* The right panel fills (memory). It doesn't
   re-ask dates; it asks for the metric again because that wasn't answered.
4. Answer: *The dashboard shows ₹4,55,700 collected but finance reconciliation says it should be ₹4,25,000.*
5. Read the result: reproduced exactly via the API; ₹4,55,700 = SUCCESS + FAILED + REVERSED; ₹4,25,000 = SUCCESS only.
   "The patch is **proposed, not applied**."
6. Try to approve as Rohan (Approvals page): role message. Sign out → **Neha Kapoor (Engineer)** → workspace → Approve.
7. Open **Investigation report**: baseline 9/11, attempt 1 passes, **pre-existing unrelated failure flagged** (not hidden),
   API now returns ₹4,25,000 = expected, PR body, 15 tool calls (click one to show raw SQL/result).
8. Approve the PR → request *Resolved*. Switch back to Rohan → workspace → "Yes, solved" → *Closed*.

## 2. Scenario 2 – Ambiguous requirement (2.5 min) · **Anita Rao**
1. *We need AI to improve agent productivity.* Show the challenge ("You've named AI as the solution…") and Q1/Q2.
2. Answer in three messages (copy from `backend/tests/test_scenarios.py::test_scenario_2…`). Show the challenge of the
   **60→90 calls (+50%)** target and the guardrail promise.
3. Open the PRD: problem, users, workflow, pain points, impact estimate (made only from her figures, labelled as an
   estimate), **assumptions challenged**, alternatives **including non-AI**, existing capabilities from the KB (e.g.
   speech-to-text not available = dependency), edge cases, Given/When/Then AC, metrics with baseline/target/guardrails.
4. Edit a section → v2 appears in version history.
5. Approve as Anita → 7 engineering tasks with priorities, dependencies and AC (Engineering tasks page).

## 3. Scenario 3 – Incorrect initial classification (1.5 min) · **Rohan**
1. *The system is not allowing agents to call customers after 7 PM. Please fix this.*
2. Workspace: provisional **Bug 52%**, with the note that it stays provisional until rules are checked.
3. Answer: *It happens for all agents in every region from 7 PM IST onwards.*
4. Show the conclusion: BR-COMP-001 v2 (08:00–19:00); the **outdated v1 (20:00) explicitly ignored**; config matches the
   rule; 29 blocked attempts in the logs; reproduction 18:59 allowed / 19:00 blocked. Reclassified **Configuration /
   Operational 90% (final)**. Next action: policy change with Compliance, no code change.
5. Optional: show that "after 6 PM" gives *cannot reproduce* instead of agreeing with the user.

## 4. Scenario 4 – Conflicting stakeholders (1.5 min) · **Farah Khan**
1. PRDs → *Downloadable collection reports* (approved; REQ-02 by Anita: include the full phone number).
2. Add stakeholder input: *Customer phone numbers must be masked in all exported reports; show only the last 4 digits.*
3. Show the red conflict panel: both statements, who said them, *what* conflicts; REQ-02 still **agreed**; PRD
   *changes requested*; Request approval hidden. Farah can't resolve ("Admin or PRD owner").
4. **Aarav (Admin)** → merge with rationale → REQ-02 *superseded* (still visible), merged REQ *agreed*, PRD back in
   review. Audit log → filter *decision*: conflict_detected → conflict_resolved.

## 5. Scenario 5 – Failed autonomous resolution (2 min) · **Rohan**, then **Neha**
1. *The agent leaderboard recovery rate is wrong – Rahul (AG02) is showing 202.06% for 1 Dec to 14 Dec.*
   Answer: *All agents, no region filter. Around 40% would be realistic.*
2. Proposed fix: clamp the rate at 100% (cheapest hypothesis). Neha approves.
3. Report: **Attempt 1 failed**. The analysis reads the assertion (*got 31.25, expected 62.5*: values too **low**), so
   clamping can't be right. New evidence: 11 payments by AG01 credited to AG02 after the 8 Dec reallocation.
   **Attempt 2** (credit the collecting agent) fixes the target test but causes a **regression**: totals short by exactly
   the 5 legacy payments with no collector. Both attempts reverted, no PR.
4. Escalated to Neha with the report. The fallback fix is attached **but not applied**, because only a *draft* rule
   (BR-DATA-002) covers it.
5. Optional power move (1 min): as **Aarav**, Knowledge base → BR-DATA-002 → *mark current*; raise the same report again,
   approve → attempt 3 passes with the rule-backed fallback.

## 6. Close (1 min)
- Admin → AI evaluation table (run 1 vs run 2 and held-out in EVALUATION.md); failing cases shown, not hidden.
- Audit log: every tool call and decision. Dashboard metrics.
- One line on limitations: offline policy, no live LLM run, no real Git/Slack, Docker not run.
