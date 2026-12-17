"""Provider abstraction.

Agent modules depend only on `LLMProvider`. Two implementations exist:

* `MockProvider` – no network, no key. `is_mock = True` tells agent modules to
  use their deterministic policies (rule/heuristic reasoning over real tool
  results). Nothing it returns is presented as model output.
* `AnthropicProvider` – Claude via the official SDK, with structured output
  (forced tool call) and a tool-use loop.

Every call is metered into `llm_usage` for latency/cost visibility.
"""
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    handler: Callable[..., dict]
    side_effect: str = "read"  # read | sandbox_write


@dataclass
class ToolLoopResult:
    final_text: str
    tool_calls: list[dict] = field(default_factory=list)
    stopped_reason: str = "end_turn"


class LLMError(RuntimeError):
    pass


class LLMProvider(ABC):
    name: str = "base"
    model: str = ""
    is_mock: bool = False

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def complete_json(self, *, system: str, prompt: str, schema: dict, purpose: str,
                      request_id: int | None = None) -> dict:
        """Return an object matching `schema` (validated by the caller)."""

    @abstractmethod
    def run_tools(self, *, system: str, prompt: str, tools: list[ToolSpec], purpose: str,
                  request_id: int | None = None, max_steps: int = 8) -> ToolLoopResult:
        """Let the model call `tools` until it stops or `max_steps` is reached."""

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "mock": self.is_mock, "available": self.available()}
