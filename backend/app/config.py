"""Application settings, read from environment variables and the root .env file."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # No default: the app must not start without an explicit database URL.
    database_url: str


settings = Settings()
