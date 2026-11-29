"""Environment-backed settings and local data paths."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _data_directory() -> Path:
    explicit = os.getenv("ERP_DATA_DIR")
    if explicit:
        return Path(explicit).expanduser().resolve()

    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "ERPProduction"

    return PROJECT_ROOT / "data"


@dataclass(frozen=True)
class Settings:
    environment: str
    username: str
    password: str
    session_secret: str
    data_directory: Path
    outbox_max_attempts: int
    outbox_base_delay_seconds: int
    mes_event_secret: str
    mes_event_max_skew_seconds: int
    reconciliation_interval_seconds: int
    mes_gateway_mode: str
    mes_http_base_url: str
    mes_http_token: str
    mes_http_timeout_seconds: float
    mes_release_path: str
    mes_pause_path: str
    mes_close_path: str
    mes_progress_path: str
    host: str
    port: int

    @property
    def database_path(self) -> Path:
        return self.data_directory / "erp.sqlite3"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "sqlite+pysqlite",
            database=str(self.database_path),
        )

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            environment=os.getenv("ERP_ENVIRONMENT", "development").strip().lower(),
            username=os.getenv("ERP_USERNAME", ""),
            password=os.getenv("ERP_PASSWORD", ""),
            session_secret=os.getenv("ERP_SESSION_SECRET", ""),
            data_directory=_data_directory(),
            outbox_max_attempts=int(os.getenv("ERP_OUTBOX_MAX_ATTEMPTS", "5")),
            outbox_base_delay_seconds=int(os.getenv("ERP_OUTBOX_BASE_DELAY_SECONDS", "2")),
            mes_event_secret=os.getenv("ERP_MES_EVENT_SECRET", ""),
            mes_event_max_skew_seconds=int(os.getenv("ERP_MES_EVENT_MAX_SKEW_SECONDS", "300")),
            reconciliation_interval_seconds=int(os.getenv("ERP_RECONCILIATION_INTERVAL_SECONDS", "300")),
            mes_gateway_mode=os.getenv("ERP_MES_GATEWAY", "mock").strip().lower(),
            mes_http_base_url=os.getenv("ERP_MES_HTTP_BASE_URL", "").strip().rstrip("/"),
            mes_http_token=os.getenv("ERP_MES_HTTP_TOKEN", ""),
            mes_http_timeout_seconds=float(os.getenv("ERP_MES_HTTP_TIMEOUT_SECONDS", "5")),
            mes_release_path=os.getenv("ERP_MES_RELEASE_PATH", "/api/mes/work-orders/release"),
            mes_pause_path=os.getenv("ERP_MES_PAUSE_PATH", "/api/mes/work-orders/pause"),
            mes_close_path=os.getenv("ERP_MES_CLOSE_PATH", "/api/mes/work-orders/close"),
            mes_progress_path=os.getenv("ERP_MES_PROGRESS_PATH", "/api/mes/work-orders/{mes_job_id}/progress"),
            host=os.getenv("ERP_HOST", "127.0.0.1").strip(),
            port=int(os.getenv("ERP_PORT", "8000")),
        )

    def validate(self) -> None:
        missing = [
            key
            for key, value in (
                ("ERP_USERNAME", self.username),
                ("ERP_PASSWORD", self.password),
                ("ERP_SESSION_SECRET", self.session_secret),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(
                "Eksik ortam ayarı: " + ", ".join(missing)
                + ". .env.example dosyasını .env olarak kopyalayıp doldurun."
            )
        if self.outbox_max_attempts < 1 or self.outbox_base_delay_seconds < 1:
            raise RuntimeError("ERP_OUTBOX_MAX_ATTEMPTS ve ERP_OUTBOX_BASE_DELAY_SECONDS pozitif tam sayı olmalıdır.")
        if self.mes_event_max_skew_seconds < 1:
            raise RuntimeError("ERP_MES_EVENT_MAX_SKEW_SECONDS pozitif tam sayı olmalıdır.")
        if self.reconciliation_interval_seconds < 60:
            raise RuntimeError("ERP_RECONCILIATION_INTERVAL_SECONDS en az 60 saniye olmalıdır.")
        if self.mes_gateway_mode not in {"mock", "http"}:
            raise RuntimeError("ERP_MES_GATEWAY yalnız mock veya http olabilir.")
        if self.environment == "test" and self.mes_gateway_mode != "mock":
            raise RuntimeError("Test ortamı yalnız Mock MES ile çalışabilir.")
        if self.mes_http_timeout_seconds <= 0:
            raise RuntimeError("ERP_MES_HTTP_TIMEOUT_SECONDS pozitif olmalıdır.")
        if not self.host or not 1 <= self.port <= 65535:
            raise RuntimeError("ERP_HOST boş olamaz ve ERP_PORT 1-65535 arasında olmalıdır.")
        if self.mes_gateway_mode == "http":
            from urllib.parse import urlparse

            parsed = urlparse(self.mes_http_base_url)
            if parsed.scheme != "https" or not parsed.netloc:
                raise RuntimeError("HTTP gateway için ERP_MES_HTTP_BASE_URL HTTPS adresi olmalıdır.")
            if not self.mes_http_token:
                raise RuntimeError("HTTP gateway için ERP_MES_HTTP_TOKEN yapılandırılmalıdır.")
            for path in (self.mes_release_path, self.mes_pause_path, self.mes_close_path, self.mes_progress_path):
                if not path.startswith("/"):
                    raise RuntimeError("MES HTTP yolları / ile başlamalıdır.")


settings = Settings.from_environment()

