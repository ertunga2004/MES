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

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from . import bantlama
from .izleyici import Kalite, KutuIzleyici, kalite_ozeti
from .ortam import RayOrtami


_LOG = logging.getLogger(__name__)
_izleyici: KutuIzleyici | None = None


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()
    kalite = Kalite(ortam)

    def istek_alanlari(payload: dict[str, Any]) -> tuple[str, str]:
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            raise HTTPException(status_code=400, detail="REQUEST_ID_GEREKLI")
        order_id = payload.get("order_id")
        if not isinstance(order_id, str) or not order_id.strip():
            raise HTTPException(status_code=400, detail="IS_EMRI_SECILMEDI")
        return request_id.strip(), order_id.strip()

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

    @router.get("/api/v2/kalite")
    def kalite_durumu() -> dict[str, Any]:
        return kalite_ozeti(ortam.get_manager().read_state())

    @router.post("/api/v2/kalite/kayip")
    def kalite_kayip(payload: dict[str, Any]) -> dict[str, Any]:
        request_id, order_id = istek_alanlari(payload)
        try:
            return kalite.kayip(order_id, request_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/v2/is-emri/kapat-eksik")
    def kapat_eksik(payload: dict[str, Any]) -> dict[str, Any]:
        _, order_id = istek_alanlari(payload)
        try:
            result = kalite.eksik_kapat(order_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "status": "already_closed" if result.get("already_closed") else "completed",
            "order": result["order"], "erpnext_report": result["erpnext_report"],
        }

    return router


def baslat(ortam: RayOrtami) -> None:
    global _izleyici
    _izleyici = KutuIzleyici(ortam)
    try:
        _izleyici.baslat()
    except (OSError, RuntimeError):
        _LOG.exception("Kutu izleyicisi başlatılamadı.")
        durdur()


def durdur() -> None:
    global _izleyici
    izleyici, _izleyici = _izleyici, None
    if izleyici is not None:
        izleyici.durdur()
