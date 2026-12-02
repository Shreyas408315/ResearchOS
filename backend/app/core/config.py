import json
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from app.services.ai.catalog import (
    MAX_INPUT_CHARS,
    MAX_OUTPUT_TOKENS,
    MODEL_ID,
    ModelOptions,
    Revision,
    Task,
    Tier,
)
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    postgres_db: str = "researchos"
    postgres_user: str = "researchos"
    postgres_password: SecretStr = Field(min_length=1)
    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=7, ge=1, le=90)
    cookie_secure: bool = True
    ai_gateway_enabled: bool = True
    gemini_api_key: SecretStr | None = None
    gemini_model_fast: str | None = None
    gemini_model_reasoning: str | None = None
    gemini_model_fast_fallback: str | None = None
    gemini_model_reasoning_fallback: str | None = None
    gemini_model_options: Annotated[dict[str, ModelOptions], NoDecode] = Field(
        default_factory=dict
    )
    ai_task_general_model: Tier = Tier.FAST
    ai_task_summarize_model: Tier = Tier.FAST
    ai_task_analyze_model: Tier = Tier.REASONING
    ai_total_timeout_seconds: float = Field(default=45, gt=0, le=120)
    ai_provider_timeout_seconds: float = Field(default=30, gt=0, le=120)
    ai_max_retries: int = Field(default=1, ge=0, le=4)
    ai_max_fallbacks: int = Field(default=1, ge=0, le=1)
    ai_retry_base_delay_ms: int = Field(default=500, ge=0, le=10_000)
    ai_max_input_chars: int = Field(default=12_000, ge=1, le=MAX_INPUT_CHARS)
    ai_max_output_tokens: int = Field(default=1024, ge=1, le=MAX_OUTPUT_TOKENS)
    ai_max_body_bytes: int = Field(default=163_840, ge=1024, le=2_000_000)
    ai_max_concurrent_requests: int = Field(default=4, ge=1, le=64)
    ai_daily_request_limit_per_user: int = Field(default=0, ge=0, le=100_000)
    ai_pricing_revision: Revision | None = None
    research_storage_dir: Path = Path(__file__).resolve().parents[3] / ".local" / "research-documents"
    research_embedding_model: str = Field(default="gemini-embedding-2", pattern=r"^gemini-[a-z0-9][a-z0-9._-]{0,99}$")
    research_embedding_dimensions: int = Field(default=768, ge=128, le=3072)
    research_max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=12 * 1024 * 1024)
    research_chunk_chars: int = Field(default=1000, ge=400, le=2400)
    research_chunk_overlap: int = Field(default=120, ge=0, le=200)
    research_top_k: int = Field(default=5, ge=1, le=10)
    research_max_cosine_distance: float = Field(default=0.65, gt=0, lt=1)

    @field_validator("gemini_api_key", "ai_pricing_revision", mode="before")
    @classmethod
    def empty_is_unset(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("gemini_model_options", mode="before")
    @classmethod
    def decode_model_options(cls, value):
        if not isinstance(value, str):
            return value
        try:
            return json.loads(value, parse_float=Decimal) if value.strip() else {}
        except ValueError:
            raise ValueError("GEMINI_MODEL_OPTIONS must be a JSON object.") from None

    @field_validator(
        "gemini_model_fast",
        "gemini_model_reasoning",
        "gemini_model_fast_fallback",
        "gemini_model_reasoning_fallback",
        mode="before",
    )
    @classmethod
    def gemini_model_id(cls, value):
        if not isinstance(value, str) or not value.strip():
            return None if value is None or isinstance(value, str) else value
        name = value.strip().removeprefix("models/")
        if not MODEL_ID.fullmatch(name):
            raise ValueError("Use a Gemini Developer API model identifier.")
        return name

    @property
    def ai_task_routes(self) -> dict[Task, Tier]:
        return {
            Task.GENERAL: self.ai_task_general_model,
            Task.SUMMARIZE: self.ai_task_summarize_model,
            Task.ANALYZE: self.ai_task_analyze_model,
        }

    @property
    def gemini_models(self) -> dict[Tier, tuple[str | None, str | None]]:
        return {
            Tier.FAST: (self.gemini_model_fast, self.gemini_model_fast_fallback),
            Tier.REASONING: (
                self.gemini_model_reasoning,
                self.gemini_model_reasoning_fallback,
            ),
        }

    @model_validator(mode="after")
    def validate_ai_policy(self):
        if self.ai_provider_timeout_seconds > self.ai_total_timeout_seconds:
            raise ValueError(
                "The AI provider timeout must fit within the total timeout."
            )
        configured = set()
        for tier, (primary, fallback) in self.gemini_models.items():
            if fallback and (not primary or primary == fallback):
                raise ValueError(
                    "A Gemini fallback requires a distinct primary in its tier."
                )
            if primary:
                configured.add(primary)
                options = self.gemini_model_options.get(primary)
                if (
                    options
                    and options.tasks is not None
                    and any(
                        task not in options.tasks
                        for task, target in self.ai_task_routes.items()
                        if target == tier
                    )
                ):
                    raise ValueError(
                        "A primary Gemini deployment must support all tasks routed to its tier."
                    )
            if fallback:
                configured.add(fallback)
        if self.gemini_model_options.keys() - configured:
            raise ValueError(
                "Gemini options must reference configured canonical model IDs."
            )
        if (
            any(options.pricing for options in self.gemini_model_options.values())
            and not self.ai_pricing_revision
        ):
            raise ValueError("Configured Gemini pricing requires AI_PRICING_REVISION.")
        return self

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def settings() -> Settings:
    return Settings()
