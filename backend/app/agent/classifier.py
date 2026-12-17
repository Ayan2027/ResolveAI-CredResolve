"""Request classification with confidence, evidence, alternatives and revision.

Mock policy: weighted cue scoring + duplicate search + human-feedback prior,
normalised into a distribution. LLM policy: structured output, then the same
duplicate/feedback evidence is merged in so learned corrections still apply.
Every (re)classification is stored, so the history is auditable.
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..knowledge import store
from ..models import Category, ClassificationRecord, Request
from . import nlu

WEIGHTS = {
    Category.BUG: (nlu.BUG_CUES, 0.32),
    Category.NEW_FEATURE: (nlu.FEATURE_CUES, 0.28),
    Category.ENHANCEMENT: (nlu.ENHANCE_CUES, 0.26),
    Category.CONFIG: (nlu.CONFIG_CUES, 0.22),
}


def _distribution(scores: dict[str, float]) -> list[tuple[str, float]]:
    total = sum(scores.values()) or 1.0
    return sorted(((c, round(s / total, 3)) for c, s in scores.items()), key=lambda x: x[1], reverse=True)


def find_duplicates(db: Session, text: str, exclude_request_id: int | None, threshold: float) -> list[dict]:
    hits = store.search(db, text, kinds=["resolved_issue", "open_request"], top_k=3, min_score=threshold)
    mine = nlu.primary_component(text)
    out = []
    for h in hits:
        if h["data"].get("request_id") == exclude_request_id:
            continue
        theirs = nlu.primary_component(h["title"] + " " + h["content"])
        if mine and theirs and mine != theirs:
            continue  # same words, different component: not the same issue
        out.append(h)
    return out


def feedback_prior(db: Session, text: str) -> list[dict]:
    """Past human corrections on similar requests."""
    return store.search(db, text, kinds=["misclassification"], top_k=3, min_score=0.45)


def heuristic_classify(db: Session, text: str, request_id: int | None, dup_threshold: float) -> dict:
    scores = {c: 0.08 for c in Category.ALL if c != Category.DUPLICATE}
    evidence: list[str] = []
    for cat, (cues, weight) in WEIGHTS.items():
        hits = nlu.has_any(cues, text)
        if hits:
            scores[cat] += weight * min(len(hits), 3)
            pretty = ", ".join(sorted({f"'{m.group(0).strip().lower()}'" for h in hits if (m := re.search(h, text, re.I))}))
            evidence.append(f"{Category.LABELS[cat]} cues in text: {pretty}")
    restricted = nlu.has_any(nlu.RESTRICT_CUES, text)
    if restricted:
        # "X is not allowed" can be a bug, a config issue or an intended policy: keep it open.
        scores[Category.BUG] += 0.25
        scores[Category.CONFIG] += 0.2
        evidence.append("Report describes something being blocked: could be a defect, configuration or an intended rule")
    if re.search(r"\bfix\b", text, re.I):
        scores[Category.BUG] += 0.15
        evidence.append("Requester asks for a fix (their framing, not yet verified)")
    if nlu.mentions_ai(text) and scores[Category.BUG] < 0.3:
        scores[Category.NEW_FEATURE] += 0.2
        evidence.append("Proposes a new capability (AI) rather than describing a malfunction")
    comps = [c for c in nlu.detect_components(text) if c != "productivity"]
    additive = nlu.has_any([r"\badd\b", r"option to", r"ability to", r"could (?:also )?\w+", r"would be", r"it would help",
                            r"\bnew (?:filter|column|button|field)"], text)
    if comps and (additive or scores[Category.ENHANCEMENT] > 0.1) and not nlu.has_any(nlu.BUG_CUES, text):
        # Asking for more on something that already exists is an enhancement, not a new product.
        moved = min(scores[Category.NEW_FEATURE] - 0.08, 0.3)
        scores[Category.NEW_FEATURE] -= max(moved, 0)
        scores[Category.ENHANCEMENT] += 0.25
        evidence.append(f"Extends an existing component ({', '.join(comps)}) rather than introducing a new one")

    dups = find_duplicates(db, text, request_id, dup_threshold)
    duplicate_of = None
    if dups:
        top = dups[0]
        scores[Category.DUPLICATE] = max(scores.values()) + 0.4 * top["score"]
        duplicate_of = top
        evidence.append(f"Very similar to '{top['title']}' (similarity {top['score']:.2f})")

    for fb in feedback_prior(db, text):
        corrected = fb["data"].get("corrected_to")
        if corrected in scores:
            scores[corrected] = scores.get(corrected, 0) + 0.35 * fb["score"] * 2
            evidence.append(f"Human feedback on a similar request corrected '{fb['data'].get('original')}' "
                            f"to '{corrected}' (similarity {fb['score']:.2f})")

    dist = _distribution(scores)
    top_cat, conf = dist[0]
    explanation = {
        Category.BUG: "The report describes existing behaviour that appears to be wrong.",
        Category.NEW_FEATURE: "The request asks for a capability that does not exist yet.",
        Category.ENHANCEMENT: "The request asks to improve something that already exists.",
        Category.CONFIG: "The behaviour looks driven by configuration, permissions or operational rules.",
        Category.DUPLICATE: "A very similar issue already exists in the knowledge base.",
    }[top_cat]
    if restricted:
        explanation += " Because something is being blocked, this stays provisional until rules and configuration are checked."
    return {
        "category": top_cat, "confidence": conf, "explanation": explanation, "evidence": evidence,
        "alternatives": [{"category": c, "confidence": p} for c, p in dist[1:4] if p >= 0.05],
        "duplicate_of": duplicate_of,
    }


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(Category.ALL)},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "explanation": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "alternatives": {"type": "array", "items": {"type": "object", "properties": {
            "category": {"type": "string", "enum": list(Category.ALL)}, "confidence": {"type": "number"}}}},
    },
    "required": ["category", "confidence", "explanation", "evidence", "alternatives"],
}


def llm_classify(provider, db: Session, text: str, request_id: int | None, dup_threshold: float) -> dict:
    dups = find_duplicates(db, text, request_id, dup_threshold)
    fb = feedback_prior(db, text)
    prompt = (f"Request: {text}\n\nPossible duplicates: {[(d['title'], d['score']) for d in dups]}\n"
              f"Past human corrections on similar requests: {[(f['title'], f['data']) for f in fb]}\n"
              "Classify the request. If something is being blocked, do not assume it is a bug: say what must be checked.")
    out = provider.complete_json(system="You classify internal requests for a collections company.",
                                 prompt=prompt, schema=LLM_SCHEMA, purpose="classify", request_id=request_id)
    if out.get("category") not in Category.ALL:
        raise ValueError("invalid category from model")
    out["confidence"] = max(0.0, min(1.0, float(out["confidence"])))
    out["duplicate_of"] = dups[0] if dups and out["category"] == Category.DUPLICATE else None
    return out


def classify(provider, db: Session, text: str, request_id: int | None, dup_threshold: float) -> dict:
    if not provider.is_mock:
        try:
            return llm_classify(provider, db, text, request_id, dup_threshold) | {"policy": "llm"}
        except Exception as exc:  # fall back, but record why
            result = heuristic_classify(db, text, request_id, dup_threshold)
            result["evidence"].append(f"LLM classification failed ({exc}); deterministic policy used")
            return result | {"policy": "fallback"}
    return heuristic_classify(db, text, request_id, dup_threshold) | {"policy": "deterministic"}


def record(db: Session, req: Request, result: dict, *, source: str, stage: str = "provisional",
           actor="agent") -> ClassificationRecord:
    previous = req.category
    rec = ClassificationRecord(request_id=req.id, category=result["category"], confidence=result["confidence"],
                               explanation=result["explanation"], evidence=result.get("evidence", []),
                               alternatives=result.get("alternatives", []), source=source, stage=stage)
    db.add(rec)
    req.category = result["category"]
    req.confidence = result["confidence"]
    action = "classified" if previous is None else ("reclassified" if previous != result["category"] else "classification_confirmed")
    audit.log(db, category="decision", action=action, request_id=req.id, actor=actor,
              detail=f"{Category.LABELS.get(previous, previous) + ' → ' if previous and previous != result['category'] else ''}"
                     f"{Category.LABELS[result['category']]} ({result['confidence']:.0%}, {stage}): {result['explanation']}",
              data={"from": previous, "to": result["category"], "evidence": result.get("evidence", []), "source": source})
    db.flush()
    return rec


def history(db: Session, request_id: int) -> list[ClassificationRecord]:
    return list(db.scalars(select(ClassificationRecord).where(ClassificationRecord.request_id == request_id)
                           .order_by(ClassificationRecord.id)))
