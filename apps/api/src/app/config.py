"""Configuração via variáveis de ambiente (SPEC §18.3). Segredos nunca têm valor real no código."""

from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_SECRET = "change-me"  # noqa: S105 - valor-sentinela recusado em produção


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_secret_key: SecretStr = SecretStr(INSECURE_SECRET)

    database_url: str = "postgresql+psycopg://app_user:app_dev_password@localhost:5434/copiloto"
    database_migration_url: str = (
        "postgresql+psycopg://owner:owner_dev_password@localhost:5434/copiloto"
    )
    app_db_user: str = "app_user"
    redis_url: str = "redis://localhost:6379/0"
    tasks_inline: bool = False
    """Executa tarefas da fila no próprio processo (testes e desenvolvimento sem Redis)."""

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "./storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None

    ai_provider: str = "anthropic"
    ai_api_key: SecretStr | None = None
    ai_model: str = "claude-haiku-5-5"
    ai_monthly_token_limit: int = 2_000_000
    ai_firm_monthly_token_limit: int = 500_000

    sentry_dsn: str | None = None
    cors_origins: str = "http://localhost:5173"
    log_json: bool = False

    demo_mode: bool = True
    demo_email: str = "demo@copiloto.dev"
    demo_password: SecretStr = SecretStr("demo-copiloto")

    access_token_minutes: int = 15
    refresh_token_days: int = 14
    login_rate_limit_per_minute: int = 20
    lockout_threshold: int = 5

    max_upload_mb: int = 50
    max_zip_files: int = 5000
    max_zip_uncompressed_mb: int = 500

    rule_set_version: str = "2027.01.0-example"
    cbs_ibs_mandatory_from: date = date(2026, 1, 1)
    tax_tolerance: Decimal = Decimal("0.02")
    risk_variation_threshold: Decimal = Decimal("0.10")
    analysis_window_months: int = 12
    """VAL-010: meses de distância da mediana do lote a partir dos quais a nota é sinalizada."""
    report_url_ttl_seconds: int = 300

    @model_validator(mode="after")
    def _production_safety(self) -> "Settings":
        if self.app_env == "production":
            if self.app_secret_key.get_secret_value() in ("", INSECURE_SECRET):
                raise ValueError("APP_SECRET_KEY precisa ser definido em produção")
            if self.tasks_inline:
                raise ValueError("TASKS_INLINE não pode ser usado em produção")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ai_enabled(self) -> bool:
        return self.ai_api_key is not None and bool(self.ai_api_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
