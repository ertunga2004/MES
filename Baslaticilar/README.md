# Tikla Calistir Baslaticilar

Bu klasordeki `.cmd` dosyalari Windows Explorer'dan cift tiklanarak kullanilabilir. PowerShell yardimci scriptleri `ps1\` altindadir. macOS icin `MES Web.command` vardir.

Hazir baslaticilar:

- `MES Web.cmd` (Windows) ve `MES Web.command` (macOS): MES'in tek baslaticisi, kipler asagida
- `Giyotin Kontrol.cmd`
- `Raspberry Saat Senkronize.cmd`
- `Raspberry Observer GUI.cmd`
- `Raspberry Observer Headless.cmd`
- `Raspberry HSV Kalibrasyon.cmd`
- `Install Desktop Shortcuts.cmd`: bu klasordeki `.cmd` dosyalari icin masaustune kisayol birakir
- `Ethernet mod/MES_Modu.cmd` ve `Ethernet mod/Ev_Modu.cmd`: atolye agi / ev agi ayari (yonetici izni ister)

## Tek Baslatici: MES Web

MES her zaman `MES Web.cmd` (macOS: `MES Web.command`) uzerinden acilir; ajanlar test ederken de. Sunucu pencerede on planda calisir, pencere kapaninca kapanir. Port her kipte 8080.

| Kip | Windows | macOS | Ne yapar |
|---|---|---|---|
| (bos) | cift tik veya `& ".\Baslaticilar\MES Web.cmd"` (PowerShell) | cift tik veya `"Baslaticilar/MES Web.command"` | `0.0.0.0:8080`, `Start-MesApp.ps1 -App mes_web -OpenBrowser`; tarayiciyi acar |
| `demo` | `cmd /c "Baslaticilar\MES Web.cmd" demo` | `"Baslaticilar/MES Web.command" demo` | `127.0.0.1:8080`, yerel test brokeri `127.0.0.1:18883`, `read_only`, yayin ve elle komut kapali; durum ve Excel `logs/demo/` altinda, gercek veriye dokunmaz |
| `izle` | `cmd /c "Baslaticilar\MES Web.cmd" izle` | `"Baslaticilar/MES Web.command" izle` | demo gibi, ama broker `broker.emqx.io:1883`; gercek hatti dinler, komut gondermez (istisna: kiosk "Ariza Bildir" konveyore `stop` gonderir, `docs/BILINEN-SORUNLAR.md` S22) |
| `fiziksel` | `cmd /c "Baslaticilar\MES Web.cmd" fiziksel` | `"Baslaticilar/MES Web.command" fiziksel` | izle gibi, ama `full_live`: ekrandaki komutlar ESP32/Mega uzerinden donanimi hareket ettirir. Ekranlar ortak aga acilir (`0.0.0.0`), adresler pencerede yazar |

Kipli calistirma `ps1\Start-MesKip.ps1` ile yapilir (eski kokteki `MES_BASLAT.cmd`, `FIZIKSEL_IZLE.cmd`, `FIZIKSEL_KONTROL.cmd` ve `tools\Start-PreSql.ps1` bunun yerine kaldirildi). Kipler disaridan gelen `MES_WEB_*` ortam degiskenlerini yok sayar ve repo kokundeki `.venv` Python'unu ister; yoksa `docs/KURULUM.md`'ye yonlendirir.
Kipler tarayici acmaz; adresler pencereye yazilir.
Kiplerde kod aynidir; kip yalniz broker adresini, komut iznini ve kayit klasorunu secer (ayrinti kok `README.md`).

Baslatici zincirini calistirmadan kontrol etmek icin (repo kokunden): `python tools/check_launchers.py` -> `MISSING = 0`.

## Ortak Mantik

Kipsiz baslaticilarda Python su sirayla aranir:

- uygulamanin kendi `.venv\Scripts\python.exe`
- repo kokundeki `.venv\Scripts\python.exe`
- parent klasordeki `.venv\Scripts\python.exe`
- `python`
- `py -3`

Bulunan ilk calisabilir interpreter kullanilir. Bu nedenle paketleri "sadece sistemde bir Python'a" degil, launcher'in gercekten kullandigi interpreter'a kurmak gerekir.

Komutu gormek icin:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Baslaticilar\ps1\Start-MesApp.ps1 -App mes_web -PrintCommand
```

Tarayiciyi otomatik acmak icin:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Baslaticilar\ps1\Start-MesApp.ps1 -App mes_web -OpenBrowser
```

## MES Web Ozel Notlari

Kipsiz `MES Web.cmd` (ve `MES Web.command`) su environment ile acilir:

- `MES_WEB_HOST=0.0.0.0`
- `MES_WEB_PORT=8080`

Bu sayede:

- ayni PC'de `http://127.0.0.1:8080`
- operator kiosk ornegi `http://127.0.0.1:8080/kiosk/kiosk-test-1`
- teknisyen ekrani `http://127.0.0.1:8080/technician/tech-1`
- ayni agdaki cihazlarda `http://<PC_IP>:8080`
- kiosk ornegi `http://<PC_IP>:8080/kiosk/kiosk-test-1`

Kiosk icin `device_id` URL'nin son parcasidir.
Teknisyen ekrani icin de `device_id` URL'nin son parcasidir.
`MES Web.cmd`, server hazir olunca dashboard, operator kiosk ve teknisyen ekranini varsayilan tarayicida otomatik acar; ayni linkleri CMD basinda da yazar.

## Bagimliliklar

Baslaticilar paket kurmaz. Gereken paketler once kurulmalidir.

MES Web icin:

```powershell
<launcherin_kullandigi_python> -m pip install -r mes_web\requirements.txt   # repo kokunden
```

Adim adim kurulum (Windows ve macOS): [docs/KURULUM.md](../docs/KURULUM.md).

Ozellikle:

- `paho-mqtt` eksikse `Broker Offline` gorunur
- `fastapi` veya `uvicorn` eksikse web katmani acilmaz
- `openpyxl` eksikse workbook tarafi calismaz

## Notlar

- `Giyotin Kontrol.cmd` interaktif konsol uygulamasidir. **Arsiv:** okudugu `data/isler.csv` temiz klonda yok; atolye-v2 giyotini MES'ten (`giyotin ` komutlari) yonetilir, bu baslaticiyi kullanmayin
- `Raspberry Observer GUI.cmd`, `Raspberry Observer Headless.cmd` ve `Raspberry HSV Kalibrasyon.cmd` uygulamayi acmadan once observer + Pi saat senkronu gonderir
- sadece saati guncellemek icin `Raspberry Saat Senkronize.cmd` kullanilabilir
- masaustune kisayol birakmak icin `Install Desktop Shortcuts.cmd` kullanilabilir
