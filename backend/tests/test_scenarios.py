"""The five mandatory demonstration scenarios, driven end-to-end through the HTTP API.

These are not scripted outputs: every assertion checks state produced by the
agent from real tool results (sandbox API, database, logs, pytest runs).
"""


def _pending(req, kind):
    return [a for a in req["approvals"] if a["kind"] == kind and a["status"] == "pending"]


def test_scenario_1_ambiguous_bug_is_investigated_fixed_and_verified(api):
    req = api.new_request("ops", "The collection dashboard is showing incorrect numbers.")
    assert req["status"] == "waiting_for_information"
    first = api.last_agent(req)
    assert first["meta"]["type"] == "question"
    assert "metric" in first["meta"]["asked"]  # asks what is wrong, not a fixed form

    req = api.say("ops", req["id"], "I was looking at 1 Dec to 7 Dec, all regions, no other filters.")
    asked = api.last_agent(req)["meta"]["asked"]
    assert "date_range" not in asked and "filters" not in asked  # remembered, not re-asked

    req = api.say("ops", req["id"], "The dashboard shows ₹4,55,700 collected but finance reconciliation says it should be ₹4,25,000.")
    inv = req["investigations"][0]
    assert inv["kind"] == "data_defect"
    assert inv["status"] == "awaiting_approval"  # proposed, not executed
    claims = " ".join(f["claim"] for f in inv["findings"])
    assert "reproduced exactly" in claims
    assert "SUCCESS payments only" in claims
    assert "FAILED" in inv["root_cause"] and "REVERSED" in inv["root_cause"]

    appr = _pending(req, "sandbox_patch")[0]
    assert api.post("ops", f"/api/approvals/{appr['id']}/decide", {"decision": "approve"}).status_code == 403
    assert api.post("engineer", f"/api/approvals/{appr['id']}/decide", {"decision": "approve"}).status_code == 200

    full = api.get("engineer", f"/api/investigations/{inv['id']}").json()
    assert full["status"] == "verified"
    attempt = full["attempts"][0]
    assert attempt["outcome"] == "passed" and attempt["regressions"] == []
    assert "tests/test_dashboard.py::test_summary_counts_only_successful_payments" in attempt["fixed"]
    assert attempt["preexisting_failures"]  # the unrelated leaderboard defect is reported, not hidden
    assert "AND p.status = 'SUCCESS'" in full["pull_request"]["diff"]
    assert any("MATCHES" in f["claim"] for f in full["findings"])  # API now returns the expected number
    tools = {t["tool"] for t in full["tool_calls"]}
    assert {"call_api", "query_db", "read_logs", "search_code", "run_tests", "apply_patch"} <= tools

    req = api.get("ops", f"/api/requests/{req['id']}").json()
    pr_appr = _pending(req, "pull_request")[0]
    assert api.post("engineer", f"/api/approvals/{pr_appr['id']}/decide", {"decision": "approve"}).status_code == 200
    req = api.get("ops", f"/api/requests/{req['id']}").json()
    assert req["status"] == "resolved"
    req = api.post("ops", f"/api/requests/{req['id']}/confirm-resolution", {"fixed": True, "comment": "Numbers match now"}).json()
    assert req["status"] == "closed"


def test_scenario_2_ambiguous_requirement_becomes_prd_with_metrics_and_approval(api):
    req = api.new_request("opshead", "We need AI to improve agent productivity.")
    assert req["category"] in ("new_feature", "enhancement")
    first = api.last_agent(req)["content"]
    assert "named AI as the solution" in first  # challenges the assumption
    answers = [
        "Our tele-calling collection agents spend about 40% of their shift typing notes after each call and searching account history before calling.",
        "They use our dialer and the CRM; notes are typed into the CRM after each call. Today each agent makes about 60 calls a day and we want to reach 90 calls a day by March.",
        "We have 200 agents and each extra connected call recovers about ₹350 on average. Calls must stay compliant with recording consent and work in Hindi and English.",
    ]
    for a in answers:
        if req["status"] != "waiting_for_information":
            break
        req = api.say("opshead", req["id"], a)
    assert req["status"] == "waiting_for_approval"
    assert any("50% increase" in m["content"] for m in req["messages"])  # challenged an aggressive target
    prd = api.get("opshead", f"/api/prds/{req['prds'][0]['id']}").json()
    s = prd["sections"]
    for key in ("problem_statement", "target_users", "current_workflow", "pain_points", "business_impact", "proposed_solution",
                "alternatives", "existing_capabilities", "edge_cases", "acceptance_criteria", "success_metrics"):
        assert s[key], key
    assert any(not a["uses_ai"] for a in s["alternatives"])  # non-AI alternatives explored
    primary = [m for m in s["success_metrics"] if m["type"] == "primary"][0]
    assert primary["baseline"].startswith("60") and primary["target"].startswith("90")
    assert any(m["type"] == "guardrail" for m in s["success_metrics"])
    appr = [a for a in prd["approvals"] if a["status"] == "pending"][0]
    assert api.post("engineer", f"/api/approvals/{appr['id']}/decide", {"decision": "approve"}).status_code == 403
    assert api.post("opshead", f"/api/approvals/{appr['id']}/decide", {"decision": "approve"}).status_code == 200
    prd = api.get("opshead", f"/api/prds/{prd['id']}").json()
    assert prd["status"] == "approved" and len(prd["tasks"]) >= 4
    assert all(t["acceptance_criteria"] for t in prd["tasks"])
    assert all(r["status"] == "agreed" for r in prd["requirements"])


def test_scenario_3_blocked_calls_are_checked_against_rules_before_calling_it_a_bug(api):
    req = api.new_request("ops", "The system is not allowing agents to call customers after 7 PM. Please fix this.")
    initial = req["classifications"][0]
    assert initial["stage"] == "provisional"
    assert initial["category"] == "bug"  # the requester's framing ...
    req = api.say("ops", req["id"], "It happens for all agents in every region from 7 PM IST onwards.")
    inv = req["investigations"][0]
    assert inv["kind"] == "access_restriction"
    final = req["classifications"][-1]
    assert final["category"] == "config_operational" and final["stage"] == "final"  # ... corrected by evidence
    assert final["confidence"] >= 0.85
    claims = " ".join(f["claim"] for f in inv["findings"])
    assert "BR-COMP-001 v2" in claims
    assert "Ignored as evidence" in claims and "OUTDATED" in claims  # the 20:00 rule is not treated as truth
    assert "19:00 → blocked" in claims and "18:59 → allowed" in claims
    assert req["status"] == "resolved"
    assert any(h["action"] == "reclassified" for h in req["history"])


def test_scenario_4_conflicting_stakeholders_never_overwrite_agreed_requirement(api):
    prd = [p for p in api.get("compliance", "/api/prds").json() if "Downloadable" in p["title"]][0]
    before = api.get("compliance", f"/api/prds/{prd['id']}").json()
    agreed = [r for r in before["requirements"] if r["key"] == "REQ-02"][0]
    assert agreed["status"] == "agreed"
    out = api.post("compliance", f"/api/prds/{prd['id']}/requirements", {
        "statement": "Customer phone numbers must be masked in all exported reports; show only the last 4 digits.",
        "stakeholder_name": "Farah Khan", "stakeholder_role": "Compliance Officer"}).json()
    assert len(out["conflicts"]) == 1
    c = out["conflicts"][0]
    assert c["existing"]["key"] == "REQ-02" and c["existing"]["statement"] == agreed["statement"]
    assert "phone" in c["aspect"].lower()
    statuses = {r["key"]: r["status"] for r in out["prd"]["requirements"]}
    assert statuses["REQ-02"] == "agreed" and statuses[c["new"]["key"]] == "conflicting"
    blocked = api.get("admin", f"/api/requests/{out['prd']['request']['id']}").json()
    assert any("Open requirement conflict" in b for b in blocked["blockers"])
    # Unauthorised users cannot resolve; generic approval path is refused.
    assert api.post("compliance", f"/api/conflicts/{c['id']}/resolve", {"decision": "accept_new", "note": "compliance wins"}).status_code == 403
    # PRD cannot be (re)approved while the conflict is open.
    pending = [a for a in api.get("admin", "/api/approvals").json() if a["kind"] == "conflict_resolution"][0]
    assert api.post("admin", f"/api/approvals/{pending['id']}/decide", {"decision": "approve"}).status_code == 409
    res = api.post("admin", f"/api/conflicts/{c['id']}/resolve", {
        "decision": "merge", "note": "Compliance rule applies to exports; ops keep in-app click-to-call",
        "merged_statement": "Exported reports mask customer phone numbers (last 4 digits); team leads call back via in-app click-to-call."}).json()
    statuses = {r["key"]: r["status"] for r in res["requirements"]}
    assert statuses["REQ-02"] == "superseded"  # kept in history, not deleted
    assert any(r["status"] == "agreed" and "mask" in r["statement"] for r in res["requirements"])
    assert res["status"] == "in_review"  # needs re-approval
    assert not any("Open requirement conflict" in b for b in api.get("admin", f"/api/requests/{res['request']['id']}").json()["blockers"])
    history = api.get("admin", f"/api/audit?request_id={res['request']['id']}").json()
    actions = [h["action"] for h in history]
    assert "conflict_detected" in actions and "conflict_resolved" in actions


def test_scenario_5_failed_fix_is_detected_reconsidered_and_escalated(api):
    req = api.new_request("ops", "The agent leaderboard recovery rate is wrong – Rahul (AG02) is showing 202.06% for 1 Dec to 14 Dec.")
    for text in ["All agents, no region filter. It should be well below 100%; around 40% would be realistic."]:
        req = api.say("ops", req["id"], text)
    appr = _pending(req, "sandbox_patch")[0]
    api.post("engineer", f"/api/approvals/{appr['id']}/decide", {"decision": "approve"})
    req = api.get("ops", f"/api/requests/{req['id']}").json()
    inv = api.get("engineer", f"/api/investigations/{req['investigations'][0]['id']}").json()
    assert inv["status"] == "escalated" and req["status"] == "escalated"
    a1, a2 = inv["attempts"][:2]
    assert a1["pattern"] == "bound_ratio" and a1["outcome"] == "failed"
    assert "too LOW" in a1["analysis"]  # read the assertion and revisited the assumption
    assert a2["pattern"] == "attribute_to_actor" and a2["outcome"] == "failed"
    assert a2["regressions"] == ["tests/test_leaderboard.py::test_leaderboard_reconciles_with_payments"]
    statuses = {h["pattern"]: h["status"] for h in inv["hypotheses"]}
    assert statuses["bound_ratio"] == "refuted"
    assert statuses["attribute_to_actor_with_fallback"] == "needs_decision"
    assert "business decision" in inv["escalation_reason"]
    assert inv["suggested_patch"] and inv["suggested_patch"]["applied"] is False
    assert not inv["pull_request"]  # no success claimed
    assert req["owner"]["role"] == "engineer"
    tests_after = [t for t in inv["tool_calls"] if t["tool"] == "revert_patches"]
    assert len(tests_after) == 2  # workspace reverted after each failed attempt


def test_scenario_5b_approving_the_business_rule_changes_the_outcome(api):
    """If an Admin approves the draft attribution rule, the same investigation succeeds via the fallback."""
    draft = [k for k in api.get("admin", "/api/knowledge?kind=business_rule").json() if k["rule_key"] == "BR-DATA-002"][0]
    assert api.patch("engineer", f"/api/knowledge/{draft['id']}", {"status": "current"}).status_code == 403
    assert api.patch("admin", f"/api/knowledge/{draft['id']}", {"status": "current"}).status_code == 200
    req = api.new_request("ops", "The agent leaderboard recovery rate is wrong – Rahul (AG02) is showing 202.06% for 1 Dec to 14 Dec.")
    req = api.say("ops", req["id"], "All agents, no region filter. Around 40% would be realistic.")
    appr = _pending(req, "sandbox_patch")[0]
    api.post("admin", f"/api/approvals/{appr['id']}/decide", {"decision": "approve"})
    inv = api.get("engineer", f"/api/investigations/{api.get('ops', f'/api/requests/{req['id']}').json()['investigations'][0]['id']}").json()
    assert inv["status"] == "verified"
    assert [a["outcome"] for a in inv["attempts"]] == ["failed", "failed", "passed"]
    assert "COALESCE(p.collected_by, a.assigned_agent_id)" in inv["pull_request"]["diff"]
