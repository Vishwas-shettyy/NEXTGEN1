from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# .env lives in the repo root (one level above backend/)
_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ROOT_ENV, extra="ignore")

    database_url: str = "postgresql+psycopg://symbio:symbio@localhost:5432/symbio"
    jwt_secret: str = "change-me"
    jwt_expire_hours: int = 24
    seed_password: str = "change-me"
    frontend_url: str = ""
    # Cookie settings: "lax" + insecure works for localhost:3000 -> localhost:8000.
    # For a deploy on two different domains set COOKIE_SAMESITE=none and COOKIE_SECURE=true.
    cookie_samesite: str = "lax"
    cookie_secure: bool = False
    osrm_url: str = "https://router.project-osrm.org"
    freight_rate: float = 4
    fee_pct: float = 1
    fee_payer: str = "buyer"
    llm_provider: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    upload_dir: str = "./uploads"

    @property
    def cors_origins(self) -> list[str]:
        origins = ["http://localhost:3000"]
        if self.frontend_url and self.frontend_url not in origins:
            origins.append(self.frontend_url.rstrip("/"))
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
