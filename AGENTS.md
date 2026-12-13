# MES - proje kurallari (yapay zeka ajanlari icin)

Bu dosya bu reponun kurallaridir. Claude, Codex ve benzeri ajanlar ise baslamadan once okur.
Kullanicinin acik talimati bu dosyadan once gelir; celiski varsa dur ve sor.

## Ogrenci calismasi bu dalda yapilmaz (once bunu oku)
`main` Ertunga'nin tez hattidir; `logs/` gercek veridir. Ogrenci isi (Zeynep, Zehra; Atolye v2 projesi) **`atolye-mes-v2` dalinda** yapilir.
Bu dalda ogrenci isi icin kod yazma, test calistirma, MES acma. Once dala gec:

```
git switch atolye-mes-v2
```

Dala gecince sirayla oku: `AGENTS.md` (o dalin kurallari: kilitli dosyalar, calisma alani, yapay zeka cercevesi),
`docs/atolye-v2/README.md` (durum ve belge listesi), `docs/atolye-v2/ray-plani-atolye-mes-v2.md` (adim adim plan; ilk kart B1.6),
`docs/atolye-v2/son-urun-atolye-v2.md` (onayli son urun).
GitHub'da: https://github.com/ertunga2004/MES/tree/atolye-mes-v2/docs/atolye-v2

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
Kipler ayri program degildir: kod ayni, kip yalniz broker adresini, komut iznini ve kayit klasorunu secer. Yeni ozellik tek yerde yazilir; kipe gore farkli davranan kod (`if kip == ...`) yazma.
Sunucu on planda calisir; pencere kapaninca sunucu da kapanir. Port her kipte 8080.

| Kip | Windows | macOS | Ne yapar |
|---|---|---|---|
| (bos) | `MES Web.cmd` (cift tik) | `MES Web.command` (cift tik) | Gunluk kullanim, tarayiciyi acar. Herkese acik broker, `full_live`, yayin acik: canli hatta komut gonderebilir. Ajan bu kipi acmaz |
| demo | `cmd /c "Baslaticilar\MES Web.cmd" demo` | `"Baslaticilar/MES Web.command" demo` | Yerel broker, `read_only`, yayin kapali. Durum, Excel ve FERP ciktisi `logs/demo/` altinda. Ajan testleri icin bunu kullan |
| izle | `cmd /c "Baslaticilar\MES Web.cmd" izle` | `"Baslaticilar/MES Web.command" izle` | Gercek hatti dinler, komut gondermez (istisna: kiosk "Ariza Bildir" konveyore `stop` gonderir, [S20](docs/BILINEN-SORUNLAR.md)). Gercek `logs/` verisine yazar |
| fiziksel | `cmd /c "Baslaticilar\MES Web.cmd" fiziksel` | `"Baslaticilar/MES Web.command" fiziksel` | Komutlar donanimi hareket ettirir. Ajan bu kipi kendisi acmaz |

8080 doluysa ikinci sunucu acma; kullaniciya sor. Isin bitince yalniz kendi actigin sureci kapat.

## Test
- Uyari: test paketi bugun gercek `logs/oee_runtime_state.json`'u yeniden yaziyor ([docs/BILINEN-SORUNLAR.md](docs/BILINEN-SORUNLAR.md) S1). Duzelene kadar testten once bu dosyayi `logs/yedek/` altina kopyala, testten sonra geri yukle.
- Windows: `.venv\Scripts\python.exe -m unittest discover -s tests`
- macOS: `.venv/bin/python -m unittest discover -s tests`
- Beklenen: `Ran N tests ... OK`. N hicbir degisiklikte azalmaz. Kirmizi birakma: duzelt ya da geri al.
- Baslatici zinciri: `python tools/check_launchers.py` -> `MISSING = 0`.
- Kurulum: `docs/KURULUM.md`.

## Atolye v2 ayrintilari
Kilitli dosyalar, istasyon ekleme, GERCEK/SIM kip ve yapay zeka cercevesi `atolye-mes-v2` dalinin `AGENTS.md` dosyasindadir.
Bu daldaki kod `atolye-mes-v2`'den etkilenmez; o dalin eklemeleri (`mes_web/stations/`, `mes_web/erpnext/`) burada yoktur.

## Konveyor sozlesmesi (dokunulmaz)
Ayrinti: [docs/mqtt-topics.md](docs/mqtt-topics.md) (dokunulmaz sozlesme bolumu; Atolye'nin D1-D11 listesi). Ozet:
- MQTT kokleri ve konu dizgileri (`sau/iot/mega/konveyor/...`) harf harf ayni kalir; retained `status` ve `heartbeat` duzeni korunur.
- Mega <-> ESP32 seri hatti (57600 8N1), Mega komut sozdizimi ve izinli preset listesi degismez.
- Mega log cumle anahtarlari (`QUEUE=ENQ`, `EVENT=PICKPLACE_DONE`, `ITEM_ID`, `MEASURE_ID`, `COLOR` ...) ve `MEGA|STATUS|`, `ESP32|BRIDGE|` onekleri degismez.
- REST/WS yollari, WS mesaj tipleri, `module_id=konveyor_main` korunur.
- `station1`/`station2` kimlikleri, runtime state JSON'u ve Excel sayfa adlari/sutun sirasi: yeni alan eklenir, mevcut alan silinmez, yeniden adlandirilmaz.
- `ITEM_ID` Mega'dan gelen tamsayidir. `CPP/mega.cpp` degismez. Mega'ya yeni karar otoritesi eklenmez.
- MQTT istemci kimlikleri (`ESP32_<mac>`, `mes-web-live-<host>-<pid>`) bicimi korunur.

## Guvenlik ve git
- Parola, token, API anahtari, Wi-Fi bilgisi veya kisisel bilgisayar yolu yazma. Sirlar `.env` / `secrets.h` gibi takip disi dosyalarda durur.
- Commit kendi git kimliginle. Push, dal silme, `reset --hard`, `push --force` yalniz kullanicinin acik onayiyla.
- Yeni Python paketi eklemeden once sor. `docs/FERP_XLS/` ve `MES_Konveyor_Veritabani_Sablonu.xlsx` yollarini tasima (kod okur).
