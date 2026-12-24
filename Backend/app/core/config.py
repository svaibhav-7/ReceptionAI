from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-3.8-flash"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    FRONTEND_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    WHATSAPP_VERIFY_TOKEN: str = ""
    META_APP_SECRET: str = ""
    WHATSAPP_CREDENTIALS_ENCRYPTION_KEY: str = ""
    WHATSAPP_GRAPH_API_VERSION: str = "v27.0"

    class Config:
        env_file = ".env"


settings = Settings()