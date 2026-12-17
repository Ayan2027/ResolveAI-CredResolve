"""Deterministic language understanding used by the offline (mock) policy.

These extractors turn free text into typed facts: components, date ranges,
money amounts (Indian formats), regions, clock times and intent cues. They are
deliberately conservative: when unsure they return None and the gathering
module asks instead of guessing.
"""
import re
from datetime import date, timedelta

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

COMPONENTS = {
    "dashboard": [r"dashboard", r"collection (?:numbers|figures|amount|total)", r"tiles?"],
    "leaderboard": [r"leaderboard", r"recovery rate", r"agent rank", r"ranking"],
    "dialer": [r"dial(?:l)?er", r"\bcall(?:s|ing)?\b", r"calling"],
    "whatsapp": [r"whats ?app", r"\bmessages?\b", r"\bsms\b", r"reminders?"],
    "reports": [r"reports?", r"download", r"export"],
    "payments": [r"payments?", r"upi", r"gateway"],
    "productivity": [r"productivity", r"efficien", r"throughput"],
    "crm": [r"\bcrm\b", r"notes?", r"account history"],
}
# Components that have an authorised integration in the sandbox.
SANDBOX_COMPONENTS = {"dashboard", "leaderboard", "dialer"}

REGIONS = ["north", "south", "east", "west"]

BUG_CUES = [r"incorrect", r"\bwrong\b", r"not (?:working|matching|showing|loading|correct)", r"mismatch",
            r"\berror\b", r"broken", r"fail(?:s|ed|ing)?\b", r"doesn'?t match", r"don'?t match", r"crash",
            r"inflated", r"impossible", r"above 100", r"more than 100", r"discrepan", r"bug", r"showing"]
FEATURE_CUES = [r"\bwe need\b", r"\bneed (?:an?|to|the)\b", r"\bwant\b", r"\badd\b", r"\bnew\b", r"ability to",
                r"option to", r"would like", r"\bbuild\b", r"introduce", r"\bfeature\b", r"\bAI\b", r"automate"]
ENHANCE_CUES = [r"improve", r"better", r"faster", r"enhance", r"existing", r"currently", r"extend", r"also",
                r"more (?:options|filters)", r"upgrade", r"optimi[sz]e", r"would be (?:great|nice|good|helpful)",
                r"it would help", r"could (?:also )?(?:show|display|have|support|include)"]
RESTRICT_CUES = [r"not allow", r"isn'?t allow", r"blocked", r"unable to", r"can'?t\b", r"cannot", r"not able to",
                 r"restrict", r"prevent", r"after \d{1,2}\s*(?:pm|am)", r"denied", r"permission"]
CONFIG_CUES = [r"setting", r"configur", r"template", r"permission", r"access", r"limit", r"threshold",
               r"enable", r"disable", r"toggle", r"policy", r"locked", r"lock(?:ed)? out", r"password", r"log ?in\b",
               r"retry count", r"change the .{0,30} from \d", r"increase the .{0,30} (?:limit|count)", r"\brole\b"]
DONT_KNOW = [r"\bdon'?t know\b", r"\bnot sure\b", r"\bno idea\b", r"\bunknown\b", r"\bskip\b", r"\bn/?a\b",
             r"\bcan'?t say\b", r"that'?s all"]
AI_CUES = [r"\bAI\b", r"\bA\.I\.", r"artificial intelligence", r"machine learning", r"\bML\b", r"\bGPT\b",
           r"chat ?bot", r"\bLLM\b", r"gen ?ai"]


def has_any(patterns: list[str], text: str, flags=re.I) -> list[str]:
    return [p for p in patterns if re.search(p, text, flags)]


def detect_components(text: str) -> list[str]:
    found = []
    for comp, pats in COMPONENTS.items():
        if has_any(pats, text):
            found.append(comp)
    return found


def primary_component(text: str) -> str | None:
    comps = detect_components(text)
    for preferred in ("leaderboard", "dashboard", "dialer", "whatsapp", "reports", "payments", "crm", "productivity"):
        if preferred in comps:
            return preferred
    return None


def _month(tok: str) -> int:
    return MONTHS[tok[:3].lower()]


def parse_date_range(text: str, today: date | None = None) -> tuple[str, str] | None:
    today = today or date.today()
    t = text.lower()
    iso = re.findall(r"(20\d\d-\d\d-\d\d)", t)
    if len(iso) >= 2:
        return iso[0], iso[1]
    if len(iso) == 1:
        return iso[0], iso[0]
    # "1 to 7 Dec", "1-7 dec", "1st - 7th december"
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s*(?:to|-|–|till|until|and)\s*(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?" + MONTH_RE, t)
    if m:
        mon = _month(m.group(3))
        year = today.year if mon <= today.month else today.year - 1
        return date(year, mon, int(m.group(1))).isoformat(), date(year, mon, int(m.group(2))).isoformat()
    # "1 Dec to 7 Dec", "Dec 1 - Dec 7"
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s*" + MONTH_RE + r"\s*(?:to|-|–|till|until)\s*(\d{1,2})(?:st|nd|rd|th)?\s*" + MONTH_RE, t)
    if m:
        m1, m2 = _month(m.group(2)), _month(m.group(4))
        y = today.year
        return date(y, m1, int(m.group(1))).isoformat(), date(y, m2, int(m.group(3))).isoformat()
    m = re.search(MONTH_RE + r"\s*(\d{1,2})\s*(?:to|-|–)\s*" + MONTH_RE + r"?\s*(\d{1,2})", t)
    if m:
        m1 = _month(m.group(1))
        m2 = _month(m.group(3)) if m.group(3) else m1
        return date(today.year, m1, int(m.group(2))).isoformat(), date(today.year, m2, int(m.group(4))).isoformat()
    if "last week" in t:
        start = today - timedelta(days=today.weekday() + 7)
        return start.isoformat(), (start + timedelta(days=6)).isoformat()
    if "this week" in t:
        start = today - timedelta(days=today.weekday())
        return start.isoformat(), today.isoformat()
    if "this month" in t or "month to date" in t or "mtd" in t:
        return today.replace(day=1).isoformat(), today.isoformat()
    if "yesterday" in t:
        d = today - timedelta(days=1)
        return d.isoformat(), d.isoformat()
    if re.search(r"\btoday\b", t):
        return today.isoformat(), today.isoformat()
    return None


AMOUNT_RE = re.compile(
    r"(?P<cur>₹|rs\.?|inr)?\s*(?P<num>\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*(?P<unit>lakhs?|lacs?|l\b|crores?|cr\b|k\b|thousand)?",
    re.I)


def parse_amounts(text: str) -> list[dict]:
    """Money-like numbers with a guessed role (expected / actual / None)."""
    out = []
    for m in AMOUNT_RE.finditer(text):
        raw_num, cur, unit = m.group("num"), m.group("cur"), (m.group("unit") or "").lower()
        if not (cur or unit or "," in raw_num or len(raw_num.replace(".", "")) >= 5):
            continue
        tail = text[m.end():m.end() + 4].lower()
        if tail.startswith(("%", " %", " percent")):
            continue
        value = float(raw_num.replace(",", ""))
        if unit.startswith(("lakh", "lac")) or unit == "l":
            value *= 100_000
        elif unit.startswith(("crore", "cr")):
            value *= 10_000_000
        elif unit in ("k", "thousand"):
            value *= 1000
        if 2000 <= value <= 2100 and not (cur or unit or "," in raw_num):
            continue  # a year
        before = text[max(0, m.start() - 70):m.start()].lower()
        role = None
        exp_pos = max(before.rfind(w) for w in ("expected", "should be", "should show", "finance", "actual collection",
                                                 "reconcil", "bank statement", "correct", "real", "supposed", "ought"))
        act_pos = max(before.rfind(w) for w in ("showing", "shows", "displays", "dashboard says", "it says",
                                                 "we see", "displayed", "reports", "is showing", "currently"))
        if exp_pos > act_pos and exp_pos >= 0:
            role = "expected"
        elif act_pos > exp_pos and act_pos >= 0:
            role = "actual"
        out.append({"value": round(value, 2), "raw": m.group(0).strip(), "role": role})
    return out


def parse_region(text: str) -> str | None:
    t = text.lower()
    if re.search(r"all regions|no filters?|without (?:any )?filters?|no region|across (?:all )?regions|overall|pan[- ]india", t):
        return "ALL"
    for r in REGIONS:
        if re.search(rf"\b{r}\b", t):
            return r.capitalize()
    return None


def parse_clock_time(text: str) -> str | None:
    t = text.lower()
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", t)
    if m:
        h, mins, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if ampm == "pm" and h != 12:
            h += 12
        if ampm == "am" and h == 12:
            h = 0
        return f"{h:02d}:{mins:02d}"
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", t)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    return None


def parse_percent(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)]


def parse_counts(text: str) -> list[dict]:
    """'60 calls a day', '200 agents' -> [{'value':60,'unit':'calls/day'}, ...]"""
    out = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(calls?|agents?|accounts?|minutes?|mins?|hours?|hrs?|ptps?|promises?)"
                         r"(?:\s*(?:a|per|/|each)\s*(day|shift|hour|agent|call))?", text, re.I):
        unit = m.group(2).lower().rstrip("s")
        if unit in ("min",):
            unit = "minute"
        if unit in ("hr",):
            unit = "hour"
        per = (m.group(3) or "").lower()
        out.append({"value": float(m.group(1)), "unit": unit + (f"/{per}" if per else ""), "raw": m.group(0)})
    return out


def is_dont_know(text: str) -> bool:
    return bool(has_any(DONT_KNOW, text)) and len(text) < 160


def mentions_ai(text: str) -> bool:
    return bool(has_any(AI_CUES, text, flags=0) or re.search(r"artificial intelligence|machine learning|chat ?bot", text, re.I))


def short(text: str, n: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"
