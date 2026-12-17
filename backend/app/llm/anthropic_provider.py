"""Claude provider (Anthropic Messages API).

Structured output is obtained by forcing a single `emit_result` tool whose
input schema is the requested JSON schema. Tool use runs a bounded loop; tool
handlers are executed by our own code, so the model can only *request*
actions, never perform them directly.
"""
import json
import time

from ..config import settings
from ..db import SessionLocal
from ..models import LlmUsage
from .base import LLMError, LLMProvider, ToolLoopResult, ToolSpec


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, client=None, model: str | None = None):
        self.model = model or settings.anthropic_model
        self._client = client

    @property
    def client(self):
        if self._client is None:
            if not settings.anthropic_api_key:
                raise LLMError("ANTHROPIC_API_KEY is not set")
            import anthropic
            self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.llm_timeout_s)
        return self._client

    def available(self) -> bool:
        return self._client is not None or bool(settings.anthropic_api_key)

    def _meter(self, resp, purpose: str, request_id: int | None, started: float) -> None:
        usage = getattr(resp, "usage", None)
        tin = getattr(usage, "input_tokens", 0) or 0
        tout = getattr(usage, "output_tokens", 0) or 0
        cost = tin / 1e6 * settings.llm_input_cost_per_mtok + tout / 1e6 * settings.llm_output_cost_per_mtok
        db = SessionLocal()
        try:
            db.add(LlmUsage(request_id=request_id, provider=self.name, model=self.model, purpose=purpose,
                            input_tokens=tin, output_tokens=tout, cost_usd=round(cost, 6),
                            latency_ms=int((time.time() - started) * 1000)))
            db.commit()
        finally:
            db.close()

    def _create(self, **kwargs):
        last = None
        for attempt in range(3):  # retry transient failures with backoff
            try:
                return self.client.messages.create(**kwargs)
            except LLMError:
                raise
            except Exception as exc:  # network / overload / rate limit
                last = exc
                time.sleep(1.5 * (attempt + 1))
        raise LLMError(f"Anthropic call failed after retries: {last}")

    def complete_json(self, *, system: str, prompt: str, schema: dict, purpose: str,
                      request_id: int | None = None) -> dict:
        started = time.time()
        resp = self._create(
            model=self.model, max_tokens=settings.llm_max_tokens, system=system,
            messages=[{"role": "user", "content": prompt}],
            tools=[{"name": "emit_result", "description": "Return the structured result.", "input_schema": schema}],
            tool_choice={"type": "tool", "name": "emit_result"},
        )
        self._meter(resp, purpose, request_id, started)
        for block in resp.content:
            if getattr(block, "type", None) == "tool_use":
                return dict(block.input)
        raise LLMError("Model did not return structured output")

    def run_tools(self, *, system: str, prompt: str, tools: list[ToolSpec], purpose: str,
                  request_id: int | None = None, max_steps: int = 8) -> ToolLoopResult:
        by_name = {t.name: t for t in tools}
        messages: list[dict] = [{"role": "user", "content": prompt}]
        calls: list[dict] = []
        tool_defs = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        for _ in range(max_steps):
            started = time.time()
            resp = self._create(model=self.model, max_tokens=settings.llm_max_tokens, system=system,
                                messages=messages, tools=tool_defs)
            self._meter(resp, purpose, request_id, started)
            messages.append({"role": "assistant", "content": [b.model_dump() if hasattr(b, "model_dump") else b
                                                              for b in resp.content]})
            uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
            if not uses:
                text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text")
                return ToolLoopResult(final_text=text, tool_calls=calls, stopped_reason=resp.stop_reason or "end_turn")
            results = []
            for use in uses:
                spec = by_name.get(use.name)
                if spec is None:
                    out = {"error": f"unknown tool {use.name}"}
                else:
                    try:
                        out = spec.handler(**dict(use.input))
                    except Exception as exc:  # tool failure is reported back to the model
                        out = {"error": str(exc)}
                calls.append({"tool": use.name, "input": dict(use.input), "output": out})
                results.append({"type": "tool_result", "tool_use_id": use.id,
                                "content": json.dumps(out, default=str)[:12000]})
            messages.append({"role": "user", "content": results})
        return ToolLoopResult(final_text="", tool_calls=calls, stopped_reason="max_steps")
