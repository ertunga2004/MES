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

`Atolye MES.cmd`, ana paneli ve yönetimi bu PC’de `http://127.0.0.1:18780` adresinde açar. Başlangıçta Windows’un etkin IPv4 adresi ve alt ağı belirlenir. Aynı alt ağdaki tabletler için yalnız Bantlama `18781`, Paketleme `18782`, Giyotin `18783` ve Konveyör `18785` portları açılır. Güncel tablet adresleri komut penceresinde ve ana panelin **İstasyonlar** sekmesinde görünür. Her tablet portu kendi istasyonuna hizmet verir. Pencere kapanınca sunucu da kapanır. Kontrollü kapatmak için `Ctrl+C` kullan.

Birden fazla ağ arasından seçim gerekiyorsa, başlatıcıyı çalıştırmadan önce `MES_WEB_TABLET_INTERFACE` değişkenine Windows ağ arayüzünün adını yaz. PC’nin IP adresi değişirse başlatıcıyı yeniden çalıştırıp gösterilen yeni adresleri kullan.

### Sahte MQTT istemcisiyle istasyon testi

MES Web bağımlılıklarının kurulu olduğu ortamda depo kökünden çalıştırın.

```cmd
call "Baslaticilar\Atolye MES.cmd" --test-mqtt
```

Komut, Konveyör ve Giyotin yazılım testlerini sahte MQTT istemcisiyle çalıştırır.

İş Emirleri’nden yerel bir dört istasyon emri oluşturulabilir. Üretim kioskundaki vardiyayı açıp emri etkinleştirin. Malzeme girişi, gözlenen kesim, bantlama ve paketleme kayıtlarını ilgili kioskta girin. Fiziksel konveyör kontrolü yapılandırılmadığında konveyör kiosku, Paketleme’ye teslim edilen kutu için gözlenen renk ve gerekçeyle operatör teslim kaydı alır. Yerel emrin koli kapanışında FERP dosyası hazırlanır. ERP’den gelen emirler mevcut HTTP gönderim kuyruğunu kullanır.

Fiziksel cihaz komutları için [saha MQTT profili](../docs/conveyor-mqtt-site.md) kullanılır.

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
