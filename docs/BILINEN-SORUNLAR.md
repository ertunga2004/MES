# Bilinen Sorunlar ve Sinirlar

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7). Satir numaralari bu daldaki koda goredir.

Her madde: **kanit** (dosya:satir ya da deneme), **etki**, **cozum** (planlanan ya da yok). "Kod okumasi" yazan maddeler calistirilarak denenmedi.
Kod degisikligi gerektiren cozumler `oee_state.py`, `app.py` gibi kilitli dosyalara dokunur; bunlari yalniz Atolye yapar ([../AGENTS.md](../AGENTS.md)).

## Ozet

| No | Sorun | Onem |
|---|---|---|
| S1 | Testler gercek `logs/oee_runtime_state.json`'u yeniden yaziyordu | atolye-mes-v2'de duzeltildi (2026-12-11, T0) |
| S2 | Varsayilan broker herkese acik, varsayilan komut kipi `full_live` | Yuksek |
| S3 | `demo` kipi gercek `logs/` klasorune yaziyordu | Duzeltildi (2026-12-11) |
| S4 | "Ariza Bildir" izin kontrolu olmadan `stop` yayinliyor | Orta |
| S5 | Ayni anda tek aktif is emri | Orta (urun karari) |
| S6 | Is emri satirina yazilan metrikler dosyada kalici degil | Dusuk |
| S7 | Renk uyusmazliginda otomatik hurda yok | Orta |
| S8 | Eksik uretimle is emri kapatilamiyor | Orta |
| S9 | OEE sayaci yalniz paketlemeden | Bilgi |
| S10 | Kalp atisi icerigine bakilmiyor | Dusuk |
| S11 | FastAPI `@app.on_event` eski API | Dusuk |
| S12 | Station 1 / Station 2 adlandirmasi karisik | Orta (yeni istasyonlarda) |
| S13 | Gece yarisini gecen oturum Excel'i eski gune yazar | Dusuk |
| S14 | Excel dosyasi acikken kayit kaybolabilir | Orta |
| S15 | Vardiya kapaliyken de urun is emrine sayilir | Dusuk |
| S16 | Giyotin PC araci temiz klonda acilmaz | Orta |
| S17 | Giris/yetki yok | Bilgi |
| S18 | Kokteki `_v2` sablonu sessizce oncelik alir | Dusuk |
| S19 | Ana veri gunluk dosyadan okunur, sablon degisikligi o gun yansimaz | Dusuk |
| S20 | Windows'ta test paketi aralikli kirmizi (gecici klasor silinemiyor, ayni milisaniye) | Dusuk (testlerde duzeltildi) |
| S21 | Teknisyen ekrani: ayni milisaniyede onay + cozum istegi "onaylandi" gosteriyordu | Dusuk (`atolye-mes-v2`'de duzeltildi; `main`'de de var) |
| S22 | `izle` kipinde kiosk "Ariza Bildir" hatta `stop` gonderir | Bilgi (bilerek korunur) |
| S23 | `demo` kipi FERP ornek dosyalarini gercek `logs/` altina yaziyordu | Duzeltildi (2026-12-11) |

## Ayrinti

### S1. Testler gercek durum dosyasini yeniden yaziyordu (atolye-mes-v2'de duzeltildi)
- Kanit: `faz0-rapor.md` 7.1 (Atolye, 2026-12-10): repo kopyasinda test oncesi/sonrasi `logs/oee_runtime_state.json` md5'i farkli; fark is emri kuyrugundaki `queuedAt`, `loadedAt`, `lastUpdatedAt` ve `folder` alanlari. Her kosu `logs/ferp_exports/pending/` altina bir klasor, `logs/ferp_exports/examples/ferp_xls_seeded/` altina 4 `.xls` ekliyordu. Kok neden: `mes_web/app.py:22-26` modul iceri aktarilinca varsayilan `logs/` yollariyla tekiller kurar.
- Duzeltme (2026-12-11, `atolye-mes-v2`, T0; uretim kodu degismedi): `tests/ortam_izolasyonu.py` `mes_web` iceri aktarilmadan once `MES_WEB_OEE_RUNTIME_STATE_PATH`, `MES_WEB_FERP_EXPORT_PENDING_DIR`, `MES_WEB_FERP_EXPORT_EXAMPLES_DIR`, `MES_WEB_EXCEL_WORKBOOK_PATH`'i surec basina bir gecici klasore (`mes-test-*`) yonlendirir; klasor cikista silinir. `mes_web` kullanan her `tests/test_*.py` once `import ortam_izolasyonu` satirini tasir; `tests/test_ortam_izolasyonu.py` bunu ve yollarin gecici kokte oldugunu denetler.
- Dogrulama: calisma klasorunde nobetci `logs/` ile test oncesi/sonrasi dosya listesi ve md5 ayni; `logs/` yokken test kosusu `logs/` olusturmuyor.
- Kalan: `python -m unittest tests.test_x` (noktali ad) bicimi calismaz (`ortam_izolasyonu` bulunamaz, gurultulu hata). Tek dosya icin: `python -m unittest discover -s tests -p test_x.py`. `main` dalinda sorun suruyor.

### S2. Herkese acik broker ve `full_live` varsayilani
- Kanit: `mes_web/config.py:53` (`broker.emqx.io`), `:58-60` (`full_live`, yayin ve elle komut acik); `CPP/esp32.cpp:13`. Kipsiz `MES Web.cmd` yalniz host/port ayarlar, bu varsayilanlarla acilir (`Baslaticilar/ps1/Start-MesApp.ps1:161-164`). Elle komut her metni gecirir (`mes_web/app.py:1911`, `:1936`); Mega'nin `smove N` komutunun ust siniri yok (`CPP/mega.cpp:2452-2472`).
- Etki: Brokera erisen herkes `sau/iot/mega/konveyor/cmd`'ye yazip hatti hareket ettirebilir. Gelistirici makinesi ayni konuya yazarsa gercek hatti karistirir.
- Not: `tests/test_mes_web_config.py` `test_live_defaults_are_enabled` bu varsayilanlari donduruyor; varsayilan degisirse test de bilincli olarak guncellenmeli.
- Planlanan cozum: yerel Mosquitto ve broker kimlik/ACL ayrimi (Atolye `plan-haberlesme-fiziksel.md` 6.1). Ogrenciler `demo` kipiyle calisir.

### S3. `demo` kipi gercek `logs/`'a yaziyordu (duzeltildi)

- Eski durum: `demo` kipi durum dosyasini ve gunun Excel'ini gercek `logs/` altina yaziyordu; acik vardiya bulursa kapatip kaydediyordu. `read_only` yalniz MQTT komutlarini kisitliyordu.
- Duzeltme (2026-12-11): `Baslaticilar/ps1/Start-MesKip.ps1` ve `Baslaticilar/MES Web.command` demo kipinde `MES_WEB_OEE_RUNTIME_STATE_PATH`, `MES_WEB_EXCEL_WORKBOOK_PATH` ve `MES_WEB_FERP_EXPORT_PENDING_DIR`'i `logs/demo/` altina yonlendirir. `tools/check_launchers.py` bunu denetler. Windows'ta canli denendi: yazim `logs/demo/`'ya gitti, gercek durum dosyasinin md5'i degismedi. macOS'ta denenmedi.
- Kalan: `izle` kipi gercek `logs/`'a yazar (bilincli: gercek hatti izler).

### S4. "Ariza Bildir" izin kontrolu olmadan `stop` yayinliyor
- Kanit: `mes_web/app.py:1355` dogrudan `publish_command("stop")` cagiriyor; `publish_enabled` kontrolu yok. Karsilastirma: "Sistemi Baslat" kontrol ediyor (`mes_web/app.py:1627-1628`). Ayni durum kamera `epick` komutu icin (`mes_web/mqtt_runtime.py:161-163`).
- Etki: `izle` kipinde (salt dinleme, gercek broker) kiosktan ariza bildirilirse gercek hatta `stop` gider. `demo` kipinde broker yoksa yayin basarisiz olur ve ariza hic kaydedilmez (HTTP 503, `mes_web/app.py:1356-1359`).
- Not: `tests/test_mes_web_kiosk_app.py` `test_fault_start_publishes_stop_and_opens_manual_fault` yayini donduruyor.
- Cozum: planlanmadi. Karar Atolye'nin.

### S5. Ayni anda tek aktif is emri
- Kanit: `mes_web/oee_state.py:4506-4507` (`ACTIVE_WORK_ORDER_EXISTS`); "bloklayan" durumlar `active`, `pending_approval` (`:33`).
- Etki: Coklu istasyonlu akista (kesim -> bantlama -> konveyor -> paketleme) istasyonlar ayni emri paylasir. Ayri paket emri 2026-12-24'te kalkti ([KARARLAR.md](KARARLAR.md) K26).
- Planlanan cozum: istasyonlarin ayni anda farkli emirde calismasi ([atolye-v2/goal.md](atolye-v2/goal.md) Faz 2).

### S6. Is emri metrikleri dosyada kalici degil
- Kanit: `_persist_work_order_metrics` (`mes_web/oee_state.py:2135-2147`) emre `goodQty`, `reworkQty`, `scrapQty`, `plannedDurationMs`, `runtimeMs`, `unplannedMs`, `performance`, `quality` yazar. Ama `_normalize_work_order_row` (`:1404-1461`) bu alanlari tanimaz ve her yazimda siler. Deneme (2026-12-10, dosyaya yazmadan): `ensure_runtime_state_shape` sonrasi `goodQty` ve `performance` yok. Gercek `logs/oee_runtime_state.json`'da `goodQty` hic gecmiyor.
- Etki: `build_work_order_snapshot`'in "kalici degere geri dus" yolu (`:3232-3240`) dosyadan okunan durumda hic calismaz; metrikler her seferinde urun/paket kayitlarindan yeniden hesaplanir. Planlardaki "`goodQty` `_persist_work_order_metrics` ile kalici olur" varsayimi (Atolye `ray-revizyon.md` B1.5) yanlis.
- Cozum: ERPNext'e gidecek iyi adet urun/paket kayitlarindan hesaplanmali ya da alan `_normalize_work_order_row`'a eklenmeli (kilitli dosya).

### S7. Renk uyusmazliginda otomatik hurda yok
- Kanit: Konveyorde biten her urun `GOOD` (`mes_web/oee_state.py:3458`). Rengi is emri kalemine uymayan urun yalniz emre sayilmaz (`:2673-2675`); `componentBuffer.byColor`'a yine eklenir (`:1988-1990`). Hurda yalniz elle kalite duzeltmesiyle (`:5326`) ya da paketleme kalitesinden dogar.
- Etki: Yanlis renkli kutu kayitta iyi gorunur. Paketleme onu baska renk koli icin kullanabilir (cikarim, olculmedi).
- Planlanan cozum: konveyor onay/hurda karari `mes_web/stations/` icinde yeni kart B2.8 (olay 48/49).

### S8. Eksik uretimle kapatma yok
- Kanit: `accept_active_work_order` yalniz `pending_approval` durumunda calisir (`mes_web/oee_state.py:4786-4787`). Bu duruma yalniz kalan adet 0 olunca gecilir (`:2498`).
- Etki: Bir urun hurdaya ayrilip hedef tutmazsa emir sonsuza dek `active` kalir; S5 yuzunden yeni emir de baslatilamaz. Cikis yolu bugun panelden "rollback" veya "reset".
- Cozum (`atolye-mes-v2`, B1.5 + F1.1): `close_active_work_order_short(reason, expected_order_id=)`; ogrenci kodu `erpnext.kapi.kapat_kisa` uzerinden. Yaris korumali ve idempotent. `main`'de sorun suruyor.

### S9. OEE sayaci yalniz paketlemeden
- Kanit: [OEE.md](OEE.md) bolum 2.
- Etki: Yalniz konveyor calisirsa OEE toplam 0, kalite %100, performans 0 gorunur. Renk kirilimi (`counts.byColor`) `atolye-mes-v2`'de paketleme kararindan dolar (23 Aralik 2026); paketleme yoksa renk sutunlari da 0'dir.
- Cozum: tasarim karari (K10). Belgelendi.

### S10. Kalp atisi icerigine bakilmiyor
- Kanit: `mes_web/store.py:1123-1128` yuku okumaz. ESP32 kopunca broker retained `offline` yayinlar (`CPP/esp32.cpp:247`).
- Etki: `offline` mesaji da "canli" sayilir; panel ESP32'yi en cok 10 sn (`heartbeat_timeout_sec`) fazla canli gosterir.
- Cozum: planlanmadi.

### S11. `@app.on_event` eski API
- Kanit: `mes_web/app.py:1076`, `:1081`. Testlerde kullanim disi uyarisi verir (`plan-temizlik.md` 5.1).
- Etki: Bugun calisiyor. FastAPI ileride kaldirirsa baslangic calismaz. `requirements.txt` `fastapi<1.0` ile koruyor.
- Cozum: `lifespan` gecisi sonraya birakildi ([architecture.md](architecture.md) 9). Giyotin MQTT istemcisi `include_router` ile bu yapiya baglanacak (Atolye `ray-revizyon.md` bulgu 6).

### S12. Station 1 / Station 2 adlandirmasi
- Kanit: `station1` = "Konveyor / Renk Dogrulama", `station2` = "Paketleme Istasyonu" (`mes_web/oee_state.py:99-133`). Excel'deki `station_id` sutunu baska bir sey: olay tipine gore 1-6 veya `station2` (`mes_web/excel_runtime.py:155-182`).
- Etki: Yeni akista sira kesim -> bantlama -> konveyor -> paketleme olacak; "istasyon 1" konveyor kalir. Kimlikler D8 geregi yeniden adlandirilamaz. Kod okuyan icin karisik.
- Cozum: yeni istasyonlar kendi adlariyla `mes_web/stations/` altinda (Faz 1). Eski kimlikler aynen kalir.

### S13. Gece yarisini gecen oturum
- Kanit (kod okumasi): Excel dosya yolu yalniz is parcacigi basladiginda bir kez hesaplanir (`mes_web/excel_runtime.py:1307`; tarih `mes_web/config.py:165-166`).
- Etki: Sunucu gece yarisindan sonra da acik kalirsa yeni gunun olaylari onceki gunun dosyasina yazilir.
- Cozum: planlanmadi. Gecici: her gun sunucuyu yeniden acin.

### S14. Excel acikken kayit
- Kanit (kod okumasi, denenmedi): `workbook.save` hata yakalamadan cagriliyor (`mes_web/excel_runtime.py:1396`, `:1398`). Windows'ta dosya Excel'de acikken kayit `PermissionError` verir.
- Etki: Hata arka plan is parcacigini durdurabilir; sonraki olaylar Excel'e yazilmaz (durum dosyasi etkilenmez). Cikarim.
- Gecici: canli gunun dosyasini MES acikken Excel'de acmayin; kopyasini acin.

### S15. Vardiya kapaliyken de urun islenir
- Kanit (kod okumasi): `apply_mega_log` vardiya kontrolu yapmaz (`mes_web/oee_state.py:5130-5323`); urun is emrine yazilir (`:2654-2692`). Panelden is emri baslatma vardiya istemez (`mes_web/app.py:2110-2156`); kiosk ister (`:1652-1653`).
- Etki: Vardiya disi deneme kutulari aktif is emrini ilerletir. OEE'ye girmez (vardiya kapali).
- Cozum: planlanmadi.

### S16. Giyotin PC araci temiz klonda acilmaz
- Kanit (kod okumasi): `Giyotin_kontrol/pc_app/cli.py:40` acilista `isleri_yukle()` cagirir; o `data/isler.csv`'yi acar (`Giyotin_kontrol/pc_app/core.py:6`, `:27`). Bu dosya `19d1e2b` ile silindi, repoda yok.
- Etki: `Baslaticilar/Giyotin Kontrol.cmd` temiz klonda dosya bulunamadi hatasi verir (cikarim, calistirilmadi).
- Cozum: yeni giyotin akisi `atolye-mes-v2`'de gelecek; eski arac yalniz basvuru.

### S17. Giris ve yetki yok
- Kanit: Hicbir uc kimlik dogrulamasi yapmaz (`mes_web/app.py`); kipsiz baslatici `0.0.0.0`'da dinler (`Baslaticilar/ps1/Start-MesApp.ps1:162`).
- Etki: Ayni agdaki herkes panelden komut gonderebilir, is emrini sifirlayabilir. Egitim hatti icin kabul edilmis sinir (cikarim).

### S18. Kokteki `_v2` sablonu oncelikli
- Kanit: `mes_web/config.py:102` once `MES_Konveyor_Veritabani_Sablonu_v2.xlsx`'e bakar; bu dosya git disidir (`.gitignore`).
- Etki: Birinin diskinde bu dosya varsa farkinda olmadan baska sablon kullanilir.

### S19. Ana veri gunluk dosyadan okunur
- Kanit: `mes_web/masterdata.py:341-348` once bugunku Excel'i, yoksa sablonu okur.
- Etki: Operator veya ariza nedeni listesini sablonda degistirmek, o gunun dosyasi zaten olustuysa o gun yansimaz (cikarim). Ertesi gun yeni dosya sablondan kopyalaninca yansir.

### S20. Windows'ta aralikli test hatasi
- Kanit: `v1-temiz-taban` (degismemis) uzerinde 8 kosudan 3'u kirmizi (2026-12-11, Atolye). Hatalar: `tempfile.TemporaryDirectory` cikisinda `OSError: [WinError 145]` (klasor bos degil) `test_mes_web_oee_state` icinde degisen testlerde; bir kez `test_mes_web_kiosk_app` `test_technician_ack_and_resolve_closes_fault_and_updates_history` `resolved_today_count 0 != 1` (yerel saat 01:44, UTC bir onceki gun). Ayni test tekrar kosunca yesil.
- Etki: R3 yesil kapi rastgele kirmizi gorebilir; ogrenci kendi degisikligini suclayabilir.
- Duzeltme (2026-12-11, `atolye-mes-v2`, T1; uretim kodu degismedi):
  - `WinError 145`: testlerdeki butun `tempfile.TemporaryDirectory()` cagrilari `TemporaryDirectory(ignore_cleanup_errors=True)` oldu. Silinemeyen klasor `%TEMP%` altinda kalir, test kirmizi olmaz. Klasoru kimin tuttugu (arka plan yazici ya da virus tarayicisi) arastirilmadi.
  - Kiosk testi: kok neden gun siniri degil, **ayni milisaniye**. Ack ve resolve ayni milisaniyeye duserse `acknowledged` gecmis satiri ile `resolved` satiri ayni zaman damgasini tasir; `mes_web/app.py` `_build_technician_snapshot` en son satiri `>=` ile sectigi icin gecmisteki `acknowledged` satiri kazanir ve `resolved_today_count` 0 olur (2026-12-11 01:56'da 4 denemeden 2'si kirmizi, ara cikti ile goruldu). Test artik `_SabitSaat` ile kosar: saat gun ortasinda baslar, her `now()` 1 sn ilerler.
  - Kanit: art arda 8 tam kosu, 8'i de `Ran 237 tests ... OK`.
- Uretim kodundaki esitlik hatasi ayri madde oldu: S21.

### S21. Teknisyen ekraninda ayni milisaniyede onay + cozum (atolye-mes-v2'de duzeltildi; main'de de var)
- Kanit: `mes_web/app.py` `_build_technician_snapshot` ayni istegin guncel satirini (`requestsByKey`) ve gecmis satirlarini (`history`, en yeni basta) gezer, en buyuk zaman damgali satiri `>=` ile secerdi. Onay ve cozum ayni milisaniyeye duserse `acknowledged` gecmis satiri `resolved` satiriyla esitlenir ve sonra geldigi icin kazanir. Ekran istegi "onaylandi" gosterir, `resolved_today_count` 0 olur. 2026-12-11'de kiosk testinde 4 denemeden 2'si bu yuzden kirmiziydi (S20).
- Duzeltme (2026-12-11, `atolye-mes-v2`, K-d): karsilastirma `>` oldu; esitlikte ilk gorulen (guncel satir, sonra en yeni gecmis) kazanir. Tek satir.
- Regresyon testi: `tests/test_mes_web_kiosk_app.py` `test_technician_ack_and_resolve_in_same_millisecond_shows_resolved` saati dondurur (ack ve resolve ayni zaman damgasi). Duzeltmeden once 3/3 kirmizi, sonra yesil.
- `main`: ayni kod `main`'de duruyor (`v1-temiz-taban` `app.py` ayni satir); orada duzeltilmedi.

### S22. `izle` kipinde "Ariza Bildir" hatta `stop` gonderir (bilerek korunur)
- Kanit: `mes_web/app.py` `kiosk_start_fault` (`/api/modules/{module_id}/kiosk/fault/start`) `publish_command("stop")` cagirir ve `publish_enabled` iznine bakmaz. Kiosk "Baslat" ve panel komutlari ise yayin kapaliyken `409 COMMAND_PUBLISH_DISABLED` doner.
- Etki: `izle` kipi gercek brokera bagli oldugu icin kiosktan ariza bildirmek hattaki konveyoru durdurur. Diger butun komutlar `izle`'de gitmez.
- Karar (Ertunga, 2026-12-11): davranis kalir; durdurma guvenli yondedir. Kod degismez, belgelenir. `izle` "komut gondermez" denen her yerde bu istisna gecerlidir. Hareket isteyen saha denemeleri `izle`'de degil, `fiziksel` kipte ve Atolye gozetiminde yapilir.

### S23. `demo` kipi FERP ornek dosyalarini gercek `logs/` altina yaziyordu (duzeltildi)
- Kanit: baslaticilar `MES_WEB_FERP_EXPORT_EXAMPLES_DIR`'i her kipte `logs/ferp_exports/examples/ferp_xls_seeded` yapiyordu; `demo` yalniz `pending` yolunu `logs/demo/` altina tasiyordu. Is emri onayi (`app.py` `_ferp_export_acceptance_result`) ornek dosyalari bu yola yazar.
- Duzeltme (2026-12-11): `Baslaticilar/ps1/Start-MesKip.ps1` ve `Baslaticilar/MES Web.command` demo blogunda ornek yolu da `logs/demo/ferp_exports/examples/ferp_xls_seeded` oldu. Yazilan dosyalar sablondan uretilen ornekler, uretim verisi degil; yine de demo artik gercek `logs/` agacina hic yazmaz.

### S24. Kapanirken yarim kalan Excel yazimi gunun dosyasini bozuyordu (duzeltildi)
- Kanit: 24 Aralik 13:20'de pencere kapanirken `MES_Konveyor_Veritabani_24-12-2026.xlsx` yarim yazildi; sonraki acilis dosyayi `.corrupt-20261224-141712` olarak ayirip yenisini acti. O gunun 13:20 oncesi Excel satirlari okunamiyor; durum dosyasi ve ERPNext etkilenmedi.
- Duzeltme: Excel once `.yaziliyor` uzantili yan dosyaya yazilir, sonra tek adimda yer degistirir (`excel_runtime._save_workbook`).

### S25. Emirden fazla gecen kutu hicbir stoga yazilmaz
- Kanit: 24 Aralik, `MFG-WO-2026-00010` (3 mavi): 3 kutu sirayla kirmizi, mavi, mavi okundu; dorduncu (mavi) kutu "fazla" sayildi. Operator kirmizi kutuyu saglam onayladigi icin emir 3/3 kapandi.
- Etki: Fazla kutu `itemsById` icinde `count_in_oee=False` olarak durur; emre, ara stoga, OEE'ye ve ERPNext'e girmez. Ara stok yalniz fazla kesilen banttir.
- Karar bekliyor: yanlis renkli kutunun yerine sonraki dogru kutunun gecmesi (bugun yalniz `BELIRSIZ` icin var) ve fazla kutunun stoga yazilmasi.
