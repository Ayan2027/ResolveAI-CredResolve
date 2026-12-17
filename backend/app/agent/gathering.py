"""Requirement gathering: decide what is still unknown and what to ask next.

The request is modelled as a set of *slots* that matter for the chosen
resolution path (profile). Every user message is run through every slot
extractor, so one answer can fill several slots and nothing already known is
asked again. The next question is chosen by slot priority among what is still
missing, phrased with what the user has already said. Contradictions are
recorded instead of silently overwritten.
"""
import re
from dataclasses import dataclass
from datetime import date

from . import nlu

MAX_QUESTION_TURNS = 4


@dataclass
class Slot:
    name: str
    label: str
    required: bool
    priority: int
    group: str | None = None
    freeform: bool = False


PROFILES: dict[str, list[Slot]] = {
    "data_mismatch": [
        Slot("component", "Affected screen", True, 1),
        Slot("metric", "Metric that looks wrong", True, 2, freeform=True),
        Slot("date_range", "Date range", True, 3, group="scope"),
        Slot("filters", "Filters applied", True, 4, group="scope"),
        Slot("actual_value", "Number shown", True, 5, group="values"),
        Slot("expected_value", "Number expected", True, 6, group="values"),
        Slot("source_of_truth", "Source of expected number", False, 7, group="values", freeform=True),
        Slot("recent_changes", "Recent changes", False, 8, freeform=True),
    ],
    "access_restriction": [
        Slot("action", "Blocked action", True, 1),
        Slot("observed_time", "Time it starts failing", True, 2, group="when"),
        Slot("scope", "Who is affected", True, 3, group="when", freeform=True),
        Slot("business_need", "Why the action is needed then", False, 4, freeform=True),
        Slot("error_message", "Error shown to agents", False, 5, freeform=True),
    ],
    "generic_bug": [
        Slot("component", "Affected area", True, 1, freeform=True),
        Slot("actual_behaviour", "What happens", True, 2, group="behaviour", freeform=True),
        Slot("expected_behaviour", "What should happen", True, 3, group="behaviour", freeform=True),
        Slot("scope", "Who is affected", True, 4, freeform=True),
        Slot("since_when", "Since when", False, 5, freeform=True),
    ],
    "product_requirement": [
        Slot("target_users", "Target users", True, 1, group="who"),
        Slot("pain_points", "Pain points", True, 2, group="who", freeform=True),
        Slot("current_workflow", "Current workflow and tools", True, 3, group="how", freeform=True),
        Slot("success_baseline", "How it is measured today", True, 4, group="numbers"),
        Slot("target", "Target outcome", True, 5, group="numbers"),
        Slot("business_impact", "Business impact", False, 6, group="impact", freeform=True),
        Slot("constraints", "Constraints (compliance, language, budget)", True, 7, group="impact", freeform=True),
        Slot("proposed_solution", "Solution proposed by requester", False, 9),
    ],
}


def choose_profile(category: str | None, text: str) -> str:
    comps = nlu.detect_components(text)
    if nlu.has_any(nlu.RESTRICT_CUES, text):
        return "access_restriction"
    if category in ("new_feature", "enhancement"):
        return "product_requirement"
    if category in ("bug", "duplicate", None) and (set(comps) & {"dashboard", "leaderboard", "reports", "payments"}
                                                   or nlu.has_any([r"numbers?", r"amount", r"rate", r"total"], text)):
        return "data_mismatch"
    if category == "config_operational":
        return "access_restriction" if nlu.has_any(nlu.RESTRICT_CUES, text) else "generic_bug"
    return "generic_bug"


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", text) if s.strip()]


def _sentence_with(text: str, patterns: list[str]) -> str | None:
    hits = [s for s in _sentences(text) if nlu.has_any(patterns, s)]
    return " ".join(hits) if hits else None


# --------------------------------------------------------------------------- extractors
def _extract(slot: str, text: str, ctx: dict, today: date) -> object | None:
    slots = ctx.get("slots", {})
    comp = (slots.get("component") or {}).get("value")
    if slot == "component":
        return nlu.primary_component(text)
    if slot == "metric":
        t = text.lower()
        for pat, label in [(r"recovery rate|recovery %|recovery percent", "recovery rate"),
                           (r"efficien", "collection efficiency"), (r"(?:number|count) of payments|payment count", "payment count"),
                           (r"collect(?:ed|ion)s? (?:amount|total|numbers?)|total collect|amount collected|collection numbers|collected", "collected amount")]:
            if re.search(pat, t):
                return label
        if comp == "leaderboard" and "recovery" in t:
            return "recovery rate"
        return None
    if slot == "date_range":
        rng = nlu.parse_date_range(text, today)
        return {"from": rng[0], "to": rng[1]} if rng else None
    if slot == "filters":
        region = nlu.parse_region(text)
        if region:
            return {"region": region}
        if re.search(r"\ball agents\b|\bno (?:agent )?filters?\b", text, re.I):
            return {"region": "ALL"}
        return None
    if slot in ("actual_value", "expected_value"):
        want = "actual" if slot == "actual_value" else "expected"
        metric = (slots.get("metric") or {}).get("value")
        if metric == "recovery rate" or comp == "leaderboard":
            pcts = re.finditer(r"(\d+(?:\.\d+)?)\s*%", text)
            for m in pcts:
                before = text[max(0, m.start() - 60):m.start()].lower()
                if re.search(r"(below|under|less than|above|over|more than|exceed\w*)\s*$", before):
                    continue  # a bound, not a value
                is_expected = any(w in before for w in ("expected", "should", "around", "about", "realistic"))
                if (want == "expected") == is_expected:
                    who = re.findall(r"\b(AG\d{2})\b", text)
                    return {"value": float(m.group(1)), "unit": "percent", "entity": who[0] if who else None}
            return None
        amounts = nlu.parse_amounts(text)
        tagged = [a for a in amounts if a["role"] == want]
        if tagged:
            return {"value": tagged[0]["value"], "raw": tagged[0]["raw"], "unit": "INR"}
        if len(amounts) == 1 and amounts[0]["role"] is None and want in ctx.get("last_asked_roles", []):
            return {"value": amounts[0]["value"], "raw": amounts[0]["raw"], "unit": "INR"}
        return None
    if slot == "source_of_truth":
        m = re.search(r"(finance(?: team)?(?:'s)? (?:reconciliation|report|sheet)|bank statement|reconciliation|gateway (?:report|settlement)"
                      r"|excel|mis report|settlement report|finance)", text, re.I)
        return m.group(1) if m else None
    if slot == "recent_changes":
        return _sentence_with(text, [r"realloc", r"reassign", r"moved", r"release", r"deploy", r"changed", r"migrat"])
    if slot == "action":
        t = text.lower()
        if re.search(r"\bcall", t):
            return "place outbound calls to customers"
        if re.search(r"message|whatsapp|sms", t):
            return "send customer messages"
        if re.search(r"log ?in|sign ?in", t):
            return "log in"
        return None
    if slot == "observed_time":
        return nlu.parse_clock_time(text)
    if slot == "scope":
        t = text.lower()
        if re.search(r"\ball\b.*\bagents\b|everyone|every agent|all teams|all users|for all", t):
            return "all agents"
        m = re.search(r"(only (?:for )?[^.]{3,60}|some agents[^.]{0,60}|specific [^.]{3,60}|(?:north|south|east|west)(?: region)? (?:team|agents)?)", t)
        return m.group(1) if m else None
    if slot == "business_need":
        return _sentence_with(text, [r"because", r"customers (?:are|prefer|only)", r"working (?:hours|customers)",
                                     r"need to call", r"available after", r"reach them"])
    if slot == "error_message":
        m = re.search(r"[\"“']([^\"”']{4,120})[\"”']", text)
        return m.group(1) if m else None
    if slot == "target_users":
        m = re.search(r"((?:our |the )?(?:tele[- ]?call(?:ing|er)s?|tele[- ]?collection|field|collection|calling|"
                      r"recovery|voice|inbound|outbound)?\s*(?:collection )?(?:agents|executives|team leads|supervisors|telecallers|callers))",
                      text, re.I)
        if m and len(m.group(1).split()) >= 2:
            return re.sub(r"^(?:our|the)\s+", "", m.group(1).strip(), flags=re.I)
        return None
    if slot == "pain_points":
        return _sentence_with(text, [r"spend", r"waste", r"time on", r"manual", r"struggl", r"problem", r"pain",
                                     r"takes? (?:too )?long", r"searching", r"typing", r"repetitive", r"idle", r"waiting",
                                     r"don'?t know what", r"miss(?:ed|ing)? follow"])
    if slot == "current_workflow":
        return _sentence_with(text, [r"they use", r"currently use", r"today they", r"we use", r"workflow", r"process",
                                     r"\bcrm\b", r"dialer", r"excel", r"spreadsheet", r"typed into"])
    if slot == "success_baseline":
        counts = [c for c in nlu.parse_counts(text) if "agent" not in c["unit"]]
        before_target = re.split(r"\b(?:want|target|goal|aim|increase to|reach|to get to)\b", text, maxsplit=1, flags=re.I)[0]
        counts_before = [c for c in nlu.parse_counts(before_target) if "agent" not in c["unit"]]
        pick = counts_before or counts
        if pick:
            return {"value": pick[0]["value"], "unit": pick[0]["unit"], "raw": pick[0]["raw"]}
        m = re.search(r"((?:connect|conversion|recovery|ptp|promise[- ]to[- ]pay|kept|contact) rate)[^.%]{0,25}?(\d+(?:\.\d+)?)\s*%",
                      before_target, re.I)
        if m:
            return {"value": float(m.group(2)), "unit": f"% {m.group(1).lower()}", "raw": m.group(0)}
        return None
    if slot == "target":
        m = re.search(r"(?:want|target|goal|aim|increase (?:it )?to|reach|get (?:it )?to|improve (?:it )?to)[^.\d]{0,30}(\d+(?:\.\d+)?)\s*(%|calls?|ptps?|accounts?)?",
                      text, re.I)
        if m:
            return {"value": float(m.group(1)), "unit": (m.group(2) or "").lower() or "same as baseline", "raw": m.group(0).strip()}
        return None
    if slot == "business_impact":
        s = _sentence_with(text, [r"₹|rs\.?\s?\d|inr", r"revenue", r"recovers?\b|recovered", r"\bcost", r"attrition",
                                  r"impact", r"lakh|crore", r"each extra"])
        return s
    if slot == "constraints":
        return _sentence_with(text, [r"complian", r"consent", r"record", r"language", r"hindi", r"tamil", r"privacy",
                                     r"\brbi\b", r"budget", r"timeline", r"must not", r"regulat", r"dpdp"])
    if slot == "proposed_solution":
        if nlu.mentions_ai(text):
            return "AI-based solution (proposed by requester, not yet validated)"
        return None
    return None


# --------------------------------------------------------------------------- questions
def _question_for(slot: str, ctx: dict) -> str:
    s = ctx.get("slots", {})
    comp = (s.get("component") or {}).get("value") or "screen"
    comp_label = {"dashboard": "collection dashboard", "leaderboard": "agent leaderboard", "dialer": "dialer"}.get(comp, comp)
    metric = (s.get("metric") or {}).get("value")
    users = (s.get("target_users") or {}).get("value") or "the agents"
    q = {
        "component": "Which screen or report shows the problem (for example the collection dashboard or the agent leaderboard)?",
        "metric": f"Which number on the {comp_label} looks wrong: total collected, number of payments, collection efficiency, recovery rate, or something else?",
        "date_range": f"Which date range were you looking at on the {comp_label}?",
        "filters": "Were any filters applied (region, agent, product), or was it all regions?",
        "actual_value": f"What exact {metric or 'value'} is the {comp_label} showing?",
        "expected_value": f"What {metric or 'value'} did you expect instead, and where does that number come from (finance reconciliation, bank statement, another report)?",
        "source_of_truth": "Where does the expected number come from, so I can check against the same source?",
        "recent_changes": "Did anything change recently (a release, account reallocation, data import)?",
        "action": "What exactly are agents unable to do?",
        "observed_time": "From what time does it start being blocked, and which timezone are the agents working in?",
        "scope": "Is this happening for all agents and all customers, or only some (a region, team or customer segment)?",
        "business_need": "Why do agents need to do this at that time? (For example, customers who are only reachable after work.)",
        "error_message": "What message, if any, do agents see when it is blocked?",
        "actual_behaviour": "What exactly happens when it goes wrong?",
        "expected_behaviour": "What should happen instead?",
        "since_when": "Since when has this been happening?",
        "target_users": "Who exactly would use this: tele-calling collection agents, field agents, team leads?",
        "pain_points": f"What takes up most of {users}' time today, or where do they get stuck during a shift?",
        "current_workflow": f"Walk me through how {users} work today: which tools (dialer, CRM, spreadsheets) and what they do before, during and after a call.",
        "success_baseline": "How is productivity measured today, and what are the current numbers (calls per agent per day, connect rate, promises-to-pay, amount recovered)?",
        "target": "What target would make this a success, and by when?",
        "business_impact": "What is the business impact if this improves: for example amount recovered per extra connected call, or cost per agent?",
        "constraints": "Are there constraints I must respect: compliance (call recording consent, RBI conduct rules), languages, budget or timeline?",
        "proposed_solution": "Do you have a particular solution in mind?",
    }
    return q[slot]


def challenges_for(profile: str, text: str, ctx: dict) -> list[str]:
    out = []
    s = ctx.get("slots", {})
    if profile == "product_requirement" and nlu.mentions_ai(text) and not ctx.get("ai_challenged"):
        out.append("You've named AI as the solution. Before committing to it, I'd like to pin down the problem: "
                   "'productivity' can mean more calls, better connects, more promises-to-pay or more money recovered, "
                   "and some of these are better solved by workflow or dialer changes than by AI.")
        ctx["ai_challenged"] = True
    base, tgt = (s.get("success_baseline") or {}).get("value"), (s.get("target") or {}).get("value")
    if profile == "product_requirement" and isinstance(base, dict) and isinstance(tgt, dict) and not ctx.get("target_challenged"):
        try:
            uplift = (float(tgt["value"]) - float(base["value"])) / float(base["value"]) * 100
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            uplift = 0
        if uplift >= 40:
            out.append(f"Going from {base['value']:g} to {tgt['value']:g} is a {uplift:.0f}% increase. Is that based on a benchmark? "
                       "Pushing call volume alone can lower call quality, so I'll add guardrail metrics (connect rate, complaints, "
                       "promise-to-pay kept rate) rather than optimise calls per day on its own.")
            ctx["target_challenged"] = True
    if profile == "data_mismatch" and not ctx.get("truth_challenged") and (s.get("component") or {}).get("value") == "dashboard":
        ev = (s.get("expected_value") or {}).get("value")
        if ev and not (s.get("source_of_truth") or {}).get("value"):
            out.append("You said the number should be different. To check it fairly I need to know what it is being compared with, "
                       "because the dashboard and finance reports can legitimately count payments differently (for example pending or reversed payments).")
            ctx["truth_challenged"] = True
    return out


# --------------------------------------------------------------------------- update step
def _same(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        if "value" in a and "value" in b:
            return abs(float(a["value"]) - float(b["value"])) < 0.01
        return a == b
    return a == b


def _display(v) -> str:
    if isinstance(v, dict):
        if "from" in v:
            return f"{v['from']} to {v['to']}"
        if "region" in v:
            return "all regions" if v["region"] == "ALL" else v["region"]
        if "value" in v:
            return str(v.get("raw") or f"{v['value']:g} {v.get('unit', '')}".strip())
    return str(v)


def update_context(ctx: dict, profile: str, text: str, message_ref: str, today: date | None = None,
                   llm_extracted: dict | None = None) -> dict:
    """Merge facts from one user message into the context. Returns a change summary."""
    today = today or date.today()
    ctx.setdefault("slots", {})
    ctx.setdefault("unknown", [])
    ctx.setdefault("asked", {})
    ctx.setdefault("contradictions", [])
    ctx["profile"] = profile
    roles = []
    for slot in ctx.get("last_asked", []):
        if slot == "actual_value":
            roles.append("actual")
        if slot == "expected_value":
            roles.append("expected")
    ctx["last_asked_roles"] = roles
    filled, contradicted, resolved = [], [], []

    # 1. Resolve open contradictions first.
    for c in ctx["contradictions"]:
        if c["status"] != "open":
            continue
        new_val = _extract(c["slot"], text, ctx, today)
        choice = None
        if new_val is not None and _same(new_val, c["new"]):
            choice = "new"
        elif new_val is not None and _same(new_val, c["previous"]):
            choice = "previous"
        elif re.search(r"\b(new|latest|second|later|updated|correct one is the last)\b", text, re.I):
            choice = "new"
        elif re.search(r"\b(first|earlier|previous|original|old)\b", text, re.I):
            choice = "previous"
        elif nlu.is_dont_know(text) or c.get("asked", 0) >= 2:
            choice = "previous"
            c["note"] = "requester could not confirm; earlier value kept"
        if choice:
            c["status"] = "resolved"
            c["resolved_to"] = choice
            if choice == "new":
                ctx["slots"][c["slot"]] = {"value": c["new"], "source": message_ref}
            resolved.append(c["slot"])

    # 2. Run every extractor (plus anything an LLM extracted).
    slots = PROFILES[profile]
    for slot in slots:
        if slot.name in resolved:
            continue
        value = (llm_extracted or {}).get(slot.name)
        if value in (None, "", []):
            value = _extract(slot.name, text, ctx, today)
        if value is None:
            continue
        current = ctx["slots"].get(slot.name)
        if current is None or slot.name in ctx["unknown"]:
            ctx["slots"][slot.name] = {"value": value, "source": message_ref}
            if slot.name in ctx["unknown"]:
                ctx["unknown"].remove(slot.name)
            filled.append(slot.name)
        elif not _same(current["value"], value) and slot.name in (
                "actual_value", "expected_value", "date_range", "observed_time", "success_baseline", "target", "filters"):
            ctx["contradictions"].append({"slot": slot.name, "previous": current["value"], "new": value,
                                          "previous_source": current["source"], "new_source": message_ref,
                                          "status": "open"})
            contradicted.append(slot.name)

    # 3. A direct answer to a free-text question fills that slot.
    asked = [s for s in ctx.get("last_asked", []) if s not in ctx["slots"]]
    if asked and not filled and not contradicted and not resolved:
        if nlu.is_dont_know(text):
            for name in asked:
                if name not in ctx["unknown"]:
                    ctx["unknown"].append(name)
        else:
            free = [s for s in slots if s.name in asked and s.freeform]
            if free:
                ctx["slots"][free[0].name] = {"value": nlu.short(text, 300), "source": message_ref}
                filled.append(free[0].name)
    elif asked and nlu.is_dont_know(text):
        for name in asked:
            if name not in ctx["slots"] and name not in ctx["unknown"]:
                ctx["unknown"].append(name)
    return {"filled": filled, "contradicted": contradicted, "resolved": resolved}


def missing_slots(ctx: dict, profile: str) -> list[Slot]:
    have = set(ctx.get("slots", {})) | set(ctx.get("unknown", []))
    return [s for s in sorted(PROFILES[profile], key=lambda s: s.priority) if s.name not in have]


def is_sufficient(ctx: dict, profile: str) -> tuple[bool, list[str]]:
    """Sufficient when every required slot is known (or explicitly unknown) and no contradiction is open."""
    if any(c["status"] == "open" for c in ctx.get("contradictions", [])):
        return False, ["open contradiction"]
    required_missing = [s.name for s in missing_slots(ctx, profile) if s.required]
    if not required_missing:
        return True, []
    if ctx.get("question_turns", 0) >= MAX_QUESTION_TURNS:
        return True, required_missing  # proceed with explicit assumptions
    return False, required_missing


def next_questions(ctx: dict, profile: str) -> tuple[list[str], list[str]]:
    """Pick up to two related missing slots (same group) and phrase questions."""
    open_c = [c for c in ctx.get("contradictions", []) if c["status"] == "open"]
    if open_c:
        c = open_c[0]
        c["asked"] = c.get("asked", 0) + 1
        label = next(s.label for s in PROFILES[profile] if s.name == c["slot"]).lower()
        return ([f"I have two different values for the {label}: earlier you said {_display(c['previous'])}, "
                 f"now {_display(c['new'])}. Which one is correct? I won't overwrite the first one until you confirm."],
                [c["slot"]])
    missing = missing_slots(ctx, profile)
    required = [s for s in missing if s.required]
    pool = required or [s for s in missing if ctx.get("asked", {}).get(s.name, 0) == 0]
    if not pool:
        return [], []
    first = pool[0]
    chosen = [first]
    if first.group:
        chosen += [s for s in pool[1:] if s.group == first.group][:1]
    return [_question_for(s.name, ctx) for s in chosen], [s.name for s in chosen]


def summary_lines(ctx: dict, profile: str) -> list[str]:
    lines = []
    for s in sorted(PROFILES[profile], key=lambda s: s.priority):
        if s.name in ctx.get("slots", {}):
            lines.append(f"{s.label}: {_display(ctx['slots'][s.name]['value'])}")
        elif s.name in ctx.get("unknown", []):
            lines.append(f"{s.label}: unknown (requester could not say)")
    return lines


def slot_value(ctx: dict, name: str, default=None):
    entry = ctx.get("slots", {}).get(name)
    return entry["value"] if entry else default


LLM_GATHER_SCHEMA = {
    "type": "object",
    "properties": {
        "extracted": {"type": "object", "description": "slot name -> value found in the latest message only"},
        "challenge": {"type": ["string", "null"], "description": "an assumption worth challenging, if any"},
    },
    "required": ["extracted"],
}


def llm_extract(provider, profile: str, ctx: dict, text: str, request_id: int | None) -> tuple[dict, str | None]:
    """LLM-assisted extraction; results still go through update_context (same ledger and contradiction rules)."""
    slots = [{"name": s.name, "label": s.label, "required": s.required} for s in PROFILES[profile]]
    prompt = (f"Profile: {profile}\nSlots: {slots}\nAlready known: {ctx.get('slots', {})}\n"
              f"Latest user message: {text}\n\nExtract only facts explicitly stated in the latest message. "
              "Use {\"from\": ISO, \"to\": ISO} for date ranges and {\"value\": number, \"unit\": str} for numbers.")
    out = provider.complete_json(system="You extract facts for a requirement-gathering agent. Never invent values.",
                                 prompt=prompt, schema=LLM_GATHER_SCHEMA, purpose="gather_extract", request_id=request_id)
    valid = {s.name for s in PROFILES[profile]}
    return {k: v for k, v in (out.get("extracted") or {}).items() if k in valid}, out.get("challenge")
