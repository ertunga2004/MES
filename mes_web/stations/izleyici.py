"""Teslim edilen kutuları konveyörün ENQ çevrimleriyle eşler."""

from __future__ import annotations

import logging
from collections import deque
from threading import Event, Lock, Thread

from ..config import AppConfig
from ..erpnext import kapi
from ..oee_state import build_work_order_snapshot
from ..parsers import normalize_color
from ..store import parse_iso_text
from . import bridge
from .kayit import MAX_RECEIPTS, section
from .ortam import RayOrtami


_LOG = logging.getLogger(__name__)
_KALITE_KILIDI = Lock()
_BITIS_BEKLEYEN = "konveyor_bitis_bekleyen"


def _cevrim(item: dict) -> tuple[str, str]:
    stamp = item.get("queued_at")
    return str(item.get("item_id") or "").strip(), stamp if isinstance(stamp, str) else ""


def kutulari_bagla(state: dict) -> tuple[int, bool]:
    """Bir durum kilidi içinde yalnız stations.links alanını günceller."""
    stations = state.get("stations") or {}
    links = stations.get("links") or {}
    boxes = stations.get("kutular") or {}
    if not boxes and not links:
        return 0, False

    items = {}
    for item in (state.get("itemsById") or {}).values():
        if not isinstance(item, dict):
            continue
        identity = _cevrim(item)
        at = parse_iso_text(identity[1])
        if identity[0] and at is not None:
            items.setdefault(identity, (at, item))

    linked = set()
    changed = False
    for link in links.values():
        identity = _cevrim(link)
        linked.add(identity)
        kopuk = identity not in items
        if kopuk != bool(link.get("kopuk")):
            if kopuk:
                link["kopuk"] = True
            else:
                link.pop("kopuk", None)
            changed = True

    pending = []
    for box_id, box in boxes.items():
        if box_id in links or box.get("durum") != "teslim" or box.get("karar"):
            continue
        teslim_at = box.get("teslim_at")
        at = parse_iso_text(teslim_at if isinstance(teslim_at, str) else None)
        if at is not None:
            pending.append((at, box_id))

    available = deque(sorted(
        ((at, identity, item) for identity, (at, item) in items.items() if identity not in linked),
        key=lambda entry: entry[0],
    ))
    count = 0
    for teslim_at, box_id in sorted(pending):
        while available and available[0][0] <= teslim_at:
            available.popleft()
        if not available:
            break
        _, (item_id, queued_at), item = available.popleft()
        links[box_id] = {"item_id": item_id, "queued_at": queued_at, "measure_id": item.get("measure_id") or ""}
        count += 1
    if count or changed:
        state.setdefault("stations", {})["links"] = links
    return count, bool(count or changed)


def _kutular(state: dict, oid: str) -> dict:
    return {bid: box for bid, box in (state.get("stations") or {}).get("kutular", {}).items()
            if box.get("order_id") == oid}


def _item_index(state: dict) -> dict:
    return {_cevrim(item): item for item in (state.get("itemsById") or {}).values() if isinstance(item, dict)}


def _sayim(boxes: dict) -> tuple[int, int]:
    return (sum(box.get("karar") == "onay" for box in boxes.values()),
            sum(box.get("karar") == "hurda" for box in boxes.values()))


def _teslim_hazir(order: dict, rows: dict, boxes: dict) -> bool:
    if any(box.get("durum") == "bantlaniyor" for box in boxes.values()):
        return False
    if rows.get("erp_iptal"):
        return rows.get("bantlama", {}).get("durum") == bridge.BITTI
    return sum(box.get("durum") == "teslim" for box in boxes.values()) == int(order["quantity"])


def kalite_ozeti(state: dict) -> dict:
    oid = bridge.active_order_id(state)
    order = bridge.order_by_id(state, oid)
    data = state.get("stations") or {}
    links = data.get("links") or {}
    linked = {_cevrim(link) for link in links.values()}
    bagsiz = [{"item_id": key[0], "queued_at": key[1], "measure_id": item.get("measure_id") or ""}
              for key, item in _item_index(state).items() if key[0] and key[1] and key not in linked]
    summary = {"order_id": oid, "konveyor": bridge.BEKLIYOR, "erp_iptal": False,
               "onay": 0, "hurda": 0, "bekleyen": 0, "kutular": [], "bagsiz_ogeler": bagsiz,
               "kayip_acik": False, "eksik_kapat_acik": False}
    if order is None:
        return summary
    rows = (data.get("orders") or {}).get(oid, {})
    boxes = _kutular(state, oid)
    onay, hurda = _sayim(boxes)
    pending = sum(box.get("durum") == "teslim" and not box.get("karar") for box in boxes.values())
    durum = rows.get("konveyor", {}).get("durum", bridge.BASLADI if boxes else bridge.BEKLIYOR)
    iptal = bool(rows.get("erp_iptal"))
    for bid, box in boxes.items():
        view = {**box, "box_id": bid, "item_id": links.get(bid, {}).get("item_id", "")}
        if box.get("karar") == "hurda":
            view["uyari"] = f"HURDA: {bid} kutusunu hurda kabına koy, pakete koyma"
        summary["kutular"].append(view)
    summary.update(konveyor=durum, erp_iptal=iptal, onay=onay, hurda=hurda, bekleyen=pending,
                   kayip_acik=bool(pending and _teslim_hazir(order, rows, boxes)),
                   eksik_kapat_acik=bool(not iptal and hurda and durum == bridge.BITTI))
    return summary


class _KararHazir(ValueError):
    pass


class Kalite:
    def __init__(self, ortam: RayOrtami) -> None:
        self._ortam = ortam
        self._iptal_log_anahtari: tuple[str, int, int] | None = None

    def tur(self) -> None:
        with _KALITE_KILIDI:
            manager = self._ortam.get_manager()
            self._kararlar(manager)
            self._istasyonlari_bitir(manager)
            self._iptal_kapat(manager)

    def _kararlar(self, manager) -> None:
        manager.edit_stations(kutulari_bagla)
        state = manager.read_state()
        data = state.get("stations") or {}
        items = _item_index(state)
        for bid, box in (data.get("kutular") or {}).items():
            if box.get("durum") != "teslim" or box.get("karar"):
                continue
            oid = box["order_id"]
            order = bridge.order_by_id(state, oid)
            link = (data.get("links") or {}).get(bid)
            if order is None or not link:
                continue
            expected = normalize_color(order.get("productColor"))
            item = items.get(_cevrim(link))
            if item and item.get("completed_at"):
                observed = normalize_color(item.get("final_color"))
                choice = "onay" if observed == expected and expected != "unknown" else "hurda"
                if choice == "hurda":
                    manager.hurda_tampondan_dus(observed, anahtar=bid, adet=1)
                self._karar_yaz(bid, oid, choice, observed, expected, item_id=link.get("item_id", ""))
            elif link.get("kopuk") and not item:
                self._karar_yaz(bid, oid, "hurda", "yok", expected,
                                item_id=link.get("item_id", ""), neden="bag_koptu")

    def _karar_yaz(self, bid: str, oid: str, karar: str, okunan: str, beklenen: str,
                   *, item_id: str = "", neden: str = "", kayip_istegi: str = "") -> bool:
        def uygula(state, event):
            data = section(state)
            box = (data.get("kutular") or {}).get(bid)
            if not box or box.get("order_id") != oid or box.get("durum") != "teslim" or box.get("karar"):
                raise _KararHazir()
            if kayip_istegi:
                kutulari_bagla(state)
                link = (data.get("links") or {}).get(bid, {})
                item = _item_index(state).get(_cevrim(link), {})
                if bridge.active_order_id(state) != oid:
                    raise ValueError("ACTIVE_ORDER_MISMATCH")
                if link.get("kopuk") or item.get("completed_at"):
                    raise _KararHazir()
                box["kayip_istegi"] = kayip_istegi
            box.update(karar=karar, okunan=okunan, beklenen=beklenen, karar_nedeni=neden)
            if self._bitise_hazir(state, oid):
                # Kiosk onayı aktif emri temizleyebilir. Son kararla bitiş adayını birlikte sakla.
                data.setdefault(_BITIS_BEKLEYEN, {})[oid] = True

        result = self._ortam.kayit.kaydet({
            "kod": "konveyor_onay" if karar == "onay" else "konveyor_hurda",
            "request_id": f"kalite-{bid}", "istasyon": "konveyor", "order_id": oid, "box_id": bid,
            "item_id": item_id, "renk": okunan, "okunan": okunan, "beklenen": beklenen, "neden": neden,
        }, uygula)
        return not result["yinelenen"]

    def _istasyonlari_bitir(self, manager) -> None:
        state = manager.read_state()
        data = state.get("stations") or {}
        candidates = set(data.get(_BITIS_BEKLEYEN) or {})
        active = bridge.active_order_id(state)
        if active:
            candidates.add(active)
        for oid in sorted(candidates):
            if self._bitise_hazir(state, oid):
                self._bitisi_yaz(oid)

    def _bitisi_yaz(self, oid: str) -> None:
        def uygula(current, event):
            pending = section(current).get(_BITIS_BEKLEYEN, {})
            if bridge.active_order_id(current) != oid and oid not in pending:
                raise _KararHazir()
            if not self._bitise_hazir(current, oid):
                raise _KararHazir()
            count, _ = _sayim(_kutular(current, oid))
            row = bridge.station_row(current, oid, "konveyor")
            row.update(durum=bridge.BITTI, adet=count, bitti_at=event["ts"])
            event["adet"] = count
            pending.pop(oid, None)

        try:
            self._ortam.kayit.kaydet({
                "kod": "operasyon_tamamlandi", "request_id": f"konveyor-bitti-{oid}",
                "istasyon": "konveyor", "order_id": oid, "erp_op": "Renk Ayirma", "fazla": 0,
            }, uygula)
        except _KararHazir:
            return

    @staticmethod
    def _bitise_hazir(state: dict, oid: str) -> bool:
        order = bridge.order_by_id(state, oid)
        rows = ((state.get("stations") or {}).get("orders") or {}).get(oid, {})
        if order is None or rows.get("konveyor", {}).get("durum") == bridge.BITTI:
            return False
        boxes = _kutular(state, oid)
        decided = sum(_sayim(boxes))
        return bool(decided and _teslim_hazir(order, rows, boxes)
                    and decided == sum(box.get("durum") == "teslim" for box in boxes.values()))

    def _iptal_kapat(self, manager) -> None:
        def uygunsa_kapat(state):
            oid = bridge.active_order_id(state)
            order = bridge.order_by_id(state, oid)
            rows = ((state.get("stations") or {}).get("orders") or {}).get(oid, {})
            if order is None or not rows.get("erp_iptal"):
                self._iptal_log_anahtari = None
                return None, False
            if any(rows.get(station, {}).get("durum") == bridge.BASLADI
                   for station in ("kesim", "bantlama", "konveyor")):
                return None, False
            boxes = _kutular(state, oid)
            if any(box.get("durum") == "bantlaniyor" or (box.get("durum") == "teslim" and not box.get("karar"))
                   for box in boxes.values()):
                return None, False
            onay, _ = _sayim(boxes)
            good = build_work_order_snapshot(state, order)["goodQty"]
            if onay != good:
                key = (oid, onay, good)
                if key != self._iptal_log_anahtari:
                    _LOG.error("ERPNext iptal kapanışı bekletildi (%r). onay=%d, goodQty=%d", oid, onay, good)
                    self._iptal_log_anahtari = key
                return None, False
            self._iptal_log_anahtari = None
            try:
                self._kapat(manager, oid, "erp_iptal")
            except ValueError as exc:
                if str(exc) not in {"ACTIVE_ORDER_MISMATCH", "ACTIVE_WORK_ORDER_NOT_FOUND"}:
                    raise
            # Kapanış kapısı durumu yazar. Bu anlık kopyayı tekrar kaydetme.
            return None, False

        manager.edit_stations(uygunsa_kapat)

    def kayip(self, oid: str, request_id: str) -> dict:
        with _KALITE_KILIDI:
            manager = self._ortam.get_manager()
            state = manager.read_state()
            previous = (state.get("stations") or {}).get("kalite_kayip_istekleri", {}).get(request_id)
            if previous is not None:
                if previous["order_id"] != oid:
                    raise ValueError("REQUEST_ID_BASKA_EMIR")
                return {**previous, "duplicate": True}
            if bridge.active_order_id(state) != oid:
                raise ValueError("ACTIVE_ORDER_MISMATCH")
            self._kararlar(manager)
            state = manager.read_state()
            order = bridge.order_by_id(state, oid)
            rows = ((state.get("stations") or {}).get("orders") or {}).get(oid, {})
            boxes = _kutular(state, oid)
            if bridge.active_order_id(state) != oid or order is None:
                raise ValueError("ACTIVE_ORDER_MISMATCH")
            if not _teslim_hazir(order, rows, boxes):
                raise ValueError("KUTULAR_BITMEDI")
            expected = normalize_color(order.get("productColor"))
            lost = []
            for bid, box in boxes.items():
                if box.get("kayip_istegi") == request_id:
                    lost.append(bid)
                elif box.get("durum") == "teslim" and not box.get("karar"):
                    try:
                        if self._karar_yaz(bid, oid, "hurda", "yok", expected, neden="kayip", kayip_istegi=request_id):
                            lost.append(bid)
                    except _KararHazir:
                        self._kararlar(manager)
            self._istasyonlari_bitir(manager)
            receipt = {"order_id": oid, "kayip": lost}

            def remember(current):
                requests = section(current).setdefault("kalite_kayip_istekleri", {})
                requests[request_id] = receipt
                while len(requests) > MAX_RECEIPTS:
                    requests.pop(next(iter(requests)))
                return None, True

            manager.edit_stations(remember)
            return {**receipt, "duplicate": False}

    def eksik_kapat(self, oid: str) -> dict:
        with _KALITE_KILIDI:
            manager = self._ortam.get_manager()
            state = manager.read_state()
            active = bridge.active_order_id(state)
            if active and active != oid:
                raise ValueError("ACTIVE_ORDER_MISMATCH")
            if active:
                summary = kalite_ozeti(state)
                if summary["erp_iptal"]:
                    raise ValueError("ERP_IPTAL")
                if not summary["eksik_kapat_acik"]:
                    raise ValueError("EKSIK_KAPAMA_HAZIR_DEGIL")
            return self._kapat(manager, oid, "konveyor_hurda")

    def _kapat(self, manager, oid: str, reason: str) -> dict:
        return kapi.kapat_kisa(manager, reason, expected_order_id=oid,
                              config=AppConfig.from_env(), sink=self._ortam.get_sink())


class KutuIzleyici:
    def __init__(self, ortam: RayOrtami) -> None:
        self._kalite = Kalite(ortam)
        self._stop = Event()
        self._thread = Thread(target=self._run, name="mes-kutu-izleyici", daemon=True)

    def baslat(self) -> None:
        self._thread.start()

    def durdur(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join()

    def _run(self) -> None:
        while not self._stop.wait(1):
            try:
                self._kalite.tur()
            except (OSError, ValueError):
                _LOG.exception("Kutu izleyicisi durum dosyasını işleyemedi.")
