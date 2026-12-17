"""Runtime configuration, read from environment variables (see .env.example)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    for candidate in (BACKEND_DIR / ".env", REPO_DIR / ".env"):
        if candidate.exists():
            for line in candidate.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get(
        "DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'var' / 'resolveai.db'}"))
    secret_key: str = field(default_factory=lambda: os.environ.get("SECRET_KEY", "dev-only-change-me"))
    token_ttl_hours: int = field(default_factory=lambda: int(os.environ.get("TOKEN_TTL_HOURS", "12")))
    # LLM provider: "mock" (deterministic, offline) or "anthropic".
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", "mock").lower())
    anthropic_api_key: str | None = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY") or None)
    anthropic_model: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5"))
    llm_max_tokens: int = field(default_factory=lambda: int(os.environ.get("LLM_MAX_TOKENS", "2048")))
    llm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("LLM_TIMEOUT_S", "60")))
    # Cost per million tokens (USD), used for cost accounting only.
    llm_input_cost_per_mtok: float = field(default_factory=lambda: float(os.environ.get("LLM_INPUT_COST_PER_MTOK", "3")))
    llm_output_cost_per_mtok: float = field(default_factory=lambda: float(os.environ.get("LLM_OUTPUT_COST_PER_MTOK", "15")))
    sandbox_source: Path = field(default_factory=lambda: Path(os.environ.get(
        "SANDBOX_SOURCE", str(REPO_DIR / "sandbox" / "collections_app"))))
    workspace_root: Path = field(default_factory=lambda: Path(os.environ.get(
        "WORKSPACE_ROOT", str(BACKEND_DIR / "var" / "workspaces"))))
    tool_timeout_s: int = field(default_factory=lambda: int(os.environ.get("TOOL_TIMEOUT_S", "60")))
    cors_origins: list[str] = field(default_factory=lambda: os.environ.get(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080").split(","))
    seed_demo_data: bool = field(default_factory=lambda: _bool("SEED_DEMO_DATA", True))


settings = Settings()

# Runtime-adjustable defaults; persisted in the `settings` table and editable by Admins.
DEFAULT_RUNTIME_SETTINGS = {
    "require_approval_for_sandbox_patch": True,
    "max_fix_attempts": 3,
    "duplicate_similarity_threshold": 0.62,
    "knowledge_top_k": 5,
    "auto_start_investigation": True,
}
