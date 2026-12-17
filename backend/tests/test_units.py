"""Unit tests: NLU extractors, fix patterns, embeddings, LLM provider plumbing (fake client)."""
from datetime import date
from types import SimpleNamespace

from app.agent import gathering, nlu
from app.knowledge.embeddings import cosine, get_embedder
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import ToolSpec
from app.tools import fix_patterns
from app.util import fmt_inr


def test_parse_indian_amounts_and_roles():
    out = nlu.parse_amounts("Dashboard shows ₹4,55,700 but finance says it should be 4.25 lakh")
    assert out[0]["value"] == 455700 and out[0]["role"] == "actual"
    assert out[1]["value"] == 425000 and out[1]["role"] == "expected"
    assert nlu.parse_amounts("since 2026") == []


def test_parse_dates_and_times():
    today = date(2026, 12, 17)
    assert nlu.parse_date_range("1 Dec to 7 Dec", today) == ("2026-12-01", "2026-12-07")
    assert nlu.parse_date_range("1-14 december", today) == ("2026-12-01", "2026-12-14")
    assert nlu.parse_date_range("this month", today) == ("2026-12-01", "2026-12-17")
    assert nlu.parse_clock_time("after 7 PM") == "19:00"
    assert nlu.parse_clock_time("from 6:30 pm") == "18:30"


def test_gathering_never_reasks_known_slots():
    ctx = {}
    gathering.update_context(ctx, "data_mismatch", "The collection dashboard for 1 Dec to 7 Dec, all regions, is wrong", "m1",
                             today=date(2026, 12, 17))
    _, slots = gathering.next_questions(ctx, "data_mismatch")
    assert "date_range" not in slots and "filters" not in slots and "component" not in slots


def test_fmt_inr():
    assert fmt_inr(455700) == "₹4,55,700" and fmt_inr(1234567) == "₹12,34,567" and fmt_inr(999) == "₹999"


def test_fix_patterns_apply_only_where_they_fit():
    src = 'sql = """\n    SELECT SUM(p.amount) FROM payments p\n    WHERE p.payment_date BETWEEN ? AND ?\n"""\n'
    patch = fix_patterns.exclude_non_success(src, "x.py")
    assert "AND p.status = 'SUCCESS'" in patch.new_content
    assert fix_patterns.exclude_non_success(patch.new_content, "x.py") is None  # idempotent: already filtered
    assert fix_patterns.bound_ratio("x = 1", "x.py") is None


def test_embeddings_rank_related_text_higher():
    e = get_embedder()
    q = e.embed("customers not receiving whatsapp reminders")
    assert cosine(q, e.embed("WhatsApp payment reminders not delivered")) > cosine(q, e.embed("dashboard totals wrong"))


class _FakeMessages:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)


def _resp(content, stop="end_turn"):
    return SimpleNamespace(content=content, stop_reason=stop, usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def test_anthropic_provider_structured_output_and_tool_loop(client):
    tool_use = SimpleNamespace(type="tool_use", id="t1", name="lookup", input={"q": "x"},
                               model_dump=lambda: {"type": "tool_use", "id": "t1", "name": "lookup", "input": {"q": "x"}})
    text = SimpleNamespace(type="text", text="done", model_dump=lambda: {"type": "text", "text": "done"})
    emit = SimpleNamespace(type="tool_use", id="e1", name="emit_result", input={"category": "bug"})
    fake = SimpleNamespace(messages=_FakeMessages([_resp([emit]), _resp([tool_use], "tool_use"), _resp([text])]))
    p = AnthropicProvider(client=fake, model="test-model")
    assert p.complete_json(system="s", prompt="p", schema={"type": "object"}, purpose="t") == {"category": "bug"}
    assert fake.messages.calls[0]["tool_choice"] == {"type": "tool", "name": "emit_result"}
    seen = []
    spec = ToolSpec(name="lookup", description="d", input_schema={"type": "object"}, handler=lambda q: seen.append(q) or {"ok": 1})
    out = p.run_tools(system="s", prompt="p", tools=[spec], purpose="t")
    assert seen == ["x"] and out.final_text == "done" and len(out.tool_calls) == 1
    # usage is metered for cost visibility
    from app.db import SessionLocal
    from app.models import LlmUsage
    with SessionLocal() as db:
        assert db.query(LlmUsage).count() >= 3
