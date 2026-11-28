from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    MONGODB_URI: str = "mongodb://localhost:27017"
    DB_NAME: str = "tishrei-entry"
    APP_ENV: str = "development"
    TIMEZONE: str = "Asia/Jerusalem"
    DEFAULT_GROUP_ID: str = "default"

    # Auth & Service-to-Service
    JWT_SECRET: str = "default_secret_for_dev"
    INTERNAL_SERVICE_SECRET: Optional[str] = None
    CORS_ORIGINS: str = "*"

    # LLM Configuration
    LLM_PROVIDER: str = "mock"
    LLM_MODEL: Optional[str] = None
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    GEMINI_API_KEY: Optional[str] = None


settings = Settings()
