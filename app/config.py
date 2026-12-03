"""Settings loaded from <project root>/.env via an absolute path. Real environment variables override.

Offline mode needs nothing. Live mode fails at startup naming every missing variable.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

LIVE_REQUIRED = [
    "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_API_VERSION",
    "AZURE_OPENAI_CHAT_DEPLOYMENT", "AZURE_OPENAI_EMBED_DEPLOYMENT",
    "AZURE_SEARCH_ENDPOINT", "AZURE_SEARCH_API_KEY", "AZURE_SEARCH_INDEX", "JWT_SECRET",
]
OFFLINE_DEV_SECRET = "offline-dev-secret-not-for-production-use-0000"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ENV_FILE), env_file_encoding="utf-8", extra="ignore")

    APP_MODE: str = "offline"
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_API_VERSION: str = ""
    AZURE_OPENAI_CHAT_DEPLOYMENT: str = ""
    AZURE_OPENAI_EMBED_DEPLOYMENT: str = ""
    AZURE_SEARCH_ENDPOINT: str = ""
    AZURE_SEARCH_API_KEY: str = ""
    AZURE_SEARCH_INDEX: str = "trading-knowledge"
    JWT_SECRET: str = ""
    DATA_DIR: str = str(ROOT / "data")

    @field_validator("*", mode="before")
    @classmethod
    def _strip_inline_comment(cls, v):
        if isinstance(v, str):
            v = v.split(" #")[0].strip().strip('"').strip("'")
        return v

    @field_validator("APP_MODE")
    @classmethod
    def _mode(cls, v: str) -> str:
        v = (v or "offline").lower()
        if v not in ("offline", "live"):
            raise ValueError("APP_MODE must be 'offline' or 'live'")
        return v

    @property
    def live(self) -> bool:
        return self.APP_MODE == "live"

    def missing_live(self) -> list[str]:
        return [k for k in LIVE_REQUIRED if not getattr(self, k)]

    def validate_for_startup(self) -> None:
        if self.live and (missing := self.missing_live()):
            raise RuntimeError(f"APP_MODE=live but these variables are missing: {', '.join(missing)}")

    @property
    def jwt_secret(self) -> str:
        return self.JWT_SECRET or OFFLINE_DEV_SECRET

    def path(self, name: str) -> Path:
        p = Path(self.DATA_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p / name


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.validate_for_startup()
    return s
