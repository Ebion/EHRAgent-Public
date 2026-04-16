from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_file() -> str | None:
    """Walk up from this file to find the nearest .env (local dev).

    In Docker, env vars are injected by docker-compose so this returns None
    and pydantic-settings falls back to reading the process environment directly.
    """
    current = Path(__file__).resolve().parent
    while current != current.parent:
        candidate = current / ".env"
        if candidate.exists():
            return str(candidate)
        current = current.parent
    return None


class Settings(BaseSettings):
    """Backend settings.

    Reads from environment variables, and also supports a `.env` file.
    """

    model_config = SettingsConfigDict(
        env_file=tuple(f for f in (_find_env_file(), ".env") if f is not None),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = ""


settings = Settings()
