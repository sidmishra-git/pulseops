"""All settings come from environment variables (or a local .env file).

No secret is written in the code. See env.example in the project root for the list.
"""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: a variable left blank in a dashboard means "use the default".
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"
    redis_url: str = "redis://localhost:6379/0"
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # Address used inside emailed links, e.g. https://pulseops.onrender.com
    public_base_url: str = ""
    render_external_url: str = ""  # Render sets this one for you

    # Login sessions
    session_ttl_hours: int = 24 * 7
    session_max_days: int = 30
    password_reset_ttl_minutes: int = 30
    verification_ttl_hours: int = 24

    # Monitoring rules
    min_interval_seconds: int = 30
    max_monitors_per_org: int = 50
    failure_threshold: int = 3
    recovery_threshold: int = 2
    check_retention_days: int = 35
    max_redirects: int = 3
    # Comma separated host names that may resolve to private addresses.
    # Only for the local demo target. Ignored when APP_ENV=production.
    allowed_private_hosts: str = ""

    # Email
    email_backend: Literal["console", "smtp", "resend", "brevo"] = "console"
    email_from: str = "alerts@pulseops.local"
    email_from_name: str = "PulseOps"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    resend_api_key: str = ""
    brevo_api_key: str = ""

    # Operations
    log_level: str = "INFO"
    metrics_token: str = ""
    sentry_dsn: str = ""
    otel_exporter_otlp_endpoint: str = ""

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        """Hosting providers give postgres:// links; SQLAlchemy needs the driver name."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value

    @field_validator("redis_url")
    @classmethod
    def require_tls_certificates(cls, value: str) -> str:
        """Celery refuses a rediss:// (TLS) address without this option."""
        if value.startswith("rediss://") and "ssl_cert_reqs" not in value:
            separator = "&" if "?" in value else "?"
            return f"{value}{separator}ssl_cert_reqs=required"
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def base_url(self) -> str:
        url = self.public_base_url or self.render_external_url or "http://localhost:8000"
        return url.rstrip("/")

    @property
    def private_host_allowlist(self) -> frozenset[str]:
        if self.is_production:
            return frozenset()
        hosts = (h.strip().lower() for h in self.allowed_private_hosts.split(","))
        return frozenset(h for h in hosts if h)


@lru_cache
def get_settings() -> Settings:
    return Settings()
