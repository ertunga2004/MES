# B1.6 · Zeynep’in Windows ortam provası

14 Aralık 2026 · `v2/zeynep/B1.6` · Taban `b2f9fa0` (`v2-taban-44-gb2f9fa0`)

| Ölçüm | Sonuç |
|---|---|
| İşletim sistemi | Windows 26H2, derleme 26300.10251, x64 |
| K4 · RAM ve boş disk | 15,73 GiB kullanılabilir fiziksel RAM, C: sürücüsünde 244,9 GiB boş alan. 8 GB RAM ve 10 GB disk eşiği karşılandı. |
| K5 · Haftalık kapasite ve hat günleri | Salı ve cuma, günde 3–4 saat, haftada yaklaşık 6–8 saat. Zehra ile ortak gün cuma. H1 tarihi Ertunga’yla kesinleştirilecek. |
| K17 · Python | Proje `.venv` ortamında CPython 3.11.18. |
| K17 · Yerel MQTT | Mosquitto 2.1.4, `127.0.0.1:18883`. |

## Test ve denetimler

```text
Ran 305 tests in 52.562s

OK
```

| Kontrol | Sonuç |
|---|---|
| `tools/check_launchers.py` | `MISSING = 0` |
| `tools/kilit_denetimi.py` | `KILITLI_DEGISIKLIK = 0` |

## Demo kanıtları

MES `Baslaticilar\MES Web.cmd demo` ile başlatıldı. Kesim (`/istasyon/kesim`) ve bantlama (`/istasyon/bantlama`) sayfaları HTTP 200 döndürdü.

- [Kesim ekranı](B1.6-zeynep-kesim.png)
- [Bantlama ekranı](B1.6-zeynep-bantlama.png)

Ekranlardaki `GERCEK` rozeti `MES_WEB_KIP` varsayılanını gösteriyor. Başlatıcı Demo kipinde MQTT’yi `127.0.0.1:18883` ile sınırlar, MES komut yayınını kapatır ve prova çıktılarını `logs/demo/` altında tutar.

Yerel brokerda `mosquitto_sub` ile sahte giyotinden üç kesimin olay dizisi doğrulandı.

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

| Kart | Çalışma ve bekleme süresi | Kurulum sorunu ve çözüm |
|---|---|---|
| B1.6 | Tam test paketi 52,562 sn sürdü. Toplam aktif süre ayrıca kronometrelenmedi. PR bekleme süresi açılış ve birleşme zamanlarından ölçülecek. | Hazır Python 3.11 ortamı bulunamadı. Çalışma alanına CPython 3.11.18 kuruldu ve depo bağımlılıkları `.venv` içine yüklendi. Mosquitto’nun Windows paketi çalışma alanına çıkarılıp yerel broker olarak çalıştırıldı. |
