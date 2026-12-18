# B1.6 · Zehra’nın macOS ortam provası

**14 Aralık 2026 · Mac provası tamamlandı. Zehra’nın B1.6 PR’ı incelemede.**

| Ölçüm | Sonuç |
|---|---|
| İşletim sistemi | macOS 15.8.3, Intel x86_64 |
| Dal | `v2/zehra/B1.6` |
| Taban | `15fa529`, `v2-taban-41-g15fa529` |
| K4 · RAM ve boş disk | 8 GB RAM, 30 GiB boş alan |
| K5 · Haftalık kapasite ve hat günleri | Haftada yaklaşık 30 saat. Fiziksel hat için çarşamba ve cuma günleri uygun. |
| K17 · Python sürümü | Python 3.11.18, proje `.venv` ortamında |
| K17 · Mosquitto, yerel 18883 | Mosquitto 2.1.2, `127.0.0.1:18883` üzerinde doğrulandı |

## Test ve denetimler

| Kontrol | Kanıt |
|---|---|
| `unittest discover -s tests` | `Ran 305 tests in 45.635s`, `OK (skipped=1)` |
| `check_launchers.py` | `MISSING = 0` |
| `kilit_denetimi.py` | `KILITLI_DEGISIKLIK = 0` |

```text
Ran 305 tests in 45.635s

OK (skipped=1)
```

Atlanan test `test_windows_uses_selector_event_loop_policy`. Test Windows’a özgü olduğu için macOS’ta atlanıyor.

## Yerel Demo kanıtları

MES, depo kökünden `"Baslaticilar/MES Web.command" demo` ile açıldı. macOS başlatıcısı sorunsuz çalıştı ve iki istasyon ekranı HTTP 200 döndürdü.

- [x] Kesim ekranı · `/istasyon/kesim` · HTTP 200 · [Ekran görüntüsü](B1.6-kesim.png)
- [x] Bantlama ekranı · `/istasyon/bantlama` · HTTP 200 · [Ekran görüntüsü](B1.6-bantlama.png)
- [x] `mosquitto_sub` çıktısında üç `BTN`, `DOWN`, `UP` dizisi

```text
sau/iot/giyotin/evt BTN|1
sau/iot/giyotin/evt DOWN|1
sau/iot/giyotin/evt UP|1
sau/iot/giyotin/evt BTN|2
sau/iot/giyotin/evt DOWN|2
sau/iot/giyotin/evt UP|2
sau/iot/giyotin/evt BTN|3
sau/iot/giyotin/evt DOWN|3
sau/iot/giyotin/evt UP|3
```

## İlk 48 saat kaydı

| Kart | Gerçek çalışma süresi | PR bekleme süresi | Kurulum sorunu ve sonuç |
|---|---|---|---|
| B1.6 | Aktif süre ayrıca ölçülmedi | PR #15, 14 Aralık 2026 15.30’da açıldı. İnceleme sürüyor. | Homebrew’un güncel yükleyicisi Intel Mac’te mimari kontrolünden geçmedi. MacPorts 2.12.7, imzası ve SHA-256 değeri doğrulanan macOS 15 paketiyle kuruldu. İlk katalog eşitlemesi rsync hatası verdi. Resmî HTTPS kataloğuyla eşitleme ve `python311` ile `mosquitto` kurulumu tamamlandı. Önceki kaynak ayarı `sources.conf.before-mes-b16` olarak yedeklendi. |

## B3.1-k · Mac ERPNext kurulumu

17 Aralık 2026: Docker Desktop Intel Mac'e kuruldu; `atolye-erpnext` ayrı Compose projesi olarak başlatıldı. `create-site` işlemi `Exited (0)` ile tamamlandı ve `http://127.0.0.1:8081/api/method/ping` `{"message":"pong"}` yanıtını verdi. Yönetici hesabıyla API üzerinden giriş, B3.2 betiklerinin çalıştırılması sırasında doğrulandı.

`01_kurulum_sihirbazi.py` ve `03_seed_atolye_hatti.py` iki kez çalıştırıldı; ikinci tur mevcut kayıtları `var` olarak tanıdı. Atölye şirketi, dört istasyon ve operasyon, üç renk için ürün ve BOM, stok girişi ve dört iş emri oluşturuldu. `MES-TEST` emri B3.7 için ayrılmıştır.

ERPNext masaüstü giriş sonrası açıldı: [Mac ekran görüntüsü](B3.1-k-erpnext.png).

### Windows örnek verisiyle karşılaştırma

17 Aralık 2026'da Mac'teki canlı kayıtlar, Zeynep'in [Windows B3.2 kabul kaydı](erpnext-dogrulama.md) ve ortak seed tanımıyla karşılaştırıldı:

| Kontrol | Mac sonucu | Windows kabul kaydı |
|---|---|---|
| Şirket | Atolye Konveyor · ATL · TRY · Türkiye | Aynı |
| Ürünler | 7 stok kalemi | 7 stok kalemi |
| BOM | 3 onaylı, operasyonsuz; her biri 1 renksiz kutu ve 2 renkli bant | 3 operasyonsuz BOM; kırmızı BOM içeriği aynı |
| Operasyon ve iş istasyonu | 4 operasyon, 4 iş istasyonu | 4 operasyon, 4 iş istasyonu |
| Açılış stoğu | 1 onaylı Material Receipt | 1 açılış stoğu kaydı |
| Örnek iş emirleri | 3 renk emri ve 3 kutuluk `MES-TEST`; tümü onaylı, üretim 0 | 4 örnek emir; `MES-TEST` 3 kutu, üretim 0 |
| `MES-TEST` stok kaydı | 0 iptal edilmemiş bağlı stok kaydı | 0 bağlı stok kaydı |

Windows'taki ek, tamamlanmış K6 iş emri ve Manufacture kaydı ayrı bir kabul denemesidir; başlangıç verisinin parçası olarak Mac'te oluşturulmadı. Windows ile karşılaştırma yayımlanmış kabul belgesine dayanır; Windows veritabanına doğrudan erişilmedi.

## B3.5 · Mac demo ERP provası

18 Aralık 2026'da PR #36'nın `7f219da` sürümü ayrı çalışma alanında yerel broker ve ERPNext ile `demo erp` kipinde denendi. Başlatıcı denetimi `MISSING = 0`; `sim erp` reddedildi. Üç ERP emri ve üç paket emri aynı kuyrukta görüldü. Ayrı bir deneme emri onaydan 1 saniye sonra geldi, iptalden 11,1 saniye sonra kuyruktan çıktı; diğer altı emir korundu. ERPNext kapatılınca durum `offline` oldu ve kuyruk korundu; yeniden açılınca bağlantı geri geldi.

Ayrı deneme emri `MFG-WO-2026-00006` kesimde başlatılıp ERPNext'te iptal edildi. Yaklaşık 15 saniye sonra uyarı göründü; yeni bantlama başlangıcı `409 ERP_IPTAL`, canlı giyotin sonucu olmadan kesimi bitirme `409 GIYOTIN_SONUC_BEKLENIYOR` döndürdü. [Kesim ekranı](B3.5-mac-kesim.jpg) ve [bantlama ekranı](B3.5-mac-bantlama.jpg).

Yerel broker kapalıyken paket yükleyicisi zaman aşımına uğradı; broker açıkken üç paket emri başarıyla yüklendi. Fiziksel giyotin bağlı değildi ve kesim yapılmadı; iptal sonrası ara stok aktarımı ve kapanış bu provada doğrulanmadı. Tabletlerdeki `GERÇEK` etiketi demo sürecinin ERPNext'e bağlı gerçek kipini ifade eder; uygulama ve veriler izole `logs/demo/` altındaydı.
Kuyruk iptali denemesinde 11,1 saniyede kuyruktan çıkan emir `MFG-WO-2026-00005` idi; yaklaşık 15 saniyede uyarı veren aktif emir ayrı bir kayıt olan `MFG-WO-2026-00006` idi. ERPNext baştan kapalıyken MES’in açılması ve kuyruğun korunması bu Mac provasında denenmedi; bu senaryo PR #25 kapsamındaki Python testlerinde yer alır.
