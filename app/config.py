from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    secret_key: str
    access_token_minutes: int = 60
    log_level: str = "INFO"
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    gleif_base_url: str = "https://api.gleif.org/api/v1"
    ares_base_url: str = "https://ares.gov.cz/ekonomicke-subjekty-v-be/rest"
    krs_base_url: str = "https://api-krs.ms.gov.pl/api/krs"
    anthropic_api_key: str = ""
    anthropic_model: str = ""

    @field_validator("secret_key")
    @classmethod
    def _strong_secret(cls, v: str) -> str:
        if len(v) < 32 or "replace-with" in v:
            raise ValueError("SECRET_KEY must be >= 32 chars and not the placeholder")
        return v

    @property
    def ai_enabled(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
