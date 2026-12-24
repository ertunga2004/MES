"""Biten istasyonları ERPNext'e bildirir: istasyon başına Job Card, sonunda mamul girişi ya da kapanış.

İşler MES durumundaki istasyon satırlarından türetilir (`isler`), `outbox`ta kalıcı bekler ve emir içinde
sırayla gönderilir (`flush`). Her yazım `mes_notification_id` taşır; yanıt kaybolursa sonraki tur kaydı bulur.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx

from ..stations import bridge
from ..stations.table import STATIONS
from . import outbox
from .client import ErpNextClient
from .errors import ErpResponseError, ErpUnavailable


_WORK_ORDER_METHOD = "/api/method/erpnext.manufacturing.doctype.work_order.work_order."
_STOCK_ENTRY = "/api/resource/Stock%20Entry"
_JOB_CARD = "/api/resource/Job%20Card"
_CLOSED = ("Cancelled", "Closed", "Completed", "Stopped")
_SANIYE = timedelta(seconds=1)
_ISTASYONLAR = sorted(STATIONS, key=lambda station: station.order)


class Rejected(RuntimeError):
    """Belge durumu bu bildirimin otomatik gönderimine uygun değil."""


def _hata_sebebi(response: httpx.Response) -> str:
    """ERPNext'in kullanıcıya gösterdiği son ileti; izleme dökümü (traceback) alınmaz."""
    try:
        payload = response.json()
        messages = json.loads(payload.get("_server_messages") or "[]")
        text = json.loads(messages[-1]).get("message") if messages else payload.get("exc_type")
    except (AttributeError, IndexError, TypeError, ValueError):
        return ""
    return " ".join(re.sub(r"<[^>]*>", " ", str(text or "")).split())[:200]


class ErpNextWriter(ErpNextClient):
    def _write(self, method: str, path: str, payload: dict) -> dict:
        try:
            response = self._http.request(method, path, json=payload)
        except httpx.RequestError:
            raise ErpUnavailable("ERPNext yazım yanıtı alınamadı.") from None
        if response.status_code >= 500:
            raise ErpUnavailable("ERPNext yazım sunucusu isteği tamamlayamadı.")
        if not response.is_success:
            raise ErpResponseError("ERPNext yazım isteğini reddetti.", status_code=response.status_code,
                                   sebep=_hata_sebebi(response))
        try:
            data = response.json()
        except ValueError:
            raise ErpResponseError("ERPNext yazım yanıtı geçersiz.") from None
        if not isinstance(data, dict):
            raise ErpResponseError("ERPNext yazım yanıtı geçersiz.")
        return data

    def find_cards(self, work_order: str, operation: str) -> list[dict]:
        result = self._get(_JOB_CARD, params={
            "filters": json.dumps([["work_order", "=", work_order], ["operation", "=", operation], ["docstatus", "<", 2]]),
            "fields": json.dumps(["name", "docstatus", "for_quantity", "mes_notification_id"]),
            "limit_page_length": 0,
        })
        return self._rows(result.get("data"), "Job Card araması")

    def busy_times(self, workstation: str, after: datetime) -> list[tuple[datetime, datetime]]:
        """İş istasyonunun `after`dan sonra biten kart süreleri (çakışan süreyi ERPNext reddeder)."""
        result = self._get(_JOB_CARD, params={
            "filters": json.dumps([["workstation", "=", workstation], ["docstatus", "<", 2],
                                   ["Job Card Time Log", "to_time", ">", str(after)]]),
            "fields": json.dumps(["time_logs.from_time", "time_logs.to_time"]),
            "limit_page_length": 0,
        })
        try:
            return [(datetime.fromisoformat(row["from_time"]), _tam_saniye(datetime.fromisoformat(row["to_time"])))
                    for row in self._rows(result.get("data"), "Job Card süreleri")]
        except (KeyError, TypeError, ValueError):
            raise ErpResponseError("ERPNext Job Card süreleri okunamadı.") from None

    def submit_card(self, name: str, values: dict) -> None:
        # Doldurma ve onay tek istektir; yarım kalmış kart oluşmaz.
        card = self._write("PUT", f"{_JOB_CARD}/{quote(name, safe='')}", {**values, "docstatus": 1}).get("data")
        if not isinstance(card, dict) or card.get("docstatus") != 1:
            raise ErpResponseError("ERPNext Job Card onayı doğrulanamadı.")

    def find_manufacture(self, identity: str) -> dict | None:
        result = self._get(_STOCK_ENTRY, params={
            "filters": json.dumps([["mes_notification_id", "=", identity]]),
            "fields": json.dumps(["name", "docstatus", "purpose", "work_order", "fg_completed_qty"]),
            "limit_page_length": 2,
        })
        rows = self._rows(result.get("data"), "MES Manufacture araması")
        if len(rows) > 1:
            raise Rejected("birden_fazla_manufacture")
        return rows[0] if rows else None

    def create_manufacture(self, name: str, qty: int, identity: str) -> dict:
        template = self._write("POST", _WORK_ORDER_METHOD + "make_stock_entry",
                               {"work_order_id": name, "purpose": "Manufacture", "qty": qty}).get("message")
        if not isinstance(template, dict):
            raise ErpResponseError("ERPNext Manufacture taslağı alınamadı.")
        template.pop("name", None)
        document = {**template, "doctype": "Stock Entry", "docstatus": 0, "mes_notification_id": identity}
        _check_stock_entry(document, name, qty, draft_template=True)
        created = self._write("POST", _STOCK_ENTRY, document).get("data")
        _check_stock_entry(created, name, qty)
        return created

    def submit_manufacture(self, name: str, job: dict) -> None:
        document = self._document("Stock Entry", name)
        if document.get("docstatus") == 1:
            return
        if document.get("docstatus") != 0:
            raise Rejected("manufacture_iptal")
        _require_open(_read_order(self, job))
        result = self._write("POST", "/api/method/frappe.client.submit", {"doc": document}).get("message")
        if not isinstance(result, dict) or result.get("docstatus") != 1:
            raise ErpResponseError("ERPNext Manufacture onayı doğrulanamadı.")

    def close_work_order(self, order: dict, identity: str) -> None:
        name = order["name"]
        if order.get("mes_notification_id") != identity:
            self._write("PUT", f"/api/resource/Work%20Order/{quote(name, safe='')}",
                        {"mes_notification_id": identity})
        result = self._write("POST", _WORK_ORDER_METHOD + "close_work_order",
                             {"work_order": name, "status": "Closed"})
        if result.get("message") != "Closed":
            raise ErpResponseError("ERPNext iş emri kapanışı doğrulanamadı.")


def _tam_saniye(an: datetime) -> datetime:
    return an.replace(microsecond=0) + (_SANIYE if an.microsecond else timedelta())


def _check_stock_entry(document: dict, name: str, qty: int, *, draft_template: bool = False) -> None:
    if not isinstance(document, dict) or (not draft_template and not document.get("name")):
        raise ErpResponseError("ERPNext Manufacture kaydı okunamadı.")
    if (document.get("work_order"), document.get("purpose"), document.get("fg_completed_qty")) != (name, "Manufacture", qty):
        raise Rejected("manufacture_kimlik_uyusmazligi")


def isler(state: dict) -> list[dict]:
    """İstasyon satırlarından ERPNext işlerini türetir (saf): biten istasyona kart, sonunda mamul girişi ya da kapanış."""
    sonuc = []
    for oid, rows in ((state.get("stations") or {}).get("orders") or {}).items():
        order = bridge.order_by_id(state, oid) or {}
        kimlik = order.get("erpnext") or {}
        name, creation = (str(kimlik.get(alan) or "").strip() for alan in ("name", "creation"))
        if rows.get("akis") != bridge.AKIS or rows.get("erp_iptal") or not name:
            continue
        qty = bridge.kutu_adedi(order)
        kok = f"MES-{name}-{hashlib.sha256(creation.encode()).hexdigest()[:16]}"
        ortak = {"v": 2, "name": name, "creation": creation, "qty": qty, "status": "queued"}
        for station in _ISTASYONLAR:
            row = rows.get(station.id) or {}
            if row.get("durum") != bridge.BITTI:
                break
            if row.get("atlandi"):
                sonuc.append({**ortak, "id": kok + "-CLOSE", "is": "kapanis", "sira": station.order})
                break
            sonuc.append({
                **ortak, "id": f"{kok}-K{station.order}", "is": station.id, "sira": station.order,
                "operasyon": station.erpnext_operation, "is_istasyonu": station.erpnext_workstation,
                "adet": qty if station.id in ("kesim", "bantlama") else int(row.get("adet") or 0),
                "basladi_at": row.get("basladi_at") or "", "bitti_at": row.get("bitti_at") or "",
            })
        else:
            sonuc.append({**ortak, "id": kok + "-FG", "is": "mamul_girisi", "sira": _ISTASYONLAR[-1].order + 1})
    return sonuc


def sirala(directory: Path, state: dict) -> None:
    """Eksik işleri kalıcı sıraya ekler; tekrar çağrı aynı işi ikinci kez eklemez."""
    for job in isler(state):
        try:
            outbox.add(directory, job)
        except OSError:
            outbox.add_error(directory, "outbox_yazilamadi", job["name"])


def _yerel(metin: object) -> datetime:
    """ERPNext site saati MES bilgisayarının yerel saatidir (ikisi aynı makinede)."""
    try:
        return datetime.fromisoformat(str(metin).replace("Z", "+00:00")).astimezone().replace(tzinfo=None, microsecond=0)
    except ValueError:
        raise Rejected("istasyon_zamani_gecersiz") from None


def bos_aralik(basla: datetime, bitis: datetime, dolu: list[tuple[datetime, datetime]]) -> tuple[datetime, datetime]:
    """Başlangıcı çakışan kartların bitişine kaydırır; süre en az 1 saniyedir. Sıralı tek geçiş yeterlidir."""
    bitis = max(bitis, basla + _SANIYE)
    for dolu_basla, dolu_bitis in sorted(dolu):
        if dolu_basla < bitis and dolu_bitis > basla:
            basla = dolu_bitis
            bitis = max(bitis, basla + _SANIYE)
    return basla, bitis


def _read_order(erp: ErpNextWriter, job: dict) -> dict:
    order = erp.get_work_order(job["name"])
    if order.get("docstatus") == 2 or order.get("status") == "Cancelled":
        raise Rejected("erpnext_iptal")
    if (order.get("name"), order.get("creation"), order.get("qty")) != (job["name"], job["creation"], job["qty"]):
        raise Rejected("erpnext_emir_kimlik_uyusmazligi")
    return order


def _require_open(order: dict) -> None:
    if order.get("docstatus") != 1 or not order.get("status") or order["status"] in _CLOSED:
        raise Rejected("erpnext_emir_acik_degil")


def _send_card(erp: ErpNextWriter, order: dict, path: Path, job: dict, onceki_bitis: str) -> None:
    kartlar = erp.find_cards(job["name"], job["operasyon"])
    kart = next((row for row in kartlar if row.get("mes_notification_id") == job["id"]), None)
    if kart is None:
        if any(row.get("docstatus") == 1 for row in kartlar):
            raise Rejected("kart_baska_kimlikle_onayli")
        taslaklar = [row for row in kartlar if not row.get("mes_notification_id")]
        if len(taslaklar) != 1:
            raise Rejected("birden_fazla_taslak_kart" if taslaklar else "taslak_kart_yok")
        kart = taslaklar[0]
    if kart.get("docstatus") == 1:
        return
    _require_open(order)
    kayip = (kart.get("for_quantity") or 0) - job["adet"]
    if kayip < 0:
        raise Rejected("kart_adedi_yetersiz")
    basla, bitis = _yerel(job["basladi_at"]), _yerel(job["bitti_at"])
    if onceki_bitis:
        basla = max(basla, datetime.fromisoformat(onceki_bitis))
    basla, bitis = bos_aralik(basla, bitis, erp.busy_times(job["is_istasyonu"], basla))
    job["bitis"] = str(bitis)
    outbox.write_job(path, job)  # yanıt kaybolsa da sonraki kart bu bitişten sonra başlar
    erp.submit_card(kart["name"], {
        "mes_notification_id": job["id"], "process_loss_qty": kayip,
        "time_logs": [{"from_time": str(basla), "to_time": str(bitis), "completed_qty": job["adet"]}],
    })


def _send_manufacture(erp: ErpNextWriter, order: dict, job: dict) -> None:
    # Emir adediyle istenir: hurda kaybını ERPNext şablonu kartlardan kendisi yazar.
    name, qty = job["name"], job["qty"]
    entry = erp.find_manufacture(job["id"])
    if entry is None:
        _require_open(order)
        entry = erp.create_manufacture(name, qty, job["id"])
    _check_stock_entry(entry, name, qty)
    if entry.get("docstatus") != 1:
        erp.submit_manufacture(entry["name"], job)


def _send(erp: ErpNextWriter, path: Path, job: dict, onceki_bitis: str) -> None:
    order = _read_order(erp, job)
    if "operasyon" in job:
        _send_card(erp, order, path, job, onceki_bitis)
    elif job["is"] == "mamul_girisi":
        _send_manufacture(erp, order, job)
    elif (order.get("status"), order.get("mes_notification_id")) != ("Closed", job["id"]):
        _require_open(order)
        erp.close_work_order(order, job["id"])


def _send_order(erp: ErpNextWriter, directory: Path, satirlar: list[tuple[Path, dict]]) -> bool:
    """Bir emrin işlerini sırayla gönderir; ilk hatada o emrin kalanı bekler. Geçici hatada True döner."""
    onceki_bitis = ""
    for path, job in sorted(satirlar, key=lambda satir: satir[1]["sira"]):
        if job["status"] == "rejected":
            return False
        if job["status"] == "queued":
            try:
                _send(erp, path, job, onceki_bitis)
            except (Rejected, ErpResponseError) as exc:
                kod = getattr(exc, "status_code", None)
                if isinstance(exc, ErpResponseError) and kod in (None, 409, 429):
                    return True
                reason = str(exc) if isinstance(exc, Rejected) else f"erpnext_http_{kod}"
                if getattr(exc, "sebep", ""):
                    reason += f": {exc.sebep}"
                outbox.write_job(path, {**job, "status": "rejected", "reason": reason})
                outbox.add_error(directory, f"{job['is']}: {reason}", job["name"])
                return False
            outbox.write_job(path, {**job, "status": "sent"})
        onceki_bitis = job.get("bitis") or onceki_bitis
    return False


def flush(directory: Path, base_url: str, api_token: str | None) -> bool:
    """Sırayı işle. Yeniden denenecek hata varsa True döner."""
    emirler: dict[tuple, list] = {}
    for path, job in outbox.jobs(directory):
        emirler.setdefault((job["name"], job.get("creation")), []).append((path, job))
    acik = [satirlar for satirlar in emirler.values() if any(job["status"] == "queued" for _, job in satirlar)]
    if not acik:
        return False
    gecici = False
    with ErpNextWriter(base_url=base_url, api_token=api_token) as erp:
        for satirlar in acik:
            try:
                gecici = _send_order(erp, directory, satirlar) or gecici
            except (ErpUnavailable, OSError):
                return True  # sonraki tur kaldığı yerden sürer
    return gecici
