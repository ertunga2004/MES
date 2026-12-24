"""Istasyon is emri yasam dongusu (atolye-v2).

Dort istasyon da ayni donguyu kullanir: bekliyor -> basladi -> bitti. Her istasyonun kendi
aktif emri vardir; iki istasyon ayni anda farkli emirlerde calisabilir. Bir emir istasyonlari
`table.py` `needs` sirasiyla gezer.

    state["stations"]["aktif"][istasyon] = oid
    state["stations"]["orders"][oid] = {akis: 2, istasyon: {durum, adet, basladi_at, bitti_at}, erp_iptal...}
    state["stations"]["oturum"][istasyon] = {vardiya, operator_id, adimlar, tamam_at}
    state["stations"]["ara_stok"][renk] = fazla kesilmis bant

Cekirdekteki `workOrders.activeOrderId` yalniz KONVEYORUN emridir: konveyor baslarken
`start_work_order` cagrilir, konveyor bitince cekirdek emri kapanir. Diger istasyonlar
cekirdek emrine dokunmaz (kesim ve bantlama sirasinda emir cekirdekte `queued` kalir).

Kurallar:
- Basla: vardiya acik, istasyon bos, onceki istasyon (`needs`) `bitti` olmali.
- Minimum = kutu adedi x per_box (kesim: 2 bant); paketlemede saglam kutu sayisi.
- Fazla kesim serbest: kesim bitince ara_stok[renk] += adet - minimum.
- Konveyor her teslim edilen kutuya karar verilmeden bitmez.
- Isi bitir olay 47'yi yazar. ERPNext bildirimi bu satirlardan turetilir (`erpnext/reporter.py`).

Saf fonksiyonlar `state` uzerinde calisir; ValueError kodlari HTTP 409 olur.
Disariya acik eylemler en altta: hepsi `kayit.Kayit.kaydet` uzerinden yazar.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Callable

from .kayit import Kayit, section
from .table import STATIONS, Station, station_by_id

BEKLIYOR, BASLADI, BITTI = "bekliyor", "basladi", "bitti"
ERP_IPTAL_UYARISI = "Bu iş emri ERPNext'te iptal edildi"
AKIS = 2  # istasyon basina emir akisi; bu isareti tasimayan eski emirler listelenmez ve bildirilmez
MAX_ORDERS = 50  # stations.orders sinirsiz buyumesin: en eski bitmis emirlerin satirlari atilir


def _work_orders(state: dict[str, Any]) -> dict[str, Any]:
    value = state.get("workOrders")
    return value if isinstance(value, dict) else {}


def _bolum(state: dict[str, Any]) -> dict[str, Any]:
    value = state.get("stations")
    return value if isinstance(value, dict) else {}


def aktif(state: dict[str, Any] | None, station_id: str) -> str:
    """Istasyonun su an calistigi emir; yoksa bos."""
    emirler = _bolum(state).get("aktif") if isinstance(state, dict) else None
    return str(emirler.get(station_id) or "") if isinstance(emirler, dict) else ""


def order_by_id(state: dict[str, Any], order_id: str) -> dict[str, Any] | None:
    order = (_work_orders(state).get("ordersById") or {}).get(order_id)
    return order if isinstance(order, dict) else None


def renk(order: dict[str, Any]) -> str:
    return str(order.get("productColor") or "").strip().lower() or "unknown"


def kutu_adedi(order: dict[str, Any]) -> int:
    return max(0, int(order.get("quantity") or 0))


def minimum(order: dict[str, Any], station: Station) -> int:
    return kutu_adedi(order) * station.per_box


def emir_satirlari(state: dict[str, Any], order_id: str) -> dict[str, Any]:
    rows = (_bolum(state).get("orders") or {}).get(order_id)
    return rows if isinstance(rows, dict) else {}


def _peek_row(state: dict[str, Any], order_id: str, station_id: str) -> dict[str, Any]:
    return emir_satirlari(state, order_id).get(station_id) or {"durum": BEKLIYOR, "adet": 0}


def hedef(state: dict[str, Any], order: dict[str, Any], station: Station) -> int:
    """Istasyonun bitirmesi gereken adet. Paketleme yalniz konveyorden saglam cikan kutulari paketler."""
    if station.id == "paketleme":
        konveyor = _peek_row(state, str(order.get("orderId") or ""), "konveyor")
        if konveyor.get("durum") == BITTI:
            return int(konveyor.get("adet") or 0)
    return minimum(order, station)


def emrin_kutulari(state: dict[str, Any], order_id: str) -> dict[str, dict[str, Any]]:
    return {bid: box for bid, box in (_bolum(state).get("kutular") or {}).items() if box.get("order_id") == order_id}


def station_row(state: dict[str, Any], order_id: str, station_id: str) -> dict[str, Any]:
    data = section(state)
    orders = data["orders"]
    if order_id not in orders:
        orders[order_id] = {}
        sahada = {*data["aktif"].values(), order_id}
        for eski in [oid for oid in orders if oid not in sahada][:max(0, len(orders) - MAX_ORDERS)]:
            orders.pop(eski)
    return orders[order_id].setdefault(station_id, {"durum": BEKLIYOR, "adet": 0, "basladi_at": "", "bitti_at": ""})


def _istasyon(station_id: str, stations: tuple[Station, ...]) -> Station:
    st = station_by_id(station_id, stations)
    if st is None:
        raise ValueError("ISTASYON_YOK")
    return st


# --- Vardiya ve kontrol listesi ------------------------------------------------------------


def _vardiya(state: dict[str, Any]) -> dict[str, Any]:
    shift = state.get("shift")
    return shift if isinstance(shift, dict) else {}


def oturum(state: dict[str, Any], station: Station) -> dict[str, Any]:
    """Istasyonun bu vardiyadaki oturumu. Vardiya degisince kontrol listesi yeniden istenir."""
    shift = _vardiya(state)
    row = (_bolum(state).get("oturum") or {}).get(station.id) or {}
    gecerli = bool(shift.get("active") and row and row.get("vardiya") == shift.get("startedAt"))
    return {"basladi": gecerli, "tamam": bool(gecerli and row.get("tamam_at")), "adimlar": list(station.kontrol)}


def ise_basla(state: dict[str, Any], station_id: str, *, operator_id: str = "",
              vardiya_ac: Callable[[], dict[str, Any]] | None = None,
              stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    st = _istasyon(station_id, stations)
    sonuc: dict[str, Any] = {"istasyon": st.id}
    if not _vardiya(state).get("active"):
        if vardiya_ac is None:
            raise ValueError("VARDIYA_KAPALI")
        acilan = vardiya_ac()
        state.clear()
        state.update(acilan["state"])
        sonuc["_sistem_satiri"] = str(acilan.get("recent_log") or "")
    shift = _vardiya(state)
    if not oturum(state, st)["basladi"]:
        section(state).setdefault("oturum", {})[st.id] = {
            "vardiya": shift.get("startedAt"), "operator_id": operator_id, "tamam_at": "",
        }
    return {**sonuc, "vardiya": str(shift.get("code") or "")}


def kontrol_tamamla(state: dict[str, Any], station_id: str, onaylanan: Any, *, at: str = "",
                    stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    st = _istasyon(station_id, stations)
    if not oturum(state, st)["basladi"]:
        raise ValueError("ISE_BASLANMADI")
    if not isinstance(onaylanan, list) or not set(st.kontrol) <= {str(x) for x in onaylanan}:
        raise ValueError("KONTROL_EKSIK")
    section(state)["oturum"][st.id]["tamam_at"] = at
    return {"istasyon": st.id, "adim_sayisi": len(st.kontrol)}


# --- Is emri dongusu -----------------------------------------------------------------------


def basla(state: dict[str, Any], station_id: str, *, order_id: str = "", at: str = "",
          start_order: Callable[[str], dict[str, Any]] | None = None,
          stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Istasyonu secilen emirde baslatir. `start_order(oid)` yalniz konveyorde cagrilir."""
    st = _istasyon(station_id, stations)
    if not _vardiya(state).get("active"):
        raise ValueError("VARDIYA_KAPALI")
    simdiki = aktif(state, st.id)
    if simdiki:
        raise ValueError("ZATEN_BASLADI" if order_id in ("", simdiki) else "BASKA_IS_EMRI_AKTIF")
    if not order_id:
        raise ValueError("IS_EMRI_SECILMEDI")
    if order_by_id(state, order_id) is None:
        raise ValueError("WORK_ORDER_NOT_FOUND")
    if emir_satirlari(state, order_id).get("erp_iptal"):
        raise ValueError("ERP_IPTAL")
    if _peek_row(state, order_id, st.id).get("durum") == BITTI:
        raise ValueError("ISTASYON_BITTI")
    if st.needs and _peek_row(state, order_id, st.needs).get("durum") != BITTI:
        raise ValueError(f"{st.needs.upper()}_BITMEDI")
    if not st.needs and order_by_id(state, order_id).get("status") != "queued":
        raise ValueError("IS_EMRI_KAPALI")
    if st.id == "konveyor":
        if start_order is None:
            raise ValueError("IS_EMRI_AKTIF_DEGIL")
        yeni = start_order(order_id)  # cekirdek kurali: tek aktif emir; hatasi ValueError
        state.clear()
        state.update(yeni)
    row = station_row(state, order_id, st.id)
    row.update({"durum": BASLADI, "basladi_at": at})
    data = section(state)
    data["orders"][order_id]["akis"] = AKIS
    data["aktif"][st.id] = order_id
    return {"istasyon": st.id, "order_id": order_id}


def kesim_say(state: dict[str, Any], *, order_id: str = "", station_id: str = "kesim",
              stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Bir kesim (giyotin UP) sayar. Kesim istasyonu `basladi` olmali; ust sinir yok."""
    st = _istasyon(station_id, stations)
    oid = order_id or aktif(state, st.id)
    if not oid or oid != aktif(state, st.id):
        raise ValueError("KESIM_BASLAMADI")
    row = station_row(state, oid, st.id)
    row["adet"] = int(row.get("adet") or 0) + 1
    return {"istasyon": st.id, "order_id": oid, "adet": row["adet"]}


def kutu_say(state: dict[str, Any], *, box_id: str, order_id: str = "", station_id: str = "bantlama",
             stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Bir kutu bantlamadan cikti (olay 41). Bantlama `basladi` olmali; ayni kutu iki kez sayilmaz."""
    st = _istasyon(station_id, stations)
    if not str(box_id or "").strip():
        raise ValueError("BOX_ID_GEREKLI")
    oid = order_id or aktif(state, st.id)
    if not oid or oid != aktif(state, st.id):
        raise ValueError("BANTLAMA_BASLAMADI")
    row = station_row(state, oid, st.id)
    kutular = row.setdefault("kutular", [])
    if box_id in kutular:
        raise ValueError("KUTU_ZATEN_SAYILDI")
    kutular.append(box_id)
    row["adet"] = int(row.get("adet") or 0) + 1
    return {"istasyon": st.id, "order_id": oid, "adet": row["adet"], "box_id": box_id}


def _iptal_kesimi_tamamlandi(data: dict[str, Any], iptal_at: str | None) -> bool:
    giyotin = data.get("giyotin_durum")
    canli = giyotin.get("canli") if isinstance(giyotin, dict) else None
    if not isinstance(canli, dict) or not iptal_at:
        return False
    try:
        live_at = datetime.fromisoformat(canli["at"])
        cancelled_at = datetime.fromisoformat(iptal_at)
    except (KeyError, TypeError, ValueError):
        return False
    boot, n = canli.get("boot"), canli.get("n")
    return (
        live_at.tzinfo is not None and cancelled_at.tzinfo is not None and live_at > cancelled_at
        and canli.get("izin") == 0 and canli.get("busy") == 0
        and isinstance(boot, str) and bool(boot) and type(n) is int and n >= 0
        and (giyotin.get("sayilan_boot"), giyotin.get("sayilan_n")) == (boot, n)
    )


def karar_bekleyen(state: dict[str, Any], order_id: str) -> int:
    return sum(box.get("durum") == "teslim" and not box.get("karar") for box in emrin_kutulari(state, order_id).values())


def bitir(state: dict[str, Any], station_id: str, *, order_id: str = "", at: str = "",
          kapat_order: Callable[[str], dict[str, Any]] | None = None,
          stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Isi bitir. `kapat_order(oid)` yalniz konveyorde cekirdek emrini kapatir."""
    st = _istasyon(station_id, stations)
    oid = aktif(state, st.id)
    if not oid:
        raise ValueError("ISTASYON_BASLAMADI")
    if order_id and order_id != oid:
        raise ValueError("BASKA_IS_EMRI_AKTIF")
    order = order_by_id(state, oid)
    if order is None:
        raise ValueError("WORK_ORDER_NOT_FOUND")
    iptal = bool(emir_satirlari(state, oid).get("erp_iptal"))
    if st.id == "konveyor":
        if karar_bekleyen(state, oid):
            raise ValueError("KARAR_BEKLEYEN_KUTU")
        if kapat_order is None:
            raise ValueError("IS_EMRI_AKTIF_DEGIL")
        yeni = kapat_order(oid)
        state.clear()
        state.update(yeni)
        adet = sum(box.get("karar") == "onay" for box in emrin_kutulari(state, oid).values())
        station_row(state, oid, st.id)["adet"] = adet
        return _bitti(state, oid, st, at, adet, 0)

    adet = int(_peek_row(state, oid, st.id).get("adet") or 0)
    alt_sinir = hedef(state, order, st)
    if not iptal and adet < alt_sinir:
        raise ValueError("MINIMUM_ALTINDA")
    data = section(state)
    order_rows = data["orders"][oid]
    fazla = max(0, adet - alt_sinir)
    iade = fazla if st.unit == "bant" else 0
    if iptal and st.id == "kesim":
        if not _iptal_kesimi_tamamlandi(data, order_rows.get("erp_iptal_at")):
            raise ValueError("GIYOTIN_SONUC_BEKLENIYOR")
        fazla = iade = adet
    elif iptal and st.id == "bantlama":
        if any(box.get("durum") == "bantlaniyor" for box in emrin_kutulari(state, oid).values()):
            raise ValueError("ACIK_KUTU")
        iade = max(0, alt_sinir - adet) * _istasyon("kesim", stations).per_box
    if iade and (not iptal or not order_rows.get("erp_iptal_stok")):
        ara_stok = data["ara_stok"]
        ara_stok[renk(order)] = int(ara_stok.get(renk(order)) or 0) + iade
    if iptal:
        order_rows["erp_iptal_stok"] = True
    return _bitti(state, oid, st, at, adet, fazla)


def _bitti(state: dict[str, Any], oid: str, st: Station, at: str, adet: int, fazla: int) -> dict[str, Any]:
    station_row(state, oid, st.id).update({"durum": BITTI, "bitti_at": at})
    section(state)["aktif"].pop(st.id, None)
    if st.id == "konveyor" and adet == 0:
        # Paketlenecek saglam kutu yok: emir paketlemeye ugramadan biter, ERPNext'te kapatilir.
        station_row(state, oid, "paketleme").update({"durum": BITTI, "bitti_at": at, "atlandi": True})
    return {"istasyon": st.id, "order_id": oid, "erp_op": st.erpnext_operation, "adet": adet, "fazla": fazla}


# --- Salt okuma ----------------------------------------------------------------------------


def _yerel_gun(text: Any) -> date | None:
    try:
        an = datetime.fromisoformat(str(text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return (an.astimezone() if an.tzinfo is not None else an).date()


def emir_ozeti(state: dict[str, Any], order_id: str, stations: tuple[Station, ...] = STATIONS) -> dict[str, Any] | None:
    order = order_by_id(state, order_id) if order_id else None
    if order is None:
        return None
    iptal = bool(emir_satirlari(state, order_id).get("erp_iptal"))
    rows: dict[str, Any] = {}
    siradaki = ""
    for st in sorted(stations, key=lambda s: s.order):
        row = _peek_row(state, order_id, st.id)
        durum = row.get("durum") or BEKLIYOR
        adet = int(row.get("adet") or 0)
        alt_sinir = hedef(state, order, st)
        if st.id == "konveyor":
            if durum == BASLADI:
                adet = sum(box.get("karar") == "onay" for box in emrin_kutulari(state, order_id).values())
            yeterli = karar_bekleyen(state, order_id) == 0
        else:
            yeterli = iptal or adet >= alt_sinir
        rows[st.id] = {"durum": durum, "adet": adet, "minimum": alt_sinir, "fazla": max(0, adet - alt_sinir),
                       "unit": st.unit, "bitir_acik": durum == BASLADI and yeterli,
                       "basladi_at": row.get("basladi_at") or "", "bitti_at": row.get("bitti_at") or ""}
        if not siradaki and durum != BITTI:
            siradaki = st.id
    ozet = {"order_id": order_id, "status": str(order.get("status") or ""), "renk": renk(order),
            "kutu": kutu_adedi(order), "siradaki": siradaki, "istasyonlar": rows}
    if iptal:
        ozet.update(erp_iptal=True, uyari=ERP_IPTAL_UYARISI)
    return ozet


def gunun_emirleri(state: dict[str, Any], stations: tuple[Station, ...] = STATIONS,
                   bugun: date | None = None) -> list[dict[str, Any]]:
    """Bugunun emirleri + gecmisten acik kalanlar. Ileri tarihli ve daha once bitmis emirler gorunmez."""
    bugun = bugun or datetime.now().astimezone().date()
    sira = [str(x) for x in _work_orders(state).get("orderSequence") or []]
    sira += [oid for oid in (_work_orders(state).get("ordersById") or {}) if oid not in sira]
    sahada = {aktif(state, st.id) for st in stations} - {""}
    liste = []
    for oid in sira:
        order = order_by_id(state, oid)
        rows = emir_satirlari(state, oid)
        if order is None or (rows.get("erp_iptal") and oid not in sahada):
            continue
        if rows.get("akis") != AKIS:
            planlanan = _yerel_gun((order.get("erpnext") or {}).get("planlanan_baslangic"))
            if order.get("status") != "queued" or (planlanan is not None and planlanan > bugun):
                continue
        ozet = emir_ozeti(state, oid, stations)
        if not ozet["siradaki"] and _yerel_gun(max(row["bitti_at"] for row in ozet["istasyonlar"].values())) != bugun:
            continue
        liste.append(ozet)
    return liste


def progress(state: dict[str, Any], station_id: str = "", stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Kiosk icin salt okuma ozeti (state'i degistirmez). `order` = `station_id`nin aktif emri."""
    return {
        "order": emir_ozeti(state, aktif(state, station_id), stations) if station_id else None,
        "ara_stok": dict(_bolum(state).get("ara_stok") or {}),
        "aktif": {st.id: aktif(state, st.id) for st in stations},
        "oturum": {st.id: oturum(state, st) for st in stations},
        "emirler": gunun_emirleri(state, stations),
    }


# --- Eylemler: hepsi kayit kapisindan gecer -------------------------------------------------


def ise_basla_kaydi(kayit: Kayit, manager: Any, station_id: str, istek: dict[str, Any],
                    stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(ise_basla(state, station_id, operator_id=str(istek.get("operator_id") or ""),
                              vardiya_ac=lambda: manager.apply_control("shift_start"), stations=stations))

    return kayit.kaydet(_olay("istasyon_ise_basladi", station_id, istek), uygula)


def kontrol_kaydi(kayit: Kayit, station_id: str, istek: dict[str, Any],
                  stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(kontrol_tamamla(state, station_id, istek.get("adimlar"), at=olay["ts"], stations=stations))

    return kayit.kaydet(_olay("istasyon_kontrol_tamam", station_id, istek), uygula)


def basla_kaydi(kayit: Kayit, manager: Any, station_id: str, istek: dict[str, Any],
                stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    def start_order(oid: str) -> dict[str, Any]:
        state = manager.read_state()
        if _work_orders(state).get("activeOrderId") == oid and (order_by_id(state, oid) or {}).get("status") == "active":
            return state  # onceki deneme cekirdegi baslatip istasyon satirini yazamadan kesilmis
        return manager.start_work_order(oid, operator_code=str(istek.get("operator_id") or ""),
                                        transition_reason=str(istek.get("transition_reason") or ""),
                                        use_inventory=False)["state"]  # her emrin kutusu kendi istasyonlarindan gelir

    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(basla(state, station_id, order_id=str(istek.get("order_id") or ""), at=olay["ts"],
                          start_order=start_order, stations=stations))

    return kayit.kaydet(_olay("istasyon_basladi", station_id, istek), uygula)


def _cekirdek_emrini_kapat(manager: Any, oid: str) -> dict[str, Any]:
    """Konveyor bitti: cekirdek emri serbest kalir. Yarida kesilmis bitirme tekrarlanabilir."""
    state = manager.read_state()
    order = order_by_id(state, oid) or {}
    if order.get("status") == "completed":
        return state
    if order.get("status") == "pending_approval":
        return manager.accept_active_work_order()["state"]
    if order.get("status") == "queued":  # panelden geri alinmis emir istasyonu kilitlemesin
        manager.start_work_order(oid, transition_reason="konveyor_bitti", use_inventory=False)
    return manager.close_active_work_order_short("konveyor_bitti", expected_order_id=oid)["state"]


def bitir_kaydi(kayit: Kayit, manager: Any, station_id: str, istek: dict[str, Any],
                stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(bitir(state, station_id, order_id=str(istek.get("order_id") or ""), at=olay["ts"],
                          kapat_order=lambda oid: _cekirdek_emrini_kapat(manager, oid), stations=stations))

    return kayit.kaydet(_olay("operasyon_tamamlandi", station_id, istek), uygula)


def kesim_kaydi(kayit: Kayit, *, request_id: str, n: int | None = None, boot: str = "", kaynak: str = "",
                beklenen_emir: str | None = None, stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Giyotin UP = 1 kesim (olay 40). `stations/giyotin.py` bunu cagirir.

    Fiziksel olay kaybolmaz: kesim istasyonu `basladi` degilse olay yine kaydedilir (durum ve Excel),
    ama sayilmaz: `durum=izinsiz`, `sayildi=False`, `neden=<hata kodu>`. Sayilan kesimde `durum=sayildi`.
    """
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        simdiki = aktif(state, "kesim")
        emir = simdiki if beklenen_emir is None else beklenen_emir
        try:
            if emir != simdiki:
                raise ValueError("IS_EMRI_DEGISTI")
            olay.update(kesim_say(state, order_id=emir, stations=stations), durum="sayildi", sayildi=True)
        except ValueError as exc:
            olay.update(istasyon="kesim", order_id=emir, durum="izinsiz", sayildi=False, neden=str(exc))

    istek = {"request_id": request_id, "n": n, "boot": boot, "kaynak": kaynak}
    return kayit.kaydet(_olay("giyotin_kalkti", "kesim", istek), uygula)


def kutu_bitti_kaydi(kayit: Kayit, *, request_id: str, box_id: str, order_id: str = "",
                     stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Bantlama 5. adim "Konveyore ver" (olay 41): bantlama adedini 1 artirir."""
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(kutu_say(state, box_id=box_id, order_id=order_id, stations=stations))

    return kayit.kaydet(_olay("bantlama_kutu_bitti", "bantlama", {"request_id": request_id}), uygula)


def _olay(kod: str, station_id: str, istek: dict[str, Any]) -> dict[str, Any]:
    olay = {"kod": kod, "istasyon": station_id, "request_id": str(istek.get("request_id") or "")}
    for alan in ("device_id", "operator_id", "n", "boot", "kaynak"):
        if istek.get(alan) not in (None, ""):
            olay[alan] = istek[alan]
    return olay
