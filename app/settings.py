import subprocess
from functools import lru_cache
from typing import Literal
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _detect_git_version() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        version = result.stdout.strip()
        return version or "dev"
    except Exception:
        return "dev"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["mock", "openai_compat", "recorded"] = "mock"
    llm_model: str = Field(default="gemini-2.5-flash", min_length=1)
    llm_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta/openai/",
        min_length=1,
    )
    llm_api_key: SecretStr = SecretStr("")
    llm_timeout_s: float = Field(default=10.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_backoff_s: float = Field(default=0.4, ge=0.0, le=10.0)
    llm_fallback_to_mock: bool = False

    db_path: str = Field(default="data/clinic.db", min_length=1)
    log_file: str = Field(default="logs/app.jsonl", min_length=1)
    recordings_dir: str = Field(default="tests/recordings", min_length=1)
    kb_dir: str = Field(default="kb", min_length=1)
    rag_top_k: int = Field(default=3, ge=1, le=5)
    rate_limit_per_min: int = Field(default=60, ge=1, le=1000)
    record_responses: bool = False
    app_version: str = ""

    mock_delay_ms: int = Field(default=0, ge=0)
    mock_failure_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    mock_failure_kind: Literal[
        "none", "timeout", "rate_limit", "unavailable", "invalid_json"
    ] = "none"

    @model_validator(mode="after")
    def validate_provider_requirements(self) -> "Settings":
        if self.llm_provider == "openai_compat" and not self.llm_api_key.get_secret_value().strip():
            raise ValueError("LLM_API_KEY must be set when LLM_PROVIDER is 'openai_compat'")
        if not self.app_version.strip():
            self.app_version = _detect_git_version()
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()