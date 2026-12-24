"""Tek istasyon ve olay tanim tablosu (atolye-v2).

Yeni istasyon eklemek = STATIONS'a bir satir. Yeni olay = OLAYLAR'a bir satir.
Kodun geri kalani bu tablolardan okur. Dort istasyon da ayni yasam dongusunu kullanir
(`bridge.py`). "builtin" yalniz ekran ayrimidir: konveyor `/kiosk`ta, digerleri `/istasyon/<id>`de acilir.

Bu modul mes_web'in baska hicbir modulunu iceri aktarmaz (excel_runtime buradan okur).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Station:
    id: str
    name: str
    order: int
    kind: str  # "manual" = /istasyon/<id> ekrani; "builtin" = kendi ekrani olan istasyon (konveyor: /kiosk)
    erpnext_operation: str  # ERP kapisi: olay 47'nin erp_op alani, ERPNext Operation adi
    erpnext_workstation: str
    unit: str = "adet"
    per_box: int = 1  # bir kutu icin kac birim gerekir (kesim: 2 bant). Kesim minimumu = kutu x per_box
    needs: str = ""  # bu istasyon baslamadan once hangi istasyon "bitti" olmali
    legacy_id: str = ""  # builtin istasyonlarda main'deki kimlik
    kontrol: tuple[str, ...] = ()  # "Ise basla" sonrasi kontrol listesi


STATIONS: tuple[Station, ...] = (
    Station("kesim", "Kesim (Giyotin)", 1, "manual", "Kesim", "Kesim Istasyonu", "bant", 2,
            kontrol=("Servo bölgesi boş", "İki el tuşları çalışıyor")),
    Station("bantlama", "Bantlama", 2, "manual", "Bantlama", "Bantlama Masasi", "kutu", 1, needs="kesim",
            kontrol=("Bant yeterli", "Kutu yeterli")),
    Station("konveyor", "Renk ayirma konveyoru", 3, "builtin", "Renk Ayirma", "Renk Ayirma Konveyoru", "kutu",
            needs="bantlama", legacy_id="station1",
            kontrol=("Güvenlik kontrolü yapıldı", "Sensör ve hat temiz", "Hat çalışmaya hazır")),
    Station("paketleme", "Paketleme", 4, "manual", "Paketleme", "Paketleme Masasi", "kutu", needs="konveyor",
            kontrol=("Paket yeterli", "Kılavuz yeterli", "Bant yeterli")),
)


@dataclass(frozen=True)
class Olay:
    no: int  # Excel 1_Olay_Logu event_type_id; 40'tan baslar (main 2-34 kullaniyor)
    kod: str  # event_type_code
    kaynak: str
    alanlar: tuple[str, ...] = ()  # Excel notes alanina yazilan ek alanlar


# ray-revizyon.md "Olay numarasi tablosu". Numara degismez, yeniden kullanilmaz.
OLAYLAR: tuple[Olay, ...] = (
    Olay(40, "giyotin_kalkti", "giyotin UP; 1 kesim = 1 bant", ("n", "boot", "kaynak", "durum", "neden")),
    Olay(41, "bantlama_kutu_bitti", "bantlama 5. adim 'Konveyore ver'", ("box_id",)),
    Olay(42, "giyotin_buton", "giyotin BTN", ("n", "boot")),
    Olay(43, "giyotin_indi", "giyotin DOWN (bicak altta)", ("n", "boot")),
    Olay(44, "giyotin_izin_acildi", "MES", ()),
    Olay(45, "giyotin_izin_kapandi", "MES", ("neden",)),
    Olay(46, "istasyon_basladi", "tablet 'Basla'", ()),
    Olay(47, "operasyon_tamamlandi", "tablet 'Isi bitir' (ERP kapisi)", ("erp_op", "adet", "fazla")),
    Olay(48, "konveyor_onay", "B2.8", ("box_id", "item_id", "renk", "rework")),
    Olay(49, "konveyor_hurda", "B2.8", ("box_id", "item_id", "okunan", "beklenen")),
    Olay(50, "bantlama_kutu_basladi", "bantlama 1. adim; kutu kimligi dogar", ("box_id",)),
    Olay(51, "bantlama_adim", "bantlama 2-4. adim", ("box_id", "adim")),
    Olay(53, "erpnext_emir_iptal", "ERPNext'te aktif is emri iptal edildi", ("uyari",)),
    Olay(54, "paketleme_adim", "paketleme adimi", ("paket", "boyut", "adim")),
    Olay(55, "paket_tamam", "paketin son adimi", ("paket", "boyut", "kutular")),
    Olay(56, "istasyon_ise_basladi", "kiosk 'Ise basla'; vardiya kapaliysa acar", ("vardiya",)),
    Olay(57, "istasyon_kontrol_tamam", "kiosk kontrol listesi", ("adim_sayisi",)),
    Olay(58, "belirsiz_rework", "BELIRSIZ olculen kutu banda yeniden konacak", ("box_id", "measure_id")),
)

FORBIDDEN_IDS = {"station1", "station2"}
IZIN_KAPANMA_NEDENLERI = ("is_emri_bitti", "vardiya_kapandi", "baglanti_koptu", "mes_yeniden_basladi",
                           "kontrol_gerekli")


def manual_stations(stations: tuple[Station, ...] = STATIONS) -> tuple[Station, ...]:
    return tuple(s for s in stations if s.kind == "manual")


def station_by_id(station_id: str, stations: tuple[Station, ...] = STATIONS) -> Station | None:
    return next((s for s in stations if s.id == station_id), None)


def olay_by_kod(kod: str, olaylar: tuple[Olay, ...] = OLAYLAR) -> Olay | None:
    return next((o for o in olaylar if o.kod == kod), None)


def station_event_type_ids(olaylar: tuple[Olay, ...] = OLAYLAR) -> dict[str, int]:
    """excel_runtime.EVENT_TYPE_IDS'e eklenen kod -> numara eslemesi."""
    return {o.kod: o.no for o in olaylar}


def validate_table(stations: tuple[Station, ...] = STATIONS, olaylar: tuple[Olay, ...] = OLAYLAR) -> list[str]:
    errors: list[str] = []
    ids = [s.id for s in stations]
    if len(ids) != len(set(ids)):
        errors.append("ayni istasyon id iki kez")
    for s in stations:
        if s.id in FORBIDDEN_IDS:
            errors.append(f"{s.id}: station1/station2 adi kullanilamaz")
        if s.needs and station_by_id(s.needs, stations) is None:
            errors.append(f"{s.id}: bilinmeyen onceki istasyon {s.needs}")
        if s.per_box < 1:
            errors.append(f"{s.id}: per_box en az 1")
    numbers = [o.no for o in olaylar]
    if len(numbers) != len(set(numbers)):
        errors.append("ayni olay numarasi iki kez")
    codes = [o.kod for o in olaylar]
    if len(codes) != len(set(codes)):
        errors.append("ayni olay kodu iki kez")
    for o in olaylar:
        if o.no < 40:
            errors.append(f"{o.kod}: olay numarasi 40 veya ustu olmali")
    return errors
