# `atolye-mes-v2` dali

Son guncelleme: 2026-12-11 (Faz 1, B1.1).

## Amac
Bu dal temiz tabandan (`v1-temiz-taban` = `a3954c5`) acildi. Atolye (ogretmen) once konveyor sozlesmesini
testlerle dondurur, sonra yeni istasyonlarin (kesim, bantlama, giyotin) ve ERPNext kancalarinin cekirdegini kurar.
Ogrenciler (Zeynep ve Zehra) bu dalin ustune kendi adim dallarini acar.

`main` (Ertunga'nin tez/hat klasoru) bu daldan etkilenmez. Bu dal `main`'in `logs/` klasorunu kullanmaz.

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
| B1.4-B1.8 | Istasyon cekirdegi, ERPNext kancalari, ogrenci provasi, saha kaydi, sahte cihazlar | sonraki yari |

Not: Windows'ta test paketi aralikli kirmizi gorebilir (gecici klasor silinemiyor); tabanda da var. Bkz. [../BILINEN-SORUNLAR.md](../BILINEN-SORUNLAR.md) S20.
