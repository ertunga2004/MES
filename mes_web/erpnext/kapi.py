"""Atolye prizi (K-c): ERPNext bildirim kapisi ve eksik uretimle kapama.

Bu dosya kilitlidir (AGENTS.md); ogrenci degistirmez, yalniz cagirir. SIM kapisi buradadir:
`config.kip == "sim"` iken `hooks.report` hic cagrilmaz.

- rapor_ver(result, config): app.py'deki is emri onay noktalari (`_erpnext_report`) bunu kullanir.
- kapat_kisa(manager, reason, ...): aktif emri eksik uretimle kapatir
  (`close_active_work_order_short`) ve ayni yoldan bildirir. B2.8 ve ogrenci kodu bunu cagirir.
"""

from __future__ import annotations

from typing import Any

from ..config import AppConfig
from ..store import utc_now_text
from . import hooks


def rapor_ver(result: dict[str, Any], config: Any) -> dict[str, Any]:
    if getattr(config, "kip", "gercek") == "sim":
        return {"status": "skipped", "reason": "sim"}
    try:
        return hooks.report(result, config)
    except Exception as exc:
        return {"status": "error", "message": type(exc).__name__}


def kapat_kisa(manager: Any, reason: str, *, config: Any = None, sink: Any = None) -> dict[str, Any]:
    """Donus: close_active_work_order_short sonucu + "erpnext_report". Hata: ValueError (durum degismez)."""
    cfg = config if config is not None else AppConfig.from_env()
    result = manager.close_active_work_order_short(reason)
    if sink is not None:
        sink.record_work_order_state(result["state"], utc_now_text())
    result["erpnext_report"] = rapor_ver(result, cfg)
    return result
