# `atolye-mes-v2` dali

Son guncelleme: 2026-12-24. Guncel hedef, sozlesme ve durum: [goal.md](goal.md). Asagidaki Faz 1 tablosu tarihidir.

## Amac
Bu dal temiz tabandan (`v1-temiz-taban` = `a3954c5`) acildi. Atolye (ogretmen) once konveyor sozlesmesini
testlerle dondurur, sonra yeni istasyonlarin (kesim, bantlama, giyotin) ve ERPNext kancalarinin cekirdegini kurar.
Ogrenciler (Zeynep ve Zehra) bu dalin ustune kendi adim dallarini acar.

`main` (Ertunga'nin tez/hat klasoru) bu daldan etkilenmez. Bu dal `main`'in `logs/` klasorunu kullanmaz.

## Belgeler
- [ray-plani-atolye-mes-v2.md](ray-plani-atolye-mes-v2.md): ogrenci ray plani (adimlar, "Bitti" olcutleri, is bolumu: Zehra giyotin rayi, Zeynep kutu + ERPNext rayi).
- [son-urun-atolye-v2.md](son-urun-atolye-v2.md): onayli son urun tanimi (tek dogruluk kaynagi).
- [ray-plani-akis-semasi.html](ray-plani-akis-semasi.html): sistem akisi, acilis kipleri ve faz x kisi is raylari (gorsel ozet; resmi metin ray plani).
- [giyotin-erpnext-tasarim.md](giyotin-erpnext-tasarim.md): giyotin izni, kalibrasyon ve ayri ERPNext (`atolye-erpnext`, 8081) tasarimi.

## Kurallar
- Proje kurallari: [../../AGENTS.md](../../AGENTS.md) (kilitli dosyalar, yapay zeka cercevesi, konveyor sozlesmesi).
- Ray kurallari R1-R8 (Atolye plani "Yol B", bolum 3). Kisaca:
  - R1 Tek ray, sirali vagon: bir adimin "bitti" olcutu saglanmadan sonraki baslamaz.
  - R2 Her adim bir dal + bir PR (`v2/<ad>/<adim-no>`), en cok ~300 satir; birlestirmeyi Ertunga yapar; herkes kendi git kimligiyle commit atar.
  - R3 Yesil kapi: `.venv\Scripts\python.exe -m unittest discover -s tests` -> `Ran N tests ... OK`; N hicbir adimda azalmaz.
  - R4 Kilitli dosyalar yalniz Atolye'nindir (liste AGENTS.md'de). Kontrol: `python tools/kilit_denetimi.py` -> `KILITLI_DEGISIKLIK = 0`.
  - R5 Her ogrenci adiminda yapay zekaya once AGENTS.md'deki cerceve metni verilir.
  - R6 Hat basindaki makinede `logs\oee_runtime_state.json` her fiziksel gun basinda yedeklenir.
  - R7 Sim asla gercek degil: sim olayi durum dosyasina, Excel'e, is emri sayacina, ERPNext'e girmez.
  - R8 Konveyor dili dokunulmaz (D1-D11, [../mqtt-topics.md](../mqtt-topics.md)). B1.2-B1.3 testleri bunu dondurur.

## Faz 1 adimlari (Atolye)
| Adim | Icerik | Durum |
|---|---|---|
| B1.1 | Dal, bu belge, taban test kaydi ([taban-testleri.txt](taban-testleri.txt)) | tamam (200) |
| T0 | Test izolasyonu: testler gercek `logs/`'a yazmaz ([../BILINEN-SORUNLAR.md](../BILINEN-SORUNLAR.md) S1), `tests/ortam_izolasyonu.py` | tamam (203) |
| B1.2 | Sozlesme dondurma testleri: `test_contract_topics`, `test_mqtt_ingest_routing`, `test_mega_seal` | tamam (233) |
| B1.3 | Altin tekrar oynatma: `test_golden_replay` + `tests/fixtures/` (uretim: `tools/golden_fixture_olustur.py`) | tamam (237) |
| T1 | Aralikli Windows kirmizilari (S20), teknisyen esitlik hatasi (S21) | tamam |
| B1.4 | Istasyon cekirdegi, kayit kapisi, istasyon is emri yasam dongusu (`mes_web/stations/`) | tamam (256) |
| B1.5 | ERPNext kancalari (`mes_web/erpnext/`), `MES_WEB_KIP`, eksik uretimle kapama (`erpnext/kapi.py`) | tamam (266) |
| B1.8 | Sahte cihazlar `tools/fake_mega.py`, `tools/fake_giyotin.py` | tamam (273) |
| B1.8 eki | Sahte giyotin ayar komutlari (`UST`/`ALT`/`HIZ`/`KAYDET`/`AYAR?`/`VARSAYILAN`); sahte cihazlar yalniz masa denemesi icindir, kabul fiziksel hatta | tamam (296) |
| F1.1-F1.10 | Bagimsiz inceleme duzeltmeleri (kisa kapama yaris korumasi, SIM kapisi, kilitler, bantlama adedi, ag yalitimi) | tamam (292) |
| P-hurda | Hurda prizi `oee_state.hurda_tampondan_dus(renk, anahtar=box_id)` (hurda kutu konveyor tamponu sayacindan bir kez duser; paketleme tampona bakmaz, hurda fiziksel ayrilir) + kilitli `tests/test_hurda_prizi.py` | tamam (300) |
| Ray iskeleti | `stations/routes.py` `RAYLAR` + `ortam.py` + bos `routes_giyotin/ikiz/kutu/erpnext.py`; `baslat`/`durdur` bir kez, yarim acilis ve kapanis hatalari guvenli (kilitli `tests/test_stations_raylar.py`) | tamam (305) |
| D-1 | Denetim duzeltmeleri: demo FERP ornek yolu `logs/demo/` altinda, kurulum Python 3.11, `paho-mqtt>=2.0`, giris belgeleri plana isaret ediyor | tamam |
| B1.6, B1.7 | Ogrenci ortam provasi, saha kaydi | ogrenciler |

Not: Windows'ta test paketi aralikli kirmizi gorebilir (gecici klasor silinemiyor); tabanda da var. Bkz. [../BILINEN-SORUNLAR.md](../BILINEN-SORUNLAR.md) S20.
