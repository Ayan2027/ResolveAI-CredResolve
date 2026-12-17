"""Offline provider. It never fabricates model output: agent modules check
`is_mock` and run their deterministic policies instead of calling it."""
from .base import LLMError, LLMProvider, ToolLoopResult


class MockProvider(LLMProvider):
    name = "mock"
    model = "deterministic-policy-v1"
    is_mock = True

    def available(self) -> bool:
        return True

    def complete_json(self, **kwargs) -> dict:
        raise LLMError("MockProvider has no language model; use the deterministic policy")

    def run_tools(self, **kwargs) -> ToolLoopResult:
        raise LLMError("MockProvider has no language model; use the deterministic policy")
