"""Zeynep'in ray yonlendiricisi (B2.7, B2.3, B2.8, B2.4). Iskelet: Atolye; icini Zeynep doldurur.

Beklenen uclar: bantlama, kalite, kapat-eksik, izleme uclari; izleyici baslat()'ta.
Sozlesme (`routes.py` bunu cagirir, adlari ve imzalari degistirme):
- `build_router(ortam)`: uclari ekleyip yonlendiriciyi dondurur.
- `baslat(ortam)`: sunucu acilisinda BIR KEZ cagrilir; arka plan isi (MQTT dinleyici vb.) burada baslar.
- `durdur()`: sunucu kapanirken BIR KEZ cagrilir; baslatilani kapatir.
`router.on_startup` / `on_shutdown` KULLANMA: FastAPI 0.167'de alt yonlendirici olaylari birden cok kez calisir.
Bir kez calismayi `routes.py` garanti eder (`tests/test_stations_raylar.py`).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from . import bantlama
from .ortam import RayOrtami


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v2/bantlama")
    def bantlama_durumu() -> dict[str, Any]:
        return bantlama.progress(ortam.get_manager().read_state())

    @router.post("/api/v2/bantlama/adim")
    def bantlama_adimi(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        istek = payload or {}
        request_id = istek.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            raise HTTPException(status_code=400, detail="REQUEST_ID_GEREKLI")
        adim = istek.get("adim")
        if type(adim) is not int or not 1 <= adim <= len(bantlama.ADIMLAR):
            raise HTTPException(status_code=400, detail="ADIM_GECERSIZ")
        try:
            sonuc = bantlama.adim_kaydi(ortam.kayit, request_id=request_id, adim=adim)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True, "event": sonuc["olay"], "duplicate": sonuc["yinelenen"]}

    return router


def baslat(ortam: RayOrtami) -> None:
    return None


def durdur() -> None:
    return None
