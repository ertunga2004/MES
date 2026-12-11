"""Atolye prizi (K-c): ERPNext bildirim kapisi ve eksik uretimle kapama.

Bu dosya kilitlidir (AGENTS.md); ogrenci degistirmez, yalniz cagirir. SIM kapisi buradadir:
`config.kip == "sim"` iken `hooks.report` hic cagrilmaz.

- rapor_ver(result, config): app.py'deki is emri onay noktalari (`_erpnext_report`) bunu kullanir.
- kapat_kisa(manager, reason, expected_order_id=, config=): aktif emri eksik uretimle kapatir
  (`close_active_work_order_short`) ve ayni yoldan bildirir. B2.8 ve ogrenci kodu bunu cagirir.
"""

from __future__ import annotations

from typing import Any

from ..store import utc_now_text
from . import hooks


def rapor_ver(result: dict[str, Any], config: Any) -> dict[str, Any]:
    if getattr(config, "kip", "gercek") == "sim":
        return {"status": "skipped", "reason": "sim"}
    try:
        return hooks.report(result, config)
    except Exception as exc:
        return {"status": "error", "message": type(exc).__name__}


def kapat_kisa(manager: Any, reason: str, *, expected_order_id: str, config: Any, sink: Any = None) -> dict[str, Any]:
    """Aktif emir `expected_order_id` ise eksik uretimle kapatir ve bir kez bildirir.

    Donus: close_active_work_order_short sonucu + "kisa_kapama": True + "erpnext_report".
    Ayni emir zaten kisa kapandiysa (tekrar cagri) durum degismez, ERPNext'e ikinci rapor gitmez.
    Aktif emir baskasiysa ValueError("ACTIVE_ORDER_MISMATCH"); durum degismez.
    `config` calisan uygulamanin AppConfig'idir (kip buradan okunur).
    """
    result = manager.close_active_work_order_short(reason, expected_order_id=expected_order_id)
    result["kisa_kapama"] = True
    if result.get("already_closed"):
        result["erpnext_report"] = {"status": "already_closed"}
        return result
    if sink is not None:
        sink.record_work_order_state(result["state"], utc_now_text())
    result["erpnext_report"] = rapor_ver(result, config)
    return result
