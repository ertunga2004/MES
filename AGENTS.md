# MES - proje kurallari (yapay zeka ajanlari icin)

Bu dosya bu reponun kurallaridir. Claude, Codex ve benzeri ajanlar ise baslamadan once okur.
Kullanicinin acik talimati bu dosyadan once gelir; celiski varsa dur ve sor.

## Bu dal ve ogrenci isi (once bunu oku)
Bu dal (`atolye-mes-v2`) Atolye v2 projesidir: Zeynep ve Zehra burada calisir. `main` Ertunga'nin tez hattidir; ogrenci isi orada yapilmaz.
Yapilacak is ve sirasi su belgelerdedir (yapay zeka araci isten once bunlari okur):
1. [docs/atolye-v2/README.md](docs/atolye-v2/README.md): durum tablosu (biten adimlar, test sayisi) ve belge listesi.
2. [docs/atolye-v2/ray-plani-atolye-mes-v2.md](docs/atolye-v2/ray-plani-atolye-mes-v2.md): adim adim plan. Her kartin "Kim, On kosul, Yap, Dokun, Dokunma, Bitti, AI'ye ekle" alanlari vardir. Ilk ogrenci karti **B1.6** (ortam provasi). Is bolumu: Zehra giyotin rayi, Zeynep kutu + ERPNext rayi (plan bolum 11).
3. [docs/atolye-v2/son-urun-atolye-v2.md](docs/atolye-v2/son-urun-atolye-v2.md): onayli son urun (tek dogruluk kaynagi).
4. [docs/atolye-v2/giyotin-erpnext-tasarim.md](docs/atolye-v2/giyotin-erpnext-tasarim.md): giyotin izni/kalibrasyonu ve ayri ERPNext tasarimi.
Bir kartla is yaparken: o kartin "Dokun" listesi disina cikma, "AI'ye ekle" satirini asagidaki cerceveye ekle, "Bitti" olcutunu PR'da kanitla.
Sahte cihazlar (`tools/fake_giyotin.py`, `tools/fake_mega.py`) yalniz masa denemesi icindir; hicbir kart sahteyle "bitti" sayilmaz, kabul fiziksel hatta yapilir.

## Proje
- Mini konveyor hatti icin MES: kontrol, izleme, OEE, operator kiosk, teknisyen ekrani, Excel kaydi.
- `mes_web/`: FastAPI + WebSocket + Excel runtime (ana uygulama). `python -m mes_web` ile repo kokunden calisir.
- `CPP/mega.cpp`: fiziksel karar ve hareket otoritesi. `CPP/esp32.cpp`: seri <-> MQTT koprusu.
- `Giyotin_kontrol/`: Giyotin yan modulu. `raspberry/`: kamera kullanilmiyor; klasore dokunma.
- Kalici veri: tarihli Excel workbook + `logs/oee_runtime_state.json`. `logs/` git disidir ve gercek uretim verisi tasir; silme, tasima, uzerine yazma. `demo` kipi `logs/demo/` altina yazar, gercek veriye dokunmaz.
- Once oku: `docs/README.md` (belge haritasi), `docs/architecture.md`, `docs/MODUL-HARITASI.md`, `docs/data-model.md`, `docs/KARARLAR.md`, `docs/BILINEN-SORUNLAR.md`.

## Tek baslatici kurali
MES her zaman tek dosyadan acilir: `Baslaticilar/MES Web.cmd` (Windows), `Baslaticilar/MES Web.command` (macOS).
Ajanlar test ederken de bunu kullanir; `python -m mes_web`'i elle, arka planda veya baska portta baslatma.
Kipler ayri program degildir: kod ayni, kip yalniz broker adresini, komut iznini ve kayit klasorunu secer. Yeni ozellik tek yerde yazilir; kipe gore farkli davranan kod (`if kip == ...`) yazma. Istisna yalniz mevcut kapilar: `MES_WEB_KIP=sim` ERPNext'i ayirir, `MES_WEB_GIYOTIN_IZIN` giyotin yayin yetkisini verir.
Sunucu on planda calisir; pencere kapaninca sunucu da kapanir. Gercek kipler (bos, demo, izle, fiziksel) 8080'de; SIM kipi (B4.4'te gelecek) 8090'da acilir, boylece ikisi ayni anda calisabilir.

| Kip | Windows | macOS | Ne yapar |
|---|---|---|---|
| (bos) | `MES Web.cmd` (cift tik) | `MES Web.command` (cift tik) | Gunluk kullanim, tarayiciyi acar. Herkese acik broker, `full_live`, yayin acik: canli hatta komut gonderebilir. Ajan bu kipi acmaz |
| demo | `cmd /c "Baslaticilar\MES Web.cmd" demo` | `"Baslaticilar/MES Web.command" demo` | Yerel broker, `read_only`, yayin kapali. Durum, Excel ve FERP ciktisi `logs/demo/` altinda. Ajan testleri icin bunu kullan |
| izle | `cmd /c "Baslaticilar\MES Web.cmd" izle` | `"Baslaticilar/MES Web.command" izle` | Gercek hatti dinler, komut gondermez (istisna: kiosk "Ariza Bildir" konveyore `stop` gonderir, [S22](docs/BILINEN-SORUNLAR.md)). Gercek `logs/` verisine yazar |
| fiziksel | `cmd /c "Baslaticilar\MES Web.cmd" fiziksel` | `"Baslaticilar/MES Web.command" fiziksel` | Komutlar donanimi hareket ettirir. Ajan bu kipi kendisi acmaz |

8080 doluysa ikinci sunucu acma; kullaniciya sor. Isin bitince yalniz kendi actigin sureci kapat.

**Isletim sistemi siniri (zaman ve limit kaybini onler):** Baska isletim sistemine ait baslatici dosyalarini (Windows `.cmd` ve `.ps1`, macOS `.command`) calistirmaya, o isletim sistemini taklit etmeye ya da kurmaya calisma (Mac'te PowerShell, Windows'ta bash/Wine vb. kurma). Bu dosyalara yalniz METIN olarak satir eklenir; dogrulamayi `python tools/check_launchers.py` ve baslatici metinlerini okuyan testler yapar. Gercek calistirma denemesi yalniz kendi isletim sisteminde yapilir. Digeri icin PR'a "yalniz metin, <isletim sistemi>'nde denenmedi" yaz: `check_launchers.py` (MISSING = 0) calisma kaniti degildir; o isletim sisteminin sahibi ogrenci (Windows: Zeynep, macOS: Zehra) birlesmeden once kendi makinesinde dener ve PR'a ekran goruntusu ekler (plan kural 10).

## Test
- `atolye-mes-v2`: testler gercek `logs/`'a yazmaz (T0, `tests/ortam_izolasyonu.py`; [docs/BILINEN-SORUNLAR.md](docs/BILINEN-SORUNLAR.md) S1). `mes_web` kullanan her yeni `tests/test_*.py` ilk satirlarda `import ortam_izolasyonu` tasir; `tests/test_ortam_izolasyonu.py` denetler. Aralikli Windows kirmizisi icin S20.
- Windows: `.venv\Scripts\python.exe -m unittest discover -s tests`
- macOS: `.venv/bin/python -m unittest discover -s tests`
- Beklenen: `Ran N tests ... OK`. N hicbir degisiklikte azalmaz. Kirmizi birakma: duzelt ya da geri al.
- Baslatici zinciri: `python tools/check_launchers.py` -> `MISSING = 0`.
- Kurulum: `docs/KURULUM.md`.

## `atolye-mes-v2` dalinda kilitli dosyalar
Ogrenci isi bu dosyalara dokunmaz (yalniz Atolye degistirir):
`mes_web/oee_state.py`, `mes_web/app.py`, `mes_web/excel_runtime.py`, `mes_web/runtime.py`, `mes_web/config.py`,
`mes_web/mqtt_runtime.py`, `mes_web/store.py`, `mes_web/parsers.py`, `CPP/*`, `Giyotin_kontrol/src/main.cpp`,
`tests/test_contract_*`, `tests/test_mega_seal.py`, `tests/test_golden_replay.py`, `tests/fixtures/*`,
kapilar: `mes_web/stations/kayit.py` (Excel'e yazan tek kapi), `mes_web/erpnext/kapi.py` (SIM kapisi, eksik uretimle kapama),
ray iskeleti: `mes_web/stations/routes.py`, `mes_web/stations/ortam.py`,
denetimler: `tests/ortam_izolasyonu.py`, `tests/test_ortam_izolasyonu.py`, `tests/test_stations_kayit.py`,
`tests/test_stations_table.py`, `tests/test_kapi_denetimi.py`, `tests/test_hurda_prizi.py`, `tests/test_stations_raylar.py`, `tools/kilit_denetimi.py`,
ERPNext kurulumu: `erpnext/pwd.yml` (proje adi, port ve imaj surumu sabit; parolalar `.env`'de).
Kilitli dosyalar okunabilir, degistirilemez. Denetim testi kirmiziysa testi degil kodu duzelt.
`mes_web/stations/table.py` aciktir (yeni istasyon/olay = bir satir), degismezlerini kilitli `tests/test_stations_table.py` denetler
(benzersiz id, `station1`/`station2` adi yok, olay no >= 40, 40-51 donmus, zorunlu alanlar dolu).

Ogrencinin calisma alani: `mes_web/stations/` (istasyonlar, tablet uclari; kilitli `routes.py`, `ortam.py`, `kayit.py` haric) ve
`mes_web/erpnext/` (ERPNext kancalari; `hooks.py`'deki `poll` / `report` imzalari degismez), `mes_web/static/istasyon.*`, `tools/`, yeni testler.
Ray yonlendiricileri (her ray kendi dosyasina yazar; sahibi disinda kimse degistirmez): `mes_web/stations/routes_giyotin.py` ve
`routes_ikiz.py` Zehra'nin, `routes_kutu.py` ve `routes_erpnext.py` Zeynep'in. Her biri `build_router(ortam)`, `baslat(ortam)`, `durdur()`
sunar; arka plan isi `baslat`'ta baslar. `router.on_startup` / `on_shutdown` kullanilmaz (FastAPI 0.167'de birden cok kez calisir).
Kartlarin ayrica izin verdigi dosyalar (yalniz o kartta, kartin "Dokun" satirindaki kadar):
- Baslaticilar (`Baslaticilar/MES Web.cmd`, `Baslaticilar/MES Web.command`, `Baslaticilar/ps1/Start-MesKip.ps1`): sahibi Zehra;
  birlesme sirasi B5.4b -> B4.4 -> B3.5 -> B6.1 (B6.1 Zehra'nin, B3.5 Zeynep'in). Sonra gelen PR `git fetch` + `git merge origin/atolye-mes-v2`
  ile guncellenir; rebase ve zorla push yok.
- `mes_web/static/app.js`: yalniz B5.4c, yalniz serbest komut gonderim dali.
- Istasyon ekrani: `istasyon.html`/`.js`/`.css` sahibi Zehra; `istasyon.bantlama.js` sahibi Zeynep (Zeynep ortak dosyalara yalniz script satiri, kap ve `.bantlama-` onekli CSS ekler).
- Ikiz: `mes_web/static/ikiz.html`, `ikiz-olaylar.js`, `digital-twin.js`, `digital-twin.css`, `mes_web/static/digital-twin/`, `mes_web/digital_twin/` (B4.x).
- Giyotin firmware: yeni `Giyotin_kontrol/izin/` (kopya PlatformIO projesi, B5.2) ve yeni `giyotin_esp/` (B5.3).
- PlatformIO ayarlari: yeni `donanim/` (B1.9, Zehra; yalniz `platformio.ini` dosyalari ve `donanim/README.md`, kaynak `CPP/` altinda kalir). `Giyotin_kontrol/src/main.cpp` ve `CPP/*` kilitli.
- ERPNext kurulumu: kok `erpnext/` (B3.1, B3.2; B3.5 yalniz `erpnext/README.md`), `.gitignore` (yalniz `!erpnext/.env.example` satiri). B3.1 birlesince Atolye `erpnext/pwd.yml`'i kilitler.
- `docs/atolye-v2/` (kartin istedigi belge), kok `README.md` (yalniz B6.4, "atolye-mes-v2" bolumu), AnyLogic kartlari icin `simulation/anylogic`, `mes_web/prepare_anylogic.py`, `mes_web/anylogic_assets`.
- Operator kiosk: `mes_web/static/kiosk.html`, `kiosk.js`, `kiosk.css` (yalniz Z2, sahibi Zehra; `docs/atolye-v2/duzeltme-plani-23-aralik.md`, Ertunga onayi 23 Aralik).
Olay numaralari: 40-51 donmus; 52 Zehra'nin, 53 ve sonrasi Zeynep'in.
Cekirdek bu klasorlere yalniz su prizlerden girer (Faz 1, Atolye): `app.py` `include_router`, `app._erpnext_report`,
`runtime._erpnext_loop`, `stations/routes.py` ray iskeleti (`RAYLAR`), `oee_state.edit_stations`, `drop_queued_orders`, `hurda_tampondan_dus` (P-hurda: hurdaya ayrilan kutu
paketleme tamponundan duser; B2.8 cagirir, tampon baska yoldan degistirilmez), `erpnext/kapi.py`.
Eksik uretimle kapama yalniz `erpnext.kapi.kapat_kisa(manager, reason, expected_order_id=, config=)` ile yapilir (`close_active_work_order_short`'i
dogrudan cagirma: ERPNext bildirimi ve SIM kapisi atlanir).
Kurallar: `mes_web/stations/`, `mes_web/erpnext/` ve `tools/` icinden Excel'e yalniz `stations/kayit.py` `Kayit.kaydet` yazar
(`record_*` cagrisi, `openpyxl` ile yazim yok; okumak icin `load_workbook(..., read_only=True)` serbest). Tek izinli istisna:
kilitli `erpnext/kapi.py` kisa kapamadan sonra `record_work_order_state` cagirir. `tests/test_stations_kayit.py` denetler.
Istasyon verisi yalniz `state["stations"]` altinda tutulur.
Kontrol: her PR oncesi `python tools/kilit_denetimi.py` (taban varsayilani `atolye-mes-v2`; Atolye etiket verirse `--taban <etiket>`) -> `KILITLI_DEGISIKLIK = 0`. Commit'li ve commit edilmemis degisiklikleri tarar; kilitli dosya varsa dur.

## Yapay zeka cercevesi (her ogrenci adiminda once bu metin verilir)
> Yalniz su dosyalara dokun: <liste>. Kilitli dosyalari acma, degistirme, yeniden adlandirma.
> Mevcut testleri silme, atlama, `skip` ekleme, beklenen degerini degistirme. Yeni Python paketi ekleme.
> Degistirdigin her dosya icin ne yaptigini iki cumleyle acikla.
> Isin sonunda `python -m unittest discover -s tests` ciktisini goster.

## Konveyor sozlesmesi (dokunulmaz)
Ayrinti: [docs/mqtt-topics.md](docs/mqtt-topics.md) (dokunulmaz sozlesme bolumu; Atolye'nin D1-D11 listesi). Ozet:
- MQTT kokleri ve konu dizgileri (`sau/iot/mega/konveyor/...`) harf harf ayni kalir; retained `status` ve `heartbeat` duzeni korunur.
- Mega <-> ESP32 seri hatti (57600 8N1), Mega komut sozdizimi ve izinli preset listesi degismez.
- Mega log cumle anahtarlari (`QUEUE=ENQ`, `EVENT=PICKPLACE_DONE`, `ITEM_ID`, `MEASURE_ID`, `COLOR` ...) ve `MEGA|STATUS|`, `ESP32|BRIDGE|` onekleri degismez.
- REST/WS yollari, WS mesaj tipleri, `module_id=konveyor_main` korunur.
- `station1`/`station2` kimlikleri, runtime state JSON'u ve Excel sayfa adlari/sutun sirasi: yeni alan eklenir, mevcut alan silinmez, yeniden adlandirilmaz.
- `ITEM_ID` Mega'dan gelen tamsayidir. `CPP/mega.cpp` degismez. Mega'ya yeni karar otoritesi eklenmez.
- MQTT istemci kimlikleri (`ESP32_<mac>`, `mes-web-live-<host>-<pid>`) bicimi korunur.

## GERCEK ve SIM kip
- Hedef: GERCEK ve SIM ayri sureclerdir, birbirine karismaz. Sim verisi gercek Excel'e, gercek is emrine ve ERPNext'e asla girmez.
- **Bugun olan (Faz 1):** `MES_WEB_KIP=gercek|sim` (varsayilan `gercek`, bilinmeyen deger hata verir; `mes_web/config.py`).
  `sim` YALNIZ ERPNext'i ayirir: `erpnext/kapi.py` `hooks.report`'u cagirmaz, `runtime` ERPNext yoklamasini (`hooks.poll`) baslatmaz.
  `hooks.report`'u yalniz `erpnext/kapi.py` cagirir (`tests/test_kapi_denetimi.py` denetler).
- **Bugun OLMAYAN:** `MES_WEB_KIP=sim` durum dosyasini, Excel'i, MQTT kokunu ve portu DEGISTIRMEZ. Yalniz bu degiskenle acilan
  surec gercek `logs/`'a ve `sau/iot/...` konularina baglanir. SIM icin bu ayarlari tek tek vermeden SIM acma.
- **Plan (B4.4, SIM baslaticisi):** port 8090, MQTT koku `sau/iot/sim/...` (broker `broker.emqx.io`), Excel ve durum dosyasi `logs/sim/`; GERCEK surec
  `sau/iot/sim/...`'e abone olmaz; SIM araclari yalniz `sau/iot/sim/...`'e yayin yapar, gercek koklere yapmaz. Sahte araclar (`tools/fake_*.py`) SIM araci degil, Demo gelistirme
  aracidir: varsayilan kok `sau/iot/...`, 127.0.0.1:18883 (Demo brokeri); SIM kabulunde yalniz `--host broker.emqx.io --port 1883 --kok sau/iot/sim/...` ile.

## Istasyon eklemek
Yeni istasyon = `mes_web/stations/table.py` `STATIONS`'a bir satir; yeni olay = `OLAYLAR`'a bir satir (numara 40 ve
ustu, `main`'in 2-34'u kaymaz, verilen numara geri alinmaz). `oee_state.py` icine elle istasyon ekleme.
Kimlikler `kesim`, `bantlama`; `station1`/`station2` adlari kullanilmaz (`validate_table` reddeder).

## Guvenlik ve git
- Parola, token, API anahtari, Wi-Fi bilgisi veya kisisel bilgisayar yolu yazma. Sirlar `.env` / `secrets.h` gibi takip disi dosyalarda durur.
- Commit kendi git kimliginle. Push, dal silme, `reset --hard`, `push --force` yalniz kullanicinin acik onayiyla.
- Yeni Python paketi eklemeden once sor. `docs/FERP_XLS/` ve `MES_Konveyor_Veritabani_Sablonu.xlsx` yollarini tasima (kod okur).
