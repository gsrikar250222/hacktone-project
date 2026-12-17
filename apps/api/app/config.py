from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (Render env vars, or a local .env)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = Field(default="development", description="development | staging | production")
    mongodb_uri: str = "mongodb://localhost:27017/?directConnection=true"
    mongodb_db: str = "harvest_rescue"
    cors_origins: list[str] = ["http://localhost:5173", "https://capable-darkturquoise-otter-17.hostingersite.com",
                               "https://harvest-rescue-ai.onrender.com"]
    default_solver: str = "cpsat"  # cpsat (default, validated) | ortools | greedy (explanation only)

    # Auth
    jwt_secret: str = Field(default="dev-only-change-me-dev-only-change-me", min_length=32)
    otp_pepper: str = Field(default="dev-only-otp-pepper", min_length=16)
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    otp_ttl_minutes: int = 5
    otp_max_attempts: int = 5
    otp_requests_per_hour: int = 5
    otp_requests_per_ip_per_hour: int = 30
    writes_per_user_per_minute: int = 120  # POST/PUT/PATCH/DELETE per signed-in user, across instances
    otp_dev_echo: bool = False  # development only: return the code in the response (never in production)
    sms_provider: str = "console"  # console | msg91 | twilio
    super_admin_phones: list[str] = []  # E.164 numbers promoted to super_admin on first login
    cookie_secure: bool = True
    # Google sign-in (Google Identity Services). The web app sends the Google ID token; the API checks its
    # signature against Google's public keys, the audience (this client ID) and the issuer.
    google_client_id: str | None = None  # OAuth 2.0 Web client ID, e.g. 1234-abc.apps.googleusercontent.com
    super_admin_emails: list[str] = []  # Google accounts promoted to super_admin on first sign-in
    google_certs_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    # Phone OTP login. The web app signs in with Google only; keep this on only for the mobile app / WhatsApp
    # linking, and only with a real SMS provider in production.
    auth_phone_otp_enabled: bool = True

    # Payments collected through the platform (Cashfree Payment Gateway). Keys only in env vars.
    cashfree_app_id: str | None = None
    cashfree_secret_key: str | None = None
    cashfree_env: str = "test"  # test (sandbox.cashfree.com) | production (api.cashfree.com)
    cashfree_api_version: str = "2025-01-01"

    # SMS + WhatsApp (keys only in env vars)
    msg91_auth_key: str | None = None
    msg91_otp_template_id: str | None = None
    msg91_flow_template_id: str | None = None
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from: str | None = None
    whatsapp_provider: str = "none"  # none | mock (dev/tests: logs, sends nothing) | meta (WhatsApp Cloud API)
    whatsapp_phone_number_id: str | None = None
    whatsapp_access_token: str | None = None
    whatsapp_template_lang: str = "en"
    # WhatsApp channel (docs/whatsapp.md). Webhook: GET/POST /api/v1/whatsapp/webhook
    whatsapp_app_secret: str | None = None    # Meta app secret: checks X-Hub-Signature-256 on every webhook call
    whatsapp_verify_token: str | None = None  # any long random string, also typed into the Meta webhook settings
    whatsapp_graph_version: str = "v26.0"
    whatsapp_business_number: str | None = None  # E.164 shown to users ("message us on ...")
    whatsapp_link_requires_sms_otp: bool = True  # linking a WhatsApp number also needs an SMS code (or app code)
    whatsapp_reengage_template: str | None = None  # approved template used outside the 24-hour window
    whatsapp_messages_per_minute: int = 20     # inbound messages per WhatsApp number per minute
    whatsapp_audio_convert: str = "none"       # none | wav (needs ffmpeg on PATH; else the original audio is sent)
    whatsapp_step_up_minutes: int = 10         # FPO high-risk actions: SMS code valid for this long

    # Mandi prices (AGMARKNET dataset on data.gov.in)
    data_gov_api_key: str | None = None
    agmarknet_resource_id: str = "9ef84268-d588-465a-a308-a864a43d0070"
    agmarknet_states: list[str] = ["Andhra Pradesh", "Telangana", "Karnataka"]
    agmarknet_commodities: list[str] = ["Tomato"]
    price_sync_hour_utc: int = 1  # nightly run (06:30 IST ≈ 01:00 UTC)
    agmarknet_timeout_s: float = 90  # data.gov.in can take a minute to answer a filtered query from outside India
    agmarknet_retries: int = 3  # attempts per page on timeouts, connection errors and 5xx
    price_sync_stale_hours: float = 20  # on start, sync at once when the last sync attempt is older than this

    # File storage (S3-compatible: AWS S3, Cloudflare R2, MinIO …)
    storage_backend: str = "local"  # local | s3 | mongo | memory
    local_storage_dir: str = "./.uploads"
    public_api_url: str = "http://localhost:8000"
    public_web_url: str = "http://localhost:5173"  # base for links printed in lot QR codes
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str = "auto"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    signed_url_seconds: int = 900
    max_upload_mb: int = 10
    run_jobs_in_api: bool = False  # free hosting with no separate worker: run lifecycle jobs + price sync in the API

    # Speech-to-text (Telugu)
    stt_provider: str = "none"  # none | whisper | bhashini
    whisper_api_url: str | None = None  # any Whisper-compatible /audio/transcriptions endpoint
    whisper_api_key: str | None = None
    whisper_model: str = "whisper-1"
    bhashini_inference_url: str = "https://dhruva-api.bhashini.gov.in/services/inference/pipeline"
    bhashini_api_key: str | None = None
    bhashini_asr_service_id: str | None = None

    # Photo grading (hosted vision model). The Anthropic SDK reads ANTHROPIC_API_KEY itself.
    grading_provider: str = "none"  # none | anthropic
    grading_model: str = "claude-opus-5-5"

    # Observability
    sentry_dsn: str | None = None
    log_json: bool = False  # true on Render: one JSON object per line
    log_level: str = "INFO"
    release: str = "dev"

    # Road distance
    routing_provider: str = "haversine"  # haversine | osrm | ors
    osrm_url: str = "https://router.project-osrm.org"
    ors_api_key: str | None = None

    def check_production(self) -> None:
        if self.env == "production":
            if self.jwt_secret.startswith("dev-only") or self.otp_pepper.startswith("dev-only"):
                raise RuntimeError("Set JWT_SECRET and OTP_PEPPER in production")
            if self.otp_dev_echo:
                raise RuntimeError("OTP_DEV_ECHO is not allowed in production")
            if self.auth_phone_otp_enabled and self.sms_provider == "console":
                raise RuntimeError("Phone OTP login needs a real SMS_PROVIDER in production "
                                   "(or set AUTH_PHONE_OTP_ENABLED=false and sign in with Google)")
            if not self.auth_phone_otp_enabled and not self.google_client_id:
                raise RuntimeError("Set GOOGLE_CLIENT_ID: with phone OTP off, nobody could sign in")
            if self.cashfree_env not in ("test", "production"):
                raise RuntimeError("CASHFREE_ENV must be test or production")
            if "*" in self.cors_origins:
                raise RuntimeError("CORS_ORIGINS must list exact origins in production")
            if self.whatsapp_provider == "mock":
                raise RuntimeError("WHATSAPP_PROVIDER=mock is not allowed in production")
            if self.whatsapp_provider == "meta" and not (self.whatsapp_app_secret and self.whatsapp_verify_token):
                raise RuntimeError("WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN are required with WHATSAPP_PROVIDER=meta")
            if self.storage_backend in ("memory", "local"):
                raise RuntimeError("STORAGE_BACKEND must be s3 or mongo in production (local disk is wiped on redeploy)")


@lru_cache
def get_settings() -> Settings:
    return Settings()
