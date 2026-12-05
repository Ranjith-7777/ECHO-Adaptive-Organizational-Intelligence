from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ECHO_", env_file=".env", extra="ignore")

    env: str = "development"
    database_url: str | None = None
    seed_demo: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    llm_provider: str = "disabled"
    adaption_examples_enabled: bool = False
    selective_extraction_enabled: bool = False
    adaption_promotion_file: str | None = None
    shadow_enabled: bool = False
    shadow_checkout: str | None = None
    shadow_timeout_seconds: int = Field(default=40, ge=5, le=120)
    llm_model: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    embedding_provider: str = "local"
    embedding_model: str = ""
    embedding_base_url: str = "https://api.openai.com/v1"
    provider_api_key_env: str = "OPENAI_API_KEY"
    llm_api_key_env: str | None = None
    embedding_api_key_env: str | None = None
    embedding_dimensions: int = Field(default=1536, ge=1, le=4096)
    provider_timeout: float = Field(default=12, gt=0, le=60)
    provider_retries: int = Field(default=1, ge=0, le=2)
    max_request_bytes: int = Field(default=160000, ge=1024)
    max_upload_chars: int = Field(default=24000, ge=10)
    demo_member_token: str = ""
    demo_reviewer_token: str = ""
    demo_enabled: bool = False
    department_demo_enabled: bool = False
    google_client_id: str = ""
    membership_assignments: dict[str, dict[str, str]] = Field(default_factory=dict)
    session_ttl_seconds: int = Field(default=28800, ge=60, le=86400)
    session_cookie_secure: bool | None = None
    session_cookie_cross_site: bool = False
    dependency_depth: int = 3

    @property
    def cors_origin_list(self) -> list[str]:
        return [value.strip() for value in self.cors_origins.split(",") if value.strip()]

    @property
    def demo_active(self) -> bool:
        return self.demo_enabled and self.env == "development" and not self.google_client_id

    @property
    def department_demo_active(self) -> bool:
        return self.department_demo_enabled and self.env == "development" and not self.google_client_id

    @property
    def secure_cookies(self) -> bool:
        return self.env != "development" or bool(self.session_cookie_secure) or self.session_cookie_cross_site


@lru_cache
def get_settings() -> Settings:
    return Settings()

