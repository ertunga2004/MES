"""Konveyor kalitesi: bandin olaylarini konveyorun emrindeki kutularla esler ve kutu kararlarini yazar.

- Yalniz konveyorun aktif emri islenir; baska istasyondaki emirlerin kutularina dokunulmaz.
- Banda giren ilk oge, teslim sirasindaki ilk bos kutuya baglanir (FIFO).
- Renk dogruysa kutu kendiliginden saglam sayilir. Renk uyusmazsa kutu operator karari bekler.
- BELIRSIZ olcum siradaki kutunun yerini tutar. Operator rework der, kutu banda yeniden konur ve
  sonra gelen ilk uygun oge o yere gecer. Emirde bos kutu kalmadiysa rework kendiliginden sayilir.
- Kutulardan fazla gelen ogeler `fazla` gorunur, emre yazilmaz.
- Kararsiz ve fazla ogeler OEE'ye sayilmaz; karar verilince sayilir.
- Rework saglam sayilir (pakete girer), OEE'de REWORK olarak gorunur.
"""

from __future__ import annotations

import logging
from threading import Event, Thread
from typing import Any

from ..oee_state import _recompute_item_counts
from ..parsers import normalize_color
from ..store import parse_iso_text
from . import bridge
from .kayit import Kayit, section
from .ortam import RayOrtami

_LOG = logging.getLogger(__name__)
MEGA_KUYRUK_SINIRI = 6  # CPP/mega.cpp MAX_PENDING_ITEMS; fazlasini Mega dusurur
KARARLAR = {"saglam": "GOOD", "rework": "REWORK", "hurda": "SCRAP"}


def _cevrim(item: dict) -> tuple[str, str]:
    stamp = item.get("queued_at")
    return str(item.get("item_id") or "").strip(), stamp if isinstance(stamp, str) else ""


def _item_index(state: dict) -> dict:
    return {_cevrim(item): item for item in (state.get("itemsById") or {}).values() if isinstance(item, dict)}


def _bagsiz_ogeler(state: dict, oid: str) -> list[tuple[Any, tuple[str, str], dict]]:
    """Konveyor bu emirde basladiktan sonra banda giren ve hicbir kutuya baglanmamis ogeler."""
    baslangic = parse_iso_text(bridge.emir_satirlari(state, oid).get("konveyor", {}).get("basladi_at"))
    if baslangic is None:
        return []
    bagli = {_cevrim(link) for link in ((state.get("stations") or {}).get("links") or {}).values()}
    sonuc = []
    for kimlik, item in _item_index(state).items():
        at = parse_iso_text(kimlik[1])
        if kimlik[0] and at is not None and at >= baslangic and kimlik not in bagli:
            sonuc.append((at, kimlik, item))
    return sorted(sonuc, key=lambda row: row[:2])


def kutulari_bagla(state: dict) -> tuple[int, bool]:
    """Bir durum kilidi icinde yalniz state["stations"] alanini gunceller."""
    data = state.get("stations") or {}
    links = data.get("links") or {}
    index = _item_index(state)
    degisti = False
    for link in links.values():
        kopuk = _cevrim(link) not in index
        if kopuk != bool(link.get("kopuk")):
            link.update(kopuk=True) if kopuk else link.pop("kopuk", None)
            degisti = True

    oid = bridge.aktif(state, "konveyor")
    if not oid:
        return 0, degisti
    kutular = bridge.emrin_kutulari(state, oid)
    belirsiz = [b for b in data.get("belirsiz") or [] if b.get("order_id") == oid]
    tutulan = {b["box_id"] for b in belirsiz if b.get("box_id")}
    bos = [bid for bid, box in sorted(kutular.items(), key=lambda kv: (str(kv[1].get("teslim_at") or ""), kv[0]))
           if box.get("durum") == "teslim" and not box.get("karar") and bid not in links and bid not in tutulan]

    olaylar = [(at, 1, kimlik, item) for at, kimlik, item in _bagsiz_ogeler(state, oid)]
    for b in belirsiz:
        at = parse_iso_text(b.get("at"))
        if b.get("durum") == "yeni" and at is not None:
            olaylar.append((at, 0, ("", ""), b))
    sayi = 0
    for _at, oge_mi, kimlik, kayit in sorted(olaylar, key=lambda row: row[:3]):
        if not oge_mi:
            onceki = next((b for b in belirsiz if b.get("durum") == "rework"), None)
            if bos:
                kayit.update(durum="bekliyor", box_id=bos.pop(0))
            elif onceki is not None:  # yeniden konan kutu yine okunamadi
                onceki.update(durum="bekliyor", measure_id=kayit.get("measure_id"), at=kayit.get("at"))
                kayit["durum"] = "yinelendi"
            else:
                kayit["durum"] = "fazla"
            degisti = True
            continue
        yer = next((b for b in belirsiz if b.get("durum") == "rework"), None)
        if yer is None and not bos:
            yer = next((b for b in belirsiz if b.get("durum") == "bekliyor"), None)
        if yer is not None:
            bid = yer["box_id"]
            yer["durum"] = "yerlesti"
            kutular[bid]["rework"] = True
        elif bos:
            bid = bos.pop(0)
        else:
            break  # kalan ogeler fazla
        links[bid] = {"item_id": kimlik[0], "queued_at": kimlik[1], "measure_id": kayit.get("measure_id") or ""}
        sayi += 1
    if sayi:
        section(state)["links"] = links
    return sayi, bool(sayi or degisti)


def _kutu_ogesi(state: dict, bid: str) -> dict | None:
    link = ((state.get("stations") or {}).get("links") or {}).get(bid)
    return _item_index(state).get(_cevrim(link)) if link else None


def _uyusmazlik(state: dict, order: dict, bid: str) -> str:
    """Tamamlanmis ogenin rengi emirden farkliysa okunan renk, degilse bos."""
    item = _kutu_ogesi(state, bid)
    if not item or not item.get("completed_at"):
        return ""
    okunan = normalize_color(item.get("final_color"))
    return "" if okunan == normalize_color(order.get("productColor")) and okunan != "unknown" else okunan


def _oee_yaz(state: dict, bid: str, box: dict, beklenen: str, at: str) -> bool:
    """Kutu kararini OEE adedine yansitir. Bantta ogesi olmayan hurda icin sayim satiri acilir."""
    items = state.setdefault("itemsById", {})
    sinif = "SCRAP" if box["karar"] == "hurda" else "REWORK" if box.get("rework") else "GOOD"
    item = _kutu_ogesi(state, bid)
    if item is None:
        if sinif != "SCRAP":
            return False
        item = items.setdefault(f"kutu:{bid}", {
            "item_id": bid, "final_color": beklenen, "color": beklenen, "completed_at": at, "count_in_oee": True,
            "queue_status": "completed", "decision_source": "OPERATOR",
        })
    if not item.get("completed_at"):
        return False
    bekliyordu = item.pop("oee_karar_bekliyor", False)
    if item.get("classification") == sinif and not bekliyordu:
        return False
    if bekliyordu:
        item["count_in_oee"] = True
    item.update(classification=sinif, updated_at=at)
    _recompute_item_counts(state)
    return True


def _oee_beklet(state: dict, oid: str) -> bool:
    """Cekirdek tamamlanan her ogeyi saglam sayar; karari olmayan ve fazla ogeleri sayimdan cikar."""
    ogeler = [item for _at, _kimlik, item in _bagsiz_ogeler(state, oid)]
    ogeler += [_kutu_ogesi(state, bid) for bid, box in bridge.emrin_kutulari(state, oid).items() if not box.get("karar")]
    degisti = False
    for item in ogeler:
        if item and item.get("completed_at") and item.get("count_in_oee"):
            item.update(count_in_oee=False, oee_karar_bekliyor=True)
            degisti = True
    if degisti:
        _recompute_item_counts(state)
    return degisti


def kalite_ozeti(state: dict) -> dict:
    oid = bridge.aktif(state, "konveyor")
    order = bridge.order_by_id(state, oid) if oid else None
    data = state.get("stations") or {}
    kuyruk = len(state.get("queueOrder") or [])
    ozet: dict[str, Any] = {
        "order_id": oid, "renk": "", "hedef": 0, "erp_iptal": False, "saglam": 0, "rework": 0, "hurda": 0,
        "bekleyen": 0, "kutular": [], "fazla": 0, "bitir_acik": False,
        "kuyruk": kuyruk, "kuyruk_siniri": MEGA_KUYRUK_SINIRI, "kuyruk_dolu": kuyruk >= MEGA_KUYRUK_SINIRI,
    }
    if order is None:
        return ozet
    links = data.get("links") or {}
    belirsiz = {b["box_id"]: b for b in data.get("belirsiz") or []
                if b.get("box_id") and b.get("durum") in ("bekliyor", "rework")}
    for bid, box in bridge.emrin_kutulari(state, oid).items():
        if box.get("durum") != "teslim":
            continue
        item = _kutu_ogesi(state, bid)
        link = links.get(bid) or {}
        uyusmazlik = "" if box.get("karar") else _uyusmazlik(state, order, bid)
        if box.get("karar"):
            durum = "hurda" if box["karar"] == "hurda" else "rework" if box.get("rework") else "saglam"
        elif bid in belirsiz:
            durum = "belirsiz" if belirsiz[bid]["durum"] == "bekliyor" else "rework_bekleniyor"
        elif uyusmazlik:
            durum = "uyusmazlik"
        elif link.get("kopuk"):
            durum = "bag_koptu"
        else:
            durum = "bantta" if item else "bekliyor"
        ozet["kutular"].append({"box_id": bid, "durum": durum, "item_id": link.get("item_id") or "",
                                "okunan": normalize_color(item.get("final_color") or item.get("sensor_color")) if item else "",
                                "karar_gerekli": durum in ("belirsiz", "uyusmazlik", "bag_koptu")})
        ozet[durum if durum in ("saglam", "rework", "hurda") else "bekleyen"] += 1
    ozet.update(renk=bridge.renk(order), hedef=bridge.kutu_adedi(order), fazla=len(_bagsiz_ogeler(state, oid)),
                erp_iptal=bool(bridge.emir_satirlari(state, oid).get("erp_iptal")), bitir_acik=ozet["bekleyen"] == 0)
    return ozet


class _KararHazir(ValueError):
    """Kutuya bu arada karar verilmis; otomatik yazim atlanir."""


class Kalite:
    def __init__(self, ortam: RayOrtami) -> None:
        self._ortam = ortam

    @property
    def _kayit(self) -> Kayit:
        return self._ortam.kayit

    def tur(self) -> None:
        """Yeni ogeleri baglar, rengi dogru tamamlanan kutulari saglam sayar."""
        manager = self._ortam.get_manager()
        manager.edit_stations(self._esitle)
        state = manager.read_state()
        oid = bridge.aktif(state, "konveyor")
        order = bridge.order_by_id(state, oid) if oid else None
        if order is None:
            return
        for bid, box in bridge.emrin_kutulari(state, oid).items():
            item = _kutu_ogesi(state, bid)
            if not box.get("karar") and item and item.get("completed_at") and not _uyusmazlik(state, order, bid):
                try:
                    self._yaz(oid, bid, "rework" if box.get("rework") else "saglam", f"kalite-{bid}", otomatik=True)
                except _KararHazir:
                    continue

    def _esitle(self, state: dict) -> tuple[int, bool]:
        sayi, degisti = kutulari_bagla(state)
        oid = bridge.aktif(state, "konveyor")
        order = bridge.order_by_id(state, oid) if oid else None
        for bid, box in (bridge.emrin_kutulari(state, oid) if order else {}).items():
            if box.get("karar"):  # karar banttan once verildiyse oge tamamlaninca OEE'ye yansir
                degisti |= _oee_yaz(state, bid, box, bridge.renk(order), self._ortam.now_text())
        if order:
            degisti |= _oee_beklet(state, oid)
        return sayi, degisti

    def karar_ver(self, oid: str, bid: str, karar: str, request_id: str) -> dict[str, Any]:
        if karar not in KARARLAR:
            raise ValueError("KARAR_GECERSIZ")
        return self._yaz(oid, bid, karar, request_id)

    def _yaz(self, oid: str, bid: str, karar: str, request_id: str, *, otomatik: bool = False,
             neden: str = "") -> dict[str, Any]:
        def uygula(state: dict, olay: dict) -> None:
            if bridge.aktif(state, "konveyor") != oid:
                raise ValueError("ACTIVE_ORDER_MISMATCH")
            kutulari_bagla(state)  # karar ile eslesme ayni yazimda: araya giren olay kutuyu iki kez saydirmaz
            order = bridge.order_by_id(state, oid) or {}
            box = bridge.emrin_kutulari(state, oid).get(bid)
            if box is None or box.get("durum") != "teslim":
                raise ValueError("KUTU_BULUNAMADI")
            if (otomatik or neden) and box.get("karar"):
                raise _KararHazir()
            data = section(state)
            acik = next((b for b in data.get("belirsiz") or []
                         if b.get("box_id") == bid and b.get("durum") in ("bekliyor", "rework")), None)
            if acik is not None and karar == "rework":
                acik["durum"] = "rework"
                olay.update(kod="belirsiz_rework", measure_id=acik.get("measure_id") or "")
                return
            item = _kutu_ogesi(state, bid)
            if karar != "hurda":
                if acik is not None:
                    raise ValueError("BELIRSIZ_KUTU")  # okunamayan kutu yalniz rework ya da hurda olur
                link = (data.get("links") or {}).get(bid) or {}
                if not (item and item.get("completed_at")) and not link.get("kopuk"):
                    raise ValueError("KUTU_BANTTA")
            elif acik is not None:
                acik["durum"] = "hurda"
            beklenen = bridge.renk(order)
            okunan = normalize_color(item.get("final_color") or item.get("sensor_color")) if item else "yok"
            box.update(karar="hurda" if karar == "hurda" else "onay", rework=karar == "rework",
                       okunan=okunan, beklenen=beklenen, karar_nedeni=neden or ("" if otomatik else "operator"))
            _oee_yaz(state, bid, box, beklenen, olay["ts"])
            olay.update(kod="konveyor_hurda" if karar == "hurda" else "konveyor_onay", renk=okunan, okunan=okunan,
                        beklenen=beklenen, rework=int(karar == "rework"), neden=neden,
                        item_id=(item or {}).get("item_id") or "")

        return self._kayit.kaydet({"kod": "konveyor_onay", "request_id": request_id, "istasyon": "konveyor",
                                   "order_id": oid, "box_id": bid}, uygula)

    def kayip(self, oid: str, request_id: str) -> dict[str, Any]:
        """Karar bekleyen butun kutulari kayip hurda sayar. Ayni istek tekrarlanirsa yeni kayit acilmaz."""
        manager = self._ortam.get_manager()
        if bridge.aktif(manager.read_state(), "konveyor") != oid:
            raise ValueError("ACTIVE_ORDER_MISMATCH")
        self.tur()
        kayip = []
        for bid, box in bridge.emrin_kutulari(manager.read_state(), oid).items():
            if box.get("durum") != "teslim" or box.get("karar"):
                continue
            try:
                self._yaz(oid, bid, "hurda", f"{request_id}-{bid}", neden="kayip")
                kayip.append(bid)
            except _KararHazir:
                continue
        return {"order_id": oid, "kayip": kayip, "duplicate": not kayip}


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
