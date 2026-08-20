"""
Centralized configuration.

Why this file exists:
Instead of scattering os.environ.get(...) calls across the codebase,
every setting lives here once. Everything else imports `settings`
from this module. When we deploy to a new environment, this is the
only file whose *values* change (via .env), not its code.
"""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # --- Supabase ---
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    SUPABASE_SERVICE_ROLE_KEY: str
    SUPABASE_JWT_SECRET: str  # used to verify JWT signatures locally (fast, no network call)

    # --- WhatsApp Cloud API ---
    WHATSAPP_ACCESS_TOKEN: str
    WHATSAPP_PHONE_NUMBER_ID: str
    WHATSAPP_BUSINESS_ACCOUNT_ID: str
    WHATSAPP_VERIFY_TOKEN: str

    # --- Groq (AI) ---
    GROQ_API_KEY: str

    # --- App ---
    ENVIRONMENT: str = "development"
    REDIS_URL: str = "redis://redis:6379/0"

    class Config:
        env_file = ".env"


settings = Settings()