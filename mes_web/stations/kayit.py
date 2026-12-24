"""Kayit kapisi (atolye-v2, son urun 5: "kayit kapisi").

Yeni kodun Excel'e yazdigi TEK yer burasidir. `record_kiosk_event` ve
`record_work_order_state` baska bir dosyada cagrilmaz.

`Kayit.kaydet(olay)`:
1. Dosya kilidi altinda (`OeeRuntimeStateManager.edit_stations`) olayi
   `state["stations"]["events"]`'e yazar (son 200). Ayni `request_id` ikinci kez
   yazilmaz ve Excel'e ikinci satir gitmez.
2. Istege bagli `uygula(state, olay)` ayni kilit icinde durumu degistirir ve olaya
   alan ekler. ValueError atarsa hicbir sey yazilmaz.
3. Kilit birakildiktan sonra Excel `1_Olay_Logu`'na tek satir gonderir.

Kapi operator dugmesi degildir; her olayda kendiliginden calisir. SQLite'a gecis
bu dosyanin arkasinda kalir.
"""

from __future__ import annotations

import uuid
from typing import Any, Callable

from .table import OLAYLAR, Olay, olay_by_kod

MAX_EVENTS = 200
MAX_RECEIPTS = 500

Uygula = Callable[[dict[str, Any], dict[str, Any]], None]


def section(state: dict[str, Any]) -> dict[str, Any]:
    """state["stations"] bolumu; eksik alt anahtarlari tamamlar."""
    data = state.setdefault("stations", {})
    data.setdefault("orders", {})
    data.setdefault("ara_stok", {})
    data.setdefault("aktif", {})
    data.setdefault("receipts", {})
    data.setdefault("events", [])
    data.setdefault("seq", 0)
    return data


class Kayit:
    def __init__(self, get_manager: Callable[[], Any], get_sink: Callable[[], Any], now_text: Callable[[], str],
                 olaylar: tuple[Olay, ...] = OLAYLAR) -> None:
        self._get_manager = get_manager
        self._get_sink = get_sink
        self._now_text = now_text
        self._olaylar = olaylar

    def kaydet(self, olay: dict[str, Any], uygula: Uygula | None = None) -> dict[str, Any]:
        """Donus: {"olay": satir, "yinelenen": bool}. Hata: ValueError (durum degismez)."""
        tanim = olay_by_kod(str(olay.get("kod") or ""), self._olaylar)
        if tanim is None:
            raise ValueError("OLAY_KODU_YOK")
        request_id = str(olay.get("request_id") or "") or uuid.uuid4().hex
        at = str(olay.get("ts") or "") or self._now_text()
        istek = {**olay, "kod": tanim.kod, "request_id": request_id, "ts": at}
        sonuc: dict[str, Any] = {}

        def operation(state: dict[str, Any]) -> tuple[dict[str, Any], bool]:
            nonlocal tanim
            onceki = section(state)["receipts"].get(request_id)
            if onceki is not None:
                return onceki, False
            aktif_once = _active_order_id(state)
            if uygula is not None:
                uygula(state, istek)  # state yerinde degisebilir (or. is emri baslatma)
                tanim = olay_by_kod(istek["kod"], self._olaylar) or tanim  # or. son adim: paketleme_adim -> paket_tamam
            sistem = istek.pop("_sistem_satiri", "")  # vardiya acildiysa SYSTEM|OEE satiri
            if sistem:
                sonuc.update(sistem_satiri=sistem, is_emri_state=state)
            data = section(state)
            data["seq"] = int(data.get("seq") or 0) + 1
            satir = {**istek, "v": 1, "seq": data["seq"], "event_type_id": tanim.no}
            data["events"] = (list(data["events"]) + [satir])[-MAX_EVENTS:]
            receipts = data["receipts"]
            receipts[request_id] = satir
            while len(receipts) > MAX_RECEIPTS:
                receipts.pop(next(iter(receipts)))
            if _active_order_id(state) != aktif_once:
                sonuc["is_emri_state"] = state
            return satir, True

        satir, degisti = self._get_manager().edit_stations(operation)
        if degisti:
            sink = self._get_sink()
            sink.record_kiosk_event(tanim.kod, self._excel_payload(tanim, satir), at)
            if "is_emri_state" in sonuc:
                sink.record_work_order_state(sonuc["is_emri_state"], at)
            if "sistem_satiri" in sonuc:
                sink.record_system_oee_log(sonuc["sistem_satiri"], at)
        return {"olay": satir, "yinelenen": not degisti}

    @staticmethod
    def _excel_payload(tanim: Olay, satir: dict[str, Any]) -> dict[str, Any]:
        parcalar = [f"order={satir.get('order_id') or ''}"]
        parcalar += [f"{alan}={satir[alan]}" for alan in tanim.alanlar if satir.get(alan) not in (None, "")]
        parcalar.append(f"seq={satir['seq']}")
        return {
            "station_id": str(satir.get("istasyon") or ""),
            "item_id": str(satir.get("item_id") or ""),
            "note": ";".join(parcalar),
            "device_id": str(satir.get("device_id") or ""),
            "operator_id": str(satir.get("operator_id") or ""),
        }


def _active_order_id(state: dict[str, Any]) -> str:
    work_orders = state.get("workOrders") if isinstance(state.get("workOrders"), dict) else {}
    return str(work_orders.get("activeOrderId") or "")
