from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ECHO_", env_file=".env", extra="ignore")

    env: str = "development"
    database_url: str | None = None
    seed_demo: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    llm_provider: str = "disabled"
    llm_model: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    embedding_provider: str = "local"
    embedding_model: str = ""
    embedding_base_url: str = "https://api.openai.com/v1"
    provider_api_key_env: str = "OPENAI_API_KEY"
    dependency_depth: int = 3

    @property
    def cors_origin_list(self) -> list[str]:
        return [value.strip() for value in self.cors_origins.split(",") if value.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

