from pathlib import Path

from pydantic_settings import BaseSettings

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = _PROJECT_ROOT / "data"
_ENV_PATH = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """BEBEK application settings — loaded from env vars / .env file."""
    database_url: str = "postgresql+asyncpg://bebek:bebek@localhost:5432/bebek"
    database_url_sync: str = "postgresql+psycopg2://bebek:bebek@localhost:5432/bebek"

    redis_url: str = "redis://localhost:6379/0"
    rq_queue_name: str = "bebek-scans"

    searxng_url: str = "http://localhost:8888"

    urlscan_api_key: str = ""
    securitytrails_api_key: str = ""
    shodan_api_key: str = ""
    google_safe_browsing_api_key: str = ""

    host: str = "0.0.0.0"
    port: int = 8000
    secret_key: str = ""
    env: str = "development"

    rate_limit_per_ip: int = 10
    rate_limit_window: int = 3600

    test_mode: bool = False

    # DNS detection settings (system + DoH dual resolver)
    dns_fallback_resolver: str = "1.1.1.1"
    dns_check_timeout: int = 3
    dns_system_resolver: str = ""  # Empty = auto-detect OS default
    doh_enabled: bool = True       # Enable DNS-over-HTTPS fallback
    doh_fetch_enabled: bool = True # Fetch content via DoH IP when DNS blocked

    # Auto-label / self-improvement
    auto_label_enabled: bool = True
    auto_label_confidence_threshold: float = 0.85
    auto_label_stage7_threshold: float = 0.50
    auto_retrain_threshold: int = 50  # Fase 2

    @property
    def DATA_DIR(self) -> Path:
        return _DATA_DIR

    @property
    def PROJECT_ROOT(self) -> Path:
        return _PROJECT_ROOT

    model_config = {"env_prefix": "BEBEK_", "env_file": str(_ENV_PATH)}


settings = Settings()
