"""Dialer guard: decides whether an agent may place a call right now.

The calling window comes from config/calling_policy.json, which is owned by the
compliance team (see the policy's `source_rule`).
"""
import json
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
POLICY_PATH = ROOT / "config" / "calling_policy.json"


def load_policy(path: Path | None = None) -> dict:
    with open(path or POLICY_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def is_call_allowed(at: datetime, policy: dict | None = None) -> tuple[bool, str]:
    """Return (allowed, reason) for a call attempt at `at`.

    Naive datetimes are treated as the policy's local timezone.
    """
    policy = policy or load_policy()
    tz = ZoneInfo(policy["timezone"])
    local = at.astimezone(tz) if at.tzinfo else at.replace(tzinfo=tz)
    start = time.fromisoformat(policy["window_start"])
    end = time.fromisoformat(policy["window_end"])
    if local.date().isoformat() in policy.get("blocked_dates", []):
        return False, "BLOCKED_DATE"
    current = local.time()
    if current < start or current >= end:
        return False, "OUTSIDE_CALLING_WINDOW"
    return True, "OK"
