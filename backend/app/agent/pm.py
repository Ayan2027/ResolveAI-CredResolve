"""Product-manager behaviour: PRD drafting, evolution, approval and task generation.

Everything in a PRD is traceable: facts come from gathered slots (the
requester's words), existing capabilities from the knowledge base, and every
inference is labelled as an assumption to validate. Approved sections are
locked; later edits create a new version that needs re-approval, so agreed
decisions are never silently lost.
"""
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..knowledge import store
from ..models import Approval, EngineeringTask, Prd, PrdVersion, Request, Requirement, Role, User
from ..util import clone, fmt_inr
from . import gathering, nlu

SECTION_ORDER = [
    ("problem_statement", "Problem statement"), ("target_users", "Target users"),
    ("current_workflow", "Current workflow"), ("pain_points", "Pain points"),
    ("business_impact", "Business impact"), ("goals", "Goals and non-goals"),
    ("assumptions_challenged", "Assumptions challenged"), ("proposed_solution", "Proposed solution"),
    ("alternatives", "Alternatives considered"), ("existing_capabilities", "Existing capabilities and dependencies"),
    ("edge_cases", "Edge cases"), ("acceptance_criteria", "Acceptance criteria"),
    ("success_metrics", "Success metrics"), ("open_questions", "Open questions"), ("rollout", "Rollout plan"),
]

THEMES = {
    "after_call_work": {
        "cues": [r"notes?", r"typing", r"after[- ]call", r"document", r"disposition", r"wrap[- ]?up", r"summar"],
        "label": "after-call work (notes and dispositions)",
        "options": [
            ("AI call summary and auto-filled disposition", True,
             "Removes most typing; consistent notes", "Needs call audio + consent, speech-to-text accuracy in Hindi/English, review step"),
            ("Structured quick-disposition form with templates", False,
             "Cheap, fast to ship, no model risk", "Still manual; saves less time"),
        ],
    },
    "context_lookup": {
        "cues": [r"search", r"history", r"look(?:ing)? up", r"context", r"previous (?:calls|promises)", r"find"],
        "label": "finding account context before/during a call",
        "options": [
            ("AI pre-call brief (last contacts, promises, payments)", True,
             "One-glance context; can personalise the pitch", "Data quality dependent; latency budget per call"),
            ("Unified account timeline panel in the CRM", False,
             "Deterministic, auditable", "Agent still has to read it"),
        ],
    },
    "dial_efficiency": {
        "cues": [r"idle", r"waiting for", r"no answer", r"not reachable", r"unreachable", r"wrong numbers?", r"dialling", r"dialing",
                 r"low connect", r"connect rate is"],
        "label": "time lost dialling unreachable customers",
        "options": [
            ("Predictive/progressive dialer pacing tuned on connect history", False,
             "Directly raises talk time", "Abandon-rate compliance limits"),
            ("Best-time-to-call model per customer", True,
             "Improves connect rate", "Needs 3+ months of call history; must respect the calling window"),
        ],
    },
    "guidance": {
        "cues": [r"what to say", r"script", r"objection", r"negotiat", r"new agents", r"training", r"coach"],
        "label": "agents unsure how to handle the conversation",
        "options": [
            ("Real-time AI suggestions during calls", True, "Helps new agents", "High latency/accuracy bar; compliance review of suggestions"),
            ("Post-call coaching from QA-scored calls", False, "Low risk", "Slower feedback loop"),
        ],
    },
}


def _themes(text: str) -> list[str]:
    return [k for k, t in THEMES.items() if nlu.has_any(t["cues"], text)]


def build_sections(db: Session, req: Request) -> dict:
    c = req.context
    v = lambda name, default=None: gathering.slot_value(c, name, default)  # noqa: E731
    users = v("target_users") or "Affected users (to be confirmed)"
    pains = v("pain_points") or ""
    workflow = v("current_workflow") or "Not yet described."
    base, target = v("success_baseline"), v("target")
    impact = v("business_impact")
    constraints = v("constraints") or "None stated."
    all_text = " ".join(str(x) for x in [req.description, pains, workflow, impact, constraints] if x)
    themes = _themes(all_text) or ["after_call_work"]
    caps = store.search(db, f"{req.description} {pains} {workflow}", kinds=["product_doc"], top_k=4, min_score=0.12)
    past = store.search(db, req.description, kinds=["prd"], top_k=2, min_score=0.2)

    base_txt = f"{base['value']:g} {base['unit'].replace('call/day', 'calls/day')}" if isinstance(base, dict) else "not measured yet"
    target_txt = f"{target['value']:g} {target.get('unit') or ''}".strip() if isinstance(target, dict) else "to be agreed"
    unit = (base or {}).get("unit", "") if isinstance(base, dict) else ""
    metric_name = {"call/day": "calls per agent per day", "call/shift": "calls per agent per shift",
                   "ptp/day": "promises-to-pay per agent per day"}.get(unit, unit or "productivity")

    # Quantified impact only when every input was given by the stakeholder.
    impact_lines = [impact] if impact else ["Not quantified by the requester."]
    agents = [x for x in nlu.parse_counts(all_text) if x["unit"].startswith("agent")]
    rupees = nlu.parse_amounts(impact or "")
    if isinstance(base, dict) and isinstance(target, dict) and agents and rupees:
        uplift = float(target["value"]) - float(base["value"])
        est = uplift * agents[0]["value"] * rupees[0]["value"]
        impact_lines.append(f"Estimate from stakeholder figures (to validate in pilot): {uplift:g} extra {metric_name} × "
                            f"{agents[0]['value']:g} agents × {fmt_inr(rupees[0]['value'])} ≈ {fmt_inr(est)} per day, "
                            "treating every extra call as a connected call; the real figure is lower by the connect rate.")

    options = []
    for th in themes:
        for name, is_ai, pro, con in THEMES[th]["options"]:
            options.append({"option": name, "uses_ai": is_ai, "addresses": THEMES[th]["label"], "pros": pro, "cons": con})
    ai_first = next((o for o in options if o["uses_ai"]), options[0])
    non_ai = next((o for o in options if not o["uses_ai"]), None)
    recommended = ai_first
    proposed = (f"Recommended: {recommended['option']} (addresses {recommended['addresses']}). "
                f"Ship together with '{non_ai['option']}' as the fallback when the AI output is unavailable or low-confidence."
                if non_ai else f"Recommended: {recommended['option']}.")
    alternatives = [o | {"decision": "recommended" if o is recommended else "considered"} for o in options]
    alternatives.append({"option": "Do nothing / hire more agents", "uses_ai": False, "addresses": "capacity",
                         "pros": "No delivery risk", "cons": "Cost grows linearly; does not fix the pain points", "decision": "rejected"})

    assumptions = []
    if v("proposed_solution"):
        assumptions.append({"assumption": "AI is required", "challenge": "The pain points include work a non-AI workflow change also reduces; "
                            "the PRD keeps a non-AI option and requires the pilot to beat it.", "status": "challenged"})
    if isinstance(base, dict):
        assumptions.append({"assumption": f"'{metric_name}' is the right productivity measure",
                            "challenge": "More calls can mean worse calls; recovery amount and promise-to-pay kept rate are guardrails.",
                            "status": "challenged"})
    assumptions.append({"assumption": "Agents will trust and use the new tool", "challenge": "Measure adoption explicitly in the pilot.",
                        "status": "to validate"})

    edge = ["Customer has not consented to call recording: no audio processing, fall back to manual notes.",
            "Mixed-language (Hindi/English) calls and poor audio quality.",
            "Calls outside the compliance calling window are never auto-dialled (BR-COMP-001).",
            "Model/provider outage: workflow must continue without AI.",
            "Disputed or sensitive calls (complaints, hardship) are flagged for human review, not auto-summarised.",
            "Agent edits the AI output: the edited version is the record."]
    ac = [f"Given a completed call with recording consent, when the agent opens the wrap-up screen, then a draft "
          f"{'summary and disposition are' if 'after_call_work' in themes else 'brief is'} shown within 5 seconds and can be edited before saving.",
          "Given no consent or an AI failure, when the agent wraps up, then the manual form is shown and the call can still be closed.",
          "Given any AI-generated note, when it is saved, then it is stored with a label showing it was AI-assisted and who approved it.",
          "Given the pilot ends, then the success metrics below are reported for pilot vs control agents."]
    metrics = [{"metric": metric_name, "baseline": base_txt, "target": target_txt, "measurement": "Dialer logs, pilot vs control, 4 weeks",
                "type": "primary"},
               {"metric": "After-call work time per call", "baseline": "to be measured in week 0", "target": "−40% (hypothesis, validate)",
                "measurement": "Wrap-up screen timestamps", "type": "driver"},
               {"metric": "Promise-to-pay kept rate", "baseline": "current value", "target": "no decrease", "measurement": "Payments vs PTPs",
                "type": "guardrail"},
               {"metric": "Compliance violations / complaints", "baseline": "current value", "target": "no increase (0 calling-window breaches)",
                "measurement": "QA + complaint log", "type": "guardrail"},
               {"metric": "Adoption", "baseline": "0%", "target": "≥70% of pilot calls use the AI draft", "measurement": "Feature telemetry",
                "type": "adoption"}]
    open_q = [f"{s.label}: not provided" for s in gathering.missing_slots(c, "product_requirement")]
    open_q += ["Which vendor/model is allowed for call audio (data residency)?",
               "Who signs off AI-generated notes for audit purposes (Compliance)?"]
    if not isinstance(target, dict):
        open_q.append("Target value and date for the primary metric.")
    problem = (f"{users[0].upper() + users[1:]} lose productive time to {', '.join(THEMES[t]['label'] for t in themes)}. "
               f"{('Requester: ' + nlu.short(pains, 220)) if pains else ''} Today {metric_name} is {base_txt}; the goal is {target_txt}.")
    return {
        "problem_statement": problem.strip(),
        "target_users": users,
        "current_workflow": workflow,
        "pain_points": [p.strip() for p in re.split(r"(?<=[.;])\s+", pains) if p.strip()] or ["Not yet described."],
        "business_impact": impact_lines,
        "goals": {"goals": [f"Move {metric_name} from {base_txt} to {target_txt} without hurting recovery quality",
                            "Reduce manual after-call effort"],
                  "non_goals": ["Replacing agents", "Changing the compliance calling window", "Automated outbound calls without an agent"]},
        "assumptions_challenged": assumptions,
        "proposed_solution": proposed,
        "alternatives": alternatives,
        "existing_capabilities": [{"capability": x["title"], "detail": x["content"], "trust": x["trust"]} for x in caps]
                                 + [{"capability": f"Historical PRD: {p['title']}", "detail": p["content"][:200], "trust": p["trust"]} for p in past],
        "edge_cases": edge,
        "acceptance_criteria": ac,
        "success_metrics": metrics,
        "open_questions": open_q,
        "rollout": ["Week 0: measure baselines", "Weeks 1–4: pilot with 20 agents vs 20 control",
                    "Go/no-go on primary + guardrail metrics", "Gradual rollout by team"],
        "constraints": constraints,
    }


def initial_requirements(sections: dict, req: Request, author: User | None) -> list[dict]:
    out = [{"statement": sections["proposed_solution"].split(". Ship")[0].replace("Recommended: ", "System must provide ")},
           {"statement": "Agents must be able to complete wrap-up manually if the AI output is unavailable."},
           {"statement": "AI-generated notes must be labelled as AI-assisted and be editable before saving."}]
    if sections.get("constraints") and sections["constraints"] != "None stated.":
        out.append({"statement": f"Must respect stated constraints: {nlu.short(sections['constraints'], 200)}"})
    return out


def create_prd(db: Session, req: Request, author: User | None, provider) -> Prd:
    sections = build_sections(db, req)
    if not provider.is_mock:
        sections = _llm_refine(provider, req, sections)
    prd = Prd(request_id=req.id, title=f"PRD: {nlu.short(req.title, 120)}", status="draft", current_version=1,
              owner_id=req.requester_id, sections=sections)
    db.add(prd)
    db.flush()
    db.add(PrdVersion(prd_id=prd.id, version=1, sections=clone(sections), author="ResolveAI agent",
                      change_note="Initial draft generated from the requirement conversation"))
    name = req.requester.name if req.requester else "Requester"
    for i, r in enumerate(initial_requirements(sections, req, author), start=1):
        db.add(Requirement(prd_id=prd.id, key=f"REQ-{i:02d}", statement=r["statement"], stakeholder_name=name,
                           stakeholder_role=req.requester.title if req.requester else "", status="proposed",
                           created_by_id=req.requester_id))
    audit.log(db, category="prd", action="prd_drafted", request_id=req.id, detail=f"PRD #{prd.id} v1 drafted",
              data={"prd_id": prd.id})
    return prd


def request_approval(db: Session, prd: Prd, by: str = "agent") -> Approval:
    existing = db.scalars(select(Approval).where(Approval.kind == "prd", Approval.target_id == prd.id,
                                                 Approval.status == "pending")).first()
    if existing:
        return existing
    prd.status = "in_review"
    appr = Approval(request_id=prd.request_id, kind="prd", target_type="prd", target_id=prd.id,
                    title=f"Approve {prd.title} (v{prd.current_version})",
                    summary="Stakeholder approval locks agreed sections and requirements and generates engineering tasks.",
                    required_roles=[Role.BUSINESS, Role.ADMIN], requested_by=by, payload={"version": prd.current_version})
    db.add(appr)
    db.flush()
    audit.log(db, category="approval", action="approval_requested", request_id=prd.request_id,
              detail=f"PRD #{prd.id} v{prd.current_version} sent for stakeholder approval (#{appr.id})")
    return appr


def edit_prd(db: Session, prd: Prd, new_sections: dict, user: User, note: str) -> dict:
    """Create a new version. Changes to an approved PRD re-open review; the approved version stays intact."""
    old = prd.sections or {}
    changed = [k for k in new_sections if new_sections[k] != old.get(k)]
    if not changed:
        return {"changed": []}
    merged = clone(old)
    merged.update(new_sections)
    prd.current_version += 1
    prd.sections = merged
    db.add(PrdVersion(prd_id=prd.id, version=prd.current_version, sections=clone(merged), author=user.name,
                      change_note=note or f"Edited: {', '.join(changed)}"))
    reopened = False
    if prd.status == "approved":
        prd.status = "changes_requested"
        reopened = True
    audit.log(db, category="prd", action="prd_edited", request_id=prd.request_id, actor=user,
              detail=f"PRD #{prd.id} v{prd.current_version}: changed {', '.join(changed)}"
                     + (f" – approved v{prd.approved_version} preserved, re-approval required" if reopened else ""),
              data={"changed": changed})
    return {"changed": changed, "reopened": reopened}


def approve(db: Session, prd: Prd, user: User) -> list[EngineeringTask]:
    prd.status = "approved"
    prd.approved_version = prd.current_version
    for r in db.scalars(select(Requirement).where(Requirement.prd_id == prd.id, Requirement.status == "proposed")):
        r.status = "agreed"
    audit.log(db, category="approval", action="prd_approved", request_id=prd.request_id, actor=user,
              detail=f"PRD #{prd.id} v{prd.current_version} approved; requirements marked agreed")
    store.add_item(db, kind="prd", title=prd.title, content=prd.sections.get("problem_statement", "") + " " +
                   str(prd.sections.get("proposed_solution", "")), tags=["approved"],
                   data={"prd_id": prd.id, "version": prd.current_version})
    existing = db.scalar(select(func.count()).select_from(EngineeringTask).where(EngineeringTask.prd_id == prd.id))
    if existing:
        return []
    return generate_tasks(db, prd)


def generate_tasks(db: Session, prd: Prd) -> list[EngineeringTask]:
    s = prd.sections
    agreed = list(db.scalars(select(Requirement).where(Requirement.prd_id == prd.id, Requirement.status == "agreed")))
    n = db.scalar(select(func.count()).select_from(EngineeringTask)) or 0
    specs = [("Instrument baseline metrics", "P0", f"Capture baselines for: {', '.join(m['metric'] for m in s.get('success_metrics', []))}.",
              ["Dashboard shows each baseline metric per agent per day", "Pilot and control cohorts can be compared"], 2, [])]
    for r in agreed:
        specs.append((f"{r.key}: {nlu.short(r.statement, 90)}", "P1", r.statement,
                      [a for a in s.get("acceptance_criteria", [])][:2] + [f"Traceable to {r.key}"], 5, [1]))
    specs.append(("Edge-case handling and fallbacks", "P1", "; ".join(s.get("edge_cases", [])[:4]),
                  ["Each edge case has an automated test", "AI outage path verified"], 3, [2]))
    specs.append(("Pilot rollout and success-metric report", "P2", "; ".join(s.get("rollout", [])),
                  ["Report compares pilot vs control on primary and guardrail metrics"], 2, [2, 3]))
    tasks = []
    keys = []
    for i, (title, prio, desc, ac, est, deps) in enumerate(specs, start=1):
        key = f"ENG-{n + i:03d}"
        keys.append(key)
        t = EngineeringTask(key=key, request_id=prd.request_id, prd_id=prd.id, title=title, description=desc, priority=prio,
                            acceptance_criteria=ac, estimate_days=est, depends_on=[keys[d - 1] for d in deps if d - 1 < len(keys) - 1])
        db.add(t)
        tasks.append(t)
    audit.log(db, category="prd", action="tasks_generated", request_id=prd.request_id,
              detail=f"{len(tasks)} engineering tasks created from approved PRD #{prd.id}")
    return tasks


PRD_SCHEMA = {"type": "object", "properties": {k: {} for k, _ in SECTION_ORDER}, "required": ["problem_statement", "proposed_solution"]}


def _llm_refine(provider, req: Request, sections: dict) -> dict:
    try:
        out = provider.complete_json(system="You are a senior product manager. Do not add facts the requester did not state; "
                                            "mark inferences as assumptions.",
                                     prompt=f"Conversation facts: {req.context.get('slots')}\nDraft PRD: {sections}\nImprove the draft.",
                                     schema=PRD_SCHEMA, purpose="prd_draft", request_id=req.id)
        merged = clone(sections)
        merged.update({k: v for k, v in out.items() if k in sections and v})
        return merged
    except Exception:
        return sections
