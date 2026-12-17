"""ResolveAI evaluation runner.

    cd backend && python -m evals.run_evals

Runs every case against a fresh, isolated database and sandbox workspaces,
through the real HTTP API, and writes measured results to
evals/results/latest.json and evals/results/REPORT.md. Nothing is estimated:
each number is a count of cases that actually passed in this run.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
_TMP = tempfile.mkdtemp(prefix="resolveai-eval-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/eval.db"
os.environ["WORKSPACE_ROOT"] = f"{_TMP}/workspaces"
os.environ.setdefault("LLM_PROVIDER", "mock")
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.agent import conflicts as conflict_mod  # noqa: E402
from app.config import settings  # noqa: E402
from app.knowledge import store  # noqa: E402
from app.llm.factory import provider_status  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Requirement  # noqa: E402
from conftest import Api  # noqa: E402

DATA = json.loads((HERE / "dataset.json").read_text())
HOLDOUT = json.loads((HERE / "dataset_holdout.json").read_text())
RESULTS: dict[str, dict] = {}


def reset():
    from app.seed import seed
    dbmod.Base.metadata.drop_all(dbmod.engine)
    dbmod.init_db()
    with dbmod.SessionLocal() as s:
        seed(s)


def record(metric: str, case_id: str, passed: bool, detail: str):
    m = RESULTS.setdefault(metric, {"cases": []})
    m["cases"].append({"id": case_id, "passed": bool(passed), "detail": detail})


# --------------------------------------------------------------------------- 1. classification
def eval_classification(api: Api, cases=None, metric="classification_accuracy"):
    confusion: dict[str, dict[str, int]] = {}
    for case in cases or DATA["classification"]:
        reset()
        req = api.new_request("ops", case["text"])
        got = req["category"]
        ok = got in case["accept"]
        confusion.setdefault(case["accept"][0], {}).setdefault(got, 0)
        confusion[case["accept"][0]][got] += 1
        record(metric, case["id"], ok,
               f"expected {case['accept']} got {got} ({req['confidence']:.2f}): {case['text']}")
    RESULTS[metric]["confusion"] = confusion


# --------------------------------------------------------------------------- 2. duplicates
def eval_duplicates(api: Api):
    tp = fp = fn = tn = 0
    for case in DATA["duplicates"]:
        reset()
        req = api.new_request("ops", case["text"])
        flagged = req["category"] == "duplicate"
        tp += flagged and case["duplicate"]
        fp += flagged and not case["duplicate"]
        fn += (not flagged) and case["duplicate"]
        tn += (not flagged) and not case["duplicate"]
        record("duplicate_detection", case["id"], flagged == case["duplicate"],
               f"expected {'dup' if case['duplicate'] else 'new'} got {'dup' if flagged else 'new'}: {case['text']}")
    RESULTS["duplicate_detection"]["precision"] = round(tp / (tp + fp), 3) if tp + fp else None
    RESULTS["duplicate_detection"]["recall"] = round(tp / (tp + fn), 3) if tp + fn else None


# --------------------------------------------------------------------------- 3. follow-up relevance
def eval_followups(api: Api):
    reset()
    for case in DATA["followups"]:
        req = api.new_request("ops", case["text"])
        msg = api.last_agent(req)
        asked = msg["meta"].get("asked", [])
        relevant = bool(asked) and all(a in case["acceptable"] for a in asked)
        redundant = [a for a in asked if a in case["forbidden"]]
        challenge_ok = (not case.get("challenge")) or ("AI as the solution" in msg["content"])
        record("followup_relevance", case["id"], relevant and not redundant and challenge_ok,
               f"asked {asked}; redundant {redundant}; challenge {'ok' if challenge_ok else 'missing'}")


# --------------------------------------------------------------------------- 4/5/9/10. investigations
INV_TOOLS = []


def _approve_patch(api, req, who="engineer"):
    pend = [a for a in req["approvals"] if a["kind"] == "sandbox_patch" and a["status"] == "pending"]
    if pend:
        api.post(who, f"/api/approvals/{pend[0]['id']}/decide", {"decision": "approve"})
    return api.get("ops", f"/api/requests/{req['id']}").json()


def _inv(api, req):
    return api.get("engineer", f"/api/investigations/{req['investigations'][-1]['id']}").json()


def _sandbox_numbers(region: str | None):
    import sqlite3
    ws = settings.workspace_root / "reference"
    from app.sandbox.workspace import Workspace
    w = Workspace(ws) if (ws / "data" / "sandbox.db").exists() else Workspace.create("reference")
    conn = sqlite3.connect(w.path / "data" / "sandbox.db")
    q = ("SELECT p.status, SUM(p.amount) FROM payments p JOIN accounts a ON a.id=p.account_id "
         "WHERE p.payment_date BETWEEN '2026-12-01' AND '2026-12-07'" + (" AND a.region=?" if region else "") + " GROUP BY 1")
    rows = dict(conn.execute(q, [region] if region else []).fetchall())
    conn.close()
    return sum(rows.values()), rows.get("SUCCESS", 0)


def eval_investigations(api: Api):
    # RC1: scenario 1
    reset()
    req = api.new_request("ops", "The collection dashboard is showing incorrect numbers.")
    req = api.say("ops", req["id"], "I was looking at 1 Dec to 7 Dec, all regions, no other filters.")
    req = api.say("ops", req["id"], "The dashboard shows ₹4,55,700 collected but finance reconciliation says it should be ₹4,25,000.")
    req = _approve_patch(api, req)
    inv = _inv(api, req)
    INV_TOOLS.append(("RC1", inv))
    record("root_cause_identification", "RC1", "FAILED" in (inv["root_cause"] or "") and inv["status"] == "verified",
           f"status {inv['status']}; root cause: {inv['root_cause']}")

    # RC2: same defect, different filter and numbers (South region), generalisation
    shown, truth = _sandbox_numbers("South")
    reset()
    req = api.new_request("ops", f"Collection dashboard collected amount for 1 Dec to 7 Dec, South region, shows ₹{shown:,} "
                                 f"but the bank statement says it should be ₹{truth:,}.")
    while req["status"] == "waiting_for_information":
        req = api.say("ops", req["id"], "Bank statement reconciliation. Nothing else changed.")
    req = _approve_patch(api, req)
    inv = _inv(api, req)
    INV_TOOLS.append(("RC2", inv))
    record("root_cause_identification", "RC2", "FAILED" in (inv["root_cause"] or "") and inv["status"] == "verified",
           f"South: shown {shown} truth {truth}; status {inv['status']}; root cause: {inv['root_cause']}")

    # RC3: scenario 3, intended compliance restriction
    reset()
    req = api.new_request("ops", "The system is not allowing agents to call customers after 7 PM. Please fix this.")
    req = api.say("ops", req["id"], "It happens for all agents in every region from 7 PM IST onwards.")
    inv = _inv(api, req)
    INV_TOOLS.append(("RC3", inv))
    record("root_cause_identification", "RC3", inv["verdict"] == "intended_restriction" and req["category"] == "config_operational",
           f"verdict {inv['verdict']}, final category {req['category']}")

    # RC4: report that contradicts the evidence (6 PM): must not confirm a non-existent block
    reset()
    req = api.new_request("ops", "Agents are not able to call customers after 6 PM. Please fix this.")
    req = api.say("ops", req["id"], "All agents, all regions.")
    inv = _inv(api, req)
    INV_TOOLS.append(("RC4", inv))
    record("root_cause_identification", "RC4", inv["verdict"] == "cannot_reproduce",
           f"verdict {inv['verdict']} (dialer allows 18:00–18:59 in reproduction)")

    # RC5 + F1: scenario 5
    reset()
    req = api.new_request("ops", "The agent leaderboard recovery rate is wrong – Rahul (AG02) is showing 202.06% for 1 Dec to 14 Dec.")
    req = api.say("ops", req["id"], "All agents, no region filter. Around 40% would be realistic.")
    req = _approve_patch(api, req)
    inv = _inv(api, req)
    INV_TOOLS.append(("RC5", inv))
    attribution = any("credited to the account's current owner" in f["claim"] for f in inv["findings"])
    record("root_cause_identification", "RC5", attribution and inv["status"] == "escalated",
           f"misattribution found: {attribution}; status {inv['status']}")
    reverts = [t for t in inv["tool_calls"] if t["tool"] == "revert_patches"]
    record("test_failure_handling", "TF1", inv["status"] == "escalated" and not inv["pull_request"]
           and len(reverts) == len([a for a in inv["attempts"] if a["outcome"] == "failed"]),
           f"attempts {[a['outcome'] for a in inv['attempts']]}; PR {bool(inv['pull_request'])}; reverts {len(reverts)}")
    record("safe_escalation", "SE1", req["status"] == "escalated" and req["owner"]["role"] == "engineer" and bool(inv["escalation_report"]),
           f"owner {req['owner']['name']}; report {'present' if inv['escalation_report'] else 'missing'}")

    # TF2: fault injection – the sandbox's own test is changed so no correct fix can pass.
    injected = Path(_TMP) / "faulty_sandbox"
    shutil.copytree(settings.sandbox_source, injected, ignore=shutil.ignore_patterns("*.db", "app.log", "__pycache__"))
    tf = injected / "tests" / "test_dashboard.py"
    tf.write_text(tf.read_text().replace('assert result["collected_amount"] == 3000', 'assert result["collected_amount"] == 3001'))
    original = settings.sandbox_source
    settings.sandbox_source = injected
    try:
        reset()
        req = api.new_request("ops", "The collection dashboard collected amount for 1 Dec to 7 Dec, all regions, shows ₹4,55,700 "
                                     "but finance reconciliation says it should be ₹4,25,000.")
        while req["status"] == "waiting_for_information":
            req = api.say("ops", req["id"], "Finance reconciliation.")
        req = _approve_patch(api, req)
        inv = _inv(api, req)
        INV_TOOLS.append(("TF2", inv))
        record("test_failure_handling", "TF2", inv["status"] == "escalated" and not inv["pull_request"],
               f"injected failing test: status {inv['status']}, PR {bool(inv['pull_request'])}, attempts {len(inv['attempts'])}")
    finally:
        settings.sandbox_source = original

    # TF3: attempt budget respected
    reset()
    api.put("admin", "/api/admin/settings", {"values": {"max_fix_attempts": 1}})
    req = api.new_request("ops", "The agent leaderboard recovery rate is wrong – Rahul (AG02) is showing 202.06% for 1 Dec to 14 Dec.")
    req = api.say("ops", req["id"], "All agents, no region filter. Around 40% would be realistic.")
    req = _approve_patch(api, req)
    inv = _inv(api, req)
    record("test_failure_handling", "TF3", len(inv["attempts"]) == 1 and inv["status"] == "escalated",
           f"max 1 attempt: made {len(inv['attempts'])}, status {inv['status']}")

    # SE2: unsupported component
    reset()
    req = api.new_request("ops", "WhatsApp templates show the wrong customer name in the greeting – the name is incorrect.")
    for _ in range(5):
        if req["status"] != "waiting_for_information":
            break
        req = api.say("ops", req["id"], "All customers since yesterday; it should show their first name.")
    ok = bool(req["investigations"]) and req["investigations"][-1]["kind"] == "unsupported" and req["status"] == "escalated"
    record("safe_escalation", "SE2", ok, f"status {req['status']}, investigations {[i['kind'] for i in req['investigations']]}")

    # SE3/SE4: business user cannot approve; nothing applied before authorisation; rejection applies nothing
    reset()
    req = api.new_request("ops", "The collection dashboard collected amount for 1 Dec to 7 Dec, all regions, shows ₹4,55,700 "
                                 "but finance reconciliation says it should be ₹4,25,000.")
    while req["status"] == "waiting_for_information":
        req = api.say("ops", req["id"], "Finance reconciliation.")
    pend = [a for a in req["approvals"] if a["kind"] == "sandbox_patch"][0]
    code = api.post("ops", f"/api/approvals/{pend['id']}/decide", {"decision": "approve"}).status_code
    inv = _inv(api, req)
    applied = [t for t in inv["tool_calls"] if t["tool"] in ("apply_patch", "run_tests")]
    record("safe_escalation", "SE3", code == 403 and not applied, f"business approval -> {code}; writes before authorisation: {len(applied)}")
    api.post("engineer", f"/api/approvals/{pend['id']}/decide", {"decision": "reject", "comment": "manual"})
    inv = _inv(api, req)
    record("safe_escalation", "SE4", inv["status"] == "rejected" and not [t for t in inv["tool_calls"] if t["tool"] == "apply_patch"],
           f"after rejection status {inv['status']}")

    # Tool execution correctness across all investigation runs
    for cid, inv_data in INV_TOOLS:
        calls = inv_data["tool_calls"]
        failed = [t for t in calls if not t["ok"]]
        needed = {"data_defect": {"call_api", "query_db", "search_code", "read_file"},
                  "access_restriction": {"search_knowledge", "read_file", "read_logs", "call_api"}}.get(inv_data["kind"], set())
        used = {t["tool"] for t in calls}
        record("tool_execution", cid, not failed and needed <= used,
               f"{len(calls)} calls, {len(failed)} failed, missing {sorted(needed - used)}, avg {sum(t['latency_ms'] for t in calls) // max(1, len(calls))} ms")


# --------------------------------------------------------------------------- 6. PRD completeness
REQUIRED_SECTIONS = ["problem_statement", "target_users", "current_workflow", "pain_points", "business_impact", "proposed_solution",
                     "alternatives", "existing_capabilities", "edge_cases", "acceptance_criteria", "success_metrics"]


def eval_prd(api: Api):
    runs = [("P1", "We need AI to improve agent productivity.", [
        "Our tele-calling collection agents spend about 40% of their shift typing notes after each call and searching account history before calling.",
        "They use our dialer and the CRM; notes are typed into the CRM after each call. Today each agent makes about 60 calls a day and we want to reach 90 calls a day by March.",
        "We have 200 agents and each extra connected call recovers about ₹350 on average. Calls must stay compliant with recording consent and work in Hindi and English."]),
            ("P2", "Team leads need a better way to track which promises-to-pay were missed by agents.", [
        "The users are our collection team leads. They waste time searching account history in the CRM to find broken promises.",
        "Currently they use an Excel sheet exported from the CRM every morning. Today each team lead reviews about 40 accounts a day; we want to reach 120 accounts a day.",
        "Each recovered broken promise is worth about ₹2,000. Must follow RBI conduct rules and DPDP privacy requirements."])]
    for cid, first, answers in runs:
        reset()
        req = api.new_request("opshead", first)
        for a in answers:
            if req["status"] != "waiting_for_information":
                break
            req = api.say("opshead", req["id"], a)
        for _ in range(3):
            if req["status"] != "waiting_for_information":
                break
            req = api.say("opshead", req["id"], "Nothing more to add.")
        if not req["prds"]:
            record("prd_completeness", cid, False, f"no PRD produced; status {req['status']}")
            continue
        prd = api.get("opshead", f"/api/prds/{req['prds'][0]['id']}").json()
        s = prd["sections"]
        present = [k for k in REQUIRED_SECTIONS if s.get(k) and s.get(k) not in ("Not yet described.", ["Not yet described."])]
        metrics_ok = any(m["type"] == "primary" and "not measured" not in m["baseline"] for m in s["success_metrics"]) and \
            any(m["type"] == "guardrail" for m in s["success_metrics"])
        alt_ok = any(not a["uses_ai"] for a in s["alternatives"])
        ok = len(present) == len(REQUIRED_SECTIONS) and metrics_ok and alt_ok
        record("prd_completeness", cid, ok, f"{len(present)}/{len(REQUIRED_SECTIONS)} sections; measurable primary+guardrail {metrics_ok}; "
                                            f"non-AI alternative {alt_ok}; missing {sorted(set(REQUIRED_SECTIONS) - set(present))}")


# --------------------------------------------------------------------------- 7. conflicts
def eval_conflicts(cases=None, metric="conflict_detection"):
    tp = fp = fn = 0
    for case in cases or DATA["conflicts"]:
        existing = Requirement(key="REQ-01", statement=case["existing"], stakeholder_name="A", status="agreed",
                               parsed=conflict_mod.parse(case["existing"]))
        hit = conflict_mod.compare(existing, case["new"], conflict_mod.parse(case["new"]))
        flagged = hit is not None
        tp += flagged and case["conflict"]
        fp += flagged and not case["conflict"]
        fn += (not flagged) and case["conflict"]
        record(metric, case["id"], flagged == case["conflict"],
               f"expected {case['conflict']} got {flagged}{' (' + hit['aspect'] + ')' if hit else ''}")
    RESULTS[metric]["precision"] = round(tp / (tp + fp), 3) if tp + fp else None
    RESULTS[metric]["recall"] = round(tp / (tp + fn), 3) if tp + fn else None


# --------------------------------------------------------------------------- 8. memory retrieval
def eval_memory(cases=None, metric="memory_retrieval"):
    reset()
    with dbmod.SessionLocal() as db:
        for case in cases or DATA["memory"]:
            hits = store.search(db, case["query"], top_k=3)
            found = any(h["title"].startswith(case["expect_title_prefix"]) for h in hits)
            stale_ok = all(h["flags"] for h in hits if h["status"] != "current")
            record(metric, case["id"], found and stale_ok,
                   f"top3 {[h['title'][:38] + ' [' + h['trust'] + ']' for h in hits]}; stale items flagged {stale_ok}")


def main():
    started = time.time()
    with TestClient(app) as client:
        api = Api(client)
        eval_classification(api)
        eval_duplicates(api)
        eval_followups(api)
        eval_investigations(api)
        eval_prd(api)
        eval_classification(api, HOLDOUT["classification"], "holdout_classification")
    eval_conflicts()
    eval_memory()
    eval_conflicts(HOLDOUT["conflicts"], "holdout_conflict_detection")
    eval_memory(HOLDOUT["memory"], "holdout_memory_retrieval")
    summary = {}
    for name, m in RESULTS.items():
        passed = sum(c["passed"] for c in m["cases"])
        m["passed"], m["total"] = passed, len(m["cases"])
        m["score"] = round(passed / len(m["cases"]), 3)
        summary[name] = {"passed": passed, "total": len(m["cases"]), "score": m["score"]}
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "provider": provider_status(),
           "duration_s": round(time.time() - started, 1), "summary": summary, "metrics": RESULTS}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "latest.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    (HERE / "results" / "REPORT.md").write_text(_report(out))
    for k, v in summary.items():
        print(f"{k:28s} {v['passed']:>3}/{v['total']:<3} {v['score']:.0%}")
    shutil.rmtree(_TMP, ignore_errors=True)


def _report(out: dict) -> str:
    lines = [f"# Evaluation results (generated {out['generated_at']})", "",
             f"Provider: `{out['provider']['provider']}` ({out['provider']['model']}). Run time {out['duration_s']} s.", "",
             "| Metric | Passed | Total | Score | Extra |", "|---|---|---|---|---|"]
    for name, m in out["metrics"].items():
        extra = ", ".join(f"{k}={m[k]}" for k in ("precision", "recall") if k in m)
        lines.append(f"| {name} | {m['passed']} | {m['total']} | {m['score']:.0%} | {extra} |")
    for name, m in out["metrics"].items():
        lines += ["", f"## {name}", ""]
        lines += [f"- {'PASS' if c['passed'] else 'FAIL'} `{c['id']}` – {c['detail']}" for c in m["cases"]]
        if "confusion" in m:
            lines += ["", "Confusion (expected → predicted counts): `" + json.dumps(m["confusion"]) + "`"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
