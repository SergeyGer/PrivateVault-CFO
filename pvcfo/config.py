"""Application configuration.

All runtime configuration is environment-driven with safe local defaults.
Secrets are never committed: ``.env`` is git-ignored and ``.env.example`` only
contains placeholders.  The same settings object is shared by the API,
masking service and gateway processes; the gateway only reads the fields it
needs and is deployed without ledger database credentials.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent

PROFILE_LITERAL = Literal["local", "hybrid", "demo", "test", "prod"]
MODE_LITERAL = Literal["local_only", "strict_hybrid", "controlled_hybrid"]
CLOUD_PROVIDER_LITERAL = Literal["mock", "deepseek", "openrouter"]
EMBEDDING_PROVIDER_LITERAL = Literal["hashing", "ollama", "fastembed"]
LOCAL_LLM_LITERAL = Literal["none", "ollama"]
MARKET_PROVIDER_LITERAL = Literal["fixture", "ecb"]


def _alias(name: str, *fallbacks: str) -> AliasChoices:
    """Accept the profile-prefixed name and the legacy un-prefixed names."""
    return AliasChoices(f"PVC_FO_{name}", *fallbacks, name)


class Settings(BaseSettings):
    """Runtime settings for every PrivateVault CFO process."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        env_prefix="PVC_FO_",
        extra="ignore",
        case_sensitive=False,
    )

    # --- deployment -----------------------------------------------------
    profile: PROFILE_LITERAL = Field(
        default="local", validation_alias=_alias("PROFILE", "PVC_FO_ENV", "ENV")
    )
    mode: MODE_LITERAL = "local_only"
    hybrid_enabled: bool = False
    demo_mode: bool = False
    log_level: str = "INFO"
    as_of_date: str = ""
    workspace_id: str = "default"
    workspace_name: str = "Personal"
    base_currency: str = "EUR"
    risk_profile: str = "conservative"

    # --- paths ----------------------------------------------------------
    data_dir: str = "data"
    policy_dir: str = "policies"
    schema_dir: str = "schemas"
    web_dist_dir: str = "apps/web/dist"
    synthetic_dir: str = "datasets/synthetic/corpus_v1"
    benchmark_dir: str = "benchmarks/results"
    evidence_dir: str = "evidence"
    capture_dir: str = ""
    market_fixture_path: str = ""

    # --- storage --------------------------------------------------------
    database_url: str = ""
    gateway_database_url: str = ""
    masking_database_url: str = ""
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = Field(
        default="", validation_alias=_alias("QDRANT_API_KEY", "QDRANT_API_KEY")
    )
    qdrant_collection: str = "pvcfo_chunks_v1"

    # --- UI / API authentication ---------------------------------------
    ui_username: str = "admin"
    ui_password: str = "change_me_local_password_1"
    session_secret: str = "change_me_session_secret_please_rotate"
    session_ttl_minutes: int = 480
    cookie_secure: bool = False
    login_rate_limit_per_minute: int = 10
    api_token: str = "change_me_service_token_please_rotate"
    consent_secret: str = "change_me_consent_secret_please_rotate"
    gateway_service_token: str = "change_me_gateway_token_please_rotate"
    consent_ttl_seconds: int = 600
    preview_ttl_seconds: int = 600
    consent_max_active: int = 8

    # --- privacy gateway / provider ------------------------------------
    gateway_url: str = "http://127.0.0.1:8002"
    cloud_provider: CLOUD_PROVIDER_LITERAL = "mock"
    cloud_base_url: str = "https://api.deepseek.com"
    cloud_model: str = "deepseek-chat"
    deepseek_api_key: str = Field(
        default="", validation_alias=_alias("DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY")
    )
    # OpenRouter (provider-independent OpenAI-compatible adapter).  The key is
    # read only by the isolated privacy gateway, never by the API or masking
    # service.  Routing is restricted to an explicit model/provider allowlist
    # with ZDR enforced and Safety Retention excluded.
    openrouter_api_key: str = Field(
        default="", validation_alias=_alias("OPENROUTER_API_KEY", "OPENROUTER_API_KEY")
    )
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model_allowlist: str = "openai/gpt-4.1-mini"
    openrouter_provider_allowlist: str = "azure"
    openrouter_zdr: bool = True
    openrouter_data_collection: str = "deny"
    openrouter_prompt_logging: bool = False
    openrouter_safety_retention: bool = False
    openrouter_structured_outputs: bool = True
    # Optional cost audit fallback: JSON object mapping an OpenRouter model id
    # to {"prompt": USD/1M tokens, "completion": USD/1M tokens}.  The gateway
    # prefers OpenRouter's reported usage.cost when present.
    openrouter_pricing: str = Field(default="")
    live_cloud_enabled: bool = False
    cloud_timeout_seconds: float = 30.0
    cloud_max_retries: int = 1
    cloud_backoff_seconds: float = 0.5
    circuit_breaker_failures: int = 3
    circuit_breaker_reset_seconds: float = 60.0
    disclosure_budget_max: int = 5
    disclosure_window_hours: int = 24
    disclosure_max_requests: int = 30
    dto_max_bytes: int = 4096
    request_ttl_seconds: int = 300
    capture_ttl_hours: int = 24
    mock_provider_mode: str = "valid"
    mock_provider_capture: bool = True
    market_provider: MARKET_PROVIDER_LITERAL = "fixture"
    provider_http_proxy: str = ""
    egress_proxy_url: str = ""
    market_proxy_url: str = ""
    market_source_url: str = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    market_stale_hours: int = 72

    # --- local AI / RAG -------------------------------------------------
    embedding_provider: EMBEDDING_PROVIDER_LITERAL = "hashing"
    embedding_model: str = "nomic-embed-text"
    embedding_dim: int = 384
    local_llm_provider: LOCAL_LLM_LITERAL = "none"
    local_llm_base_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias=_alias("LOCAL_LLM_BASE_URL", "LOCAL_LLM_BASE_URL"),
    )
    local_llm_model: str = "qwen2.5:1.5b-instruct"
    local_llm_timeout_seconds: float = 20.0
    local_llm_num_ctx: int = 4096
    local_llm_temperature: float = 0.0
    local_llm_json_schema: bool = True
    rag_top_k: int = 10
    rag_hybrid_semantic_weight: float = 0.55
    rag_hybrid_lexical_weight: float = 0.45
    rag_rerank_enabled: bool = True
    rag_rerank_candidates: int = 40
    rag_embedding_batch_size: int = 16

    # --- masking / encryption ------------------------------------------
    masking_salt: str = Field(
        default="change_me_deterministic_salt",
        validation_alias=_alias("MASKING_SALT", "MASKING_SALT"),
    )
    encryption_key: str = ""
    token_map_ttl_minutes: int = 15
    masking_url: str = ""
    ocr_enabled: bool = True
    ocr_language: str = "eng+deu"
    review_confidence_threshold: float = 0.85
    import_auto_commit: bool = True
    import_max_mb: int = 20
    import_max_pages: int = 100
    pdf_parser_version: str = "pvcfo-parser-1.0.0"
    export_include_raw: bool = False

    # --- worker / operations -------------------------------------------
    worker_enabled: bool = True
    worker_poll_seconds: float = 1.0
    outbox_max_attempts: int = 8
    rate_limit_per_minute: int = 240
    demo_rate_limit_per_minute: int = 40
    request_max_bytes: int = 64 * 1024
    n8n_base_url: str = Field(default="http://127.0.0.1:5678", validation_alias=_alias("N8N_BASE_URL", "N8N_BASE_URL"))
    n8n_api_key: str = Field(default="", validation_alias=_alias("N8N_API_KEY", "N8N_API_KEY"))
    n8n_owner_email: str = Field(
        default="admin@privatevault.local", validation_alias=_alias("N8N_OWNER_EMAIL", "N8N_OWNER_EMAIL")
    )
    n8n_owner_password: str = Field(
        default="", validation_alias=_alias("N8N_OWNER_PASSWORD", "N8N_OWNER_PASSWORD")
    )

    @field_validator("mode", mode="before")
    @classmethod
    def _normalise_mode(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("risk_profile")
    @classmethod
    def _normalise_risk_profile(cls, value: str) -> str:
        allowed = {"conservative", "balanced", "growth"}
        value = value.strip().lower()
        return value if value in allowed else "conservative"

    # --- derived paths --------------------------------------------------
    @property
    def root(self) -> Path:
        return REPO_ROOT

    def _resolve(self, value: str) -> Path:
        path = Path(value).expanduser()
        return path if path.is_absolute() else (self.root / path)

    @property
    def data_path(self) -> Path:
        return self._resolve(self.data_dir)

    @property
    def policy_path(self) -> Path:
        return self._resolve(self.policy_dir)

    @property
    def schema_path(self) -> Path:
        return self._resolve(self.schema_dir)

    @property
    def web_dist_path(self) -> Path:
        return self._resolve(self.web_dist_dir)

    @property
    def synthetic_path(self) -> Path:
        return self._resolve(self.synthetic_dir)

    @property
    def benchmark_path(self) -> Path:
        return self._resolve(self.benchmark_dir)

    @property
    def evidence_path(self) -> Path:
        return self._resolve(self.evidence_dir)

    @property
    def capture_path(self) -> Path:
        if self.capture_dir:
            return self._resolve(self.capture_dir)
        return self.data_path / "captures"

    @property
    def market_fixture(self) -> Path:
        if self.market_fixture_path:
            return self._resolve(self.market_fixture_path)
        return self.synthetic_path / "market" / "market_fixture.json"

    @property
    def fx_fixture_csv(self) -> Path:
        return self.synthetic_path / "market" / "fx_rates.csv"

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{self.data_path / 'pvcfo.db'}"

    @property
    def gateway_sqlalchemy_url(self) -> str:
        if self.gateway_database_url:
            return self.gateway_database_url
        return f"sqlite:///{self.data_path / 'gateway.db'}"

    @property
    def masking_sqlalchemy_url(self) -> str:
        if self.masking_database_url:
            return self.masking_database_url
        return f"sqlite:///{self.data_path / 'masking.db'}"

    @property
    def upload_path(self) -> Path:
        return self.data_path / "uploads"

    @property
    def derived_path(self) -> Path:
        return self.data_path / "derived"

    @property
    def token_vault_path(self) -> Path:
        return self.data_path / "token_vault.db"

    @property
    def as_of(self) -> date:
        """Business date used for valuation, forecasts and staleness checks.

        Fixed in the deterministic synthetic demo; defaults to the system date
        in live deployments.  Tests override ``PVC_FO_AS_OF_DATE``.
        """
        if self.as_of_date:
            return date.fromisoformat(self.as_of_date)
        return date.today()

    @property
    def effective_mode(self) -> MODE_LITERAL:
        """Mode after applying the explicit hybrid opt-in gate."""
        if self.mode == "local_only":
            return "local_only"
        if not self.hybrid_enabled:
            return "local_only"
        return self.mode

    def hybrid_mode_available(self) -> bool:
        return bool(self.hybrid_enabled)

    def capture_ttl_seconds(self) -> int:
        return int(self.capture_ttl_hours * 3600)

    def provider_is_mock(self) -> bool:
        if not self.live_cloud_enabled:
            return True
        if self.cloud_provider == "deepseek":
            return not bool(self.deepseek_api_key)
        # OpenRouter selection does not require the key in the API process;
        # the gateway enforces key presence before any egress and fails closed.
        return self.cloud_provider != "openrouter"

    def default_secrets_in_use(self) -> list[str]:
        """Names of security-sensitive settings still on development defaults."""
        defaults = {
            "PVC_FO_UI_PASSWORD": "change_me_local_password_1",
            "PVC_FO_SESSION_SECRET": "change_me_session_secret_please_rotate",
            "PVC_FO_API_TOKEN": "change_me_service_token_please_rotate",
            "PVC_FO_CONSENT_SECRET": "change_me_consent_secret_please_rotate",
            "PVC_FO_GATEWAY_SERVICE_TOKEN": "change_me_gateway_token_please_rotate",
            "PVC_FO_MASKING_SALT": "change_me_deterministic_salt",
        }
        current = {
            "PVC_FO_UI_PASSWORD": self.ui_password,
            "PVC_FO_SESSION_SECRET": self.session_secret,
            "PVC_FO_API_TOKEN": self.api_token,
            "PVC_FO_CONSENT_SECRET": self.consent_secret,
            "PVC_FO_GATEWAY_SERVICE_TOKEN": self.gateway_service_token,
            "PVC_FO_MASKING_SALT": self.masking_salt,
        }
        return [name for name, value in current.items() if value == defaults[name]]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (cached)."""
    return Settings()


def reload_settings() -> Settings:
    """Clear the settings cache (used by tests and admin tooling)."""
    get_settings.cache_clear()
    return get_settings()
