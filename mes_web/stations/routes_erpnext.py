"""ERPNext ray yonlendiricisi.

Uclar: GET /api/v2/erpnext (baglanti ve bildirim durumu), POST /api/v2/erpnext/yeniden-dene
(reddedilen isleri siraya alir; gonderimi sonraki yoklama yapar).
Sozlesme (`routes.py` bunu cagirir, adlari ve imzalari degistirme):
- `build_router(ortam)`: uclari ekleyip yonlendiriciyi dondurur.
- `baslat(ortam)`: sunucu acilisinda BIR KEZ cagrilir; arka plan isi (MQTT dinleyici vb.) burada baslar.
- `durdur()`: sunucu kapanirken BIR KEZ cagrilir; baslatilani kapatir.
`router.on_startup` / `on_shutdown` KULLANMA: FastAPI 0.167'de alt yonlendirici olaylari birden cok kez calisir.
Bir kez calismayi `routes.py` garanti eder (`tests/test_stations_raylar.py`).
"""

from __future__ import annotations

from fastapi import APIRouter

from ..erpnext import source
from .ortam import RayOrtami


_active_source: source.ErpNextSource | None = None


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v2/erpnext")
    def erpnext_status() -> dict:
        return source.for_manager(ortam.get_manager()).status()

    @router.post("/api/v2/erpnext/yeniden-dene")
    def erpnext_yeniden_dene() -> dict:
        return {"siraya_alinan": source.for_manager(ortam.get_manager()).yeniden_dene()}

    return router


def baslat(ortam: RayOrtami) -> None:
    global _active_source
    _active_source = source.for_manager(ortam.get_manager())
    _active_source.kayit = ortam.kayit


def durdur() -> None:
    global _active_source
    if _active_source is not None:
        _active_source.kayit = None
        _active_source = None
