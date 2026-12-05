import logging
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)

MIN_SECRET_KEY_LENGTH = 32
_PLACEHOLDERS = ("change-me", "changeme", "dev-only", "your-secret", "example")


def secret_key_problem(key: str) -> str | None:
    """Why `key` is unsafe as a signing key, or None if it is fine."""
    if any(p in key.lower() for p in _PLACEHOLDERS):
        return "it looks like a placeholder"
    if len(key) < MIN_SECRET_KEY_LENGTH:
        return f"it is shorter than {MIN_SECRET_KEY_LENGTH} characters"
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "production" refuses to start with a weak SECRET_KEY; "development" only warns.
    environment: Literal["development", "production"] = "development"
    database_url: str = "postgresql+asyncpg://taskuser:taskpass@localhost:5432/taskdb"
    secret_key: str = "dev-only-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cors_origins: list[str] = ["http://localhost:5173"]

    @model_validator(mode="after")
    def _check_secret_key(self) -> "Settings":
        problem = secret_key_problem(self.secret_key)
        if problem is None:
            return self
        message = (
            f"SECRET_KEY is not safe: {problem}. Generate one with: "
            'python -c "import secrets; print(secrets.token_hex(32))"'
        )
        if self.environment == "production":
            raise ValueError(message)
        log.warning(message)
        return self


settings = Settings()
