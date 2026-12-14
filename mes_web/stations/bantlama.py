"""Bantlama adımları, kutu kimliği ve iş emrine ayrılmış bantlar."""

from __future__ import annotations

from typing import Any

from . import bridge
from .kayit import Kayit, section
from .table import STATIONS


ADIMLAR = ("Kutuyu masaya koy", "Gerekli bandı al", "Üstünü kapla", "Etrafını kapla", "Konveyöre ver")
BANT_KUTU_BASI = next(station.per_box for station in STATIONS if station.id == "kesim")
ADIM_OLAYLARI = (
    "bantlama_kutu_basladi", "bantlama_adim", "bantlama_adim", "bantlama_adim", "bantlama_kutu_bitti",
)


def _emrin_kutulari(data: dict[str, Any], order_id: str) -> dict[str, dict[str, Any]]:
    return {box_id: kutu for box_id, kutu in (data.get("kutular") or {}).items() if kutu["order_id"] == order_id}


def _etkin_kutu(kutular: dict[str, dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    return next(((box_id, kutu) for box_id, kutu in kutular.items() if kutu["durum"] == "bantlaniyor"), None)


def _dogan_kutular(emir_satiri: dict[str, Any], kutular: dict[str, dict[str, Any]]) -> set[str]:
    # B1.4'te teslim edilen kimlikler yalnız bantlama satırında tutulabiliyordu.
    return set(kutular).union(emir_satiri.get("bantlama", {}).get("kutular", []))


def _kalan_bant(kesim: dict[str, Any], dogan: set[str]) -> int:
    if kesim["durum"] != bridge.BITTI:
        return 0
    return max(0, kesim["adet"] - kesim["fazla"] - BANT_KUTU_BASI * len(dogan))


def _yeni_kimlik(order_id: str, dogan: set[str]) -> str:
    onek = f"{order_id}-K"
    sonlar = (box_id[len(onek):] for box_id in dogan if box_id.startswith(onek))
    numaralar = (int(son) for son in sonlar if son.isdecimal())
    return f"{onek}{max(numaralar, default=0) + 1:03d}"


def progress(state: dict[str, Any]) -> dict[str, Any]:
    ozet = bridge.progress(state)
    order = ozet["order"]
    sonuc: dict[str, Any] = {"order_id": "", "renk": "", "aktif_kutu": None, "adim": 0, "siradaki_adim": None,
                             "kalan_bant": 0, "teslim_sayisi": 0, "ara_stok": 0, "adimlar": list(ADIMLAR)}
    if order is None:
        return sonuc

    oid, renk = order["order_id"], order["renk"]
    data = state.get("stations") or {}
    emir_satiri = (data.get("orders") or {}).get(oid, {})
    kutular = _emrin_kutulari(data, oid)
    etkin = _etkin_kutu(kutular)
    istasyonlar = order["istasyonlar"]
    kalan = _kalan_bant(istasyonlar["kesim"], _dogan_kutular(emir_satiri, kutular))
    bantlama = istasyonlar["bantlama"]
    sonuc.update(order_id=oid, renk=renk, kalan_bant=kalan, teslim_sayisi=bantlama["adet"],
                 ara_stok=int(ozet["ara_stok"].get(renk) or 0))
    if etkin is not None:
        box_id, kutu = etkin
        sonuc.update(aktif_kutu={"box_id": box_id, **kutu}, adim=kutu["adim"], siradaki_adim=kutu["adim"] + 1)
    elif bantlama["durum"] == bridge.BASLADI and kalan >= BANT_KUTU_BASI and not emir_satiri.get("erp_iptal"):
        sonuc["siradaki_adim"] = 1
    return sonuc


def adim_kaydi(kayit: Kayit, *, request_id: str, adim: int) -> dict[str, Any]:
    """Adımı denetler, kutuyu günceller ve teslimi aynı durum kilidinde sayar."""
    def uygula(state: dict[str, Any], olay: dict[str, Any]) -> None:
        order = bridge.progress(state)["order"]
        if order is None:
            raise ValueError("IS_EMRI_SECILMEDI")
        oid = order["order_id"]
        data = section(state)
        emir_satiri = data["orders"].get(oid, {})
        istasyonlar = order["istasyonlar"]
        kesim = istasyonlar["kesim"]
        if adim == 1 and emir_satiri.get("erp_iptal"):
            raise ValueError("ERP_IPTAL")
        if kesim["durum"] != bridge.BITTI:
            raise ValueError("KESIM_BITMEDI")
        if istasyonlar["bantlama"]["durum"] != bridge.BASLADI:
            raise ValueError("BANTLAMA_BASLAMADI")

        kutular = _emrin_kutulari(data, oid)
        etkin = _etkin_kutu(kutular)
        if adim == 1:
            if etkin is not None:
                raise ValueError("ACIK_KUTU")
            dogan = _dogan_kutular(emir_satiri, kutular)
            if _kalan_bant(kesim, dogan) < BANT_KUTU_BASI:
                raise ValueError("BANT_YOK")
            box_id = _yeni_kimlik(oid, dogan)
            data.setdefault("kutular", {})[box_id] = {
                "order_id": oid, "adim": 1, "durum": "bantlaniyor", "basladi_at": olay["ts"],
                "teslim_at": "", "karar": "",
            }
        else:
            if etkin is None or adim != etkin[1]["adim"] + 1:
                raise ValueError("ADIM_SIRASI")
            box_id, kutu = etkin
            if adim == len(ADIMLAR):
                olay.update(bridge.kutu_say(state, box_id=box_id, order_id=oid))
                kutu.update(durum="teslim", teslim_at=olay["ts"])
            kutu["adim"] = adim
        olay.update(order_id=oid, box_id=box_id, adim=adim)

    return kayit.kaydet({"kod": ADIM_OLAYLARI[adim - 1], "istasyon": "bantlama", "request_id": request_id}, uygula)
