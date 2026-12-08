"""Environment-backed settings and local data paths."""

from __future__ import annotations

import os
import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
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
    mes_release_route_path: str = "/api/mes/work-orders/release-route"
    mes_http_ca_file: str = ""
    mes_pilot_catalog_path: str = ""

    @cached_property
    def mes_pilot_catalog(self) -> dict:
        if not self.mes_pilot_catalog_path:
            return {}
        path = Path(self.mes_pilot_catalog_path).expanduser()
        try:
            catalog = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("ERP_MES_PILOT_CATALOG_PATH geçerli bir JSON dosyası olmalıdır.") from exc
        if not isinstance(catalog, dict) or not all(
            isinstance(catalog.get(key), dict) for key in ("work_centers", "products")
        ):
            raise RuntimeError("ERP_MES_PILOT_CATALOG_PATH iş merkezlerini ve pilot ürünlerini içermelidir.")
        for product in catalog["products"].values():
            empty_box_item_code = product.get("empty_box_item_code") if isinstance(product, dict) else None
            if (not isinstance(product, dict) or not isinstance(product.get("outputs"), dict)
                    or product.get("color") not in ("blue", "red", "yellow")
                    or (empty_box_item_code is not None
                        and (not isinstance(empty_box_item_code, str) or not empty_box_item_code))):
                raise RuntimeError("Pilot ürünü için renk ve istasyon çıktıları; eski kutu rotasında ayrıca boş kutu kodu gereklidir.")
            boxes = product.get("boxes_per_package", 1)
            packing_items = product.get("packaging_material_item_codes", [])
            if (type(boxes) is not int or boxes not in (1, 2, 3) or not isinstance(packing_items, list)
                    or any(not isinstance(code, str) or not code.strip() for code in packing_items)):
                raise RuntimeError("Pilot paket oranı ve ambalaj kalemi kodları geçersiz.")
        return catalog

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
            mes_release_route_path=os.getenv("ERP_MES_RELEASE_ROUTE_PATH", "/api/mes/work-orders/release-route"),
            mes_http_ca_file=os.getenv("ERP_MES_HTTP_CA_FILE", ""),
            mes_pilot_catalog_path=os.getenv("ERP_MES_PILOT_CATALOG_PATH", ""),
            host=os.getenv("ERP_HOST", "127.0.0.1").strip(),
            port=int(os.getenv("ERP_PORT", "8000")),
        )

    def validate(self) -> None:
        missing = [
            key
            for key, value in (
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
        if self.mes_pilot_catalog_path and (not self.mes_pilot_catalog["products"] or not self.mes_event_secret):
            raise RuntimeError("MES pilotu için ürün eşlemeleri ve ERP_MES_EVENT_SECRET gereklidir.")
        if not self.host or not 1 <= self.port <= 65535:
            raise RuntimeError("ERP_HOST boş olamaz ve ERP_PORT 1-65535 arasında olmalıdır.")
        if self.mes_gateway_mode == "http":
            from urllib.parse import urlparse

            parsed = urlparse(self.mes_http_base_url)
            is_local_http = parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS
            if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                    or parsed.query or parsed.fragment or not (parsed.scheme == "https" or is_local_http)):
                raise RuntimeError("ERP_MES_HTTP_BASE_URL için yerel HTTP veya HTTPS adresi girilmelidir.")
            if not self.mes_http_token:
                raise RuntimeError("HTTP gateway için ERP_MES_HTTP_TOKEN yapılandırılmalıdır.")
            for path in (self.mes_release_path, self.mes_release_route_path, self.mes_pause_path,
                         self.mes_close_path, self.mes_progress_path):
                if not path.startswith("/") or path.startswith("//"):
                    raise RuntimeError("MES HTTP yolları / ile başlamalıdır.")


settings = Settings.from_environment()

