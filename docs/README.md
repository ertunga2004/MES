# MES Belge Haritasi

Bu klasor projenin belgelerini tutar. Kurulum, calistirma ve test icin once repo kokundeki [README.md](../README.md) dosyasina bakin.
Son guncelleme: 2026-12-10 (`faz0-temizlik` dali, B0.7).

## Hangi soru icin hangi belge

| Soru | Belge |
|---|---|
| Bilgisayarima nasil kurarim? | [KURULUM.md](KURULUM.md) |
| MES'i nasil acarim, hangi kip ne yapar? | [../Baslaticilar/README.md](../Baslaticilar/README.md) |
| Sistem buyuk resimde nasil calisiyor? Bir urun hattan gecince ne olur? | [architecture.md](architecture.md) |
| Hangi dosya ne yapar, hangi fonksiyon nerede? | [MODUL-HARITASI.md](MODUL-HARITASI.md) |
| Ekranda hangi dugme hangi uca gider, ne kaydedilir? | [SYSTEM_FLOW.md](SYSTEM_FLOW.md) |
| Durum dosyasinda ve Excel'de hangi alanlar var? Yeni alan nasil eklenir? | [data-model.md](data-model.md), [workbook-schema.md](workbook-schema.md) |
| MQTT konulari, Mega komutlari, dokunulmaz sozlesme | [mqtt-topics.md](mqtt-topics.md) |
| OEE nasil hesaplaniyor? Hangi sure nereye sayiliyor? | [OEE.md](OEE.md) |
| Bu sistem neden boyle? Hangi karar ne zaman, neden verildi? | [KARARLAR.md](KARARLAR.md) |
| Bilinen hatalar ve sinirlar neler? | [BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) |
| Donanim parcalari | [hardware.md](hardware.md) |
| Fiziksel hatta saha testi nasil yapilir? | [field-test-plan.md](field-test-plan.md) |
| FERP dosya aktarimi | [FERP_INTEGRATION.md](FERP_INTEGRATION.md), [FERP_JSON_CONTRACT.md](FERP_JSON_CONTRACT.md) |
| Atolye v2 plani, sira bende hangi adim? | [atolye-v2/README.md](atolye-v2/README.md), [atolye-v2/ray-plani-atolye-mes-v2.md](atolye-v2/ray-plani-atolye-mes-v2.md), [atolye-v2/son-urun-atolye-v2.md](atolye-v2/son-urun-atolye-v2.md) |
| Yapay zeka asistanina ne soylemeliyim? | [../AGENTS.md](../AGENTS.md), [AI_GUIDE.md](AI_GUIDE.md) |
| MES Web uygulamasinin ayarlari (ortam degiskenleri) | [../mes_web/README.md](../mes_web/README.md) |
| Raspberry kamera (kullanilmiyor) | [../raspberry/README.md](../raspberry/README.md) |

Ogrenci icin okuma sirasi: `../AGENTS.md` -> `atolye-v2/README.md` -> `atolye-v2/ray-plani-atolye-mes-v2.md` -> `KURULUM.md` -> `architecture.md`.
Yeni gelen biri icin okuma sirasi: `KURULUM.md` -> `architecture.md` -> `MODUL-HARITASI.md` -> `BILINEN-SORUNLAR.md` -> `KARARLAR.md`.

## Tarihi belgeler

Asagidaki belgeler basinda "Durum: tarihi belge" notu tasir. Bugunku sistemi tam anlatmazlar; guncel bilgi icin yukaridaki tabloya bakin.

- [roadmap.md](roadmap.md): Nisan-Mayis 2026 yol haritasi.
- [tablet_plan.md](tablet_plan.md): kiosk ve teknisyen ekraninin ilk durum notu.
- [FERP_INTEGRATION.md](FERP_INTEGRATION.md), [FERP_JSON_CONTRACT.md](FERP_JSON_CONTRACT.md): FERP dosya aktarimi. Kod hala calisir; ama hedef ERP artik ERPNext ([KARARLAR.md](KARARLAR.md) K17).

## Referans ve arsiv

- [referans/](referans/): ileride SQL'e gecis icin hazirlanmis veri sozlugu ve tasarim belgeleri. Bugunku calisan sistemi tarif etmez. Excel gecici veritabanidir; ileride SQLite dusunuluyor ([KARARLAR.md](KARARLAR.md) K11).
  - [workbook-data-dictionary.md](referans/workbook-data-dictionary.md)
  - [workbook-field-inventory.md](referans/workbook-field-inventory.md)
  - [workbook-needs-review-fields.md](referans/workbook-needs-review-fields.md)
  - [workbook-schema-validator-requirements.md](referans/workbook-schema-validator-requirements.md)
  - [masterdata-design.md](referans/masterdata-design.md)
  - [masterdata-field-dictionary.md](referans/masterdata-field-dictionary.md)
  - [canonical-work-order-model.md](referans/canonical-work-order-model.md)
- [arsiv/](arsiv/): tarihi notlar ([TODO-2026-04.md](arsiv/TODO-2026-04.md)). Arsivdeki `picktolight` maddeleri artik gecersizdir; modul 2026-12-10'da kaldirildi ([KARARLAR.md](KARARLAR.md) K14).

## Calisma zamani klasoru (belge degil)

`FERP_XLS/`: FERP sablonlari. Kod bu klasoru okur (`mes_web/config.py:158`, `mes_web/ferp_labels.py:17`); yolu degistirmeyin.

## Bu belgeleri yazarken uyulan kural

Her iddia kodda dogrulanir ve `dosya:satir` ile verilir. Satir numaralari `faz0-temizlik` dalindaki koda goredir; kod degisince kayabilir. Kanit ile yorum ayrilir: yorum ya da cikarim olan cumleler "cikarim" diye isaretlenir.
