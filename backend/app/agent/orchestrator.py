"""Conversation orchestrator: one entry point per user action.

new request → classify (provisional) → gather (ask only what is missing) →
when sufficient: re-classify on everything known → route to investigation
(bugs / blocked actions) or PRD (product requirements) → report back.
Later messages update the same context, so new facts can re-open the
classification, re-run an investigation or evolve a PRD.
"""
import re
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..knowledge import store
from ..llm.factory import get_provider
from ..models import (Category, Investigation, Message, Prd, Request, RequestStatus, User)
from ..util import clone, fmt_inr
from . import classifier, gathering, investigator, nlu, pm
from .runtime import get_runtime_setting


def _say(db: Session, req: Request, text: str, kind: str, **meta) -> Message:
    msg = Message(request_id=req.id, role="assistant", content=text, meta={"type": kind, **meta})
    db.add(msg)
    db.flush()
    return msg


def _next_key(db: Session) -> str:
    n = db.scalar(select(func.count()).select_from(Request)) or 0
    return f"RQ-{n + 1:04d}"


def create_request(db: Session, user: User, text: str, title: str | None = None) -> Request:
    text = text.strip()
    if len(text) < 8:
        raise ValueError("Please describe the problem in at least a few words.")
    provider = get_provider()
    req = Request(key=_next_key(db), title=title or nlu.short(text, 90), description=text, requester_id=user.id,
                  status=RequestStatus.OPEN, context={"original_text": text})
    db.add(req)
    db.flush()
    msg = Message(request_id=req.id, role="user", author_id=user.id, content=text)
    db.add(msg)
    db.flush()
    audit.log(db, category="status", action="request_created", request_id=req.id, actor=user, detail=f"{req.key} created")
    result = classifier.classify(provider, db, text, req.id, get_runtime_setting(db, "duplicate_similarity_threshold"))
    classifier.record(db, req, result, source="initial", stage="provisional")
    store.add_item(db, kind="open_request", title=f"{req.key}: {req.title}", content=text, tags=["open"],
                   data={"request_id": req.id, "key": req.key})
    ctx = clone(req.context)
    ctx["profile"] = gathering.choose_profile(result["category"], text)
    req.context = ctx
    if result["category"] == Category.DUPLICATE and result.get("duplicate_of"):
        _offer_duplicate(db, req, result)
        return req
    _advance(db, req, user, text, f"message:{msg.id}", first=True)
    return req


def _offer_duplicate(db: Session, req: Request, result: dict) -> None:
    dup = result["duplicate_of"]
    target_id = dup["data"].get("request_id")
    target = db.get(Request, target_id) if target_id else None
    if target:
        req.duplicate_of_id = target.id
    ctx = clone(req.context)
    ctx["awaiting_duplicate_confirmation"] = dup["id"]
    req.context = ctx
    req.status = RequestStatus.WAITING_INFO
    resolution = dup["content"]
    _say(db, req, f"This looks like a duplicate of **{dup['title']}** (similarity {dup['score']:.2f}).\n\n"
                  f"What we know about it: {nlu.short(resolution, 400)}\n\n"
                  "Is this the same problem? Reply **same** to link and close this request, or tell me what is different "
                  "and I'll treat it as a new issue.", "duplicate_check", knowledge_id=dup["id"])
    audit.log(db, category="decision", action="duplicate_suspected", request_id=req.id,
              detail=f"Possible duplicate of '{dup['title']}' ({dup['score']:.2f}); asked requester to confirm")


def handle_message(db: Session, req: Request, user: User, text: str) -> Request:
    text = text.strip()
    if not text:
        raise ValueError("Empty message")
    msg = Message(request_id=req.id, role="user", author_id=user.id, content=text)
    db.add(msg)
    db.flush()
    ref = f"message:{msg.id}"
    ctx = clone(req.context)
    if ctx.get("awaiting_duplicate_confirmation"):
        kid = ctx.pop("awaiting_duplicate_confirmation")
        req.context = ctx
        if re.search(r"\b(same|yes|correct|exactly|duplicate)\b", text, re.I) and not re.search(r"\bnot\b|different", text, re.I):
            req.status = RequestStatus.CLOSED
            _say(db, req, "Linked and closed as a duplicate. You'll be notified on the original request.", "summary")
            audit.log(db, category="status", action="closed_as_duplicate", request_id=req.id, actor=user,
                      detail="Requester confirmed duplicate")
            return req
        # Not a duplicate: learn from it and continue as a new request.
        store.add_item(db, kind="misclassification", title=f"{req.key} was not a duplicate",
                       content=req.description, data={"original": Category.DUPLICATE, "corrected_to": None, "knowledge_id": kid})
        req.duplicate_of_id = None
        full = f"{req.description} {text}"
        result = classifier.heuristic_classify(db, full, req.id, 0.99)  # duplicate path already rejected by requester
        classifier.record(db, req, result, source="updated", stage="provisional", actor=user)
        ctx = clone(req.context)
        ctx["profile"] = gathering.choose_profile(result["category"], full)
        req.context = ctx
        _advance(db, req, user, full, ref)
        return req
    phase = ctx.get("phase")
    if phase == "prd":
        _evolve_prd(db, req, user, text, ref)
        return req
    if phase == "investigated":
        _new_info_after_investigation(db, req, user, text, ref)
        return req
    _advance(db, req, user, text, ref)
    return req


def _advance(db: Session, req: Request, user: User, text: str, ref: str, first: bool = False) -> None:
    provider = get_provider()
    ctx = clone(req.context)
    profile = ctx["profile"]
    llm_slots, llm_challenge = None, None
    if not provider.is_mock:
        try:
            llm_slots, llm_challenge = gathering.llm_extract(provider, profile, ctx, text, req.id)
        except Exception as exc:
            audit.log(db, category="decision", action="llm_fallback", request_id=req.id,
                      detail=f"LLM extraction failed, deterministic extraction used: {exc}")
    asked_before = list(ctx.get("last_asked", []))
    changes = gathering.update_context(ctx, profile, text, ref, llm_extracted=llm_slots)
    for slot in asked_before:  # stop re-asking something the requester cannot answer
        if slot not in ctx["slots"] and slot not in ctx["unknown"] and ctx["asked"].get(slot, 0) >= 2:
            ctx["unknown"].append(slot)
            ctx.setdefault("assumptions", []).append(f"{slot} unknown after asking twice; proceeding without it")
    for c in changes["contradicted"]:
        audit.log(db, category="decision", action="contradiction_detected", request_id=req.id,
                  detail=f"New value for '{c}' contradicts an earlier answer; earlier value kept until confirmed")
    challenges = gathering.challenges_for(profile, f"{req.description} {text}", ctx)
    if llm_challenge:
        challenges.append(llm_challenge)
    sufficient, missing = gathering.is_sufficient(ctx, profile)
    understood = [s for s in gathering.summary_lines(ctx, profile)
                  if any(s.startswith(next(x.label for x in gathering.PROFILES[profile] if x.name == f)) for f in changes["filled"])]
    if not sufficient:
        questions, slots = gathering.next_questions(ctx, profile)
        ctx["last_asked"] = slots
        for s in slots:
            ctx["asked"][s] = ctx["asked"].get(s, 0) + 1
        ctx["question_turns"] = ctx.get("question_turns", 0) + 1
        req.context = ctx
        req.status = RequestStatus.WAITING_INFO
        parts = []
        if first:
            parts.append(_opening(req, profile))
        if understood:
            parts.append("Noted: " + "; ".join(understood) + ".")
        parts += challenges
        parts += [f"**Q{i + 1}.** {q}" for i, q in enumerate(questions)]
        _say(db, req, "\n\n".join(parts), "question", asked=slots, profile=profile, missing=missing)
        audit.log(db, category="decision", action="asked_followup", request_id=req.id,
                  detail=f"Asked about {', '.join(slots)} (missing: {', '.join(missing)})")
        return
    ctx["last_asked"] = []
    req.context = ctx
    if missing:
        audit.log(db, category="decision", action="proceeding_with_assumptions", request_id=req.id,
                  detail=f"Proceeding without: {', '.join(missing)}")
    _route(db, req, user, challenges)


def _opening(req: Request, profile: str) -> str:
    return {
        "data_mismatch": "Thanks, I'll investigate this. To check the numbers against the data I need a few specifics first.",
        "access_restriction": "Understood. Before treating this as a bug I'll check whether it is a defect, a configuration "
                              "setting or an intentional rule. A couple of details first.",
        "product_requirement": "Happy to turn this into a product requirement.",
        "generic_bug": "Thanks for reporting this. A few details so I can investigate.",
    }[profile]


def _route(db: Session, req: Request, user: User, challenges: list[str]) -> None:
    provider = get_provider()
    ctx = clone(req.context)
    profile = ctx["profile"]
    transcript = " ".join(m.content for m in req.messages if m.role == "user")
    result = classifier.classify(provider, db, transcript, req.id, 0.99)  # duplicates handled at intake
    if profile == "product_requirement" and result["category"] not in (Category.NEW_FEATURE, Category.ENHANCEMENT):
        result["evidence"].append("Conversation established a product requirement (users, workflow, target)")
        result["category"] = Category.NEW_FEATURE if req.category != Category.ENHANCEMENT else Category.ENHANCEMENT
    if result["category"] != req.category or result["confidence"] > (req.confidence or 0) + 0.05:
        classifier.record(db, req, result, source="updated", stage="provisional")
    summary = gathering.summary_lines(ctx, profile)
    if profile == "product_requirement":
        prd = pm.create_prd(db, req, user, provider)
        appr = pm.request_approval(db, prd)
        ctx["phase"] = "prd"
        ctx["prd_id"] = prd.id
        req.context = ctx
        req.status = RequestStatus.WAITING_APPROVAL
        req.pending_actions = [f"Stakeholder to review and approve PRD #{prd.id} (approval #{appr.id})"]
        alts = [a for a in prd.sections["alternatives"] if a["decision"] != "recommended"]
        text = ("\n\n".join(challenges) + "\n\n" if challenges else "") + \
            "I have enough to draft the PRD. What I understood:\n" + "\n".join(f"- {s}" for s in summary) + \
            f"\n\n**Recommendation:** {prd.sections['proposed_solution']}\n\n" \
            f"I also considered {len(alts)} alternatives (including non-AI options) and listed the assumptions I'm challenging. " \
            f"Success is measured by {len(prd.sections['success_metrics'])} metrics including guardrails.\n\n" \
            f"PRD #{prd.id} is ready for review and needs stakeholder approval before engineering tasks are created."
        _say(db, req, text, "prd", prd_id=prd.id, approval_id=appr.id)
        return
    if not get_runtime_setting(db, "auto_start_investigation"):
        req.status = RequestStatus.OPEN
        req.pending_actions = ["Engineer to start the investigation (auto-start disabled)"]
        _say(db, req, "I have the details I need. Auto-investigation is disabled by an Admin, so an engineer will pick this up.", "summary")
        return
    _say(db, req, "I have what I need. Summary:\n" + "\n".join(f"- {s}" for s in summary) +
         "\n\nStarting the investigation in an isolated sandbox now.", "summary")
    inv = investigator.start(db, req, provider)
    ctx = clone(req.context)
    ctx["phase"] = "investigated"
    ctx["investigation_id"] = inv.id
    req.context = ctx
    _report_investigation(db, req, inv)


def _report_investigation(db: Session, req: Request, inv: Investigation) -> None:
    ranked = [f["claim"] for f in inv.findings if f["kind"] in ("comparison", "verification")]
    ranked += [f["claim"] for f in inv.findings if f["kind"] == "rule"]
    top = ranked[:5] or [f["claim"] for f in inv.findings][-3:]
    ev = "\n".join(f"- {t}" for t in top)
    if inv.status == "awaiting_approval":
        prop = inv.state.get("proposal", {})
        text = (f"**Likely root cause:** {inv.root_cause}\n\n**Evidence:**\n{ev}\n\n"
                f"**Proposed fix (not applied yet):** {prop.get('summary')} in `{prop.get('path')}`.\n\n"
                "An Engineer or Admin must authorise applying it inside the sandbox and running the test suite. "
                "Nothing has been changed yet, and production is never touched.")
    elif inv.status == "verified":
        text = f"**Fix verified in the sandbox.** {inv.conclusion}\n\n**Evidence:**\n{ev}\n\nNext: {inv.next_action}"
    elif inv.status == "escalated":
        text = (f"**I could not resolve this automatically, so I escalated it.**\n\nReason: {inv.escalation_reason}\n\n"
                f"**What I found:**\n{ev}\n\nNext: {inv.next_action}")
    else:
        text = f"**Conclusion:** {inv.conclusion}\n\n**Evidence:**\n{ev}\n\n**Next action:** {inv.next_action}"
    _say(db, req, text, "investigation", investigation_id=inv.id, status=inv.status)


def report_after_fix_loop(db: Session, req: Request, inv: Investigation) -> None:
    attempts = inv.attempts or []
    lines = [f"Attempt {a['n']} ({a['pattern']}): {'passed' if a['outcome'] == 'passed' else 'failed'}"
             + (f" – {a['analysis']}" if a.get("analysis") else "") for a in attempts]
    if inv.status == "verified":
        text = ("**Fix verified with real tests in the sandbox.**\n\n" + "\n".join(f"- {line}" for line in lines) +
                f"\n\n{inv.conclusion}\n\nNext: {inv.next_action}")
    else:
        text = ("**The fix did not pass the tests, so I'm not claiming success.**\n\n" + "\n".join(f"- {line}" for line in lines) +
                f"\n\nEscalated: {inv.escalation_reason}\n\nNext: {inv.next_action}")
    _say(db, req, text, "investigation", investigation_id=inv.id, status=inv.status)


def _evolve_prd(db: Session, req: Request, user: User, text: str, ref: str) -> None:
    ctx = clone(req.context)
    changes = gathering.update_context(ctx, "product_requirement", text, ref)
    req.context = ctx
    prd = db.get(Prd, ctx.get("prd_id"))
    if changes["contradicted"]:
        q, _ = gathering.next_questions(ctx, "product_requirement")
        _say(db, req, "That conflicts with something agreed earlier, so I have not changed the PRD.\n\n" + "\n".join(q), "question")
        return
    if not changes["filled"] and not changes["resolved"]:
        _say(db, req, "Noted. That doesn't change any PRD section. Edit the PRD directly, or add it as a stakeholder requirement "
                      "on the PRD page, and I'll check it for conflicts.", "summary")
        return
    new_sections = pm.build_sections(db, req)
    locked = set()
    if prd.status == "approved":
        locked = {"proposed_solution", "goals"}  # agreed decisions are not regenerated
    proposal = {k: v for k, v in new_sections.items() if k not in locked}
    res = pm.edit_prd(db, prd, proposal, user, note=f"Updated from new information in the conversation ({', '.join(changes['filled'])})")
    extra = " The approved version is preserved and the change needs re-approval." if res.get("reopened") else ""
    if res.get("reopened"):
        pm.request_approval(db, prd)
    _say(db, req, f"Updated PRD #{prd.id} to v{prd.current_version}: changed {', '.join(res['changed']) or 'nothing'}.{extra}",
         "prd", prd_id=prd.id)


def _new_info_after_investigation(db: Session, req: Request, user: User, text: str, ref: str) -> None:
    ctx = clone(req.context)
    changes = gathering.update_context(ctx, ctx["profile"], text, ref)
    req.context = ctx
    if changes["contradicted"]:
        q, _ = gathering.next_questions(ctx, ctx["profile"])
        _say(db, req, "\n".join(q), "question")
        return
    if changes["filled"] or changes["resolved"]:
        audit.log(db, category="decision", action="reinvestigating", request_id=req.id, actor="agent",
                  detail=f"New facts ({', '.join(changes['filled'] + changes['resolved'])}) – re-running the investigation")
        _say(db, req, "That's new information, so I'm re-running the investigation with it.", "summary")
        inv = investigator.start(db, req, get_provider())
        ctx = clone(req.context)
        ctx["investigation_id"] = inv.id
        req.context = ctx
        _report_investigation(db, req, inv)
        return
    _say(db, req, "Noted on the request. It doesn't change the investigation. If something is different from what I found, "
                  "tell me the specific time, account or number and I'll re-check.", "summary")


# --------------------------------------------------------------------------- human feedback
def human_reclassify(db: Session, req: Request, user: User, category: str, reason: str) -> None:
    if category not in Category.ALL:
        raise ValueError("unknown category")
    original = req.category
    classifier.record(db, req, {"category": category, "confidence": 1.0, "explanation": f"Set by {user.name}: {reason}",
                                "evidence": [reason], "alternatives": []}, source="human", stage="final", actor=user)
    store.add_item(db, kind="misclassification", title=f"{req.key}: {Category.LABELS.get(original, original)} → {Category.LABELS[category]}",
                   content=req.description, tags=["feedback"],
                   data={"original": original, "corrected_to": category, "request_id": req.id, "reason": reason})
    from ..models import Feedback
    db.add(Feedback(request_id=req.id, user_id=user.id, kind="classification_incorrect", comment=reason,
                    data={"original": original, "corrected_to": category}))


def confirm_resolution(db: Session, req: Request, user: User, fixed: bool, comment: str) -> None:
    from ..models import Feedback
    db.add(Feedback(request_id=req.id, user_id=user.id, kind="resolution_confirmed" if fixed else "resolution_failed",
                    comment=comment))
    if fixed:
        req.status = RequestStatus.CLOSED
        req.pending_actions = []
        audit.log(db, category="status", action="resolution_confirmed", request_id=req.id, actor=user,
                  detail=f"Requester confirmed the problem is solved. {comment}")
    else:
        req.status = RequestStatus.OPEN
        req.resolved_at = None
        blockers = list(req.blockers or []) + [f"Requester reports not fixed: {comment or 'no detail'}"]
        req.blockers = blockers
        req.pending_actions = ["Owner to re-investigate with the requester's new information"]
        audit.log(db, category="status", action="reopened", request_id=req.id, actor=user,
                  detail=f"Reopened: solution did not address the problem. {comment}")
        store.add_item(db, kind="feedback", title=f"{req.key} reopened", content=comment or req.description,
                       data={"request_id": req.id, "kind": "resolution_failed"})
        from ..audit import notify
        notify(db, req.owner_id, f"{req.key} was reopened by {user.name}: {comment}", req.id)


def mark_resolved(req: Request) -> None:
    req.status = RequestStatus.RESOLVED
    req.resolved_at = datetime.now(timezone.utc)
