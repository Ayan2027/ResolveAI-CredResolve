"""Local, dependency-free text embeddings.

`HashingEmbedder` maps normalised unigrams and bigrams into a fixed-size
signed vector (the "hashing trick") and L2-normalises it. It runs offline,
costs nothing and is deterministic, which keeps evaluation reproducible.
It captures lexical overlap and a small domain synonym table, not deep
semantics; `get_embedder()` is the seam where a sentence-transformer or a
hosted embedding API could be plugged in.
"""
import hashlib
import math
import re

STOPWORDS = set("""a an the is are was were be been being of to in on for and or not no it its this that these those
with as at by from we our you your they them their he she his her i me my us can could should would will shall may
might must do does did done have has had please just also very so too there here what which who whom when where why
how all any some into than then up out about over after before again more most only own same such""".split())

SYNONYMS = {
    "calls": "call", "calling": "call", "dial": "call", "dialer": "call", "dialler": "call", "phone": "call",
    "collections": "collection", "collected": "collection", "collect": "collection", "recovery": "collection",
    "numbers": "amount", "figures": "amount", "total": "amount", "totals": "amount", "values": "amount",
    "wrong": "incorrect", "mismatch": "incorrect", "mismatching": "incorrect", "matching": "match",
    "downloads": "export", "download": "export", "exports": "export", "csv": "export", "excel": "export",
    "msgs": "message", "messages": "message", "sms": "message", "whatsapp": "whatsapp",
    "agents": "agent", "telecallers": "agent", "telecaller": "agent", "executives": "agent",
    "reports": "report", "dashboards": "dashboard", "slow": "latency", "lag": "latency", "laggy": "latency",
    "pm": "evening", "night": "evening", "evenings": "evening", "7pm": "evening",
    "leaderboard": "leaderboard", "ranking": "leaderboard", "customers": "customer", "borrowers": "customer",
    "borrower": "customer", "mobile": "call", "masked": "mask", "masking": "mask", "hide": "mask",
    "receiv": "deliver", "received": "deliver", "sent": "deliver", "send": "deliver", "reach": "deliver",
    "reminder": "message", "notification": "message", "notif": "message",
}


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for w in words:
        if w in STOPWORDS or len(w) < 2:
            continue
        w = SYNONYMS.get(w, w)
        if len(w) > 5 and w.endswith("ing"):
            w = w[:-3]
        elif len(w) > 4 and w.endswith("ed"):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(SYNONYMS.get(w, w))
    return out


class HashingEmbedder:
    name = "hashing-512-v1"

    def __init__(self, dim: int = 512):
        self.dim = dim

    def _index(self, feature: str) -> tuple[int, float]:
        h = hashlib.md5(feature.encode()).digest()
        return int.from_bytes(h[:4], "little") % self.dim, (1.0 if h[4] & 1 else -1.0)

    def embed(self, text: str) -> list[float]:
        tokens = tokenize(text)
        vec = [0.0] * self.dim
        feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for f in feats:
            idx, sign = self._index(f)
            vec[idx] += sign * (0.6 if "_" in f else 1.0)
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [round(v / norm, 5) for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


_embedder = HashingEmbedder()


def get_embedder() -> HashingEmbedder:
    return _embedder
