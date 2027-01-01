from typing import Literal

from pydantic import Field, field_validator
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    SECRET_KEY: str = Field(min_length=32)
    GEMINI_API_KEY: str = ""
    AI_MODE: Literal["nvidia", "gemini", "mock"] = "mock"
    GEMINI_MODEL: str = "gemini-3.8-flash"
    NVIDIA_API_KEY: str = ""
    NVIDIA_MODEL: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    FRONTEND_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    WHATSAPP_VERIFY_TOKEN: str = ""
    META_APP_SECRET: str = ""
    WHATSAPP_CREDENTIALS_ENCRYPTION_KEY: str = ""
    WHATSAPP_GRAPH_API_VERSION: str = "v27.0"
    WHATSAPP_REMINDER_TEMPLATE_24H: str = ""
    WHATSAPP_REMINDER_TEMPLATE_2H: str = ""
    WHATSAPP_REMINDER_TEMPLATE_LANGUAGE: str = "en"
    ENABLE_IN_PROCESS_SCHEDULER: bool = False
    RATE_LIMIT_PER_MINUTE: int = 60
    SECURITY_HEADERS_ENABLED: bool = True
    ENVIRONMENT: str = "development"
    REDIS_URL: str = ""
    RATE_LIMIT_BACKEND: Literal["memory", "redis"] = "memory"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    SUBSCRIPTION_GRACE_DAYS: int = Field(default=7, ge=0, le=90)
    GOOGLE_CLIENT_ID: str = ""

    @field_validator("FRONTEND_ORIGINS")
    @classmethod
    def validate_frontend_origins(cls, value: str) -> str:
        origins = [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("FRONTEND_ORIGINS must contain at least one origin.")
        if any(origin == "*" for origin in origins):
            raise ValueError("FRONTEND_ORIGINS cannot contain wildcard origins.")
        return ",".join(origins)

    @model_validator(mode="after")
    def validate_ai_configuration(self):
        if self.ENVIRONMENT.lower() in {"production", "prod"}:
            if self.AI_MODE not in {"nvidia", "gemini"}:
                raise ValueError("Production must use AI_MODE=nvidia or AI_MODE=gemini.")
            if self.AI_MODE == "gemini" and not self.GEMINI_API_KEY:
                raise ValueError("GEMINI_API_KEY is required in production.")
            if self.AI_MODE == "nvidia" and not self.NVIDIA_API_KEY:
                raise ValueError("NVIDIA_API_KEY is required in production.")
        if self.AI_MODE == "gemini" and not self.GEMINI_API_KEY:
            raise ValueError(
                "GEMINI_API_KEY is required when AI_MODE=gemini. "
                "Use AI_MODE=mock for local development."
            )
        if self.AI_MODE == "nvidia" and not self.NVIDIA_API_KEY:
            raise ValueError(
                "NVIDIA_API_KEY is required when AI_MODE=nvidia. "
                "Use AI_MODE=mock for local development."
            )
        if self.RATE_LIMIT_BACKEND == "redis" and not self.REDIS_URL:
            raise ValueError("REDIS_URL is required when RATE_LIMIT_BACKEND=redis.")
        return self


settings = Settings()