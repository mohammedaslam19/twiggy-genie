"""Application settings, read from environment variables (and a local .env file)."""
import os
from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./twiggy.db"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-3.5-flash"
    # Render sets RENDER_EXTERNAL_URL automatically; PUBLIC_URL overrides it.
    public_url: str = Field("http://localhost:8000", validation_alias=AliasChoices("PUBLIC_URL", "RENDER_EXTERNAL_URL"))

    # Genie calls our own /mcp over loopback (Render sets $PORT).
    internal_base_url: str = Field(default_factory=lambda: f"http://127.0.0.1:{os.environ.get('PORT', '8000')}")

    travel_speed_kmph: float = 25.0      # ETA travel = straight-line km / this speed
    sim_speed: float = 10.0              # order simulator runs this many times faster than real time
    confirmation_ttl_s: int = 300        # preview_order confirmation ids expire after 5 minutes
    enforce_open_hours: bool = False     # only is_open closes a restaurant unless this is on
    high_value_threshold: int = 2000     # totals above this need an explicit second confirmation
    max_qty_per_line: int = 20
    chat_rate_limit_per_min: int = 10
    eval_token_rate_limit_per_min: int = 60

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Neon/Render hand out postgres:// URLs; SQLAlchemy needs the psycopg driver name.
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            v = "postgresql+psycopg://" + v[len("postgresql://"):]
        return v

    @field_validator("public_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
