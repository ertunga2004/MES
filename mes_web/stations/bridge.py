"""Istasyon is emri yasam dongusu (atolye-v2, ray-revizyon B1.4).

Durum yalniz state["stations"] altinda tutulur; main'in diger anahtarlarina
dokunulmaz. Tek istisna: kesimde "Basla", main is emri aktif degilse
`OeeRuntimeStateManager.start_work_order` cagirir (ayni anda tek aktif emir kurali
main'de korunur).

    state["stations"]["orders"][oid][istasyon] =
        {durum: bekliyor|basladi|bitti, adet, basladi_at, bitti_at}
    state["stations"]["ara_stok"][renk] = fazla kesilmis bant

Kurallar (son-urun-atolye-v2.md 2, 4):
- Basla: vardiya acik olmali. `needs` olan istasyon (bantlama) onceki istasyon
  `bitti` olmadan baslamaz.
- Minimum = kutu adedi x per_box (kesim: 2 bant). "Isi bitir" adet >= minimum ise.
  Ara stok minimumdan dusulmez.
- Fazla kesim serbest: kesim bitince ara_stok[renk] += adet - minimum.
- Isi bitir olay 47'yi (ERP kapisi) yazar.
- Bantlama adedi olay 41 `bantlama_kutu_bitti` ile artar (`kutu_bitti_kaydi`, kutu basina bir kez).
  Kutu kimligini uretmek ve 1-5. adim akisi B2.7'nin (`stations/bantlama.py`) isidir.

Saf fonksiyonlar `state` uzerinde calisir; ValueError kodlari HTTP 409 olur.
Disariya acik eylemler en altta: hepsi `kayit.Kayit.kaydet` uzerinden yazar.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from ..oee_state import _is_package_work_order
from .kayit import Kayit, section
from .table import STATIONS, Station, manual_stations, station_by_id

BEKLIYOR, BASLADI, BITTI = "bekliyor", "basladi", "bitti"
ERP_IPTAL_UYARISI = "Bu iş emri ERPNext'te iptal edildi"


def _work_orders(state: dict[str, Any]) -> dict[str, Any]:
    value = state.get("workOrders")
    return value if isinstance(value, dict) else {}


def active_order_id(state: dict[str, Any]) -> str:
    return str(_work_orders(state).get("activeOrderId") or "")


def order_by_id(state: dict[str, Any], order_id: str) -> dict[str, Any] | None:
    order = (_work_orders(state).get("ordersById") or {}).get(order_id)
    return order if isinstance(order, dict) else None


def renk(order: dict[str, Any]) -> str:
    return str(order.get("productColor") or "").strip().lower() or "unknown"


def minimum(order: dict[str, Any], station: Station) -> int:
    return max(0, int(order.get("quantity") or 0)) * station.per_box


MAX_ORDERS = 50  # stations.orders sinirsiz buyumesin: en eski emirlerin istasyon satirlari atilir


def station_row(state: dict[str, Any], order_id: str, station_id: str) -> dict[str, Any]:
    orders = section(state)["orders"]
    if order_id not in orders:
        orders[order_id] = {}
        while len(orders) > MAX_ORDERS:
            orders.pop(next(iter(orders)))
    rows = orders[order_id]
    return rows.setdefault(station_id, {"durum": BEKLIYOR, "adet": 0, "basladi_at": "", "bitti_at": ""})


def _manual(station_id: str, stations: tuple[Station, ...]) -> Station:
    st = station_by_id(station_id, stations)
    if st is None or st.kind != "manual":
        raise ValueError("ISTASYON_YOK")
    return st


def _peek_row(state: dict[str, Any], order_id: str, station_id: str) -> dict[str, Any]:
    stations = state.get("stations") if isinstance(state.get("stations"), dict) else {}
    return ((stations.get("orders") or {}).get(order_id) or {}).get(station_id) or {"durum": BEKLIYOR, "adet": 0}


def basla(state: dict[str, Any], station_id: str, *, order_id: str = "", at: str = "",
          start_order: Callable[[str], dict[str, Any]] | None = None,
          stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Istasyonu baslatir. `start_order(oid)` main is emrini baslatip yeni state'i dondurur."""
    st = _manual(station_id, stations)
    shift = state.get("shift") if isinstance(state.get("shift"), dict) else {}
    if not shift.get("active"):
        raise ValueError("VARDIYA_KAPALI")
    active = active_order_id(state)
    if active and order_id and order_id != active:
        raise ValueError("BASKA_IS_EMRI_AKTIF")
    oid = order_id or active
    if not oid:
        raise ValueError("IS_EMRI_SECILMEDI")
    order = order_by_id(state, oid)
    if order is None:
        raise ValueError("WORK_ORDER_NOT_FOUND")
    if _is_package_work_order(order):
        raise ValueError("PAKET_EMRI_ISTASYONDA_BASLATILAMAZ")
    order_rows = ((state.get("stations") or {}).get("orders") or {}).get(oid, {})
    if order_rows.get("erp_iptal"):
        raise ValueError("ERP_IPTAL")
    durum = _peek_row(state, oid, st.id).get("durum")
    if durum == BASLADI:
        raise ValueError("ZATEN_BASLADI")
    if durum == BITTI:
        raise ValueError("ISTASYON_BITTI")
    if st.needs:
        if _peek_row(state, oid, st.needs).get("durum") != BITTI:
            raise ValueError(f"{st.needs.upper()}_BITMEDI")
        if oid != active:
            raise ValueError("IS_EMRI_AKTIF_DEGIL")
    elif not active:
        if start_order is None:
            raise ValueError("IS_EMRI_AKTIF_DEGIL")
        yeni = start_order(oid)  # main kurali: tek aktif emir; hatasi ValueError
        state.clear()
        state.update(yeni)
    row = station_row(state, oid, st.id)
    row.update({"durum": BASLADI, "basladi_at": at})
    return {"istasyon": st.id, "order_id": oid}


def kesim_say(state: dict[str, Any], *, order_id: str = "", station_id: str = "kesim",
              stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Bir kesim (giyotin UP) sayar. Kesim istasyonu `basladi` olmali; ust sinir yok."""
    st = _manual(station_id, stations)
    oid = order_id or active_order_id(state)
    if not oid or _peek_row(state, oid, st.id).get("durum") != BASLADI:
        raise ValueError("KESIM_BASLAMADI")
    row = station_row(state, oid, st.id)
    row["adet"] = int(row.get("adet") or 0) + 1
    return {"istasyon": st.id, "order_id": oid, "adet": row["adet"]}


def kutu_say(state: dict[str, Any], *, box_id: str, order_id: str = "", station_id: str = "bantlama",
             stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Bir kutu bantlamadan cikti (olay 41). Bantlama `basladi` olmali; ayni kutu iki kez sayilmaz."""
    st = _manual(station_id, stations)
    if not str(box_id or "").strip():
        raise ValueError("BOX_ID_GEREKLI")
    oid = order_id or active_order_id(state)
    if not oid or _peek_row(state, oid, st.id).get("durum") != BASLADI:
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


def bitir(state: dict[str, Any], station_id: str, *, order_id: str = "", at: str = "",
          stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Isi bitir: adet >= minimum olmali. Olay 47 (ERP kapisi) alanlarini dondurur."""
    st = _manual(station_id, stations)
    oid = order_id or active_order_id(state)
    order = order_by_id(state, oid) if oid else None
    if order is None:
        raise ValueError("IS_EMRI_SECILMEDI")
    if _peek_row(state, oid, st.id).get("durum") != BASLADI:
        raise ValueError("ISTASYON_BASLAMADI")
    row = station_row(state, oid, st.id)
    adet = int(row.get("adet") or 0)
    alt_sinir = minimum(order, st)
    data = section(state)
    order_rows = data["orders"][oid]
    iptal = bool(order_rows.get("erp_iptal"))
    if not iptal and adet < alt_sinir:
        raise ValueError("MINIMUM_ALTINDA")
    fazla = adet - alt_sinir
    iade = max(0, fazla) if st.unit == "bant" else 0
    if iptal and st.id == "kesim":
        if not _iptal_kesimi_tamamlandi(data, order_rows.get("erp_iptal_at")):
            raise ValueError("GIYOTIN_SONUC_BEKLENIYOR")
        fazla = iade = adet
    elif iptal and st.id == "bantlama":
        if any(box.get("order_id") == oid and box.get("durum") == "bantlaniyor"
               for box in (data.get("kutular") or {}).values()):
            raise ValueError("ACIK_KUTU")
        kesim = _manual("kesim", stations)
        iade = max(0, alt_sinir - adet) * kesim.per_box
        fazla = max(0, fazla)
    if iade and (not iptal or not order_rows.get("erp_iptal_stok")):
        ara_stok = data["ara_stok"]
        ara_stok[renk(order)] = int(ara_stok.get(renk(order)) or 0) + iade
    if iptal:
        order_rows["erp_iptal_stok"] = True
    row.update({"durum": BITTI, "bitti_at": at})
    return {"istasyon": st.id, "order_id": oid, "erp_op": st.erpnext_operation, "adet": adet, "fazla": fazla}


def progress(state: dict[str, Any], order_id: str = "", stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Tablet icin salt okuma ozeti (state'i degistirmez)."""
    raw = state.get("stations") if isinstance(state.get("stations"), dict) else {}
    oid = order_id or active_order_id(state)
    order = order_by_id(state, oid) if oid else None
    sira = [str(x) for x in _work_orders(state).get("orderSequence") or []]
    sirada = []
    kesim_sirasi = []
    for queued_id in sira:
        queued = order_by_id(state, queued_id)
        if queued is None or queued.get("status") != "queued":
            continue
        sirada.append(queued_id)
        if len(kesim_sirasi) < 10 and not _is_package_work_order(queued):
            kesim_sirasi.append({
                "order_id": queued_id, "renk": renk(queued), "kutu": max(0, int(queued.get("quantity") or 0)),
            })
    out: dict[str, Any] = {
        "order": None, "ara_stok": dict(raw.get("ara_stok") or {}),
        "sirada": sirada[:10], "kesim_sirasi": kesim_sirasi,
    }
    if order is None:
        return out
    iptal = bool(((raw.get("orders") or {}).get(oid) or {}).get("erp_iptal"))
    rows = {}
    for st in manual_stations(stations):
        row = _peek_row(state, oid, st.id)
        adet = int(row.get("adet") or 0)
        alt_sinir = minimum(order, st)
        rows[st.id] = {
            "durum": row.get("durum") or BEKLIYOR, "adet": adet, "minimum": alt_sinir,
            "fazla": max(0, adet - alt_sinir), "unit": st.unit,
            "bitir_acik": row.get("durum") == BASLADI and (iptal or adet >= alt_sinir),
        }
    out["order"] = {"order_id": oid, "status": str(order.get("status") or ""), "renk": renk(order),
                    "kutu": max(0, int(order.get("quantity") or 0)), "istasyonlar": rows,
                    "paket_emri": _is_package_work_order(order)}
    if iptal:
        out["order"].update(erp_iptal=True, uyari=ERP_IPTAL_UYARISI)
    return out


# --- Eylemler: hepsi kayit kapisindan gecer -------------------------------------------------


def basla_kaydi(kayit: Kayit, manager: Any, station_id: str, istek: dict[str, Any],
                stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    def start_order(oid: str) -> dict[str, Any]:
        return manager.start_work_order(oid, operator_code=str(istek.get("operator_id") or ""),
                                        transition_reason=str(istek.get("transition_reason") or ""))["state"]

    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(basla(state, station_id, order_id=str(istek.get("order_id") or ""), at=olay["ts"],
                          start_order=start_order, stations=stations))

    return kayit.kaydet(_olay("istasyon_basladi", station_id, istek), uygula)


def bitir_kaydi(kayit: Kayit, station_id: str, istek: dict[str, Any],
                stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(bitir(state, station_id, order_id=str(istek.get("order_id") or ""), at=olay["ts"],
                          stations=stations))

    return kayit.kaydet(_olay("operasyon_tamamlandi", station_id, istek), uygula)


def kesim_kaydi(kayit: Kayit, *, request_id: str, n: int | None = None, boot: str = "", kaynak: str = "",
                beklenen_emir: str | None = None, stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Giyotin UP = 1 kesim (olay 40). B5.4 `stations/giyotin.py` bunu cagirir.

    Fiziksel olay kaybolmaz: kesim istasyonu `basladi` degilse olay yine kaydedilir (durum ve Excel),
    ama sayilmaz: `durum=izinsiz`, `sayildi=False`, `neden=<hata kodu>`. Sayilan kesimde `durum=sayildi`.
    """
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        aktif = active_order_id(state)
        emir = aktif if beklenen_emir is None else beklenen_emir
        try:
            if emir != aktif:
                raise ValueError("IS_EMRI_DEGISTI")
            olay.update(kesim_say(state, order_id=emir, stations=stations), durum="sayildi", sayildi=True)
        except ValueError as exc:
            olay.update(istasyon="kesim", order_id=emir, durum="izinsiz", sayildi=False, neden=str(exc))

    istek = {"request_id": request_id, "n": n, "boot": boot, "kaynak": kaynak}
    return kayit.kaydet(_olay("giyotin_kalkti", "kesim", istek), uygula)


def kutu_bitti_kaydi(kayit: Kayit, *, request_id: str, box_id: str, order_id: str = "",
                     stations: tuple[Station, ...] = STATIONS) -> dict[str, Any]:
    """Bantlama 5. adim "Konveyore ver" (olay 41): bantlama adedini 1 artirir. B2.7 bunu cagirir."""
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        olay.update(kutu_say(state, box_id=box_id, order_id=order_id, stations=stations))

    return kayit.kaydet(_olay("bantlama_kutu_bitti", "bantlama", {"request_id": request_id}), uygula)


def _olay(kod: str, station_id: str, istek: dict[str, Any]) -> dict[str, Any]:
    olay = {"kod": kod, "istasyon": station_id, "request_id": str(istek.get("request_id") or "")}
    for alan in ("device_id", "operator_id", "n", "boot", "kaynak"):
        if istek.get(alan) not in (None, ""):
            olay[alan] = istek[alan]
    return olay
