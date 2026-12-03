# Tikla Calistir Baslaticilar

Bu klasordeki `.cmd` dosyalari Windows Explorer'dan cift tiklanarak kullanilabilir. PowerShell yardimci scriptleri `ps1\` altindadir.

Hazir baslaticilar:

- `Atolye MES.cmd`
- `MES Web.cmd`
- `Pick To Light.cmd`
- `Giyotin Kontrol.cmd`
- `Raspberry Saat Senkronize.cmd`
- `Raspberry Observer GUI.cmd`
- `Raspberry Observer Headless.cmd`
- `Raspberry HSV Kalibrasyon.cmd`

## Ortak Mantik

Python su sirayla aranir:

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

`Atolye MES.cmd`, bu PC’de ana paneli açar. Tabletleri ana paneldeki **İstasyonlar** sekmesinin bağlantılarından açabilirsin. Paneller giriş bilgisi istemeden açılır. Pencere kapanınca sunucu da kapanır. Kontrollü kapatmak için `Ctrl+C` kullan.

### Yapay MQTT ile konveyör testi

Windows'ta Python 3.13 ile, depoyu indirdikten sonra depo kökünde CMD'den bir kez kurun:

```cmd
py -3.13 -m venv .local\conveyor-mqtt-venv
.local\conveyor-mqtt-venv\Scripts\python.exe -m pip install -r mes_web\requirements-conveyor-mqtt.txt
```

Testi açmak için:

```cmd
call "Baslaticilar\Atolye MES.cmd" --test-mqtt
```

[Çalışan İzleme](http://127.0.0.1:18880/monitoring) açılır. Konveyör kartından **Başlat** ve **Durdur** komutlarını deneyin. Yerel broker ve sahte ESP32/Mega, örnek iş emri ve vardiya ile birlikte başlar. Oturum kayıtları `.local` altında tutulur. Kapatmak için CMD'de `Ctrl+C` kullanın.

İş Emirleri’nden yerel bir dört istasyon emri oluşturulabilir. Üretim kioskundaki vardiyayı açıp emri etkinleştirin. Malzeme girişi, gözlenen kesim, bantlama ve paketleme kayıtlarını ilgili kioskta girin. Fiziksel konveyör kontrolü yapılandırılmadığında konveyör kiosku, Paketleme’ye teslim edilen kutu için gözlenen renk ve gerekçeyle operatör teslim kaydı alır. Yerel emrin koli kapanışında FERP dosyası hazırlanır. ERP’den gelen emirler mevcut HTTP gönderim kuyruğunu kullanır.

Bu başlatıcı HTTP’yi bu PC’ye bağlar. Fiziksel cihaz komutları için [saha MQTT kurulumu](../docs/conveyor-mqtt-site.md) kullanılır. Atölye ağındaki başka cihazlar için `MES Web.cmd` öncesinde `MES_WEB_HOST` değişkenine sunucunun atölye IP adresini verin.

`MES Web.cmd` su environment ile acilir:

- `MES_WEB_HOST=127.0.0.1` (ortamda başka bir adres tanımlanabilir)
- `MES_WEB_PORT=18780`
- `MES_WEB_STATION_PORTS_ENABLED=1`

Bu sayede:

- Ana panel `http://127.0.0.1:18780`
- Konveyör tableti `http://<PC_IP>:18785/`
- Kiosk Tasarımcı `http://127.0.0.1:18780/designer`

`MES Web.cmd`, sunucu hazır olunca ana paneli varsayılan tarayıcıda açar. Fiziksel hat için [saha MQTT kurulumu](../docs/conveyor-mqtt-site.md) uygulanır.

## Bagimliliklar

Baslaticilar paket kurmaz. Gereken paketler once kurulmalidir.

MES Web icin:

```powershell
<launcherin_kullandigi_python> -m pip install -r C:\Users\acer\Documents\.CODE\codex\MES\mes_web\requirements.txt
```

Ozellikle:

- `paho-mqtt` eksikse `Broker Offline` gorunur
- `fastapi` veya `uvicorn` eksikse web katmani acilmaz
- `openpyxl` eksikse workbook tarafi calismaz

## Notlar

- `Giyotin Kontrol.cmd` interaktif konsol uygulamasidir
- `Raspberry Observer GUI.cmd`, `Raspberry Observer Headless.cmd` ve `Raspberry HSV Kalibrasyon.cmd` uygulamayi acmadan once observer + Pi saat senkronu gonderir
- sadece saati guncellemek icin `Raspberry Saat Senkronize.cmd` kullanilabilir
- masaustune kisayol birakmak icin `Install Desktop Shortcuts.cmd` kullanilabilir
