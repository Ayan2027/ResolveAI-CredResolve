"""Select the configured provider; fall back to mock (and say so) if unavailable."""
from ..config import settings
from .anthropic_provider import AnthropicProvider
from .base import LLMProvider
from .mock import MockProvider

_override: LLMProvider | None = None


def set_provider(provider: LLMProvider | None) -> None:
    """Test hook / admin switch."""
    global _override
    _override = provider


def get_provider() -> LLMProvider:
    if _override is not None:
        return _override
    if settings.llm_provider == "anthropic":
        provider = AnthropicProvider()
        if provider.available():
            return provider
    return MockProvider()


def provider_status() -> dict:
    p = get_provider()
    info = p.describe()
    info["configured"] = settings.llm_provider
    if settings.llm_provider == "anthropic" and p.is_mock:
        info["warning"] = "LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is missing: running deterministic mock mode"
    return info
