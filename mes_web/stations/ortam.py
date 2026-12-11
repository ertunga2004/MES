"""Ray dosyalarina verilen ortak ortam (Atolye, kilitli).

`routes.py` her ray dosyasina (`routes_giyotin.py`, `routes_ikiz.py`, `routes_kutu.py`, `routes_erpnext.py`)
ayni `RayOrtami`'ni verir. Ray dosyasi cekirdege yalniz bunun uzerinden erisir.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .kayit import Kayit


@dataclass(frozen=True)
class RayOrtami:
    get_manager: Callable[[], Any]  # OeeRuntimeStateManager (oku, edit_stations, prizler)
    get_sink: Callable[[], Any]  # Excel kaydi; dogrudan cagirma, `kayit.kaydet` kullan
    now_text: Callable[[], str]
    static_dir: Path
    kayit: Kayit  # Excel'e yazan tek kapi
