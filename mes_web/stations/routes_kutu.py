"""Zeynep'in ray yonlendiricisi (B2.7, B2.3, B2.8, B2.4). Iskelet: Atolye; icini Zeynep doldurur.

Uclar: bantlama, paketleme, kalite, izleme; izleyici baslat()'ta.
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

from . import bantlama, paketleme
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

    @router.get("/api/v2/paketleme")
    def paketleme_durumu() -> dict[str, Any]:
        return paketleme.progress(ortam.get_manager().read_state())

    @router.post("/api/v2/paketleme/adim")
    def paketleme_adimi(payload: dict[str, Any]) -> dict[str, Any]:
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            raise HTTPException(status_code=400, detail="REQUEST_ID_GEREKLI")
        paket, adim = payload.get("paket"), payload.get("adim")
        if type(paket) is not int or type(adim) is not int:
            raise HTTPException(status_code=400, detail="ADIM_GECERSIZ")
        try:
            sonuc = paketleme.adim_kaydi(ortam.kayit, request_id=request_id, paket=paket, adim=adim)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True, "event": sonuc["olay"], "duplicate": sonuc["yinelenen"]}

    @router.get("/api/v2/kalite")
    def kalite_durumu() -> dict[str, Any]:
        return kalite_ozeti(ortam.get_manager().read_state())

    @router.get("/api/v2/izleme/{box_id}")
    def kutu_izleme(box_id: str) -> dict[str, Any]:
        state = ortam.get_manager().read_state()
        data = state.get("stations") or {}
        orders = data.get("orders") or {}
        box = (data.get("kutular") or {}).get(box_id)
        if box is None:
            # Eski kayıtlar teslim edilen kimliği yalnızca bantlama satırında tutuyordu.
            for oid, rows in orders.items():
                if box_id in rows.get("bantlama", {}).get("kutular", []):
                    box = {"order_id": oid, "durum": "teslim"}
                    break
            else:
                raise HTTPException(status_code=404, detail="KUTU_BULUNAMADI")

        oid = box["order_id"]
        cut = orders.get(oid, {}).get("kesim")
        link = (data.get("links") or {}).get(box_id) or {}
        tamamlanan = box.get("adim")
        olaylar = [*(data.get("events") or []), *(data.get("receipts") or {}).values()]
        zamanlar = {
            event["adim"]: event.get("ts")
            for event in olaylar
            if event.get("box_id") == box_id and event.get("order_id") == oid
            and event.get("kod") in bantlama.ADIM_OLAYLARI and type(event.get("adim")) is int
        }
        if box.get("basladi_at"):
            zamanlar[1] = box["basladi_at"]
        if box.get("teslim_at"):
            zamanlar[len(bantlama.ADIMLAR)] = box["teslim_at"]
        return {
            "box_id": box_id,
            "order_id": oid,
            "kesim": {key: cut.get(key) for key in ("durum", "adet", "basladi_at", "bitti_at")} if cut else None,
            "bantlama": {
                "durum": box.get("durum"),
                "tamamlanan_adim": tamamlanan,
                "adimlar": [
                    {"adim": adim, "etiket": etiket, "ts": zamanlar.get(adim)}
                    for adim, etiket in enumerate(bantlama.ADIMLAR, 1)
                    if adim <= (tamamlanan or 0) or adim in zamanlar
                ],
            },
            "konveyor": {
                "item_id": link.get("item_id") or None,
                "queued_at": link.get("queued_at"),
                "measure_id": link.get("measure_id") or None,
                "kopuk": bool(link.get("kopuk")),
                "karar": box.get("karar") or None,
                "okunan": box.get("okunan"),
                "beklenen": box.get("beklenen"),
                "neden": box.get("karar_nedeni") or None,
            },
        }

    @router.post("/api/v2/kalite/karar")
    def kalite_karar(payload: dict[str, Any]) -> dict[str, Any]:
        request_id, order_id = istek_alanlari(payload)
        try:
            sonuc = kalite.karar_ver(order_id, str(payload.get("box_id") or ""), str(payload.get("karar") or ""), request_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True, "event": sonuc["olay"], "duplicate": sonuc["yinelenen"]}

    @router.post("/api/v2/kalite/kayip")
    def kalite_kayip(payload: dict[str, Any]) -> dict[str, Any]:
        request_id, order_id = istek_alanlari(payload)
        try:
            return kalite.kayip(order_id, request_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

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
