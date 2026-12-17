"""Small shared helpers."""
import copy
import json
from datetime import datetime, timezone
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clone(value: Any) -> Any:
    """Deep copy a JSON value so a reassigned column is seen as changed."""
    return copy.deepcopy(value) if value is not None else value


def truncate(value: Any, limit: int = 6000) -> Any:
    """Keep stored tool results bounded."""
    text = json.dumps(value, default=str)
    if len(text) <= limit:
        return value
    return {"truncated": True, "preview": text[:limit]}


def fmt_inr(amount: float | int | None) -> str:
    """Indian digit grouping: 455700 -> ₹4,55,700."""
    if amount is None:
        return "n/a"
    negative = amount < 0
    n = int(round(abs(amount)))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return ("-" if negative else "") + "₹" + s
