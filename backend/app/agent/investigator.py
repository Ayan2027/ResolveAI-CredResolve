"""Autonomous investigation of bugs and blocked actions in the sandbox.

Flow for a data defect
  1. Gather evidence with tools: knowledge, API reproduction, code location,
     schema, ground-truth queries, logs.
  2. Form hypotheses with a prior and an evidence cost; test the cheapest
     well-supported one first.
  3. Propose a patch; wait for Engineer/Admin authorisation of sandbox writes.
  4. Fix loop: baseline tests → apply → tests → compare. Success needs the
     target tests to pass AND no regressions. The harness decides success from
     real pytest results; nothing (including an LLM) can claim it.
  5. On failure: read the failing assertions, revisit the hypothesis, gather
     more evidence, try the next safe hypothesis, else revert and escalate.
"""
import itertools
import json
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..knowledge import store
from ..models import (Approval, Category, Investigation, PullRequest, Request, RequestStatus, Role, User)
from ..sandbox.workspace import Workspace
from ..tools import fix_patterns
from ..tools.registry import ToolContext, execute
from ..util import clone, fmt_inr, now_iso
from . import classifier, gathering, nlu
from .runtime import get_runtime_setting


# --------------------------------------------------------------------------- helpers
def _step(inv: Investigation, phase: str, title: str, detail: str = "", calls: list | None = None) -> None:
    steps = clone(inv.steps) or []
    steps.append({"phase": phase, "title": title, "detail": detail, "tool_call_ids": calls or [], "at": now_iso()})
    inv.steps = steps


def _finding(inv: Investigation, claim: str, calls: list | None = None, kind: str = "observation") -> None:
    findings = clone(inv.findings) or []
    findings.append({"claim": claim, "evidence": calls or [], "kind": kind})
    inv.findings = findings


def _set_state(inv: Investigation, **kw) -> None:
    st = clone(inv.state) or {}
    st.update(kw)
    inv.state = st


def _ctx(db: Session, inv: Investigation, authorised: bool = False) -> ToolContext:
    return ToolContext(db=db, investigation=inv, workspace=Workspace(inv.workspace), request_id=inv.request_id,
                       sandbox_write_authorised=authorised)


def _engineer(db: Session) -> User | None:
    return db.scalars(select(User).where(User.role == Role.ENGINEER, User.active.is_(True)).order_by(User.id)).first()


def _pending(req: Request, add: str | None = None, remove_prefix: str | None = None) -> None:
    items = [p for p in (req.pending_actions or []) if not (remove_prefix and p.startswith(remove_prefix))]
    if add and add not in items:
        items.append(add)
    req.pending_actions = items


def _assertion_pairs(message: str) -> list[tuple[float, float]]:
    pairs = []
    for got, exp in re.findall(r"assert\s+(-?\d+(?:\.\d+)?)\s*==\s*(-?\d+(?:\.\d+)?)", message):
        pairs.append((float(got), float(exp)))
    return pairs


def decide_kind(ctx: dict, profile: str) -> tuple[str, str | None]:
    comp = gathering.slot_value(ctx, "component") or nlu.primary_component(ctx.get("original_text", ""))
    if profile == "access_restriction":
        return "access_restriction", "dialer" if "call" in (gathering.slot_value(ctx, "action") or "") else comp
    if profile == "data_mismatch" and comp in nlu.SANDBOX_COMPONENTS:
        return "data_defect", comp
    return "unsupported", comp


# --------------------------------------------------------------------------- entry
def start(db: Session, req: Request, provider) -> Investigation:
    profile = req.context.get("profile", "generic_bug")
    kind, comp = decide_kind(req.context, profile)
    inv = Investigation(request_id=req.id, kind=kind, component=comp, status="running")
    db.add(inv)
    db.flush()
    req.status = RequestStatus.INVESTIGATING
    audit.log(db, category="decision", action="investigation_started", request_id=req.id,
              detail=f"Investigation #{inv.id} ({kind}) on component '{comp}'", data={"investigation_id": inv.id})
    if kind == "unsupported":
        _unsupported(db, req, inv)
        return inv
    ws = Workspace.create(f"inv-{inv.id}")
    inv.workspace = str(ws.path)
    _step(inv, "setup", "Created isolated sandbox workspace",
          "Private copy of the Collectly sandbox with a freshly seeded database and log. Production is not reachable from here.")
    if kind == "access_restriction":
        _investigate_restriction(db, req, inv)
    else:
        _investigate_data_defect(db, req, inv, provider)
    db.flush()
    return inv


# --------------------------------------------------------------------------- unsupported
def _unsupported(db: Session, req: Request, inv: Investigation) -> None:
    hits = store.search(db, req.description, kinds=["resolved_issue", "product_doc", "business_rule"], top_k=3)
    _step(inv, "evidence", "Searched knowledge base", "; ".join(f"{h['title']} ({h['score']})" for h in hits) or "no matches")
    for line in gathering.summary_lines(req.context, req.context.get("profile", "generic_bug")):
        _finding(inv, f"Reported: {line}", kind="comparison")
    for h in hits[:2]:
        _finding(inv, f"Possibly related knowledge: '{h['title']}' (similarity {h['score']}, {h['trust']})", kind="rule")
    inv.status = "escalated"
    inv.conclusion = (f"There is no authorised integration for '{inv.component or 'this area'}' in this environment, "
                      "so I cannot inspect its logs, APIs, data or code. I have not guessed a root cause.")
    inv.escalation_reason = "No authorised tooling for the affected component"
    inv.next_action = "Engineering to investigate manually using the gathered context."
    _escalate_request(db, req, inv)


# --------------------------------------------------------------------------- access restriction
def _investigate_restriction(db: Session, req: Request, inv: Investigation) -> None:
    ctx = _ctx(db, inv)
    c = req.context
    observed = gathering.slot_value(c, "observed_time") or "19:00"
    rules = execute(ctx, "search_knowledge", "Find business rules about calling hours / contact restrictions",
                    query=f"{req.description} calling hours contact window customer call time restriction",
                    kinds=["business_rule"], top_k=5)
    current = [r for r in rules["results"] if r["trust"] == "current" and r["data"].get("window_end")]
    stale = [r for r in rules["results"] if r["trust"] != "current" and r["data"].get("window_end")]
    _step(inv, "evidence", "Checked business rules before assuming a defect",
          f"{len(current)} current and {len(stale)} non-current calling-window rule(s) found.", [rules["_tool_call_id"]])
    for r in stale:
        _finding(inv, f"Ignored as evidence: '{r['title']}' – {'; '.join(r['flags'])}", [rules["_tool_call_id"]], "rule")
    rule = current[0] if current else None
    if rule:
        _finding(inv, f"Current rule {rule['rule_key']} v{rule['version']} (from {rule['valid_from']}): calls allowed "
                      f"{rule['data']['window_start']}–{rule['data']['window_end']} {rule['data'].get('timezone', '')}.",
                 [rules["_tool_call_id"]], "rule")

    code = execute(ctx, "search_code", "Locate where the calling window is enforced and configured",
                   pattern=r"window_end|window_start|calling_window", glob="**/*.*")
    files = sorted({h["file"] for h in code.get("hits", [])})
    _step(inv, "evidence", "Located enforcement code and configuration", ", ".join(files), [code["_tool_call_id"]])
    cfg_file = next((f for f in files if f.endswith(".json")), None)
    config = {}
    calls = [code["_tool_call_id"]]
    if cfg_file:
        cfg = execute(ctx, "read_file", "Read the calling policy configuration", path=cfg_file)
        calls.append(cfg["_tool_call_id"])
        raw = "\n".join(line[6:] for line in cfg.get("content", "").splitlines())
        try:
            config = json.loads(raw)
        except json.JSONDecodeError:
            config = {}
        _finding(inv, f"{cfg_file}: window {config.get('window_start')}–{config.get('window_end')} "
                      f"{config.get('timezone')}, owner '{config.get('owner')}', source rule {config.get('source_rule')}.",
                 [cfg["_tool_call_id"]], "comparison")

    logs = execute(ctx, "read_logs", "Look for blocked call attempts in the application log", contains=["call_blocked"], limit=8)
    times = re.findall(r"local_time=(\d\d:\d\d)", " ".join(logs.get("lines", [])))
    _step(inv, "evidence", "Read dialer logs", f"{logs.get('total_matches', 0)} blocked attempts; sample local times: "
                                                f"{', '.join(times[:6])}", [logs["_tool_call_id"]])
    if logs.get("total_matches"):
        reasons = sorted(set(re.findall(r"reason=(\w+)", " ".join(logs["lines"]))))
        _finding(inv, f"{logs['total_matches']} call attempts were blocked; reasons: {', '.join(reasons)}; "
                      f"earliest sampled block at {min(times) if times else 'n/a'}.", [logs["_tool_call_id"]], "comparison")

    # Reproduce at the boundary and around the reported time.
    end = config.get("window_end") or (rule["data"]["window_end"] if rule else "19:00")
    day = "2026-12-10"
    probes = sorted({_shift(end, -1), end, _shift(observed, -5), _shift(observed, 5)})
    results = {}
    for t in probes:
        r = execute(ctx, "call_api", f"Reproduce: can an agent call at {t}?", path=f"/api/dialer/can-call?at={day}T{t}:00")
        body = r.get("body", {})
        results[t] = body.get("allowed")
        calls.append(r["_tool_call_id"])
    repro = ", ".join(f"{t} → {'allowed' if a else 'blocked'}" for t, a in results.items())
    _step(inv, "reproduce", "Reproduced dialer behaviour at the reported time and the window boundary", repro, calls[-len(probes):])
    _finding(inv, f"Reproduced through the dialer API: {repro}.", calls[-len(probes):], "comparison")

    blocked_inside = [t for t, a in results.items() if a is False and config.get("window_start", "00:00") <= t < end]
    rule_end = rule["data"]["window_end"] if rule else None
    cfg_matches_rule = bool(rule and config and config.get("window_start") == rule["data"]["window_start"]
                            and config.get("window_end") == rule_end)
    reported_outside = observed >= end

    if blocked_inside:
        verdict, category, conf = "bug", Category.BUG, 0.85
        explanation = (f"Calls are blocked at {', '.join(blocked_inside)}, which is inside the configured window "
                       f"{config.get('window_start')}–{end}. The enforcement code does not match its configuration.")
        inv.next_action = "Investigate dialer guard code; engineer assigned."
    elif rule and not cfg_matches_rule:
        verdict, category, conf = "misconfiguration", Category.CONFIG, 0.8
        explanation = (f"The dialer config ({config.get('window_start')}–{config.get('window_end')}) does not match the current "
                       f"rule {rule['rule_key']} ({rule['data']['window_start']}–{rule_end}). This is a configuration issue.")
        inv.next_action = (f"Change {cfg_file} to match {rule['rule_key']}. The file is owned by Compliance, so the change needs "
                           "Compliance approval; ResolveAI has not modified it.")
    elif rule and cfg_matches_rule and reported_outside:
        verdict, category, conf = "intended_restriction", Category.CONFIG, 0.9
        explanation = (f"Not a defect. Calls after {end} IST are blocked on purpose: the dialer enforces compliance rule "
                       f"{rule['rule_key']} (calls only {rule['data']['window_start']}–{rule_end}), the config matches the rule, "
                       f"and the system behaved exactly as configured in every reproduction.")
        inv.next_action = ("No code change. If the business needs evening calling, that is a policy change: raise it with "
                           "Compliance, who own BR-COMP-001. ResolveAI will not change the window.")
    elif not rule:
        verdict, category, conf = "unconfirmed_policy", Category.CONFIG, 0.55
        explanation = "The block is configured, but I found no current business rule that justifies it, so I cannot confirm the policy."
        inv.next_action = "Ask the policy owner to confirm the intended calling window."
    else:
        verdict, category, conf = "cannot_reproduce", Category.CONFIG, 0.5
        explanation = f"Reported time {observed} is inside the window and the dialer allowed calls there in reproduction."
        inv.next_action = "Ask the requester for a specific failing call (account, agent, timestamp)."

    alternatives = [{"category": Category.BUG, "confidence": round(1 - conf, 2)}] if category != Category.BUG else \
        [{"category": Category.CONFIG, "confidence": round(1 - conf, 2)}]
    classifier.record(db, req, {"category": category, "confidence": conf, "explanation": explanation,
                                "evidence": [f["claim"] for f in inv.findings][-5:], "alternatives": alternatives},
                      source="investigation", stage="final")
    inv.root_cause = explanation
    inv.conclusion = explanation
    _set_state(inv, verdict=verdict)
    _step(inv, "conclusion", f"Verdict: {verdict.replace('_', ' ')}", explanation)
    if verdict == "intended_restriction":
        inv.status = "concluded"
        req.status = RequestStatus.RESOLVED
        req.resolved_at = datetime.now().astimezone()
        _pending(req, "Requester to confirm the explanation (or reopen with new information)")
        _pending(req, "Optional: raise a policy-change request with Compliance if evening calling is needed")
        store.add_item(db, kind="resolved_issue", title=f"{req.key}: {nlu.short(req.description, 80)}",
                       content=f"Resolution: {explanation}", tags=["dialer", "compliance", "calling window"],
                       data={"request_id": req.id, "category": category, "resolution": "no_change_required"})
    elif verdict == "bug":
        inv.status = "escalated"
        inv.escalation_reason = "Defect in enforcement code; no automated fix pattern for this class"
        _escalate_request(db, req, inv)
    else:
        inv.status = "concluded"
        req.status = RequestStatus.WAITING_INFO if verdict in ("cannot_reproduce", "unconfirmed_policy") else RequestStatus.WAITING_APPROVAL
        _pending(req, inv.next_action)
    audit.log(db, category="decision", action="investigation_concluded", request_id=req.id,
              detail=f"{verdict}: {explanation}", data={"investigation_id": inv.id})


def _shift(hhmm: str, minutes: int) -> str:
    t = datetime.strptime(hhmm, "%H:%M") + timedelta(minutes=minutes)
    return t.strftime("%H:%M")


# --------------------------------------------------------------------------- data defect
def _investigate_data_defect(db: Session, req: Request, inv: Investigation, provider) -> None:
    ctx = _ctx(db, inv)
    c = req.context
    rng = gathering.slot_value(c, "date_range") or {"from": "2026-12-01", "to": "2026-12-14"}
    filters = gathering.slot_value(c, "filters") or {"region": "ALL"}
    region = None if filters.get("region") in (None, "ALL") else filters["region"]
    actual = (gathering.slot_value(c, "actual_value") or {}).get("value")
    expected = (gathering.slot_value(c, "expected_value") or {}).get("value")
    if not gathering.slot_value(c, "date_range"):
        _finding(inv, "Assumption: no date range given, using the sandbox data window 2026-12-01..2026-12-14", kind="assumption")

    kb = execute(ctx, "search_knowledge", "Look for similar past issues and relevant metric definitions",
                 query=f"{req.description} {gathering.slot_value(c, 'metric', '')}", top_k=5)
    useful = [r for r in kb["results"] if r["score"] >= 0.2]
    _step(inv, "evidence", "Searched knowledge base for similar issues and definitions",
          "; ".join(f"{r['title']} [{r['trust']}] ({r['score']})" for r in useful) or "nothing relevant", [kb["_tool_call_id"]])
    for r in useful:
        if r["trust"] != "current":
            _finding(inv, f"Not used as truth: '{r['title']}' – {'; '.join(r['flags'])}", [kb["_tool_call_id"]], "rule")

    eps = execute(ctx, "discover_endpoints", "Find the API endpoint that serves the affected screen")
    endpoint = next((e for e in eps.get("endpoints", []) if inv.component in e["path"]), None)
    if not endpoint:
        inv.status = "escalated"
        inv.escalation_reason = f"No endpoint found for component {inv.component}"
        _escalate_request(db, req, inv)
        return
    path = f"{endpoint['path']}?from={rng['from']}&to={rng['to']}" + (f"&region={region}" if region and "region" in endpoint["params"] else "")
    api = execute(ctx, "call_api", "Reproduce what the screen shows with the requester's parameters", path=path)
    body = api.get("body", {})
    _step(inv, "reproduce", f"Called {endpoint['path']} with the requester's filters", json.dumps(body)[:400],
          [eps["_tool_call_id"], api["_tool_call_id"]])

    handler = endpoint["operation"].split("_api_")[0]
    loc = execute(ctx, "search_code", "Find the API handler", pattern=rf"def {handler}\(")
    api_file = loc["hits"][0]["file"] if loc.get("hits") else "collectly/api.py"
    src = execute(ctx, "read_file", "Read the API handler", path=api_file)
    m = re.search(rf"def {handler}\(.*?\n(.*?)(?:\n@app|\Z)", src.get("content", ""), re.S)
    service_fn = None
    if m:
        calls_in = re.findall(r"(\w+)\(conn", m.group(1))
        service_fn = calls_in[0] if calls_in else None
    svc_loc = execute(ctx, "search_code", "Find the service function behind the endpoint", pattern=rf"def {service_fn}\(") if service_fn else {"hits": []}
    service_file = svc_loc["hits"][0]["file"] if svc_loc.get("hits") else None
    svc_src = execute(ctx, "read_file", "Read the service implementation", path=service_file) if service_file else {}
    _step(inv, "evidence", "Traced endpoint to code", f"{endpoint['path']} → {api_file}:{handler}() → {service_file}:{service_fn}()",
          [loc["_tool_call_id"], src["_tool_call_id"]] + ([svc_loc["_tool_call_id"], svc_src["_tool_call_id"]] if service_file else []))
    schema = execute(ctx, "query_db", "Introspect the database schema", sql="SELECT name, sql FROM sqlite_master WHERE type='table'")
    _set_state(inv, endpoint=endpoint, api_path=path, service_file=service_file, service_fn=service_fn,
               date_from=rng["from"], date_to=rng["to"], region=region, expected=expected, actual=actual,
               api_body=body, schema_call=schema["_tool_call_id"])

    if inv.component == "dashboard":
        _diagnose_dashboard(db, req, inv, ctx, body, rng, region, actual, expected, api["_tool_call_id"])
    elif inv.component == "leaderboard":
        _diagnose_leaderboard(db, req, inv, ctx, body, svc_src.get("content", ""), api["_tool_call_id"], schema)
    if not provider.is_mock:
        _llm_review_hypotheses(provider, db, req, inv, ctx)
    _propose_next(db, req, inv)


def _diagnose_dashboard(db, req, inv, ctx, body, rng, region, actual, expected, api_call_id) -> None:
    api_value = body.get("collected_amount")
    if actual is not None:
        same = abs(float(actual) - float(api_value or 0)) < 1
        _finding(inv, f"API returns collected {fmt_inr(api_value)}; requester saw {fmt_inr(actual)} – "
                      f"{'reproduced exactly' if same else 'NOT the same number, parameters may differ'}.", [api_call_id], "comparison")
    join = " JOIN accounts a ON a.id = p.account_id" if region else ""
    where = " AND a.region = ?" if region else ""
    params = [rng["from"], rng["to"]] + ([region] if region else [])
    q = execute(ctx, "query_db", "Ground truth: payments in the window broken down by status",
                sql=f"SELECT p.status, COUNT(*) AS n, SUM(p.amount) AS amount FROM payments p{join} "
                    f"WHERE p.payment_date BETWEEN ? AND ?{where} GROUP BY p.status ORDER BY p.status", params=params)
    by_status = {r["status"]: r["amount"] or 0 for r in q.get("rows", [])}
    counts = {r["status"]: r["n"] for r in q.get("rows", [])}
    _step(inv, "evidence", "Queried the payments table directly",
          ", ".join(f"{s}: {counts[s]} rows, {fmt_inr(a)}" for s, a in by_status.items()), [q["_tool_call_id"]])
    # Differential diagnosis: which set of statuses does the API total correspond to?
    matches, expected_match = [], []
    statuses = sorted(by_status)
    for n in range(1, len(statuses) + 1):
        for combo in itertools.combinations(statuses, n):
            total = sum(by_status[s] for s in combo)
            if api_value is not None and abs(total - api_value) < 1:
                matches.append(combo)
            if expected is not None and abs(total - float(expected)) < 1:
                expected_match.append(combo)
    calls = [api_call_id, q["_tool_call_id"]]
    if matches:
        combo = max(matches, key=len)
        _finding(inv, f"The API total {fmt_inr(api_value)} equals the sum of payments with status {' + '.join(combo)}.", calls, "comparison")
    if expected_match:
        _finding(inv, f"The requester's expected {fmt_inr(expected)} equals the sum of {' + '.join(expected_match[0])} payments only.", calls, "comparison")
    non_success = [s for s in (max(matches, key=len) if matches else ()) if s != "SUCCESS"]
    log_calls = []
    for s in non_success:
        pattern = ["new_status=REVERSED"] if s == "REVERSED" else ["status=FAILED"]
        lg = execute(ctx, "read_logs", f"Look for {s} payments in the log", contains=pattern,
                     date_from=rng["from"], date_to=rng["to"], limit=5)
        log_calls.append(lg["_tool_call_id"])
        _finding(inv, f"Log has {lg.get('total_matches', 0)} {s} payment events in the window "
                      f"(e.g. {nlu.short(lg['lines'][0], 120) if lg.get('lines') else 'none'}).", [lg["_tool_call_id"]])
    hyps = []
    if non_success:
        prior = 0.9 if expected_match and expected_match[0] == ("SUCCESS",) else 0.65
        hyps.append({"id": "H1", "statement": f"The dashboard aggregate counts {', '.join(non_success)} payments as collected money.",
                     "pattern": "exclude_non_success", "params": {"table": "payments"}, "prior": prior, "cost": 1,
                     "evidence": calls + log_calls, "status": "candidate"})
    else:
        hyps.append({"id": "H1", "statement": "Discrepancy not explained by payment status; needs manual analysis.",
                     "pattern": None, "params": {}, "prior": 0.2, "cost": 5, "evidence": calls, "status": "candidate"})
    inv.hypotheses = hyps


def _diagnose_leaderboard(db, req, inv, ctx, body, service_src, api_call_id, schema) -> None:
    rows = body.get("rows", [])
    over = [r for r in rows if r.get("recovery_rate_pct", 0) > 100]
    entity = (gathering.slot_value(req.context, "actual_value") or {}).get("entity")
    _finding(inv, "Leaderboard rates: " + ", ".join(f"{r['agent_id']} {r['recovery_rate_pct']}%" for r in rows), [api_call_id])
    if over:
        _finding(inv, f"{len(over)} agent(s) above 100%: " + ", ".join(f"{r['agent_name']} ({r['agent_id']}) {r['recovery_rate_pct']}%" for r in over)
                 + " – impossible under the metric definition.", [api_call_id], "comparison")
    rule = execute(ctx, "search_knowledge", "Check the business definition of recovery rate",
                   query="recovery rate definition agent credit collected leaderboard", kinds=["business_rule"], top_k=3)
    formula = re.search(r"round\((\w+) / (\w+) \* 100, 2\)", service_src)
    hyps = [{"id": "H1", "statement": "The recovery-rate formula is unbounded, so values can exceed 100%.",
             "pattern": "bound_ratio", "params": {}, "prior": 0.55 if (over and formula) else 0.2, "cost": 1,
             "evidence": [api_call_id], "status": "candidate"},
            {"id": "H2", "statement": "Payments are credited to the wrong agent (attribution), inflating some agents and deflating others.",
             "pattern": "attribute_to_actor", "params": {}, "prior": 0.35, "cost": 3,
             "evidence": [rule["_tool_call_id"]], "status": "candidate",
             "note": "Needs payment-level attribution analysis (deferred: more expensive)."}]
    if formula:
        _finding(inv, f"Service computes `round({formula.group(1)} / {formula.group(2)} * 100, 2)` with no bound.", [], "observation")
    inv.hypotheses = hyps
    _set_state(inv, schema_sql={r["name"]: r["sql"] for r in schema.get("rows", [])}, rule_call=rule["_tool_call_id"])


def _ranked(inv: Investigation) -> list[dict]:
    cands = [h for h in inv.hypotheses if h["status"] == "candidate" and h.get("pattern")]
    return sorted(cands, key=lambda h: h["prior"] / h["cost"], reverse=True)


def _build_patch(inv: Investigation, hyp: dict, ws: Workspace) -> fix_patterns.PatchProposal | None:
    st = inv.state
    path = st.get("service_file")
    if not path:
        return None
    if hyp.get("llm_patch"):
        return fix_patterns.PatchProposal("llm", hyp["llm_patch"]["path"], hyp["llm_patch"]["new_content"],
                                          hyp["llm_patch"].get("summary", "LLM-proposed change"))
    source = (ws.path / path).read_text(encoding="utf-8")
    p = hyp["pattern"]
    if p == "exclude_non_success":
        return fix_patterns.exclude_non_success(source, path, **hyp["params"])
    if p == "bound_ratio":
        return fix_patterns.bound_ratio(source, path)
    if p in ("attribute_to_actor", "attribute_to_actor_with_fallback"):
        params = hyp.get("params") or {}
        if not params.get("actor_column"):
            return None
        return fix_patterns.attribute_to_actor(source, path, params["owner_expr"], params["actor_column"],
                                               fallback_to_owner=p.endswith("fallback"))
    return None


def _propose_next(db: Session, req: Request, inv: Investigation) -> None:
    """Pick the best candidate hypothesis and ask for authorisation to test its patch."""
    ws = Workspace(inv.workspace)
    for hyp in _ranked(inv):
        proposal = _build_patch(inv, hyp, ws)
        if proposal is None:
            _mark(inv, hyp["id"], "refuted", "fix pattern does not apply to the located code")
            continue
        from ..sandbox.workspace import unified_diff
        diff = unified_diff(proposal.path, (ws.path / proposal.path).read_text(encoding="utf-8"), proposal.new_content)
        inv.root_cause = hyp["statement"]
        _mark(inv, hyp["id"], "selected")
        _set_state(inv, proposal={"hypothesis": hyp["id"], "pattern": proposal.pattern, "path": proposal.path,
                                  "summary": proposal.summary, "diff": diff})
        _step(inv, "hypothesis", f"Most likely root cause ({hyp['id']}): {hyp['statement']}",
              f"Chosen by evidence/cost ranking (prior {hyp['prior']}, cost {hyp['cost']}). Proposed change: {proposal.summary}",
              hyp.get("evidence", []))
        classifier.record(db, req, {"category": Category.BUG, "confidence": min(0.95, 0.5 + hyp["prior"] / 2),
                                    "explanation": f"Evidence supports a defect: {hyp['statement']}",
                                    "evidence": [f["claim"] for f in inv.findings][-4:],
                                    "alternatives": [{"category": Category.CONFIG, "confidence": 0.05}]},
                          source="investigation", stage="evidence-backed")
        need = get_runtime_setting(db, "require_approval_for_sandbox_patch")
        if need and not inv.state.get("authorised_by"):
            appr = Approval(request_id=req.id, kind="sandbox_patch", target_type="investigation", target_id=inv.id,
                            title=f"Authorise sandbox patch & test run for {req.key}",
                            summary=(f"Root cause hypothesis: {hyp['statement']}\nChange: {proposal.summary}\n"
                                     f"Scope: apply to the isolated workspace only, run the sandbox test suite, up to "
                                     f"{get_runtime_setting(db, 'max_fix_attempts')} attempts. No production access."),
                            required_roles=[Role.ENGINEER, Role.ADMIN], payload={"diff": diff, "path": proposal.path})
            db.add(appr)
            db.flush()
            inv.status = "awaiting_approval"
            req.status = RequestStatus.WAITING_APPROVAL
            _pending(req, f"Engineer/Admin to authorise sandbox patch (approval #{appr.id})")
            audit.log(db, category="approval", action="approval_requested", request_id=req.id,
                      detail=f"Sandbox patch authorisation requested (#{appr.id}) – proposed, not executed",
                      data={"approval_id": appr.id})
            return
        run_fix_loop(db, req, inv, authorised_by=inv.state.get("authorised_by", "auto (approval not required by settings)"))
        return
    inv.status = "escalated"
    inv.escalation_reason = "No hypothesis produced an applicable fix"
    _escalate_request(db, req, inv)


def _mark(inv: Investigation, hid: str, status: str, reason: str = "") -> None:
    hyps = clone(inv.hypotheses)
    for h in hyps:
        if h["id"] == hid:
            h["status"] = status
            if reason:
                h["reason"] = reason
    inv.hypotheses = hyps


# --------------------------------------------------------------------------- fix loop
def authorise_and_run(db: Session, req: Request, inv: Investigation, user: User) -> None:
    _set_state(inv, authorised_by=f"{user.name} ({user.role})")
    _pending(req, remove_prefix="Engineer/Admin to authorise sandbox patch")
    run_fix_loop(db, req, inv, authorised_by=f"{user.name} ({user.role})")


def _test_index(result: dict) -> dict:
    return {t["id"]: t for t in result.get("tests", [])}


def run_fix_loop(db: Session, req: Request, inv: Investigation, authorised_by: str) -> None:
    ctx = _ctx(db, inv, authorised=True)
    max_attempts = int(get_runtime_setting(db, "max_fix_attempts"))
    req.status = RequestStatus.TESTING
    inv.status = "testing"
    baseline = inv.state.get("baseline")
    if not baseline:
        b = execute(ctx, "run_tests", "Baseline: run the full sandbox suite before changing anything")
        baseline = {"tests": b.get("tests", []), "passed": b.get("passed"), "failed": b.get("failed"), "call": b["_tool_call_id"]}
        _set_state(inv, baseline=baseline)
        failing = [t["id"] for t in baseline["tests"] if t["outcome"] != "passed"]
        _step(inv, "test", "Baseline test run (before any change)",
              f"{baseline['passed']} passed, {baseline['failed']} failed: {', '.join(failing) or 'none'}", [b["_tool_call_id"]])
    base_idx = _test_index(baseline)
    module = (inv.state.get("service_file") or "").rsplit("/", 1)[-1].replace(".py", "")

    while len(inv.attempts or []) < max_attempts:
        proposal = inv.state.get("proposal")
        if not proposal:
            break
        hyp = next(h for h in inv.hypotheses if h["id"] == proposal["hypothesis"])
        built = _build_patch(inv, hyp, ctx.workspace)
        if built is None:
            _mark(inv, hyp["id"], "refuted", "patch no longer applies")
            if not _select_next(db, req, inv):
                break
            continue
        n = len(inv.attempts or []) + 1
        applied = execute(ctx, "apply_patch", f"Attempt {n}: apply {built.pattern} in sandbox workspace",
                          path=built.path, new_content=built.new_content)
        if not applied.get("_ok"):
            _mark(inv, hyp["id"], "refuted", applied.get("error", "apply failed"))
            if not _select_next(db, req, inv):
                break
            continue
        after = execute(ctx, "run_tests", f"Attempt {n}: run the full sandbox suite after the change")
        after_idx = _test_index(after)
        target = [tid for tid in after_idx if f"test_{module}" in tid]
        still_failing = [tid for tid in target if after_idx[tid]["outcome"] != "passed"
                         and base_idx.get(tid, {}).get("outcome") != "passed"]
        fixed = [tid for tid in target if after_idx[tid]["outcome"] == "passed" and base_idx.get(tid, {}).get("outcome") != "passed"]
        regressions = [tid for tid, t in after_idx.items() if t["outcome"] != "passed" and base_idx.get(tid, {}).get("outcome") == "passed"]
        preexisting = [tid for tid, t in after_idx.items() if t["outcome"] != "passed" and tid not in target and tid not in regressions]
        success = after.get("_ok") and not still_failing and not regressions and bool(after_idx)
        attempt = {"n": n, "hypothesis": hyp["id"], "statement": hyp["statement"], "pattern": built.pattern,
                   "summary": built.summary, "diff": applied.get("diff", ""), "tests_call": after["_tool_call_id"],
                   "passed": after.get("passed"), "failed": after.get("failed"), "fixed": fixed,
                   "still_failing": still_failing, "regressions": regressions, "preexisting_failures": preexisting,
                   "failures": [{"id": tid, "message": after_idx[tid]["message"]} for tid in still_failing + regressions],
                   "outcome": "passed" if success else "failed", "authorised_by": authorised_by, "at": now_iso()}
        _step(inv, "test", f"Attempt {n} ({built.pattern}): {'tests pass' if success else 'TESTS FAILED'}",
              f"fixed: {', '.join(fixed) or '–'}; still failing: {', '.join(still_failing) or '–'}; "
              f"regressions: {', '.join(regressions) or '–'}", [applied["_tool_call_id"], after["_tool_call_id"]])
        if success:
            attempts = clone(inv.attempts) or []
            attempts.append(attempt)
            inv.attempts = attempts
            _mark(inv, hyp["id"], "confirmed")
            _on_success(db, req, inv, ctx, attempt)
            return
        analysis = _analyse_failure(db, req, inv, ctx, hyp, built, attempt, after_idx)
        attempt["analysis"] = analysis
        attempts = clone(inv.attempts) or []
        attempts.append(attempt)
        inv.attempts = attempts
        execute(ctx, "revert_patches", f"Attempt {n} failed: revert the workspace to its original code")
        _step(inv, "analysis", f"Attempt {n} rejected – revisiting the root-cause assumption", analysis)
        audit.log(db, category="decision", action="fix_attempt_failed", request_id=req.id,
                  detail=f"Attempt {n} ({built.pattern}) failed tests; not claiming success. {analysis}")
        if inv.state.get("needs_decision"):
            break
        if not _select_next(db, req, inv):
            break

    inv.status = "escalated"
    if not inv.escalation_reason:
        inv.escalation_reason = (inv.state.get("needs_decision") or
                                 f"No verified fix after {len(inv.attempts or [])} attempt(s); remaining hypotheses exhausted or attempt limit reached")
    _escalate_request(db, req, inv)


def _select_next(db: Session, req: Request, inv: Investigation) -> bool:
    ws = Workspace(inv.workspace)
    for hyp in _ranked(inv):
        proposal = _build_patch(inv, hyp, ws)
        if proposal is None:
            _mark(inv, hyp["id"], "refuted", "fix pattern does not apply")
            continue
        if proposal.requires_business_decision and not hyp.get("rule_backed"):
            _mark(inv, hyp["id"], "needs_decision", "would encode a business rule that no current rule covers")
            continue
        from ..sandbox.workspace import unified_diff
        diff = unified_diff(proposal.path, (ws.path / proposal.path).read_text(encoding="utf-8"), proposal.new_content)
        _mark(inv, hyp["id"], "selected")
        inv.root_cause = hyp["statement"]
        _set_state(inv, proposal={"hypothesis": hyp["id"], "pattern": proposal.pattern, "path": proposal.path,
                                  "summary": proposal.summary, "diff": diff})
        _step(inv, "hypothesis", f"Revised root cause ({hyp['id']}): {hyp['statement']}", proposal.summary, hyp.get("evidence", []))
        return True
    _set_state(inv, proposal=None)
    return False


def _analyse_failure(db, req, inv, ctx, hyp, built, attempt, after_idx) -> str:
    """Read failing assertions and decide what they say about the hypothesis."""
    st = inv.state
    notes = []
    pairs = []
    for f in attempt["failures"]:
        for pair in _assertion_pairs(f["message"]):
            if pair not in pairs:
                pairs.append(pair)
    if attempt["fixed"] and attempt["regressions"]:
        _mark(inv, hyp["id"], "partially_confirmed",
              f"fixed {', '.join(attempt['fixed'])} but caused regressions: {', '.join(attempt['regressions'])}")
    else:
        _mark(inv, hyp["id"], "refuted", "target tests still fail: " + ", ".join(attempt["still_failing"] or attempt["regressions"]))
    if built.pattern == "bound_ratio":
        under = [(g, e) for g, e in pairs if g < e]
        notes.append("Clamping only lowers values; the failing test shows values that are too LOW "
                     f"({', '.join(f'got {g:g}, expected {e:g}' for g, e in under) or 'n/a'}). "
                     "So the formula is not the root cause: credit is landing on the wrong agent.")
        # Deeper evidence for the attribution hypothesis.
        schema_sql = st.get("schema_sql", {})
        pay_sql = schema_sql.get("payments", "")
        actor = re.search(r"(\w+)\s+TEXT\s+REFERENCES\s+agents\(id\)", pay_sql)
        actor_col = actor.group(1) if actor else None
        src = (ctx.workspace.path / st["service_file"]).read_text(encoding="utf-8")
        owner = re.search(r"(\w+\.\w*agent\w*) = \?", src)
        owner_expr = owner.group(1) if owner else None
        if actor_col and owner_expr:
            q = execute(ctx, "query_db", "Compare who collected each payment with who owns the account now",
                        sql=f"SELECT p.{actor_col} AS collected_by, a.assigned_agent_id AS current_owner, COUNT(*) AS n, SUM(p.amount) AS amount "
                            f"FROM payments p JOIN accounts a ON a.id = p.account_id WHERE p.status = 'SUCCESS' "
                            f"AND p.payment_date BETWEEN ? AND ? AND p.{actor_col} IS NOT NULL AND p.{actor_col} <> a.assigned_agent_id "
                            f"GROUP BY 1, 2", params=[st["date_from"], st["date_to"]])
            lg = execute(ctx, "read_logs", "Look for account reallocations", contains=["reassigned"], limit=6)
            mism = q.get("rows", [])
            moved = sum(r["amount"] or 0 for r in mism)
            _finding(inv, "Payments collected by one agent but credited to the account's current owner: "
                          + ", ".join(f"{r['collected_by']}→{r['current_owner']}: {r['n']} payments, {fmt_inr(r['amount'])}" for r in mism)
                          + f" (total {fmt_inr(moved)}). Log shows {lg.get('total_matches', 0)} reallocation events.",
                     [q["_tool_call_id"], lg["_tool_call_id"]], "comparison")
            hyps = clone(inv.hypotheses)
            for h in hyps:
                if h["pattern"] == "attribute_to_actor":
                    h["prior"] = 0.85 if mism else 0.3
                    h["params"] = {"actor_column": actor_col, "owner_expr": owner_expr}
                    h["evidence"] = h.get("evidence", []) + [q["_tool_call_id"], lg["_tool_call_id"]]
            inv.hypotheses = hyps
    elif built.pattern == "attribute_to_actor":
        actor_col = hyp["params"]["actor_column"]
        if attempt["regressions"]:
            diffs = [e - g for g, e in pairs]
            notes.append(f"The attribution fix makes the target test pass but breaks {', '.join(attempt['regressions'])} "
                         f"(totals short by {', '.join(f'{d:g}' for d in diffs) or 'n/a'}). Rows excluded by the new predicate "
                         f"must be ones with no {actor_col}.")
        q = execute(ctx, "query_db", f"Which successful payments have no {actor_col}?",
                    sql=f"SELECT source, COUNT(*) AS n, SUM(amount) AS amount FROM payments WHERE status = 'SUCCESS' "
                        f"AND {actor_col} IS NULL AND payment_date BETWEEN ? AND ? GROUP BY source",
                    params=[st["date_from"], st["date_to"]])
        rows = q.get("rows", [])
        _finding(inv, f"{sum(r['n'] for r in rows)} successful payments ({fmt_inr(sum(r['amount'] or 0 for r in rows))}) in the window "
                      f"have no {actor_col}: " + ", ".join(f"source={r['source']}" for r in rows)
                      + ". Crediting by collector drops them from the leaderboard.", [q["_tool_call_id"]], "comparison")
        rule = execute(ctx, "search_knowledge", "Is there an approved rule for crediting payments with no collector?",
                       query="payments without collector unattributed legacy import credit agent fallback owner",
                       kinds=["business_rule"], top_k=3)
        backing = [r for r in rule["results"] if r["trust"] == "current" and r["data"].get("policy") == "credit_current_owner_when_collector_missing"]
        drafts = [r for r in rule["results"] if r["trust"] != "current" and r["data"].get("policy") == "credit_current_owner_when_collector_missing"]
        for d in drafts:
            _finding(inv, f"Found '{d['title']}' but it is not approved ({'; '.join(d['flags'])}), so it cannot justify a code change.",
                     [rule["_tool_call_id"]], "rule")
        hyps = clone(inv.hypotheses)
        hyps.append({"id": f"H{len(hyps) + 1}", "statement": "Credit by collector, and credit payments with no collector to the account's current owner.",
                     "pattern": "attribute_to_actor_with_fallback", "params": hyp["params"], "prior": 0.7, "cost": 1,
                     "evidence": [q["_tool_call_id"], rule["_tool_call_id"]],
                     "status": "candidate" if backing else "needs_decision",
                     "rule_backed": bool(backing), "rule": backing[0]["title"] if backing else None})
        inv.hypotheses = hyps
        if not backing:
            msg = (f"Who gets credit for payments with no {actor_col} is a business decision. No current business rule covers it "
                   "(searched the knowledge base), so applying a fallback would mean the agent inventing policy.")
            notes.append(msg)
            _set_state(inv, needs_decision=msg + " Escalating with the candidate change attached instead of applying it.")
        else:
            notes.append(f"Current rule '{backing[0]['title']}' covers unattributed payments; the fallback is rule-backed and will be tested.")
    else:
        notes.append("Failures not explained by the hypothesis: " +
                     "; ".join(f"{f['id']}: {f['message'][:160]}" for f in attempt["failures"]))
    return " ".join(notes)


def _on_success(db: Session, req: Request, inv: Investigation, ctx: ToolContext, attempt: dict) -> None:
    st = inv.state
    verify = execute(ctx, "call_api", "Verify: call the endpoint again on the patched workspace", path=st["api_path"])
    before, after_body = st.get("api_body", {}), verify.get("body", {})
    expected = st.get("expected")
    check = ""
    if inv.component == "dashboard":
        b, a = before.get("collected_amount"), after_body.get("collected_amount")
        matches = expected is not None and abs(float(a) - float(expected)) < 1
        check = (f"Collected amount before {fmt_inr(b)} → after {fmt_inr(a)}; requester expected {fmt_inr(expected)}: "
                 f"{'MATCHES' if matches else 'does not match' if expected is not None else 'no expected value given'}.")
    else:
        check = "Rates after fix: " + ", ".join(f"{r['agent_id']} {r['recovery_rate_pct']}%" for r in after_body.get("rows", []))
    _finding(inv, check, [verify["_tool_call_id"]], "verification")
    _step(inv, "verify", "Verified behaviour through the API on the patched workspace", check, [verify["_tool_call_id"]])
    diff = attempt["diff"]
    body = _pr_body(req, inv, attempt, check)
    pr = PullRequest(investigation_id=inv.id, request_id=req.id, title=f"[{req.key}] {attempt['summary']}",
                     branch=f"resolveai/{req.key.lower()}-attempt-{attempt['n']}", diff=diff, body_md=body,
                     test_summary={"passed": attempt["passed"], "failed": attempt["failed"], "fixed": attempt["fixed"],
                                   "regressions": attempt["regressions"], "preexisting_failures": attempt["preexisting_failures"]})
    db.add(pr)
    db.flush()
    appr = Approval(request_id=req.id, kind="pull_request", target_type="pull_request", target_id=pr.id,
                    title=f"Review PR #{pr.id}: {pr.title}", summary="Verified in sandbox; merging to a real repository is a human action.",
                    required_roles=[Role.ENGINEER, Role.ADMIN])
    db.add(appr)
    inv.status = "verified"
    inv.conclusion = f"Root cause confirmed: {inv.root_cause} Fix verified by tests in the sandbox. {check}"
    inv.next_action = f"Engineer to review PR #{pr.id}. After approval the requester validates the numbers."
    req.status = RequestStatus.WAITING_APPROVAL
    _pending(req, f"Engineer to review PR #{pr.id}")
    store.add_item(db, kind="resolved_issue", title=f"{req.key}: {nlu.short(req.description, 80)}",
                   content=f"Root cause: {inv.root_cause} Fix: {attempt['summary']} Verified: {check}",
                   tags=[inv.component or "", "verified-fix"], data={"request_id": req.id, "pr_id": pr.id, "category": "bug"})
    audit.log(db, category="decision", action="fix_verified", request_id=req.id,
              detail=f"Attempt {attempt['n']} passed {attempt['passed']} tests with no regressions; PR #{pr.id} opened for review",
              data={"pr_id": pr.id})
    if attempt["preexisting_failures"]:
        _finding(inv, "Unrelated pre-existing failing tests (not caused by this change, flagged for a separate investigation): "
                 + ", ".join(attempt["preexisting_failures"]), [attempt["tests_call"]])


def _pr_body(req: Request, inv: Investigation, attempt: dict, check: str) -> str:
    ev = "\n".join(f"- {f['claim']} (tool calls: {', '.join(map(str, f['evidence'])) or '–'})" for f in inv.findings)
    hist = "\n".join(f"- Attempt {a['n']} `{a['pattern']}`: {a['outcome']}" + (f" – {a.get('analysis', '')}" if a['outcome'] != 'passed' else "")
                     for a in inv.attempts)
    return f"""## {req.key}: {attempt['summary']}

**Reported:** {req.description}

### Root cause
{inv.root_cause}

### Evidence
{ev}

### Change
`{inv.state.get('service_file')}` – {attempt['summary']}

```diff
{attempt['diff']}```

### Tests (real pytest run in the sandbox workspace)
- Passed: {attempt['passed']}, failed: {attempt['failed']}
- Fixed by this change: {', '.join(attempt['fixed']) or 'none'}
- Regressions: {', '.join(attempt['regressions']) or 'none'}
- Pre-existing failures outside this change: {', '.join(attempt['preexisting_failures']) or 'none'}

### Attempt history
{hist}

### Verification
{check}

### Safety
Applied only in isolated workspace `{inv.workspace.rsplit('/', 1)[-1] if inv.workspace else ''}` after authorisation by {attempt['authorised_by']}.
Not merged anywhere: ResolveAI has no production or repository write access. Rollback: revert this diff.
"""


# --------------------------------------------------------------------------- escalation
def _escalate_request(db: Session, req: Request, inv: Investigation) -> None:
    eng = _engineer(db)
    req.status = RequestStatus.ESCALATED
    if eng:
        req.owner_id = eng.id
    blockers = list(req.blockers or [])
    if inv.escalation_reason and inv.escalation_reason not in blockers:
        blockers.append(inv.escalation_reason)
    req.blockers = blockers
    _pending(req, "Engineering to take over with the escalation report")
    if not inv.next_action:
        inv.next_action = "Engineering to review the escalation report and decide."
    cand = next((h for h in inv.hypotheses or [] if h["status"] == "needs_decision"), None)
    report = _escalation_report(req, inv, cand)
    _set_state(inv, escalation_report=report)
    if cand:
        ws = Workspace(inv.workspace) if inv.workspace else None
        prop = _build_patch(inv, cand, ws) if ws else None
        if prop:
            from ..sandbox.workspace import unified_diff
            _set_state(inv, suggested_patch={"summary": prop.summary, "diff": unified_diff(
                prop.path, (ws.path / prop.path).read_text(encoding="utf-8"), prop.new_content), "applied": False})
        inv.next_action = ("Product/Business owner to decide how payments with no collector are credited; "
                           "then an engineer applies the suggested change (attached, not applied) or another one.")
    store.add_item(db, kind="escalation", title=f"{req.key} escalated: {nlu.short(req.description, 70)}",
                   content=f"Reason: {inv.escalation_reason}. Attempts: {len(inv.attempts or [])}. Root-cause notes: {inv.root_cause}",
                   tags=[inv.component or "", "escalated"], data={"request_id": req.id})
    audit.log(db, category="decision", action="escalated", request_id=req.id,
              detail=f"Escalated to {eng.name if eng else 'engineering'}: {inv.escalation_reason}", data={"investigation_id": inv.id})
    from ..audit import notify
    notify(db, eng.id if eng else None, f"{req.key} escalated to you: {inv.escalation_reason}", req.id)
    notify(db, req.requester_id, f"{req.key}: I could not resolve this automatically and have escalated it to engineering.", req.id)


def _escalation_report(req: Request, inv: Investigation, cand: dict | None) -> str:
    lines = [f"Escalation report for {req.key}", f"Reason: {inv.escalation_reason}", "", "Findings:"]
    lines += [f"  - {f['claim']}" for f in inv.findings or []]
    lines += ["", "Hypotheses:"]
    lines += [f"  - {h['id']} [{h['status']}] {h['statement']}" + (f" – {h.get('reason')}" if h.get("reason") else "")
              for h in inv.hypotheses or []]
    lines += ["", "Attempts:"]
    for a in inv.attempts or []:
        lines.append(f"  - #{a['n']} {a['pattern']}: {a['outcome']}; failing: "
                     + "; ".join(f"{f['id']} ({f['message'][:120]})" for f in a.get("failures", [])))
        if a.get("analysis"):
            lines.append(f"    analysis: {a['analysis']}")
    if cand:
        lines += ["", f"Candidate needing a decision ({cand['id']}): {cand['statement']} – NOT applied."]
    return "\n".join(lines)


# --------------------------------------------------------------------------- LLM assistance
LLM_PATCH_SCHEMA = {
    "type": "object",
    "properties": {"hypotheses": {"type": "array", "items": {"type": "object", "properties": {
        "statement": {"type": "string"}, "confidence": {"type": "number"}, "new_content": {"type": "string"},
        "summary": {"type": "string"}}, "required": ["statement", "confidence", "summary"]}}},
    "required": ["hypotheses"],
}


def _llm_review_hypotheses(provider, db, req, inv, ctx) -> None:
    """Ask the model for extra hypotheses/patches from the gathered evidence. Its patches go through the
    same authorisation and test harness; failures to call the model are recorded and ignored."""
    try:
        path = inv.state["service_file"]
        source = (ctx.workspace.path / path).read_text(encoding="utf-8")
        prompt = (f"Report: {req.description}\nFindings: {[f['claim'] for f in inv.findings]}\n"
                  f"Current hypotheses: {[h['statement'] for h in inv.hypotheses]}\nFile {path}:\n{source}\n"
                  "Return root-cause hypotheses ranked by likelihood. For each, give the full corrected file in new_content.")
        out = provider.complete_json(system="You are a careful senior engineer. Only propose changes the evidence supports.",
                                     prompt=prompt, schema=LLM_PATCH_SCHEMA, purpose="hypotheses", request_id=req.id)
        hyps = clone(inv.hypotheses)
        for i, h in enumerate(out.get("hypotheses", [])[:2]):
            if h.get("new_content"):
                hyps.append({"id": f"L{i + 1}", "statement": h["statement"], "pattern": "llm", "params": {},
                             "prior": float(h.get("confidence", 0.5)), "cost": 1, "evidence": [], "status": "candidate",
                             "llm_patch": {"path": path, "new_content": h["new_content"], "summary": h["summary"]}})
        inv.hypotheses = hyps
    except Exception as exc:
        _step(inv, "analysis", "LLM hypothesis review unavailable", f"{exc}; continuing with deterministic hypotheses")
