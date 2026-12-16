"""Zehra'nin ray yonlendiricisi (B5.4a, B5.4b, B5.4c). Iskelet: Atolye; icini Zehra doldurur.

Beklenen uclar: GET /api/v2/giyotin, POST /api/v2/giyotin/komut; giyotin dinleyicisi baslat()'ta.
Sozlesme (`routes.py` bunu cagirir, adlari ve imzalari degistirme):
- `build_router(ortam)`: uclari ekleyip yonlendiriciyi dondurur.
- `baslat(ortam)`: sunucu acilisinda BIR KEZ cagrilir; arka plan isi (MQTT dinleyici vb.) burada baslar.
- `durdur()`: sunucu kapanirken BIR KEZ cagrilir; baslatilani kapatir.
`router.on_startup` / `on_shutdown` KULLANMA: FastAPI 0.167'de alt yonlendirici olaylari birden cok kez calisir.
Bir kez calismayi `routes.py` garanti eder (`tests/test_stations_raylar.py`).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .giyotin import GiyotinDinleyici, GiyotinKomutHatasi
from .ortam import RayOrtami

_LOG = logging.getLogger(__name__)
_dinleyici: GiyotinDinleyici | None = None


class GiyotinKomutIstegi(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    komut: str


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v2/giyotin")
    def giyotin_durumu() -> dict:
        return (_dinleyici or GiyotinDinleyici(ortam)).ozet()

    @router.post("/api/v2/giyotin/komut")
    def giyotin_komutu(istek: GiyotinKomutIstegi) -> dict:
        try:
            return (_dinleyici or GiyotinDinleyici(ortam)).ayar_komutu(istek.request_id, istek.komut)
        except GiyotinKomutHatasi as hata:
            neden = str(hata)
            kod = {"GECERSIZ_KOMUT": 400, "GIYOTIN_BAGLI_DEGIL": 503,
                   "GIYOTIN_YAYIN_BASARISIZ": 503}.get(neden, 409)
            raise HTTPException(status_code=kod, detail=neden) from hata

    return router


def baslat(ortam: RayOrtami) -> None:
    global _dinleyici
    _dinleyici = GiyotinDinleyici(ortam)
    try:
        _dinleyici.baslat()
    except (ImportError, OSError, RuntimeError, ValueError):
        _LOG.exception("Giyotin MQTT dinleyicisi başlatılamadı")
        durdur()


def durdur() -> None:
    global _dinleyici
    dinleyici, _dinleyici = _dinleyici, None
    if dinleyici is not None:
        dinleyici.durdur()
