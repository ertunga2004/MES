# MES - proje kurallari (yapay zeka ajanlari icin)

Bu dosya bu reponun kurallaridir. Claude, Codex ve benzeri ajanlar ise baslamadan once okur.
Kullanicinin acik talimati bu dosyadan once gelir; celiski varsa dur ve sor.

## Bu dal ve ogrenci isi (once bunu oku)
Bu dal (`atolye-mes-v2`) Atolye v2 projesidir: Zeynep ve Zehra burada calisir. `main` Ertunga'nin tez hattidir; ogrenci isi orada yapilmaz.
Yapilacak is ve sirasi su belgelerdedir (yapay zeka araci isten once bunlari okur):
1. [docs/atolye-v2/README.md](docs/atolye-v2/README.md): durum tablosu (biten adimlar, test sayisi) ve belge listesi.
2. [docs/atolye-v2/ray-plani-atolye-mes-v2.md](docs/atolye-v2/ray-plani-atolye-mes-v2.md): adim adim plan. Her kartin "Kim, On kosul, Yap, Dokun, Dokunma, Bitti, AI'ye ekle" alanlari vardir. Ilk ogrenci karti **B1.6** (ortam provasi). Is bolumu: Zehra giyotin rayi, Zeynep kutu + ERPNext rayi (plan bolum 11).
3. [docs/atolye-v2/son-urun-atolye-v2.md](docs/atolye-v2/son-urun-atolye-v2.md): onayli son urun (tek dogruluk kaynagi).
0. [docs/atolye-v2/goal.md](docs/atolye-v2/goal.md): 24 Aralik revizesinin hedefi, veri sozlesmesi ve ilerlemesi. Eski kartlarla celisirse bu gecerlidir.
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
| demo | `cmd /c "Baslaticilar\MES Web.cmd" demo` | `"Baslaticilar/MES Web.command" demo` | Yerel broker, `read_only`, yayin kapali. Durum ve Excel `logs/demo/` altinda. Ajan testleri icin bunu kullan |
| izle | `cmd /c "Baslaticilar\MES Web.cmd" izle` | `"Baslaticilar/MES Web.command" izle` | Gercek hatti dinler, komut gondermez (istisna: kiosk "Ariza Bildir" konveyore `stop` gonderir, [S22](docs/BILINEN-SORUNLAR.md)). Gercek `logs/` verisine yazar |
| fiziksel | `cmd /c "Baslaticilar\MES Web.cmd" fiziksel` | `"Baslaticilar/MES Web.command" fiziksel` | Komutlar donanimi hareket ettirir. Ekranlar ortak aga acilir (0.0.0.0, PIN yok). Ajan bu kipi kendisi acmaz |

8080 doluysa ikinci sunucu acma; kullaniciya sor. Isin bitince yalniz kendi actigin sureci kapat.

**Isletim sistemi siniri (zaman ve limit kaybini onler):** Baska isletim sistemine ait baslatici dosyalarini (Windows `.cmd` ve `.ps1`, macOS `.command`) calistirmaya, o isletim sistemini taklit etmeye ya da kurmaya calisma (Mac'te PowerShell, Windows'ta bash/Wine vb. kurma). Bu dosyalara yalniz METIN olarak satir eklenir; dogrulamayi `python tools/check_launchers.py` ve baslatici metinlerini okuyan testler yapar. Gercek calistirma denemesi yalniz kendi isletim sisteminde yapilir. Digeri icin PR'a "yalniz metin, <isletim sistemi>'nde denenmedi" yaz: `check_launchers.py` (MISSING = 0) calisma kaniti degildir; o isletim sisteminin sahibi ogrenci (Windows: Zeynep, macOS: Zehra) birlesmeden once kendi makinesinde dener ve PR'a ekran goruntusu ekler (plan kural 10).

## Test
- `atolye-mes-v2`: testler gercek `logs/`'a yazmaz (T0, `tests/ortam_izolasyonu.py`; [docs/BILINEN-SORUNLAR.md](docs/BILINEN-SORUNLAR.md) S1). `mes_web` kullanan her yeni `tests/test_*.py` ilk satirlarda `import ortam_izolasyonu` tasir; `tests/test_ortam_izolasyonu.py` denetler. Aralikli Windows kirmizisi icin S20.
- Windows: `.venv\Scripts\python.exe -m unittest discover -s tests`
- macOS: `.venv/bin/python -m unittest discover -s tests`
- Beklenen: `Ran N tests ... OK`. N hicbir degisiklikte azalmaz. Kirmizi birakma: duzelt ya da geri al.
- Baslatici zinciri: `python tools/check_launchers.py` -> `MISSING = 0`.
- Kurulum: `docs/KURULUM.md`.

## Kilitli dosyalar ve modul kurallari
24 Aralik revizesinden beri kilitli olan yalniz firmware ve konveyor sozlesmesidir:
`CPP/*`, `Giyotin_kontrol/src/main.cpp`, `tests/test_contract_*`, `tests/test_mega_seal.py`, `tests/test_golden_replay.py`, `tests/fixtures/*`.
Kontrol: `python tools/kilit_denetimi.py` -> `KILITLI_DEGISIKLIK = 0`. Denetim testi kirmiziysa testi degil kodu duzelt.

Istasyon akisi ([docs/atolye-v2/goal.md](docs/atolye-v2/goal.md) veri sozlesmesi):
- Dort istasyon (`kesim`, `bantlama`, `konveyor`, `paketleme`) ayni donguyu kullanir: ise basla, kontrol listesi, emri baslat, isi bitir.
  Her istasyonun kendi aktif emri vardir (`stations/bridge.py`). Cekirdekteki `activeOrderId` yalniz konveyorun emridir.
- Istasyon verisi yalniz `state["stations"]` altinda tutulur ve yalniz `stations/kayit.py` `Kayit.kaydet` ile yazilir. `mes_web/stations/`,
  `mes_web/erpnext/` ve `tools/` icinden Excel'e baska yazim yok (`tests/test_stations_kayit.py`; okumak icin `load_workbook(..., read_only=True)` serbest).
- ERPNext'e yalniz `mes_web/erpnext/` yazar. Bildirimler biten istasyon satirlarindan turetilir (`reporter.isler`), ayri bir cagri eklenmez.
  SIM kapisi `hooks.poll` ve `runtime`dadir (`tests/test_kapi_denetimi.py`).
- ERPNext kaynaginda emir panelden baslatilmaz, onaylanmaz, geri alinmaz (409); yalniz istasyon kiosklarindan yurur.
- Ekranlar `static/kiosk-ortak.js` akisini kullanir: `istasyon.html`/`istasyon.js` (giyotin, bantlama, paketleme), `kiosk.html`/`kiosk.js` (konveyor).
- Ray yonlendiricileri `build_router(ortam)`, `baslat(ortam)`, `durdur()` sunar; `router.on_startup` / `on_shutdown` kullanilmaz
  (FastAPI 0.167'de birden cok kez calisir).
- Olay numaralari 40-58 donmustur; yeni olay 59'dan baslar.
- `erpnext/pwd.yml`: proje adi, port ve imaj surumu sabit; parolalar `.env`'de.

## Yapay zeka cercevesi (her ogrenci adiminda once bu metin verilir)
> Yalniz su dosyalara dokun: <liste>. Kilitli dosyalari degistirme, yeniden adlandirma.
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
  `sim` YALNIZ ERPNext'i ayirir: `hooks.poll` ve `runtime` hicbir sey okumaz ve yazmaz.
- **Bugun OLMAYAN:** `MES_WEB_KIP=sim` durum dosyasini, Excel'i, MQTT kokunu ve portu DEGISTIRMEZ. Yalniz bu degiskenle acilan
  surec gercek `logs/`'a ve `sau/iot/...` konularina baglanir. SIM icin bu ayarlari tek tek vermeden SIM acma.
- **Plan (B4.4, SIM baslaticisi):** port 8090, MQTT koku `sau/iot/sim/...` (broker `broker.emqx.io`), Excel ve durum dosyasi `logs/sim/`; GERCEK surec
  `sau/iot/sim/...`'e abone olmaz; SIM araclari yalniz `sau/iot/sim/...`'e yayin yapar, gercek koklere yapmaz. Sahte araclar (`tools/fake_*.py`) SIM araci degil, Demo gelistirme
  aracidir: varsayilan kok `sau/iot/...`, 127.0.0.1:18883 (Demo brokeri); SIM kabulunde yalniz `--host broker.emqx.io --port 1883 --kok sau/iot/sim/...` ile.

## Istasyon eklemek
Yeni istasyon = `mes_web/stations/table.py` `STATIONS`'a bir satir; yeni olay = `OLAYLAR`'a bir satir (numara 40 ve
ustu, `main`'in 2-34'u kaymaz, verilen numara geri alinmaz). `oee_state.py` icine elle istasyon ekleme.
Kimlikler `kesim`, `bantlama`, `konveyor`, `paketleme`; `station1`/`station2` adlari kullanilmaz (`validate_table` reddeder).

## Guvenlik ve git
- Parola, token, API anahtari, Wi-Fi bilgisi veya kisisel bilgisayar yolu yazma. Sirlar `.env` / `secrets.h` gibi takip disi dosyalarda durur.
- Commit kendi git kimliginle. Push, dal silme, `reset --hard`, `push --force` yalniz kullanicinin acik onayiyla.
- Yeni Python paketi eklemeden once sor. `MES_Konveyor_Veritabani_Sablonu.xlsx` yolunu tasima (kod okur).
