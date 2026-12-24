"""ERPNext kancasi: cekirdegin bu pakete tek girisi.

poll(manager, config) -> bool
    `MES_WEB_WORK_ORDER_SOURCE=erpnext` iken `runtime._erpnext_loop` her
    `config.erpnext_poll_sec` saniyede bir `asyncio.to_thread` ile cagirir.
    - Ag cagrisi burada yapilir; oee_state kilidi altinda DEGIL.
    - Emirleri ceker, biten istasyonlarin bildirimlerini durumdan turetip gonderir (`source.py`).
    - Istisna atarsa tur atlanir, MES mevcut kuyrukla devam eder.
    - `config.kip == "sim"` iken hicbir sey okunmaz ve yazilmaz (SIM kapisi; `runtime` da yoklamayi baslatmaz).
    - Donus: MES durumu degisti mi.
"""

from __future__ import annotations

from typing import Any


def poll(manager: Any, config: Any) -> bool:
    if manager is None or config is None or config.kip == "sim" or config.work_order_source != "erpnext":
        return False
    from .source import for_manager

    return for_manager(manager).poll(manager, config)
