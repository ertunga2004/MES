"""ERPNext yoklaması: açık emirleri MES kuyruğuna alır, biten istasyonları geri bildirir."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
from weakref import WeakKeyDictionary

from ..stations import bridge
from ..stations.kayit import Kayit, section
from ..stations.table import STATIONS
from . import client, outbox, reporter
from .errors import ErpResponseError, ErpUnavailable
from .mapper import WorkOrderMappingError, map_work_orders


_CLOSED = ("Closed", "Stopped", "Completed")
_TRACKED = {"queued", "active", "pending_approval"}
_ENV_FILE = Path(__file__).resolve().parents[2] / "erpnext" / ".env"
_KESIM = next(station for station in STATIONS if station.id == "kesim")


def _api_token(url: str) -> str | None:
    names = ("ATL_API_KEY", "ATL_API_SECRET")
    values = {name: os.getenv(name, "").strip() for name in names}
    if not any(values.values()) and urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}:
        try:
            lines = _ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            return None
        for line in lines:
            name, _, value = line.partition("=")
            if name.strip() in values:
                values[name.strip()] = value.strip().strip("'\"")
    return ":".join(values.values()) if all(values.values()) else None


def _listed_as_new(summary: dict, existing: dict) -> bool:
    name = summary.get("name")
    return not isinstance(name, str) or name.strip() not in existing


def _eski_bicimli(state: dict) -> set[str]:
    """Operasyon denetiminden önceki sürümde alınmış, işe başlanmamış ERPNext emirleri."""
    return {oid for oid, order in state["workOrders"]["ordersById"].items()
            if order.get("status") == "queued" and (order.get("erpnext") or {}).get("name")
            and "planlanan_baslangic" not in order["erpnext"] and not bridge.emir_satirlari(state, oid).get("akis")}


def _is_closed(detail: dict) -> bool:
    return detail.get("docstatus") == 2 or detail.get("status") in _CLOSED


def _sahada(rows: dict) -> bool:
    """Bir istasyonda baslamis, paketlemesi bitmemis emir. Cekirdekte `completed` olsa da ERPNext'te aciktir."""
    return rows.get("akis") == bridge.AKIS and rows.get("paketleme", {}).get("durum") != bridge.BITTI


def _read_document(fetch, name: str):
    try:
        return fetch(name)
    except ErpResponseError as exc:
        if exc.status_code != 403:
            raise
        raise WorkOrderMappingError("ERPNext belge erişimini reddetti (403).") from None


class ErpNextSource:
    def __init__(self, state_path: Path) -> None:
        self._outbox = outbox.folder(state_path)
        self._status = {"durum": "offline", "son_yoklama": None, "son_basarili_yoklama": None}
        self.kayit: Kayit | None = None

    def status(self) -> dict:
        return {**self._status, **outbox.ozet(self._outbox), "hatalar": outbox.errors(self._outbox)}

    def yeniden_dene(self) -> int:
        return outbox.yeniden_dene(self._outbox)

    def poll(self, manager, config) -> bool:
        at = datetime.now().astimezone().isoformat(timespec="milliseconds")
        try:
            token = _api_token(config.erpnext_url)
            with client.ErpNextClient(base_url=config.erpnext_url, api_token=token) as erp:
                changed, degraded = self._pull(manager, erp)
        except (ErpUnavailable, ErpResponseError) as exc:
            reporter.sirala(self._outbox, manager.read_state())
            durum = "offline" if isinstance(exc, ErpUnavailable) else "degraded"
            self._status = {**self._status, "durum": durum, "son_yoklama": at}
            return False
        reporter.sirala(self._outbox, manager.read_state())  # iptaller işlendikten sonra
        degraded = reporter.flush(self._outbox, config.erpnext_url, token) or degraded
        self._status = {
            "durum": "degraded" if degraded or outbox.ozet(self._outbox)["reddedilenler"] else "connected",
            "son_yoklama": at,
            "son_basarili_yoklama": at if not degraded else self._status["son_basarili_yoklama"],
        }
        return changed

    def _pull(self, manager, erp: client.ErpNextClient) -> tuple[bool, bool]:
        summaries = erp.list_open_work_orders()
        state = manager.read_state()
        existing = state["workOrders"]["ordersById"]
        eski = _eski_bicimli(state)
        new_summaries = [row for row in summaries if _listed_as_new(row, existing) or row["name"].strip() in eski]
        details = {}

        def read_order(name: str) -> dict:
            detail = _read_document(erp.get_work_order, name)
            if detail.get("name") != name:
                raise ErpResponseError("ERPNext yanlış iş emri belgesi döndürdü.")
            details[name] = detail
            return detail

        mapped = map_work_orders(
            new_summaries, get_work_order=read_order,
            get_bom_items=lambda name: _read_document(erp.get_bom_items, name),
        )
        degraded = len(mapped) < len(new_summaries)
        incoming = []
        for row in mapped:
            detail = details[row["orderId"]]
            if detail.get("docstatus") == 1 and not _is_closed(detail):
                incoming.append(row)

        # Yeni denetimden geçmeyen eski emir kioskta seçilemesin; ERPNext'te düzelince yeniden gelir.
        listed = {row["name"].strip() for row in new_summaries if isinstance(row.get("name"), str)}
        closed_ids = sorted((eski & listed) - {row["orderId"] for row in incoming})
        cancellations = {}
        for oid, order in existing.items():
            name = order.get("erpnext", {}).get("name")
            rows = bridge.emir_satirlari(state, oid)
            sahada = _sahada(rows)
            if not isinstance(name, str) or not name.strip() or rows.get("erp_iptal_uyari"):
                continue
            if rows.get("akis") == bridge.AKIS:
                if not sahada:
                    continue
            elif order.get("status") not in _TRACKED:
                continue
            try:
                detail = details.get(name) or read_order(name)
            except ValueError:
                degraded = True
                continue
            except ErpResponseError as exc:
                if exc.status_code not in (None, 404):
                    raise
                degraded = True
                continue
            if _is_closed(detail):
                closed_ids.append(oid)
            if detail.get("docstatus") == 2 or (sahada and _is_closed(detail)):
                cancellations[oid] = datetime.now().astimezone().isoformat(timespec="microseconds")

        changed = False
        if closed_ids:
            changed = bool(manager.drop_queued_orders(closed_ids)["dropped"])
        for oid, at in cancellations.items():
            changed = self._record_cancellation(manager, oid, at) or changed
        if incoming:
            manager.import_work_orders(incoming, replace_existing=False)
            changed = True
        return changed, degraded

    def _record_cancellation(self, manager, oid: str, at: str) -> bool:
        at = bridge.emir_satirlari(manager.read_state(), oid).get("erp_iptal_at") or at

        def mark(state: dict) -> tuple[dict, bool]:
            rows = bridge.emir_satirlari(state, oid)
            if not _sahada(rows):
                return {}, False
            data = section(state)
            if rows.get("erp_iptal"):
                return rows, False
            rows.update(erp_iptal=True, erp_iptal_at=at)
            cut_finished = rows.get("kesim", {}).get("durum") == bridge.BITTI
            tape_waiting = rows.get("bantlama", {}).get("durum", bridge.BEKLIYOR) == bridge.BEKLIYOR
            if cut_finished and tape_waiting and not rows.get("erp_iptal_stok"):
                order = bridge.order_by_id(state, oid)
                color = bridge.renk(order)
                stock = data["ara_stok"]
                stock[color] = int(stock.get(color) or 0) + bridge.minimum(order, _KESIM)
                rows["erp_iptal_stok"] = True
            return rows, True

        kayit = self.kayit
        if kayit is None:
            return manager.edit_stations(mark)[1]

        def record(state: dict, _event: dict) -> None:
            rows, _ = mark(state)
            if not rows or rows.get("erp_iptal_uyari"):
                raise ValueError("ERP_IPTAL_UYARISI_GEREKMIYOR")
            rows["erp_iptal_uyari"] = True

        try:
            result = kayit.kaydet(
                {"kod": "erpnext_emir_iptal", "request_id": f"erpnext-iptal:{oid}",
                 "order_id": oid, "ts": at, "uyari": bridge.ERP_IPTAL_UYARISI},
                record,
            )
        except ValueError as exc:
            if str(exc) != "ERP_IPTAL_UYARISI_GEREKMIYOR":
                raise
            return False
        return not result["yinelenen"]


_sources: WeakKeyDictionary = WeakKeyDictionary()
_sources_lock = Lock()


def for_manager(manager) -> ErpNextSource:
    with _sources_lock:
        if manager not in _sources:
            _sources[manager] = ErpNextSource(manager.path)
        return _sources[manager]
