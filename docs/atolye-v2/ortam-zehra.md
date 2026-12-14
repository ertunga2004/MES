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
