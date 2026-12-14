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

    # Auth
    jwt_secret: str = Field(default="dev-only-change-me-dev-only-change-me", min_length=32)
    otp_pepper: str = Field(default="dev-only-otp-pepper", min_length=16)
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    otp_ttl_minutes: int = 5
    otp_max_attempts: int = 5
    otp_requests_per_hour: int = 5
    otp_requests_per_ip_per_hour: int = 30
    otp_dev_echo: bool = False  # development only: return the code in the response (never in production)
    sms_provider: str = "console"  # console | msg91 | twilio
    super_admin_phones: list[str] = []  # E.164 numbers promoted to super_admin on first login
    cookie_secure: bool = True

    def check_production(self) -> None:
        if self.env == "production":
            if self.jwt_secret.startswith("dev-only") or self.otp_pepper.startswith("dev-only"):
                raise RuntimeError("Set JWT_SECRET and OTP_PEPPER in production")
            if self.otp_dev_echo or self.sms_provider == "console":
                raise RuntimeError("OTP_DEV_ECHO / console SMS are not allowed in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
