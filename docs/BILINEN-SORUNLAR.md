# Bilinen Sorunlar ve Sinirlar

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7). Satir numaralari bu daldaki koda goredir.

Her madde: **kanit** (dosya:satir ya da deneme), **etki**, **cozum** (planlanan ya da yok). "Kod okumasi" yazan maddeler calistirilarak denenmedi.
Kod degisikligi gerektiren cozumler `oee_state.py`, `app.py` gibi kilitli dosyalara dokunur; bunlari yalniz Atolye yapar ([../AGENTS.md](../AGENTS.md)).

## Ozet

| No | Sorun | Onem |
|---|---|---|
| S1 | Testler gercek `logs/oee_runtime_state.json`'u yeniden yaziyor | Yuksek |
| S2 | Varsayilan broker herkese acik, varsayilan komut kipi `full_live` | Yuksek |
| S3 | `demo` kipi gercek `logs/` klasorune yaziyordu | Duzeltildi (2026-12-11) |
| S4 | "Ariza Bildir" izin kontrolu olmadan `stop` yayinliyor | Orta |
| S5 | Ayni anda tek aktif is emri | Orta (urun karari) |
| S6 | Is emri satirina yazilan metrikler dosyada kalici degil | Dusuk |
| S7 | Renk uyusmazliginda otomatik hurda yok | Orta |
| S8 | Eksik uretimle is emri kapatilamiyor | Orta |
| S9 | OEE sayaci yalniz paketlemeden; renk kirilimi bos | Bilgi |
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
| S20 | `izle` kipinde kiosk "Ariza Bildir" hatta `stop` gonderir | Bilgi (bilerek korunur) |
| S21 | `demo` kipi FERP ornek dosyalarini gercek `logs/` altina yaziyordu | Duzeltildi (2026-12-11) |

## Ayrinti

### S1. Testler gercek durum dosyasini yeniden yaziyor
- Kanit: `faz0-rapor.md` 7.1 (Atolye, 2026-12-10): repo kopyasinda test oncesi/sonrasi `logs/oee_runtime_state.json` md5'i farkli; fark is emri kuyrugundaki `queuedAt`, `loadedAt`, `lastUpdatedAt` ve `folder` alanlari. Her kosu `logs/ferp_exports/pending/` altina da bir klasor ekliyor. Hangi testin yazdigi bu belge icin belirlenmedi; kok neden adayi `mes_web/app.py:22-26` (modul iceri aktarilinca varsayilan `logs/` yolunu kullanan tekiller olusur).
- Etki: Gercek vardiya/is emri verisi test sirasinda degisebilir. Icerik kaybi gorulmedi ama dogrulanamadi.
- Bugun yapilacak: testten **once** `logs/oee_runtime_state.json`'u `logs/yedek/` altina kopyalayin, testten sonra geri koyun.
- Planlanan cozum: Faz 1'de testler gecici `MES_WEB_OEE_RUNTIME_STATE_PATH` kullanacak.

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
- Etki: Kutu emri (konveyor) ile paket emri ayni anda acik olamaz. Paket emri, kutu emri kabul edildikten sonra baslar. Coklu istasyonlu akista (kesim -> bantlama -> konveyor -> paketleme) istasyonlar ayni emri paylasir.
- Planlanan cozum: urun karari "kutu emri kapandiktan sonra ayri paket emri" (E, `son-urun-atolye-v2.md` 2.5). Kural degismiyor.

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
- Planlanan cozum: Atolye B1.5'te ~25 satirlik `close_active_work_order_short` (kilitli dosyaya).

### S9. OEE sayaci yalniz paketlemeden
- Kanit: [OEE.md](OEE.md) bolum 2.
- Etki: Yalniz konveyor calisirsa OEE toplam 0, kalite %100, performans 0 gorunur. Renk kirilimi (`counts.byColor`) paketleme sayiminda hep 0 (`mes_web/oee_state.py:2427-2431`); trend ve `5_OEE_Anliklari`'daki renk sutunlari bu yuzden 0.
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

### S20. `izle` kipinde "Ariza Bildir" hatta `stop` gonderir (bilerek korunur)
- Kanit: `mes_web/app.py` `kiosk_start_fault` (`/api/modules/{module_id}/kiosk/fault/start`) `publish_command("stop")` cagirir ve `publish_enabled` iznine bakmaz. Kiosk "Baslat" ve panel komutlari ise yayin kapaliyken `409 COMMAND_PUBLISH_DISABLED` doner.
- Etki: `izle` kipi gercek brokera bagli oldugu icin kiosktan ariza bildirmek hattaki konveyoru durdurur. Diger butun komutlar `izle`'de gitmez.
- Karar (Ertunga, 2026-12-11): davranis kalir; durdurma guvenli yondedir. Kod degismez, belgelenir. `izle` "komut gondermez" denen her yerde bu istisna gecerlidir. Hareket isteyen saha denemeleri `izle`'de degil, `fiziksel` kipte ve Atolye gozetiminde yapilir.

### S21. `demo` kipi FERP ornek dosyalarini gercek `logs/` altina yaziyordu (duzeltildi)
- Kanit: baslaticilar `MES_WEB_FERP_EXPORT_EXAMPLES_DIR`'i her kipte `logs/ferp_exports/examples/ferp_xls_seeded` yapiyordu; `demo` yalniz `pending` yolunu `logs/demo/` altina tasiyordu. Is emri onayi (`app.py` `_ferp_export_acceptance_result`) ornek dosyalari bu yola yazar.
- Duzeltme (2026-12-11): `Baslaticilar/ps1/Start-MesKip.ps1` ve `Baslaticilar/MES Web.command` demo blogunda ornek yolu da `logs/demo/ferp_exports/examples/ferp_xls_seeded` oldu. Yazilan dosyalar sablondan uretilen ornekler, uretim verisi degil; yine de demo artik gercek `logs/` agacina hic yazmaz.
