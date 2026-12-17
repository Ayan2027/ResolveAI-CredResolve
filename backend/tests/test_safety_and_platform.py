"""RBAC, sandbox guard rails, knowledge freshness, duplicates, feedback learning, workflow."""
import pytest

from app.config import settings
from app.sandbox.workspace import SandboxError, Workspace


def test_unauthenticated_and_bad_token_are_rejected(client):
    assert client.get("/api/requests").status_code == 401
    assert client.get("/api/requests", headers={"Authorization": "Bearer abc.def"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ops@resolveai.dev", "password": "wrong"}).status_code == 401


def test_role_permissions(api):
    assert api.get("ops", "/api/audit").status_code == 403
    assert api.get("engineer", "/api/audit").status_code == 200
    assert api.put("engineer", "/api/admin/settings", {"values": {"max_fix_attempts": 1}}).status_code == 403
    assert api.put("admin", "/api/admin/settings", {"values": {"max_fix_attempts": 2}}).status_code == 200
    assert api.patch("ops", "/api/tasks/1", {"status": "done"}).status_code == 403
    assert api.post("ops", "/api/admin/reset-workspaces").status_code == 403


def test_workspace_is_isolated_and_protects_tests_and_compliance_config(tmp_path):
    ws = Workspace.create("guard-test")
    assert settings.sandbox_source.resolve() not in ws.path.parents
    with pytest.raises(SandboxError):
        ws.apply_change("tests/test_dashboard.py", "def test_x(): assert True\n")
    with pytest.raises(SandboxError):
        ws.apply_change("config/calling_policy.json", "{}")
    with pytest.raises(SandboxError):
        ws.read_file("../../../etc/passwd")
    with pytest.raises(SandboxError):
        ws.query_db("DELETE FROM payments")
    with pytest.raises(SandboxError):
        ws.query_db("SELECT 1; DROP TABLE payments")
    original = (settings.sandbox_source / "collectly/services/dashboard.py").read_text()
    ws.apply_change("collectly/services/dashboard.py", original + "\n# changed\n")
    assert (settings.sandbox_source / "collectly/services/dashboard.py").read_text() == original  # source untouched
    assert ws.revert_all() == ["collectly/services/dashboard.py"]


def test_patch_cannot_run_without_authorisation(api):
    req = api.new_request("ops", "The collection dashboard is showing incorrect numbers for 1 Dec to 7 Dec, all regions. "
                                 "It shows ₹4,55,700 collected but finance reconciliation says ₹4,25,000. Metric: collected amount.")
    inv = api.get("engineer", f"/api/investigations/{req['investigations'][0]['id']}").json()
    assert inv["status"] == "awaiting_approval"
    assert not [t for t in inv["tool_calls"] if t["tool"] in ("apply_patch", "run_tests")]


def test_rejected_patch_is_never_applied(api):
    req = api.new_request("ops", "The collection dashboard is showing incorrect numbers for 1 Dec to 7 Dec, all regions. "
                                 "It shows ₹4,55,700 collected but finance reconciliation says ₹4,25,000. Metric: collected amount.")
    appr = [a for a in req["approvals"] if a["kind"] == "sandbox_patch"][0]
    api.post("engineer", f"/api/approvals/{appr['id']}/decide", {"decision": "reject", "comment": "I'll check manually"})
    inv = api.get("engineer", f"/api/investigations/{req['investigations'][0]['id']}").json()
    assert inv["status"] == "rejected"
    assert not [t for t in inv["tool_calls"] if t["tool"] == "apply_patch"]
    assert api.get("ops", f"/api/requests/{req['id']}").json()["status"] == "escalated"


def test_duplicate_detected_and_confirmed(api):
    req = api.new_request("ops", "Customers are not receiving WhatsApp messages")
    assert req["category"] == "duplicate"
    assert "RQ-0001" in api.last_agent(req)["content"]
    req = api.say("ops", req["id"], "Yes, same problem")
    assert req["status"] == "closed"


def test_not_a_duplicate_continues_as_new_request(api):
    req = api.new_request("ops", "Customers are not receiving WhatsApp messages")
    req = api.say("ops", req["id"], "No, this is different: the template is fine but only customers in the South region get nothing.")
    assert req["category"] != "duplicate"
    assert req["status"] in ("waiting_for_information", "escalated", "under_investigation")


def test_human_reclassification_is_learned(api):
    req = api.new_request("ops", "Team leads in the West region cannot see the download report button.")
    original = req["category"]
    api.post("engineer", f"/api/requests/{req['id']}/reclassify", {"category": "config_operational", "reason": "Missing role permission"})
    kb = api.get("admin", "/api/knowledge?kind=misclassification").json()
    assert any(k["data"].get("corrected_to") == "config_operational" for k in kb)
    again = api.new_request("ops", "Team leads in the North region cannot see the download report button.")
    assert again["category"] == "config_operational", original
    assert any("Human feedback" in e for e in again["classifications"][0]["evidence"])


def test_knowledge_freshness_flags(api):
    hits = api.get("engineer", "/api/knowledge?q=calling hours window evening").json()
    by_title = {h["title"]: h for h in hits}
    v1 = next(h for t, h in by_title.items() if t.startswith("BR-COMP-001 v1"))
    v2 = next(h for t, h in by_title.items() if t.startswith("BR-COMP-001 v2"))
    assert v1["trust"] == "outdated" and v1["flags"]
    assert v2["trust"] == "current"


def test_contradiction_is_flagged_not_overwritten(api):
    req = api.new_request("ops", "The collection dashboard is showing incorrect numbers. It shows ₹4,55,700 collected.")
    req = api.say("ops", req["id"], "Actually it shows ₹3,90,000 collected.")
    assert req["context"]["contradictions"][0]["status"] == "open"
    assert req["context"]["slots"]["actual_value"]["value"]["value"] == 455700  # earlier value kept
    assert "Which one is correct" in api.last_agent(req)["content"]
    req = api.say("ops", req["id"], "The new one, ₹3,90,000.")
    assert req["context"]["slots"]["actual_value"]["value"]["value"] == 390000


def test_reopen_after_failed_resolution(api):
    req = api.new_request("ops", "The system is not allowing agents to call customers after 7 PM. Please fix this.")
    req = api.say("ops", req["id"], "All agents from 7 PM IST.")
    assert req["status"] == "resolved"
    req = api.post("ops", f"/api/requests/{req['id']}/confirm-resolution", {"fixed": False, "comment": "Calls are blocked at 6:30 PM too"}).json()
    assert req["status"] == "open" and req["blockers"]


def test_new_information_reopens_investigation(api):
    req = api.new_request("ops", "The system is not allowing agents to call customers after 7 PM. Please fix this.")
    req = api.say("ops", req["id"], "All agents from 7 PM IST.")
    req = api.say("ops", req["id"], "Correction: some agents are blocked from 6:30 pm as well.")
    # the new time contradicts the earlier one, so the agent asks before re-running
    assert "Which one is correct" in api.last_agent(req)["content"]


def test_unsupported_component_is_escalated_honestly(api):
    req = api.new_request("ops", "WhatsApp templates show the wrong customer name in the greeting – it is a bug, the name is incorrect.")
    for _ in range(4):
        if req["status"] != "waiting_for_information":
            break
        req = api.say("ops", req["id"], "All customers since yesterday; it should show their first name.")
    inv = req["investigations"][-1]
    assert inv["kind"] == "unsupported" and inv["status"] == "escalated"
    assert "cannot inspect" in inv["conclusion"] and inv["findings"]
    assert req["status"] == "escalated" and req["owner"]["role"] == "engineer"


def test_task_completion_triggers_requester_validation(api):
    tasks = [t for t in api.get("engineer", "/api/tasks").json() if t["request"] and t["request"]["key"] == "RQ-0002"]
    for t in tasks:
        assert api.patch("engineer", f"/api/tasks/{t['id']}", {"status": "done"}).status_code == 200
    req = api.get("opshead", f"/api/requests/{tasks[0]['request']['id']}").json()
    assert req["status"] == "resolved"
    assert any("validate" in p for p in req["pending_actions"])


def test_dashboard_metrics(api):
    m = api.get("ops", "/api/dashboard/metrics").json()
    for key in ("total_requests", "bugs", "product_requirements", "resolved", "escalated", "pending_approvals", "avg_resolution_hours"):
        assert key in m
