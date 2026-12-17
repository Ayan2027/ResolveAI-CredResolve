"""Requirement conflict detection.

A requirement is parsed into salient entities, polarity (include vs exclude)
and exclusive values (frequency, format, numbers). Two requirements conflict
when they talk about the same salient entity and disagree on polarity or on an
exclusive value. Approved ("agreed") requirements are never overwritten: the
new statement is stored as `conflicting` and an authorised decision is required.
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..knowledge.embeddings import cosine, get_embedder, tokenize
from ..models import Approval, Conflict, Prd, Requirement, Role
from . import nlu

NEG = [r"must not", r"should not", r"shouldn'?t", r"must never", r"never", r"\bexclud", r"\bmask", r"\bhide", r"\bhidden",
       r"\bremove", r"\bwithout\b", r"\bno\b", r"not (?:be )?(?:include|show|display|contain|visible|allowed|export)", r"redact"]
POS = [r"\binclud", r"\bshow", r"\bdisplay", r"\bcontain", r"must have", r"\bwith (?:the )?full", r"\bvisible", r"\bexpose",
       r"\ballow"]
FREQ = ["real-time", "realtime", "hourly", "daily", "weekly", "monthly"]
FORMATS = ["csv", "pdf", "xlsx", "excel"]
GENERIC = {"report", "export", "system", "must", "user", "data", "agent", "feature", "able", "option", "column", "field",
           "show", "include", "mask", "customer", "screen", "need", "allow", "file"}


def parse(statement: str) -> dict:
    t = statement.lower()
    neg = bool(nlu.has_any(NEG, t))
    pos = bool(nlu.has_any(POS, t))
    polarity = "exclude" if neg else ("include" if pos else "neutral")
    entities = [w for w in tokenize(statement) if w not in GENERIC and len(w) > 2 and not w.isdigit()]
    if re.search(r"phone|mobile|contact number", t):
        entities.append("phone_number")
    if re.search(r"\bpan\b|aadhaar|pii|personal data|email", t):
        entities.append("pii")
    return {"polarity": polarity, "entities": sorted(set(entities)),
            "frequency": next((f for f in FREQ if f in t), None),
            "format": next((f for f in FORMATS if re.search(rf"\b{f}\b", t)), None),
            "exclusive": bool(re.search(r"\bonly\b|\bmust be\b|\bexactly\b", t)),
            "numbers": [float(x) for x in re.findall(r"\b(\d+(?:\.\d+)?)\b", t)],
            "clock": nlu.parse_clock_time(statement)}


def compare(a: Requirement, b_statement: str, b_parsed: dict) -> dict | None:
    pa = a.parsed or parse(a.statement)
    shared = sorted(set(pa["entities"]) & set(b_parsed["entities"]))
    salient = [e for e in shared if e in ("phone_number", "pii") or len(e) > 4]
    sim = cosine(get_embedder().embed(a.statement), get_embedder().embed(b_statement))
    if not salient and sim < 0.45:
        return None
    topic = salient[0].replace("_", " ") if salient else "the same capability"
    if pa["polarity"] != "neutral" and b_parsed["polarity"] != "neutral" and pa["polarity"] != b_parsed["polarity"]:
        return {"aspect": f"Whether {topic} is included",
                "description": f"{a.key} requires {topic} to be {'included' if pa['polarity'] == 'include' else 'excluded/masked'}; "
                               f"the new statement requires it to be {'included' if b_parsed['polarity'] == 'include' else 'excluded/masked'}.",
                "similarity": round(sim, 2), "shared": salient}
    if pa["frequency"] and b_parsed["frequency"] and pa["frequency"] != b_parsed["frequency"]:
        return {"aspect": f"Refresh/delivery frequency of {topic}",
                "description": f"{a.key} says {pa['frequency']}; the new statement says {b_parsed['frequency']}.",
                "similarity": round(sim, 2), "shared": salient}
    ca, cb = pa.get("clock") or nlu.parse_clock_time(a.statement), b_parsed.get("clock")
    if ca and cb and ca != cb:
        return {"aspect": f"Time setting for {topic}",
                "description": f"{a.key} says {ca}; the new statement says {cb}.", "similarity": round(sim, 2), "shared": salient}
    if pa["format"] and b_parsed["format"] and pa["format"] != b_parsed["format"] and (pa["exclusive"] or b_parsed["exclusive"]):
        return {"aspect": f"File format for {topic}",
                "description": f"{a.key} says {pa['format']}; the new statement says only {b_parsed['format']}.",
                "similarity": round(sim, 2), "shared": salient}
    return None


def add_requirement(db: Session, prd: Prd, statement: str, stakeholder_name: str, stakeholder_role: str,
                    user) -> tuple[Requirement, list[Conflict]]:
    existing = list(db.scalars(select(Requirement).where(Requirement.prd_id == prd.id,
                                                         Requirement.status.in_(["agreed", "proposed"]))))
    parsed = parse(statement)
    n = db.scalars(select(Requirement).where(Requirement.prd_id == prd.id)).all()
    req = Requirement(prd_id=prd.id, key=f"REQ-{len(n) + 1:02d}", statement=statement, stakeholder_name=stakeholder_name,
                      stakeholder_role=stakeholder_role, status="proposed", parsed=parsed, created_by_id=user.id)
    db.add(req)
    db.flush()
    conflicts = []
    for other in existing:
        hit = compare(other, statement, parsed)
        if not hit:
            continue
        conflict = Conflict(prd_id=prd.id, existing_requirement_id=other.id, new_requirement_id=req.id,
                            aspect=hit["aspect"], description=hit["description"])
        db.add(conflict)
        db.flush()
        conflicts.append(conflict)
        db.add(Approval(request_id=prd.request_id, kind="conflict_resolution", target_type="conflict", target_id=conflict.id,
                        title=f"Resolve conflict on PRD #{prd.id}: {hit['aspect']}",
                        summary=(f"{other.key} ({other.stakeholder_name}, {other.stakeholder_role}, {other.status}): {other.statement}\n"
                                 f"{req.key} ({stakeholder_name}, {stakeholder_role}): {statement}"),
                        required_roles=[Role.ADMIN], payload={"conflict_id": conflict.id}))
        audit.log(db, category="decision", action="conflict_detected", request_id=prd.request_id, actor="agent",
                  detail=f"{req.key} conflicts with {other.key} ({other.status}) on '{hit['aspect']}'. "
                         f"{other.key} is preserved; {req.key} held as conflicting until an authorised decision.",
                  data={"conflict_id": conflict.id, **hit})
    if conflicts:
        req.status = "conflicting"
        prd.status = "changes_requested" if prd.status == "approved" else prd.status
    audit.log(db, category="prd", action="requirement_added", request_id=prd.request_id, actor=user,
              detail=f"{req.key} from {stakeholder_name} ({stakeholder_role}): {statement}")
    return req, conflicts


def resolve(db: Session, conflict: Conflict, decision: str, note: str, user, merged_statement: str | None = None) -> None:
    existing = db.get(Requirement, conflict.existing_requirement_id)
    new = db.get(Requirement, conflict.new_requirement_id)
    if decision == "keep_existing":
        new.status = "rejected"
    elif decision == "accept_new":
        existing.status = "superseded"
        new.status = "agreed"
    elif decision == "merge":
        if not merged_statement:
            raise ValueError("merged_statement is required for a merge")
        existing.status = "superseded"
        new.status = "superseded"
        n = db.scalars(select(Requirement).where(Requirement.prd_id == conflict.prd_id)).all()
        db.add(Requirement(prd_id=conflict.prd_id, key=f"REQ-{len(n) + 1:02d}", statement=merged_statement,
                           stakeholder_name=user.name, stakeholder_role=f"{user.role} (resolution of {existing.key}/{new.key})",
                           status="agreed", parsed=parse(merged_statement), created_by_id=user.id))
    else:
        raise ValueError("decision must be keep_existing, accept_new or merge")
    conflict.status = "resolved"
    conflict.resolution = decision
    conflict.resolution_note = note
    conflict.resolved_by_id = user.id
    from datetime import datetime, timezone
    conflict.resolved_at = datetime.now(timezone.utc)
    for appr in db.scalars(select(Approval).where(Approval.kind == "conflict_resolution", Approval.target_id == conflict.id,
                                                  Approval.status == "pending")):
        appr.status = "approved"
        appr.decided_by_id = user.id
        appr.decided_at = conflict.resolved_at
        appr.comment = f"{decision}: {note}"
    prd = db.get(Prd, conflict.prd_id)
    audit.log(db, category="decision", action="conflict_resolved", request_id=prd.request_id, actor=user,
              detail=f"{existing.key} vs {new.key}: {decision}. Rationale: {note}",
              data={"conflict_id": conflict.id, "decision": decision})
