from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (Render env vars, or a local .env)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = Field(default="development", description="development | staging | production")
    mongodb_uri: str = "mongodb://localhost:27017/?directConnection=true"
    mongodb_db: str = "harvest_rescue"
    cors_origins: list[str] = ["http://localhost:5173", "https://harvest-rescue-ai.onrender.com"]
    default_solver: str = "greedy"  # greedy | ortools


@lru_cache
def get_settings() -> Settings:
    return Settings()
