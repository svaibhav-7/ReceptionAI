from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    SECRET_KEY: str = Field(min_length=32)
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-3.8-flash"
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

    @field_validator("FRONTEND_ORIGINS")
    @classmethod
    def validate_frontend_origins(cls, value: str) -> str:
        origins = [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("FRONTEND_ORIGINS must contain at least one origin.")
        if any(origin == "*" for origin in origins):
            raise ValueError("FRONTEND_ORIGINS cannot contain wildcard origins.")
        return ",".join(origins)


settings = Settings()