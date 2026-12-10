# Kurulum (Windows ve macOS)

Bu belge MES'i sifirdan bir bilgisayara kurar: klonla, Python ortami kur, testleri calistir, baslaticiyla ac.
Tum komutlar **repo kokunden** calistirilir (klonladiginiz `MES` klasoru).

Gerekenler: Git, Python 3.13 (testler bu surumle dogrulandi; daha eski surumler denenmedi), internet (paket kurulumu icin).

## Windows

1. Klonla ve dala gec:

   ```powershell
   git clone https://github.com/ertunga2004/MES.git
   cd MES
   git switch atolye-mes-v2
   ```

   (`atolye-mes-v2` dali henuz acilmadiysa `main`'de kalin.)

2. Python ortamini kur:

   ```powershell
   py -3 -m venv .venv
   .venv\Scripts\python.exe -m pip install --upgrade pip
   .venv\Scripts\python.exe -m pip install -r mes_web\requirements.txt
   ```

3. Testleri calistir:

   ```powershell
   .venv\Scripts\python.exe -m unittest discover -s tests
   ```

   Beklenen son satirlar: `Ran N tests ...` ve `OK`.

4. Baslatici zincirini kontrol et:

   ```powershell
   .venv\Scripts\python.exe tools\check_launchers.py
   ```

   Beklenen son satir: `MISSING = 0`.

5. MES'i ac (guvenli demo kipi):

   ```powershell
   cmd /c "Baslaticilar\MES Web.cmd" demo
   ```

   Tarayicida acin: `http://127.0.0.1:8080/`, `http://127.0.0.1:8080/kiosk/kiosk-test-1`, `http://127.0.0.1:8080/technician/tech-1`.
   Kapatmak icin pencerede `Ctrl+C` veya pencereyi kapatin.

## macOS

1. Klonla ve dala gec:

   ```bash
   git clone https://github.com/ertunga2004/MES.git
   cd MES
   git switch atolye-mes-v2
   ```

   (`atolye-mes-v2` dali henuz acilmadiysa `main`'de kalin.)

2. Python ortamini kur (Python yoksa: python.org kurulumu veya `brew install python`):

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install --upgrade pip
   .venv/bin/python -m pip install -r mes_web/requirements.txt
   ```

3. Testleri calistir:

   ```bash
   .venv/bin/python -m unittest discover -s tests
   ```

   Beklenen son satirlar: `Ran N tests ...` ve `OK`.

4. Baslatici zincirini kontrol et:

   ```bash
   .venv/bin/python tools/check_launchers.py
   ```

   Beklenen son satir: `MISSING = 0`.

5. MES'i ac (guvenli demo kipi):

   ```bash
   "Baslaticilar/MES Web.command" demo
   ```

   Finder'dan cift tik de calisir (kipsiz, gunluk kullanim). Ilk acilista macOS "tanimlanamayan gelistirici" uyarisi verirse: dosyaya sag tik > Ac.
   Dosya calistirilamiyor derse bir kez: `chmod +x "Baslaticilar/MES Web.command"`.
   Kapatmak icin pencerede `Ctrl+C` veya Terminal penceresini kapatin.

## Baslatici kipleri

MES her zaman tek baslaticiyla acilir (Windows `Baslaticilar\MES Web.cmd`, macOS `Baslaticilar/MES Web.command`). Port her kipte 8080.

| Kip | Ne yapar | Ne zaman |
|---|---|---|
| (bos) | `0.0.0.0:8080`, varsayilan broker, tarayiciyi acar | Atolye bilgisayarinda gunluk kullanim |
| `demo` | `127.0.0.1:8080`, yerel test brokeri, `read_only`, yayin kapali | Gelistirme, ajan testleri |
| `izle` | Gercek hat brokerini dinler, komut gondermez | Hatti izlemek |
| `fiziksel` | Komutlar ESP32/Mega uzerinden donanimi hareket ettirir | Yalniz hat basinda, Atolye izniyle |

`demo` kipinde yerel broker acik degilse ekranda `Broker Offline` gorunmesi normaldir; web ekranlari calisir.

Demo + sahte cihaz (`tools/fake_mega.py`, `tools/fake_giyotin.py`): demo kipi brokeri `127.0.0.1:18883`'te bekler ama baslatmaz. Ayri bir pencerede `mosquitto -p 18883` acin (Windows'ta `"C:\Program Files\mosquitto\mosquitto.exe" -p 18883`). Sahte araclarin varsayilan portu da 18883'tur ve yalniz 127.0.0.1'e baglanir.

## Bilmeniz gerekenler

- `logs/` klasoru git disidir. Uygulama ilk calismada kendi `logs/` klasorunu ve gunluk Excel dosyasini olusturur.
- Repo kokune `MES_Konveyor_Veritabani_Sablonu_v2.xlsx` adinda dosya koymayin; varsa uygulama onu ana sablon yerine kullanir.
- Paket eklemeyin; eksik paket varsa Atolye'ye sorun.
- Proje kurallari (kilitli dosyalar, yapay zeka cercevesi): [AGENTS.md](../AGENTS.md).

## ERPNext (sonraki faz)

ERPNext Docker ile kurulur ve MES'ten ayri calisir (port 8081; MES 8080'de kalir).
Windows ve macOS'ta once Docker Desktop kurulmalidir (macOS'ta Apple Silicon veya Intel surumunu secin). ERPNext kurulum adimlari ERPNext fazinda ayri belgeyle verilecek.
