"""Paketleme: saglam kutulari once 2'lik, kalani 1'lik paketlere boler; adimlar tek tek onaylanir.

Adim listesi ERPNext `Paketleme` operasyonunun aciklamasindan gelir (satir satir); bossa varsayilan
kullanilir. "Kutuyu koy" adimi paketteki kutu sayisi kadar tekrarlanir.
"""

from __future__ import annotations

from typing import Any

from . import bridge
from .kayit import Kayit, section

VARSAYILAN_ADIMLAR = ("Paketi getir", "Kutuyu koy", "Kılavuz koy", "Kapağı kapat", "Bantla")
_KUTU_ADIMI = "kutuyu koy"


def paket_bol(adet: int) -> list[int]:
    return [2] * (adet // 2) + [1] * (adet % 2)


def adimlar(order: dict[str, Any], boyut: int) -> list[str]:
    kaynak = (order.get("erpnext") or {}).get("paketleme_adimlari")
    sablon = [str(x).strip() for x in kaynak if str(x).strip()] if isinstance(kaynak, list) else []
    sonuc: list[str] = []
    for adim in sablon or VARSAYILAN_ADIMLAR:
        if adim.lower() == _KUTU_ADIMI and boyut > 1:
            sonuc += [f"{i}. kutuyu koy" for i in range(1, boyut + 1)]
        else:
            sonuc.append(adim)
    return sonuc


def _paketler(state: dict[str, Any], oid: str) -> list[dict[str, Any]]:
    kayitli = ((state.get("stations") or {}).get("paketler") or {}).get(oid)
    if kayitli:
        return kayitli
    order = bridge.order_by_id(state, oid) or {}
    saglam = [bid for bid, box in bridge.emrin_kutulari(state, oid).items() if box.get("karar") == "onay"]
    paketler = []
    for no, boyut in enumerate(paket_bol(len(saglam)), 1):
        kutular, saglam = saglam[:boyut], saglam[boyut:]
        paketler.append({"no": no, "boyut": boyut, "adim": 0, "adimlar": adimlar(order, boyut),
                         "kutular": kutular, "durum": bridge.BEKLIYOR})
    return paketler


def progress(state: dict[str, Any]) -> dict[str, Any]:
    oid = bridge.aktif(state, "paketleme")
    paketler = _paketler(state, oid) if oid else []
    simdiki = next((p for p in paketler if p["durum"] != bridge.BITTI), None)
    order = bridge.order_by_id(state, oid) if oid else None
    return {"order_id": oid, "renk": bridge.renk(order) if order else "", "paketler": paketler,
            "paket": simdiki, "siradaki_adim": simdiki["adim"] + 1 if simdiki else None}


def adim_kaydi(kayit: Kayit, *, request_id: str, paket: int, adim: int) -> dict[str, Any]:
    """Siradaki paketin siradaki adimini onaylar; son adimda paketin kutulari sayilir."""
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        oid = bridge.aktif(state, "paketleme")
        if not oid:
            raise ValueError("PAKETLEME_BASLAMADI")
        paketler = _paketler(state, oid)
        simdiki = next((p for p in paketler if p["durum"] != bridge.BITTI), None)
        if simdiki is None:
            raise ValueError("PAKETLER_BITTI")
        if (paket, adim) != (simdiki["no"], simdiki["adim"] + 1):
            raise ValueError("ADIM_SIRASI")
        simdiki.update(adim=adim, durum=bridge.BASLADI)
        olay.update(order_id=oid, paket=paket, boyut=simdiki["boyut"], adim=adim)
        if adim == len(simdiki["adimlar"]):
            simdiki["durum"] = bridge.BITTI
            row = bridge.station_row(state, oid, "paketleme")
            row["adet"] = int(row.get("adet") or 0) + simdiki["boyut"]
            olay.update(kod="paket_tamam", adet=row["adet"], kutular=",".join(simdiki["kutular"]))
        kayitli = section(state).setdefault("paketler", {})
        kayitli[oid] = paketler
        while len(kayitli) > bridge.MAX_ORDERS:
            kayitli.pop(next(iter(kayitli)))

    return kayit.kaydet({"kod": "paketleme_adim", "istasyon": "paketleme", "request_id": request_id}, uygula)
