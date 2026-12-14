# MQTT Konulari ve Konveyor Sozlesmesi

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7). Satir numaralari bu daldaki koda goredir.

- Kok: `sau/iot/mega/konveyor` (`mes_web/config.py:52`, `CPP/esp32.cpp:19-25`). Asagida `R` diye kisaltildi.
- Varsayilan broker: `broker.emqx.io:1883`, herkese acik bir broker (`mes_web/config.py:53-54`, `CPP/esp32.cpp:13`). Baslatici kiplerinde degisir: [../Baslaticilar/README.md](../Baslaticilar/README.md).
- Tum yayinlar QoS 0: mesaj kaybolabilir (`mes_web/mqtt_runtime.py:189`).
- Tarayici ekranlari MQTT'ye baglanmaz. MQTT'yi yalniz `mes_web` arka ucu kullanir.
- `mes_web` joker (`#`, `+`) kullanmaz; konulara tek tek abone olur (`mes_web/mqtt_runtime.py:77-80`, konu listesi `mes_web/config.py:175-189`).

## 1. Konu envanteri

| Konu | Yon | Yuk | Yayinlayan | Dinleyen | Retained | Kanit |
|---|---|---|---|---|---|---|
| `R/cmd` | MES -> ESP32 -> Mega | Duz metin komut | `mes_web` | ESP32 (Mega'ya aynen yazar) | Hayir | `mes_web/mqtt_runtime.py:184-191`; `CPP/esp32.cpp:265` |
| `R/status` | Mega -> ESP32 -> MES | `MEGA|STATUS|AUTO=..|STATE=..|CONVEYOR=..|...|QUEUE=..` + ESP32 eki `|BRIDGE_SEQ=n|BRIDGE_RX_MS=n` | ESP32 | `mes_web` (panel) | **Evet** | `CPP/mega.cpp:2186-2240`; `CPP/esp32.cpp:139-142`; `mes_web/parsers.py:124-146` |
| `R/logs` | Mega -> ESP32 -> MES | Diger her Mega satiri: `MEGA|<MODUL>|K=V|...` | ESP32 | `mes_web` (panel log, OEE durumu, Excel) | Hayir | `CPP/mega.cpp:1438-1454`; `mes_web/mqtt_runtime.py:110-117` |
| `R/heartbeat` | ESP32 -> MES | `online` (retained), `boot`, `ok` (10 sn'de bir); son vasiyet `offline` (retained) | ESP32 | `mes_web` | `online`/`offline` evet | `CPP/esp32.cpp:247-267`, `:361`; `mes_web/store.py:1123-1128` |
| `R/bridge/status` | ESP32 -> MES | `ESP32|BRIDGE|QUEUE=..|DROP_UART=..|RSSI=..|WIFI=0/1|MQTT=0/1|...` | ESP32 | `mes_web` | **Evet** | `CPP/esp32.cpp:155-185`; `mes_web/parsers.py:149-169` |
| `R/tablet/log` | dis kaynak -> MES | `...|Tablet|OEE|K:V...`, `...|Tablet|Ariza|K:V...` | Repoda yayinlayan yok (eski tablet/Node-RED kanali) | `mes_web` | - | `mes_web/mqtt_runtime.py:124-131`; `mes_web/parsers.py:311-371` |
| `R/vision/status`, `R/vision/tracks`, `R/vision/heartbeat` | Pi -> MES | JSON | Raspberry gozlemcisi (kullanilmiyor) | `mes_web` | - | `raspberry/observer/app.py:369-460`; `mes_web/mqtt_runtime.py:132-146` |
| `R/vision/events` | Pi -> MES | JSON olay | Raspberry | `mes_web` | - | `raspberry/observer/app.py:474`; `mes_web/mqtt_runtime.py:147-182` |
| `R/vision/clock_status` | Pi -> yerel arac | JSON | Raspberry | `mes_web` abone degil | Evet | `raspberry/observer/app.py:298-342` |
| `R/vision/time_sync` | arac -> Pi | JSON; `set_system_clock` ile Pi'nin sistem saatini degistirebilir | `raspberry/tools/publish_time_sync.ps1` | Raspberry | - | `raspberry/observer/app.py:342`; `raspberry/observer/system_clock.py:13` |

`mes_web`'in abone oldugu 9 konu: `status`, `logs`, `heartbeat`, `bridge/status`, `tablet/log`, `vision/status`, `vision/tracks`, `vision/heartbeat`, `vision/events`. `cmd`'ye abone olmaz (`mes_web/mqtt_runtime.py:77-80`).

Pick-to-light konulari bu repodan kaldirildi (2026-12-10, `c2f7059`). `mes_web` bu konulari hic kullanmiyordu.

Not: `mes_web` kalp atisinin icerigine bakmaz; `offline` vasiyeti bile "canli" sayilir (`mes_web/store.py:1123-1128`). Bkz. [BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) S10.

## 2. MES'in yayinladigi komutlar

| Komut | Ne zaman | Izin kontrolu | Kanit |
|---|---|---|---|
| Preset (`start`, `stop`, `rev`, `status`, `q`, `pickplace`, `cal x/k/s/m`) | Panel komut dugmesi | `publish_enabled` ve izinli liste | `mes_web/config.py:11-23`; `mes_web/app.py:1904-1943` |
| Elle yazilan her metin | Panel "manual" komut | `publish_enabled` ve `manual_command_enabled` | `mes_web/app.py:1919-1920`, `:1936` |
| `__reset_counts__` | Panel | MQTT'ye gitmez, yerelde sayaclari sifirlar (yine de `publish_enabled` ister) | `mes_web/command_policy.py:4-5`; `mes_web/app.py:1922-1933` |
| `start` | Kiosk "Sistemi Baslat" | `publish_enabled` | `mes_web/app.py:1620-1630` |
| `stop` | Kiosk "Ariza Bildir" | **Kontrol yok**: `read_only` kipte de yayinlanir | `mes_web/app.py:1355` |
| `epick <item_id>` | Yuksek guvenli kamera olayi (kamera kullanilmiyor) | **Kontrol yok** | `mes_web/oee_state.py:5662`; `mes_web/mqtt_runtime.py:161-163` |

Komut izinleri `MES_WEB_COMMAND_MODE` ile belirlenir: `read_only` (hicbir komut), `preset_live` (yalniz preset), `full_live` (preset + elle) (`mes_web/store.py:1249-1268`). Varsayilan `full_live` (`mes_web/config.py:58`).

## 3. Mega'nin anladigi komutlar

Mega tum girdiyi kucuk harfe cevirir (`CPP/mega.cpp:2158`). Ayrisma `CPP/mega.cpp:2352-2579`.

| Komut | Etki | Sinir |
|---|---|---|
| `help`, `status` | Yardim metni / durum paketi | - |
| `q` | Tek seferlik renk testi (otomatik kipte engelli) | - |
| `start`, `stop`, `rev` | Otomatik kip ac/kapat, bant yonu | - |
| `speed N` | Bant PWM | 0-255 |
| `t N`, `center N`, `settle N` | Zamanlamalar (ms) | 500-20000, 0-1500, 0-2000 |
| `smove N`, `sspeed N`, `shold 0/1`, `sstop` | Step motor | `smove` icin ust sinir yok |
| `pickplace`, `epick N` | Robot kol dongusu / erken alma | - |
| `servo a b c d`, `s1..s4 a` | Servo acilari | 0-180 |
| `cal reset/show/r/k/y/s/b/m/x` | Renk kalibrasyonu | Sira onemli |

Kaynak tablo: Atolye'nin `plan-haberlesme-fiziksel.md` 1.2; satirlar bu belge icin `CPP/mega.cpp:2352` ve `:2293` uzerinden yeniden kontrol edildi.

## 4. MES'in anladigi Mega cumleleri

`mes_web/parsers.py:172-233`. Anahtarlardan biri degisirse sayac sessizce durur.

| Cumle | MES olayi | Mega'da |
|---|---|---|
| `MEGA|TCS3200|STATE=MEASURING|...|FINAL=..` | `measurement_decision` | `CPP/mega.cpp:2931-2937` |
| `MEGA|AUTO|QUEUE=ENQ|ITEM_ID|MEASURE_ID|COLOR|...` | `queue_enq` | `CPP/mega.cpp:3036` |
| `MEGA|AUTO|EVENT=ARM_POSITION_REACHED` | `arm_position_reached` | - |
| `MEGA|AUTO|EVENT=PICK_EARLY_REJECT|REASON=..` | `pick_command_rejected` | - |
| `MEGA|AUTO|EVENT=PICKPLACE_DONE|ITEM_ID|COLOR` | `pickplace_done` (tamamlama) | `CPP/mega.cpp:1545` |
| `MEGA|AUTO|EVENT=PICKPLACE_RETURN_DONE` | `pickplace_return_done` | - |
| `MEGA|ROBOT|PICKPLACE=START` / `=DROP_REACHED` | `pickplace_started` / `pick_drop_reached` | - |
| `MEGA|ROBOT|EVENT=RELEASED` | `pick_released` (tamamlama) | `CPP/mega.cpp:471` |
| `MEGA|ROBOT|EVENT=RETURN_STARTED` / `=RETURN_REACHED` | kol donusu | - |

## 5. Gelecek ad alanlari (plan, kodda yok)

- Yeni istasyonlar kendi kokunu kullanir, ornek `sau/iot/giyotin/` (`cmd`, `evt`, `status`, `heartbeat`). Konveyor kokune yazmaz, ondan okumaz.
- SIM kip ayri surec, kok `sau/iot/sim/...` (broker `broker.emqx.io`). Gercek surec `sau/iot/sim/...`'e abone olmaz; SIM araclari yalniz `sau/iot/sim/...`'e yayin yapar, gercek koklere yapmaz ([../AGENTS.md](../AGENTS.md), [KARARLAR.md](KARARLAR.md) K20).

## 6. Dokunulmaz sozlesme (D1-D11, ozet)

Ayrinti ve gerekce: Atolye'nin `plan-haberlesme-fiziksel.md` bolum 2 (repo disi belge). Degisiklik ayri karar, ayri PR ve sahada 10 dakikalik deneme ister.

| Kod | Dokunulmaz | Kodda nerede |
|---|---|---|
| D1 | Bolum 1'deki tum `R/...` konu dizgileri, harf harf | `mes_web/config.py:175-189`; `CPP/esp32.cpp:19-25` |
| D2 | `status` ve `bridge/status` retained; `heartbeat` vasiyeti `offline` retained | `CPP/esp32.cpp:139-142`, `:182`, `:247` |
| D3 | Mega <-> ESP32 seri hat: 57600 8N1, satir sonu `\n` | `CPP/mega.cpp:2293`; `CPP/esp32.cpp:325` |
| D4 | Bolum 3'teki komut sozdizimi ve sinirlari; izinli preset listesi | `CPP/mega.cpp:2352-2579`; `mes_web/config.py:11-23` |
| D5 | Bolum 4'teki cumle anahtarlari (`QUEUE=ENQ`, `EVENT=PICKPLACE_DONE`, `EVENT=RELEASED`, `ITEM_ID`, `MEASURE_ID`, `COLOR`, `STATE=MEASURING|FINAL=`) | `mes_web/parsers.py:172-233` |
| D6 | `MEGA|STATUS|` onekli satirin `status`'a yonlendirilmesi ve `ESP32|BRIDGE|` anahtarlari | `CPP/esp32.cpp:139`; `mes_web/parsers.py:124-169` |
| D7 | REST/WS yollari, WS mesaj tipleri, `module_id=konveyor_main` | [MODUL-HARITASI.md](MODUL-HARITASI.md) 2.2 |
| D8 | `station1`/`station2` kimlikleri, durum dosyasi JSON'u (surum 6), Excel sayfa adlari ve sutun sirasi. Yeni alan eklenir, mevcut alan silinmez | `mes_web/oee_state.py:99-235`; `mes_web/excel_runtime.py:100-111` |
| D9 | `ITEM_ID` Mega'dan gelen tamsayi; `0`/`-` bos | `mes_web/parsers.py:41-45` |
| D10 | `CPP/mega.cpp` degismez (planlanan guvenlik yamasi haric) | - |
| D11 | Istemci kimlikleri: `ESP32_<mac>`, `mes-web-live-<host>-<pid>`. Ayni kimlikle iki istemci birbirini duser | `CPP/esp32.cpp:240`; `mes_web/config.py:39-41` |
