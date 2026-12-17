"""Zehra'nin ray yonlendiricisi (B4.2, B4.3). Iskelet: Atolye; icini Zehra doldurur.

Beklenen uclar: GET /ikiz, GET /api/v2/kip.
Sozlesme (`routes.py` bunu cagirir, adlari ve imzalari degistirme):
- `build_router(ortam)`: uclari ekleyip yonlendiriciyi dondurur.
- `baslat(ortam)`: sunucu acilisinda BIR KEZ cagrilir; arka plan isi (MQTT dinleyici vb.) burada baslar.
- `durdur()`: sunucu kapanirken BIR KEZ cagrilir; baslatilani kapatir.
`router.on_startup` / `on_shutdown` KULLANMA: FastAPI 0.167'de alt yonlendirici olaylari birden cok kez calisir.
Bir kez calismayi `routes.py` garanti eder (`tests/test_stations_raylar.py`).
"""

from __future__ import annotations

from os.path import abspath
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from ..config import AppConfig
from .ortam import RayOrtami


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()

    @router.get("/ikiz", response_class=FileResponse)
    async def ikiz(request: Request) -> Response:
        if request.query_params.get("twin") != "live":
            query = request.url.include_query_params(twin="live").query
            return RedirectResponse(f"/ikiz?{query}")
        return FileResponse(ortam.static_dir / "ikiz.html")

    @router.get("/api/v2/kip")
    async def kip(ayrim: bool = False) -> dict[str, str | bool]:
        config = AppConfig.from_env()
        bilgi: dict[str, str | bool] = {"kip": config.kip}
        if ayrim:
            bilgi["veri_ayrik"] = config.kip == "sim" and _sim_verisi_ayrik(config)
        return bilgi

    return router


def _sim_verisi_ayrik(config: AppConfig) -> bool:
    # Yolun tamamını HTTP yanıtında paylaşmadan çalışan MES'in yazma hedeflerini denetle.
    sim = config.logs_dir / "sim"
    yazma_yollari = (
        config.oee_runtime_state_path,
        config.excel_workbook_path,
        config.ferp_export_pending_dir,
        config.ferp_export_examples_dir,
    )
    try:
        if sim.resolve() != sim:
            return False
        for yol in yazma_yollari:
            mutlak = Path(abspath(yol))
            if mutlak == sim or not mutlak.is_relative_to(sim):
                return False
            hedef = yol.resolve()
            if hedef == sim or not hedef.is_relative_to(sim):
                return False
            # Geçici dosyalar hedefin üst dizinine yazılabilir.
            if not yol.parent.resolve().is_relative_to(sim):
                return False
    except (OSError, RuntimeError):
        return False
    return True


def baslat(ortam: RayOrtami) -> None:
    return None


def durdur() -> None:
    return None
