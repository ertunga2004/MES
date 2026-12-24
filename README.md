# MES

> **Atolye v2 (bu dal):** ogrenci plani ve durum [docs/atolye-v2/](docs/atolye-v2/README.md) altinda; ilk is [ray plani](docs/atolye-v2/ray-plani-atolye-mes-v2.md) B1.6. Kurallar: [AGENTS.md](AGENTS.md).
> **B6.4:** [Demo akışı, ölçüm kanıtları ve sözlü kabul hazırlığı](docs/atolye-v2/demo-ve-tasarim-taslagi.md)

Bu repo, mini konveyor hattinin kontrol, izleme, OEE, operator kiosk ve workbook tabanli audit akisini ayni kod tabaninda toplar. Aktif uygulama omurgasi `mes_web/` altindaki FastAPI + WebSocket + Excel runtime katmanidir.

## Bugunku Sistem Ozeti

- fiziksel karar ve hareket otoritesi `CPP/mega.cpp`
- seri <-> MQTT bridge `CPP/esp32.cpp`
- dashboard, operator kiosk, teknisyen kiosk, OEE runtime ve workbook yazimi `mes_web/`
- `raspberry/` vision observer kodu repoda durur; kamera su an kullanilmiyor
- `Giyotin_kontrol/` ayri modul olarak yasiyor
- birincil kalici veri siniri CSV degil, tarihli workbook + runtime state

## Kurulum

Windows ve macOS icin adim adim: [docs/KURULUM.md](docs/KURULUM.md).

## Calistirma

**Kip neden var:** kod her kipte aynidir; MES'in nasil davrandigi kipe gore degismez. Kip yalniz uc ortam ayarini secer: hangi MQTT brokerina baglanilir (gercek hat ya da yalniz bu bilgisayardaki yerel broker), konveyore ve giyotine komut gonderme izni var mi, kayitlar hangi klasore yazilir (gercek `logs/` ya da `logs/demo/`). Amac: evde hat yokken ve yapay zeka ajanlari test ederken gercek hatta ve gercek veriye dokunmadan ayni kodu calistirmak. Sahte cihazlar (`tools/fake_*.py`) gercek cihazlarin mesajlarinin aynisini basar; `demo`'da denenen kod `fiziksel`de degistirilmeden calisir.

MES tek baslaticiyla acilir; sunucu on planda calisir, pencere kapaninca kapanir. Port her kipte 8080. Repo kokunden:

```powershell
& ".\Baslaticilar\MES Web.cmd"  # cift tik ile ayni: gunluk kullanim
cmd /c "Baslaticilar\MES Web.cmd" demo      # yerel broker, read_only, yayin kapali
cmd /c "Baslaticilar\MES Web.cmd" izle      # gercek hatti dinler, komut gondermez (istisna: kiosk Ariza Bildir stop gonderir, BILINEN-SORUNLAR S22)
cmd /c "Baslaticilar\MES Web.cmd" fiziksel  # komutlar donanimi hareket ettirir
```

macOS:

```bash
"Baslaticilar/MES Web.command"        # cift tik ile ayni
"Baslaticilar/MES Web.command" demo   # izle / fiziksel ayni sekilde
```

Ana adresler:

- dashboard: `http://127.0.0.1:8080`
- kiosk ornegi: `http://127.0.0.1:8080/kiosk/kiosk-test-1`
- teknisyen ekrani: `http://127.0.0.1:8080/technician/tech-1`
- ayni agdaki cihazdan (yalniz kipsiz calistirmada; kipler `127.0.0.1` dinler): `http://<PC_IP>:8080/kiosk/kiosk-test-1`

Kipsiz `Baslaticilar\MES Web.cmd`, server hazir oldugunda dashboard, kiosk ve teknisyen ekranlarini varsayilan tarayicida otomatik acar; linkler CMD ekraninda da yazilir. Ayrinti: [Baslaticilar/README.md](Baslaticilar/README.md).

## Test

Repo kokunden:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests     # Windows
.venv/bin/python -m unittest discover -s tests             # macOS
```

Beklenen: `Ran N tests ... OK`. Desen (`-p`) vermeyin; desenli komut test dosyalarinin bir kismini atlar.
Baslatici zinciri: `python tools/check_launchers.py` -> `MISSING = 0`.

## Onemli Operasyon Notlari

- kiosk browser tabanlidir; MQTT'ye dogrudan baglanmaz
- dahili sure hesaplari ms-first tutulur
- `openingChecklistDurationMs` OEE/availability disidir
- `closingChecklistDurationMs` planned stop / planned maintenance olarak sayilir
- `manualFaultDurationMs` unplanned stop olarak sayilir
- hurda urun depoya dusmez
- `Broker Offline` goruluyorsa once launcher'in kullandigi Python ortaminda `paho-mqtt` kurulu mu kontrol edilmelidir
- MQTT client id varsayilan olarak benzersiz uretilir; ayni id ile iki MES Web acilmasi broker baglantisini titretir
- repo kokunde `MES_Konveyor_Veritabani_Sablonu_v2.xlsx` varsa uygulama onu ana sablondan once secer (`mes_web/config.py`); bu dosya git disidir, bilmeden birakmayin

## Ag Ayari

Atolye agi icin elle ag ayari scriptleri `Baslaticilar/Ethernet mod/` altindadir: `MES_Modu.cmd` (atolye agi), `Ev_Modu.cmd` (geri donus). Ikisi de yonetici izni ister.

## Dokuman Haritasi

- [Dokuman haritasi](docs/README.md)
- [Kurulum](docs/KURULUM.md)
- [Sistem akisi](docs/SYSTEM_FLOW.md)
- [Genel Mimari](docs/architecture.md)
- [Veri Modeli](docs/data-model.md)
- [MQTT Topicleri](docs/mqtt-topics.md)
- [Tablet ve Teknisyen Kiosk Durumu](docs/tablet_plan.md)
- [MES Web](mes_web/README.md)
- [Baslaticilar](Baslaticilar/README.md)
- [AI Guide](docs/AI_GUIDE.md)
- Yapay zeka ajanlari icin proje kurallari: [AGENTS.md](AGENTS.md)
