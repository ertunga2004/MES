"""Istasyon tableti ve olay uclari. app.py'ye tek satirla baglanir (include_router).

Kesim sayisi icin HTTP ucu YOKTUR: kesimi giyotin sayar (B5.4 `stations/giyotin.py`
-> `bridge.kesim_kaydi`). Kiosk akisi: ise-basla -> kontrol -> basla -> bitir.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..oee_state import WorkOrderTransitionReasonRequired
from . import bridge, routes_erpnext, routes_giyotin, routes_ikiz, routes_kutu
from .kayit import Kayit
from .ortam import RayOrtami
from .table import STATIONS, Station, manual_stations, station_by_id

# Ogrenci raylari: her biri build_router / baslat / durdur sunar (Ek B "Ortak dosyalar"). Sira sabit.
RAYLAR = (routes_giyotin, routes_ikiz, routes_kutu, routes_erpnext)


def build_station_router(get_manager: Callable[[], Any], get_sink: Callable[[], Any], now_text: Callable[[], str],
                         static_dir: Path, stations: tuple[Station, ...] = STATIONS) -> APIRouter:
    router = APIRouter()
    kayit = Kayit(get_manager, get_sink, now_text)

    def _manual_or_404(station_id: str) -> Station:
        st = station_by_id(station_id, stations)
        if st is None or st not in manual_stations(stations):
            raise HTTPException(status_code=404, detail="ISTASYON_YOK")
        return st

    def _istasyon_or_404(station_id: str) -> Station:
        st = station_by_id(station_id, stations)
        if st is None:
            raise HTTPException(status_code=404, detail="ISTASYON_YOK")
        return st

    def _istek(payload: dict[str, Any]) -> dict[str, Any]:
        if not str(payload.get("request_id") or ""):
            raise HTTPException(status_code=400, detail="REQUEST_ID_GEREKLI")
        return payload

    def _calistir(eylem: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        try:
            sonuc = eylem()
        except WorkOrderTransitionReasonRequired as exc:
            raise HTTPException(status_code=409, detail={"code": "WORK_ORDER_REASON_REQUIRED",
                                                         "previous_order_id": exc.previous_order_id}) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True, "event": sonuc["olay"], "duplicate": sonuc["yinelenen"]}

    @router.get("/istasyon/{station_id}")
    async def station_page(station_id: str) -> FileResponse:
        _manual_or_404(station_id)
        return FileResponse(static_dir / "istasyon.html", headers={"Cache-Control": "no-cache"})

    @router.get("/api/v2/istasyonlar")
    async def station_list(istasyon: str = "") -> dict[str, Any]:
        state = get_manager().read_state()
        shift = state.get("shift") if isinstance(state.get("shift"), dict) else {}
        return {
            "stations": [{"id": s.id, "name": s.name, "order": s.order, "kind": s.kind, "unit": s.unit,
                          "erpnext_operation": s.erpnext_operation}
                         for s in sorted(stations, key=lambda s: s.order)],
            "vardiya_acik": bool(shift.get("active")),
            "progress": bridge.progress(state, istasyon, stations),
        }

    @router.post("/api/v2/istasyonlar/{station_id}/ise-basla")
    def station_login(station_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        st = _istasyon_or_404(station_id)
        istek = _istek(payload)
        return _calistir(lambda: bridge.ise_basla_kaydi(kayit, get_manager(), st.id, istek, stations))

    @router.post("/api/v2/istasyonlar/{station_id}/kontrol")
    def station_checklist(station_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        st = _istasyon_or_404(station_id)
        istek = _istek(payload)
        return _calistir(lambda: bridge.kontrol_kaydi(kayit, st.id, istek, stations))

    @router.post("/api/v2/istasyonlar/{station_id}/basla")
    def station_start(station_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        st = _istasyon_or_404(station_id)
        istek = _istek(payload)

        def eylem() -> dict[str, Any]:
            state = get_manager().read_state()
            if (state.get("shift") or {}).get("active") and not bridge.oturum(state, st)["tamam"]:
                raise ValueError("KONTROL_GEREKLI")
            return bridge.basla_kaydi(kayit, get_manager(), st.id, istek, stations)

        return _calistir(eylem)

    @router.post("/api/v2/istasyonlar/{station_id}/bitir")
    def station_finish(station_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        st = _istasyon_or_404(station_id)
        istek = _istek(payload)
        return _calistir(lambda: bridge.bitir_kaydi(kayit, get_manager(), st.id, istek, stations))

    @router.get("/api/v2/olaylar")
    async def events(after: int = 0) -> dict[str, Any]:
        state = get_manager().read_state()
        raw = state.get("stations") if isinstance(state.get("stations"), dict) else {}
        rows = [e for e in raw.get("events") or [] if int(e.get("seq", 0)) > after]
        return {"events": rows}

    ortam = RayOrtami(get_manager=get_manager, get_sink=get_sink, now_text=now_text, static_dir=static_dir, kayit=kayit)
    for ray in RAYLAR:
        router.include_router(ray.build_router(ortam))

    # FastAPI 0.167 yonlendirici olaylarini birden cok kez calistirir; raylar yine de bir kez baslar/durur.
    yasam = {"basladi": False}

    baslayanlar: list[Any] = []

    def _durdur(raylar: list[Any]) -> None:
        hatalar = []
        for ray in reversed(raylar):
            try:
                ray.durdur()
            except Exception as exc:  # bir rayin hatasi digerlerinin kapanmasini engellemez
                hatalar.append(exc)
                print(f"MES Web: ray durdurulamadi: {getattr(ray, '__name__', ray)}: {exc!r}")
        if hatalar:
            raise hatalar[0]

    def _raylari_baslat() -> None:
        if yasam["basladi"]:
            return
        yasam["basladi"] = True
        for ray in RAYLAR:
            try:
                ray.baslat(ortam)
            except Exception:
                # yarim acilis: baslamis raylari kapat, hatayi yukari ver
                _durdur(list(baslayanlar))
                baslayanlar.clear()
                yasam["basladi"] = False
                raise
            baslayanlar.append(ray)

    def _raylari_durdur() -> None:
        if not yasam["basladi"]:
            return
        yasam["basladi"] = False
        raylar = list(baslayanlar)
        baslayanlar.clear()
        _durdur(raylar)

    router.on_startup.append(_raylari_baslat)
    router.on_shutdown.append(_raylari_durdur)
    return router
