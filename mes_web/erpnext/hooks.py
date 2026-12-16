"""ERPNext kancalari (atolye-v2 B1.5). BOS UYGULAMA: hicbir sey yapmaz.

Cekirdek (kilitli dosyalar) yalniz bu iki islevi cagirir. Imzalari degistirme.

poll(manager, config) -> bool
    `MES_WEB_WORK_ORDER_SOURCE=erpnext` iken `runtime._erpnext_loop` her
    `config.erpnext_poll_sec` saniyede bir `asyncio.to_thread` ile cagirir.
    - Ag cagrisi burada yapilir; oee_state kilidi altinda DEGIL.
    - Sonuc yalniz `manager.import_work_orders(...)` ve
      `manager.drop_queued_orders(order_ids)` ile MES'e verilir.
    - Istisna atarsa tur atlanir, MES mevcut kuyrukla devam eder.
    - Donus: MES durumu degisti mi.

report(result, config) -> dict
    Is emri onay noktalarinda (`app.py` kiosk ve REST "accept") cagrilir.
    `result` = `accept_active_work_order` sonucu ({"state", "summary", "order"}).
    - Hizli olmali: ag yok, yalniz yerel kuyruga (outbox) yazar; gonderimi poll yapar.
      app.py bunu `asyncio.to_thread` ile cagirir (olay dongusu donmaz), ama yavas report
      kiosk onay cevabini geciktirir.
    - Yalniz `erpnext/kapi.py` cagirir (`tests/test_kapi_denetimi.py`).
    - `config.kip == "sim"` iken HIC cagrilmaz (SIM ERPNext'e yazmaz).
    - Donus cevaba `erpnext_report` anahtariyla eklenir.
"""

from __future__ import annotations

from typing import Any


def poll(manager: Any, config: Any) -> bool:
    if manager is None or config is None or config.kip == "sim" or config.work_order_source != "erpnext":
        return False
    from .source import for_manager

    return for_manager(manager).poll(manager, config)


def report(result: dict[str, Any], config: Any) -> dict[str, Any]:
    if config is None:
        return {"status": "disabled"}
    from .reporter import enqueue

    return enqueue(result, config)
