# Giyotin kartında ne var (B5.1, K3)

Durum: **TASLAK**. Atölye (Claude) yazdı, Zehra ve Ertunga hatta doğrular. Doğrulanmamış satırlar "?" ile işaretli.
Tarih: 16 Aralık 2026. Yöntem: yalnız okuma. Karta yükleme yok, `cmd` konusuna yayın yok, EEPROM okuma/yazma yok.

## B5.1 ek saha bilgileri

- Seviye dönüştürücü: Ertunga var dedi; gözle doğrulama bekliyor (?).
- Servo ve Nano ortak tek USB’den besleniyor; masa denemesinde çalışıyor. Ortak GND gözle doğrulanacak.
- Wi-Fi ve broker bilgisi eski kodda gömülü; yeni kodda secrets.h kullanılacak.
- SERVO_TEST_NO_BLADE yazılım modu MQTT dökümünde görüldü. Bıçağın fiziksel olarak bağlı olmadığı henüz doğrulanmadı (?). Servo/güç enerjilenmeden önce bıçağın sökülü olduğu fiziksel olarak doğrulanır.
- Bootloader türü ve mekanik güvenli açı aralığı bilinmiyor; yedek alınmadan yükleme yapılmaz.

Bu bilgiler aşağıdaki ilk taslaktaki aynı konulu açık soruları günceller.

## 1. Özet

| Soru | Cevap | Kaynak |
|---|---|---|
| Nano nedir? | Nano klon (ATmega328 sınıfı). Bootloader bilinmiyor; yapılandırılmış ayar nanoatmega328new + upload_speed = 57600; COM11’de avrdude -n imza okuma 57600 ve 115200’de senkron alamadı (Nano kendi kodunu yayınlıyor, reset düğmesiyle de olmadı). | Ertunga |
| ESP32 nedir? | ESP32-WROOM, 38 pinli geliştirme kartı | Ertunga |
| ESP32 Nano'ya bağlı mı? | Evet. ESP32 GPIO16 (RX2) ← Nano D1/TX, GPIO17 (TX2) → Nano D0/RX; 9600 baud | Ertunga (D0/D1 bağlı), `giyotin_esp/src/main.cpp:20-21` |
| Kaç buton var? | **İki**: D2 ve D3. `IKI_EL = true` | Ertunga, MQTT dökümü |
| Kartlarda hangi yazılım çalışıyor? | **Protokol 4** (eski, JSON ve oturum tabanlı). Plandaki sade kod (`NANO_READY DISARMED`, `IZIN`, `HB`) **yüklü değil** | MQTT dökümü |
| ESP32 kaynağı nerede? | eski depo, dal `at-zeze/pre-sql-two-station`, `giyotin_esp/src/main.cpp` (504 satır). Plan bu kodu taşımaz (karar 14) | repo |
| Nano (protokol 4) kaynağı nerede? | Aynı dal: `Giyotin_v2/Nano/GiyotinNano/GiyotinNano.ino` (801 satır) ve `Giyotin_kontrol/main.cpp` (protokol 4) | repo |
| Güvenli açı aralığı | Kartın kayıtlı ayarı: `home_angle=150`, `cycle_angle=0`, hız 150 °/sn. Mekanik olarak güvenli aralık ölçülmedi (?) | MQTT dökümü |

K3 cevabı: kartta protokol 4 var, iki buton bağlı (`IKI_EL = true`), ESP32 Nano'nun D0/D1'ine bağlı.

## 2. MQTT dökümü (yaklaşık 230 sn, `sau/iot/giyotin/#`)

Komut: `mosquitto_sub -h broker.emqx.io -t "sau/iot/giyotin/#" -v`. Ham döküm: Ertunga'nın masaüstü dosyası (`giyotin mosquitto log.txt`); repoya girmez.

| Konu | Adet | Aralık | İçerik |
|---|---|---|---|
| `sau/iot/giyotin/heartbeat` | 46 | ~5 sn | JSON: `state=online`, `wifi_connected`, `mqtt_connected`, `nano_connected`, `session_id`, `protocol=4`, `uptime_ms`, `rssi` (-49 … -56) |
| `sau/iot/giyotin/bridge/status` | 70 | ~5 sn (başlangıçta sık) | JSON: `queue_depth`, `dropped_publish=0`, `last_nano_rx_ms` |
| `sau/iot/giyotin/status` | 53 | ~5 sn | JSON, Nano durumu (aşağıda) |
| `sau/iot/giyotin/logs` | 19 | olay başına | JSON olaylar |

`evt`, `log` (tekil) ve `cmd` konuları görülmedi; kök altında `logs` (çoğul) kullanılıyor. Düz metin `STATE|...` satırı yok.

Açılışta görülen sıra:
1. `NANO_BOOT`: `BOOT|mode=SERVO_TEST_NO_BLADE|state=DISARMED|servo_pin=D9|protocol=4|cycle_seq=10`.
2. `status` ilk anda `nano_state=SESSION_REQUIRED` (ESP32 oturum kimliği üretip Nano'ya `ACK|SESSION` ile iletene kadar).
3. `NANO_ACK`: `ACK|SESSION|session_id=...`, sonra `NANO_PONG`: `PONG|mode=SERVO_TEST_NO_BLADE`.
4. Sonra `nano_state=PERMIT_REQUIRED` (MES izni bekliyor), `phase=IDLE`.

Tipik `status` yükü: `state=disabled`, `nano_ready=true`, `nano_armed=false`, `cycle_busy=false`, `permit_active=false`, `config_revision="1"`, `calibration_saved=true`, `home_angle=150`, `cycle_angle=0`, `servo_speed_dps=150`, `d2_pressed`, `d3_pressed`.

## 3. Buton denemesi (dökümün sonu)

Ertunga iki butona basıp bıraktı. Görülen olaylar: 5 `BUTTON_PRESSED`, 5 `BUTTON_RELEASED` (`button` = `D2` ya da `D3`), 6 `BUTTON_PAIR_REJECTED`.

- İki buton okunuyor; `BUTTON_PAIR_REJECTED` olayları iki el güvenliğini kanıtlamaz. İki el güvenliği B5.5 (j) ile doğrulanacak.
- İzin olmadığı için hiçbir basışta çevrim başlamadı (`nano_state` hep `PERMIT_REQUIRED`).

## 4. Çıkarımlar

- `IKI_EL = true` (B5.2). Donanımın yeterliliği B5.5 (j) kabulünde görülür.
- Cihaz bu hâliyle MES v2'nin giyotin kodunu (`STATE|`, `IZIN|1|wo=`, `HB`, `OK|UST=`) anlamaz; cihazın yazılımı B5.2 (Nano) ve B5.3 (ESP32) ile değiştirilecek. Değişikliğe kadar MES v2 giyotin kodu yalnız `fake_giyotin` ile denenir.
- Eski kodun ilgili davranışları (korunacak ya da bilerek bırakılacak): oturum ve izin numarası (bırakılacak, karar 14), EEPROM'da ayar kaydı (`calibration_saved`; B5.2 de EEPROM kullanır, aynı adresleri ezmeme kararı B5.2'de verilir), iki el şartı (korunur), `SERVO_TEST_NO_BLADE` yazılım modu (bıçağın sökülü olduğu fiziksel olarak henüz doğrulanmadı).
- Kartlarda yüklü kodun yedeği alındığına dair kayıt yok. B5.5'te yükleme günü Ertunga kural 16'ya göre yedeği alır (Nano'dan `avrdude` ile hex okuma ve ESP32 yedeği); yedek alınmadan üzerine yazılmaz.

## 5. Açık sorular (B5.2 derlemesini engellemez; B5.5'te kapanır)

1. Nano klonunun bootloader türü (eski 57600 / yeni 115200)? Mevcut `Giyotin_kontrol/platformio.ini` `nanoatmega328new` ve `upload_speed = 57600` kullanıyor. Bu ayarın gerçekten yüklediği doğrulanmadı. Yükleme yapmadan imza okuma COM11'de iki hızda sonuçsuz kaldı (bootloader'a girilemedi); bu denemeler türü kanıtlamaz ya da çürütmez. B5.5'te yedek alırken görülür.
2. Servonun mekanik olarak güvenli üst/alt açısı (ölçüm gerekir, motor gücü kapalı, bıçak yokken elle). Şu anki kayıtlı 150° / 0° güvenli sayılmaz, yalnız "kayıtlı ayar" olarak not edildi.
3. Wi-Fi ve broker bilgisi eski kodda gömülü; yeni kodda `secrets.h` kullanılacak. Repoya parola girmez. (Kapandı.)
4. Seviye dönüştürücü var (Ertunga beyanı); gözle doğrulama açık.
5. Servo ve Nano ortak tek USB’den besleniyor; masa denemesinde çalışıyor. Ortak GND ve hat gününde servo yükü altında davranış gözle/B5.5’te doğrulanacak.

## 6. Kart yazılımı güncellemesi (18 Aralık 2026)

Bu bölüm B5.1 ekinin istediği "kartlara hangi kaynaktan yüklendi" kaydıdır.

| Kart | Önce | Şimdi | Kaynak | Yükleme |
|---|---|---|---|---|
| Nano (COM11) | Protokol 4 (JSON, oturum) | `Giyotin_kontrol/izin` (sade metin, `IZIN`/`HB`, iki el) | PR #37, `20f654a` | 16 Aralık, PlatformIO env `nanoatmega328new_izin`, `upload_speed = 57600`, imza `0x1e950f`, 7594 bayt |
| ESP32 (COM12, ESP32-D0WD-V3 rev 3.1, MAC `38:18:2b:8a:d7:d8`) | Protokol 4 (JSON köprü) | `giyotin_esp` B5.3 köprüsü | PR #40, `1eae03a` | 18 Aralık, `esptool` 115200 baud, 756.560 bayt, `Hash of data verified`; kartı elle indirme moduna alma gerekti (`BOOT` basılı + `EN`, `--before no_reset`) |

- Eski kartlardaki kod (yedek = kaynak kaydı): Nano `Giyotin_kontrol/main.cpp` ve ESP32 `giyotin_esp/src/main.cpp`, dal `at-zeze/pre-sql-two-station`. Geri dönüş gerekirse bu kaynaklardan yeniden yüklenir; hex okuması alınmadı.
- `secrets.h` (Wi-Fi ve broker): Ertunga'nın bilgisayarında `giyotin_esp/src/secrets.h`; Git dışında (`giyotin_esp/.gitignore`), repoya girmez. Değerler `CPP/esp32.cpp`'deki atölye ağıyla aynı.
- Brokerda eski yazılımdan kalan retained `sau/iot/giyotin/bridge/status` mesajı var; yeni kod bu konuya yayın yapmaz.
- Tek besleme: tüm sistem (Nano ve servo dahil) ESP32'nin USB'sinden beslenir; ESP32 resetlendiğinde 5 V hattı kesilmez. Detay `giyotin-kabul.md`.
- Seviye dönüştürücü gerilim ölçümü Ertunga tarafından yapıldı (başarılı, 18 Aralık). 5. açık soru (servo yükü altında davranış): 9+ kesimde `boot=` değişmedi (reset yok), bıçaksız.
