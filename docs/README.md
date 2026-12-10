# MES Dokuman Haritasi

Bu klasor projenin belgelerini tutar. Kurulum, calistirma ve test icin repo kokundeki [README.md](../README.md) dosyasina bakin.

## Su Anda Sistem Nasil Calisiyor

1. Mega; olcum, queue ve robot olaylarini text log ve status satiri olarak uretir.
2. ESP32 bu satirlari MQTT topiclerine tasir.
3. `mes_web` topicleri dinler, dashboard, kiosk ve teknisyen snapshot'larini uretir.
4. Browser dashboard REST + WebSocket ile; kiosk ve teknisyen ekranlari ayri route, bootstrap ve WebSocket akislari ile beslenir.
5. `mes_web` ayni olaylardan workbook'a kayit yazar.
6. OEE runtime `logs/oee_runtime_state.json` icinde tutulur ve backend tarafinda hesaplanir.
7. Dahili sure alanlari milisaniye birincil olacak sekilde tutulur.

## Operasyonel Notlar

- sistem acildiginda acik kalan vardiya otomatik devam ettirilmez
- `__reset_counts__` Mega'ya gitmez; backend icinde yerel sifirlama yapar
- kiosk browser tabanlidir; MQTT bilgisi bilmez
- teknisyen ekrani browser tabanlidir; MQTT bilgisi bilmez
- kioskta son 5 tamamlanan urun icin kalite duzeltme vardir
- `Ariza Bildir`, manuel fault ile birlikte teknisyen cagrisi acar
- teknisyen `Cevapla` ve `Tamamla` aksiyonlariyla cevap, giderme ve toplam sureleri sabitler
- hurda urun depoya dusmez
- `Broker Offline` goruluyorsa once launcher'in kullandigi interpreter'da `paho-mqtt` kurulu mu kontrol edilmelidir

## Dokuman Haritasi

Baslangic:

- [Kurulum (Windows ve macOS)](KURULUM.md)

Sistem:

- [Sistem Akisi](SYSTEM_FLOW.md)
- [Genel Mimari](architecture.md)
- [Veri Modeli](data-model.md)
- [Workbook Semasi](workbook-schema.md)
- [MQTT Topicleri](mqtt-topics.md)
- [Donanim](hardware.md)
- [Tablet ve Teknisyen Kiosk Durumu](tablet_plan.md)
- [Saha Test Plani](field-test-plan.md)
- [Yol Haritasi](roadmap.md)

FERP:

- [FERP Entegrasyonu](FERP_INTEGRATION.md)
- [FERP JSON Kontrati](FERP_JSON_CONTRACT.md)
- `FERP_XLS/`: FERP sablonlari. Bu klasor belge degil, calisma zamani bagimliligidir; yolu degistirilmez.

Moduller:

- [MES Web](../mes_web/README.md)
- [Baslaticilar](../Baslaticilar/README.md)
- [Raspberry](../raspberry/README.md)
- [Pick To Light](../picktolight/README.md)

Yapay zeka:

- [AI Guide](AI_GUIDE.md)
- [Proje kurallari (AGENTS.md)](../AGENTS.md)

Referans ve arsiv:

- [referans/](referans/): ileride SQL'e gecis icin hazirlanmis veri sozlugu ve tasarim belgeleri. Bugunku calisan sistemi tarif etmez; SQL karari verilmedi.
  - [workbook-data-dictionary.md](referans/workbook-data-dictionary.md)
  - [workbook-field-inventory.md](referans/workbook-field-inventory.md)
  - [workbook-needs-review-fields.md](referans/workbook-needs-review-fields.md)
  - [workbook-schema-validator-requirements.md](referans/workbook-schema-validator-requirements.md)
  - [masterdata-design.md](referans/masterdata-design.md)
  - [masterdata-field-dictionary.md](referans/masterdata-field-dictionary.md)
  - [canonical-work-order-model.md](referans/canonical-work-order-model.md)
- [arsiv/](arsiv/): tarihi gecmis notlar ([TODO-2026-04.md](arsiv/TODO-2026-04.md)).
