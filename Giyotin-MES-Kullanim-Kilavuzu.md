# Giyotin–MES kullanım ve entegrasyon kılavuzu

**Hedef okuyucu:** ESP32–Nano kartlarını MES’e bağlayacak geliştirici  
**Protokol:** Giyotin ESP32/Nano firmware `protocol=4`  
**Durum:** Bıçaksız servo test prototipi

Bu kılavuz, ESP32’yi MES’e bağlayıp MES’in çalışma izniyle Giyotin çevrimini nasıl kontrol edeceğini anlatır. Önceki entegrasyon belgesindeki `START`, `STOP`, `enabled`, `shift_open` ve `order_active` komut biçimi güncel ESP32 firmware’iyle uyumlu değildir. Güncel firmware, oturum kimliğiyle birlikte artan sayısal `permit_id` ve `permit: 1/0` bekler.

> **Donanım kapsamı:** Depodaki Nano firmware’i `SERVO_TEST_NO_BLADE` modundadır; bıçak bağlı değildir. İki buton, yazılımın çevrimi başlatma koşuludur ve sertifikalı makine emniyeti ya da acil durdurma devresi değildir. Bu kılavuz üretim makinesini çalıştırma veya emniyet onayı yerine geçmez.

## 1. Sistem davranışı

```text
MES vardiyası ve aktif iş emri
            │
            ├── izin ver / izni kaldır (permit)
            ▼
        MQTT broker
            │
            ▼
       ESP32 köprüsü ── UART 9600 ── Nano
                                       │
                                       ├── izin geçerli mi?
                                       ├── iki buton uygun sürede basıldı mı?
                                       └── tek servo çevrimi
```

- **MES** vardiya ve iş emri durumuna göre izin kararını verir; operatör, hedef ve sayaç bilgisini tutar.
- **ESP32** MQTT ile Nano arasındaki köprüdür. Oturum kimliği üretir, izin mesajını seri hatta iletir ve Nano durum/olaylarını MES’e yayımlar. Tek başına iş emri kararı vermez.
- **Nano** geçerli izni, hazır durumunu ve iki fiziksel butonun eşzamanlı basılmasını denetler. Her `permit: 1` en fazla **bir** servo çevrimine izin verir; çevrim başlayınca bu izin tüketilir.
- MES’in izni olmadan butonlar çevrim başlatamaz. MES izni de kendi başına çevrimi başlatmaz; operatörün iki butonu kullanması gerekir.

## 2. Bağlantı bilgileri

| Ayar | Güncel değer |
|---|---|
| Test MQTT broker | `broker.emqx.io:1883` |
| MQTT taşıması | TCP |
| Topic kökü | `sau/iot/giyotin` |
| ESP32 → Nano UART | 9600 baud, ESP32 GPIO16 RX2 / GPIO17 TX2 |
| Nano UART | D1/TX → ESP32 RX2; D0/RX ← ESP32 TX2 |
| Butonlar | Nano D2 ve D3, `INPUT_PULLUP`, aktif düşük |
| Servo sinyali | Nano D9 |

ESP32’nin Nano’ya giden UART hattında uygun seviye dönüştürücü ve ortak GND gerekir. Nano D0/D1 USB seri hattıyla paylaşıldığından, kartlar arası UART bağlıyken Nano’ya USB üzerinden firmware yüklemeyin. Wi-Fi kimlik bilgileri ESP32’de `include/secrets.h` dosyasına konur; bu dosya depoya eklenmemelidir.

`broker.emqx.io` ortak, kimlik doğrulamasız test broker’ıdır. Yalnızca sentetik test emriyle kullanın. Gerçek istasyon devreye alınırken broker ve erişim güvenliği kuruma/istasyona özel ayarlanmalıdır.

### ESP32 ve Nano için gerekenler

| Bileşen | Gereken bilgi / koşul | Nereden gelir, ne işe yarar |
|---|---|---|
| ESP32 | Wi-Fi SSID ve parola | `giyotin_esp/include/secrets.h` içinde yerel olarak tanımlanır; ESP32 ağa bağlanır. |
| ESP32 | MQTT broker adresi ve portu | Firmware’de şu an `broker.emqx.io:1883`; gerçek kurulumda MES/broker ayarıyla aynı olmalıdır. |
| ESP32 | Topic kökü | `sau/iot/giyotin`; komut ve telemetri topic’leri bu kökün altındadır. |
| ESP32 | UART baud ve pin eşleşmesi | 9600 baud; GPIO16/RX2 Nano TX’ten alır, GPIO17/TX2 Nano RX’e yollar. |
| ESP32 | Nano UART elektrik seviyesi ve ortak GND | Seviye dönüştürücüyle uyumlu seri bağlantı gerekir; yanlış seviye karta zarar verebilir veya haberleşmeyi bozabilir. |
| ESP32 → MES | Canlı `session_id` | ESP32 her MQTT oturumu açılışında üretip heartbeat’te yayımlar. MES izin/kalibrasyon yazma komutuna aynen koyar. |
| MES → ESP32 | Artan `permit_id` ve `permit: 1/0` | `1` tek çevrim izni verir; `0` izni kapatır. İzin ve kalibrasyon numaraları aynı artan sıra alanını paylaşır. |
| Nano | `SESSION` ve `PERMIT` seri komutları | ESP32, oturum açınca `SESSION|<session_id>`; izin için `PERMIT|<session_id>|<permit_id>|<0-or-1>` yollar. |
| Nano | İki buton girişi | D2 ve D3, `INPUT_PULLUP`/aktif düşük. Geçerli çift için iki basış varsayılan 500 ms içinde eşleşmeli; çevrimden önce iki buton bırakılmış olmalı. |
| Nano | Servo ve beslemesi | Sinyal D9’dadır. Servo beslemesi uygun harici kaynaktan sağlanmalı ve GND ortaklanmalıdır. |
| Nano | Çalışma ayarı ve kalibrasyon | Firmware’de varsayılan çevrim 2000 ms, buton penceresi 500 ms; açı/hız `CALIBRATE` ile ayarlanabilir. Kalibrasyon sınırları ve bıçaksız prototip sınırlaması Bölüm 6’dadır. |
| MES | Aktif iş emri, hedef ve sayaç | ESP/Nano mevcut firmware protokolünde bu iş emri alanlarını taşımıyor; MES kendi kalıcı durumunda tutar ve izin/çevrim olayını doğru emirle eşler. |

Bu tabloda ESP32’nin ağ ve köprü ayarlarıyla Nano’nun yerel çevrim koşulları ayrılmıştır. Nano’ya iş emri adı veya kutu hedefi gönderilmez; Nano yalnız oturum/izin, buton, çevrim ve servo durumunu yönetir.

## 3. MQTT topic’leri

| Topic | Yön | Retain | Kullanım |
|---|---|---:|---|
| `sau/iot/giyotin/cmd` | MES → ESP32 | Hayır | İzin, izin kaldırma, `PING`, `STATUS`, kalibrasyon ve olay onayı komutları |
| `sau/iot/giyotin/status` | ESP32 → MES | Evet | Nano’nun anlık durumu, butonlar, çevrim ve servo bilgisi |
| `sau/iot/giyotin/logs` | ESP32 → MES | Hayır | ACK/NACK, çevrim olayları, açılış ve ret bildirimleri |
| `sau/iot/giyotin/heartbeat` | ESP32 → MES | Evet | ESP32 bağlantısı, canlı `session_id` ve `protocol: 4`; yaklaşık 5 saniyede bir |
| `sau/iot/giyotin/bridge/status` | ESP32 → MES | Evet | Wi-Fi/MQTT/Nano bağlantısı, UART verisinin yaşı ve yayın kuyruğu; yaklaşık 10 saniyede bir |

MES backend’i beş topic’e abone olmalıdır. `status`, `logs`, `heartbeat` ve `bridge/status` JSON mesajları Giyotin işleyicisine yönlendirilmelidir. Tarayıcı/Kiosk MQTT broker’a doğrudan yazmamalı; kontrol istekleri MES backend’ine gitmelidir.

ESP32 telemetrisinde `nano_connected: true`, `wifi_connected: true` ve `mqtt_connected: true` görülmeden yazma komutu göndermeyin. `session_id` değerini yalnızca canlı heartbeat’ten okuyun. ESP32 MQTT bağlantısını yeniden kurduğunda yeni bir `session_id` üretir; önceki oturuma ait izin komutları geçersiz olur.

## 4. İzin komutu: güncel sözleşme

ESP32’nin kabul ettiği kontrol yükü aşağıdaki alanları kullanır:

```json
{
  "action": "PERMIT",
  "session_id": "heartbeat-mesajindan-guncel-oturum",
  "permit_id": 101,
  "permit": 1
}
```

- `session_id`: ESP32’nin `heartbeat` mesajındaki güncel oturum değeri.
- `permit_id`: Pozitif tam sayı. Aynı ESP32 oturumunda daha önce kullanılan en büyük izin/kalibrasyon numarasından büyük olmalıdır. Her yeni izin veya izin kaldırma işleminde bir artırın. Backend yeniden başlasa bile aynı oturum için numarayı geriye almayın.
- `permit`: JSON sayısı `1` (tek çevrim izni) veya `0` (izni kaldır). Boolean `true/false` değil, tam sayı gönderin.
- `action`: İzin mesajında `PERMIT` kullanın. ESP32’de özel sorgu eylemleri `PING`, `STATUS` ve `CALIBRATE`’tır.
- Mesajı `cmd` topic’ine QoS 0 ve `retain=false` ile yayınlayın.

İzni kaldırma örneği:

```json
{
  "action": "PERMIT",
  "session_id": "heartbeat-mesajindan-guncel-oturum",
  "permit_id": 102,
  "permit": 0
}
```

### Tek çevrim izin sırası

1. MES vardiyanın açık, ilgili iş emrinin aktif, istasyonun çevrimiçi/hazır ve hedefin tamamlanmamış olduğunu doğrular.
2. MES, yeni ve artan `permit_id` ile `permit: 1` gönderir.
3. MES `logs` içindeki `NANO_ACK` olayında `nano_line` alanının `ACK|PERMIT|permit_id=101|permit=1` olduğunu ve `status.permit_active: true` değerini doğrular. Yalnız MQTT publish başarısı yeterli onay değildir.
4. Nano `WAIT_RELEASE` durumundaysa iki butonun da bırakılması beklenir. Ardından iki butonun basışları varsayılan 500 ms pencerede eşleşirse bir çevrim başlar.
5. Nano çevrim başlarken izni tüketir; çevrim bitince `CUT_DONE` olayı yollar. Yeni çevrim için MES yeni bir `permit_id` ile tekrar `permit: 1` vermelidir.
6. Operatör durdurduğunda, iş emri/ vardiya kapanınca veya hedefe ulaşılınca MES artan `permit_id` ile `permit: 0` yayınlar. Kapanıştan sonra `status.permit_active: false` durumunu izler.

Nano izin süresi 15 saniyedir. Bu süre içinde geçerli buton çifti gelmezse izin zaman aşımına uğrar; `permit_active` false olur. Yeniden denemede yeni bir `permit_id` kullanın. ESP32 veya Nano yeniden başlatıldığında eski izne güvenmeyin; canlı oturum ve Nano durumu yeniden doğrulanıp MES tarafından taze izin verilmelidir.

`permit_id` izni numaralandırır, iş emri numarası değildir. ESP32/Nano’nun mevcut MQTT yüklerinde iş emri `job_id`, iş hedefi veya sayaç taşınmıyor. MES aktif iş emri bağlamını kendisi tutmalı ve olayları bu bağlamla ilişkilendirmelidir. İş emri değişince önce eski izin kapatılmalı; yeni emir için MES’in başlatma koşulları yeniden doğrulanmalıdır.

## 5. Durum ve olayların MES’te işlenmesi

Örnek `status` mesajı:

```json
{
  "device": "giyotin_nano",
  "state": "waiting_for_buttons",
  "nano_ready": true,
  "nano_armed": true,
  "cycle_busy": false,
  "permit_active": true,
  "nano_state": "READY",
  "phase": "IDLE",
  "d2_pressed": false,
  "d3_pressed": false,
  "config_revision": "1",
  "uptime_ms": 123456
}
```

`state` MES ekranındaki cihaz görünümünü, `nano_state` Nano’nun gerçek kontrol durumunu verir. Başlıca `nano_state` değerleri:

| Değer | Anlamı |
|---|---|
| `SESSION_REQUIRED` | ESP32’den oturum bekleniyor |
| `CONFIG_REQUIRED` | Nano’da geçerli çalışma ayarı yok |
| `PERMIT_REQUIRED` | Geçerli çalışma izni yok |
| `WAIT_RELEASE` | Yeni çevrim öncesi iki butonun da bırakılması gerekiyor |
| `WAIT_SECOND_BUTTON` | İlk buton algılandı, eşleşen ikinci buton bekleniyor |
| `READY` | İzin geçerli, yeni buton çifti bekleniyor |
| `CYCLE_RUNNING` | Servo çevrimi sürüyor |
| `EVENT_PENDING` | Tamamlanan çevrim olayı MES onayı bekliyor |
| `CYCLE_UNCERTAIN` | Reset/kesinti nedeniyle çevrim sonucu kesinleştirilemiyor; operatör/MES uzlaştırması gerekli |

MES sayaçlaması:

- `CUT_START` çevrim başlatma telemetrisidir; üretim tamamlandı sayılmaz.
- `CUT_DONE` tek bir tamamlanmış çevrimi bildirir. Tekilleştirme için `event_id` kullanın. Olay kimliği oturum ve izin kimliğinden türetilir.
- `CYCLE_UNCERTAIN` otomatik olarak tamamlandı veya başarısız kabul edilmemeli; fiziksel/operatör uzlaştırması yapılmadan yeni çevrime izin verilmemelidir.
- Nano olaylarında iş emri kimliği ve `completed_count` bulunmaz. Backend, olayı o anda aktif olan iş emriyle ilişkilendirip sayacı kalıcı tutmalıdır. Gecikmiş olayları doğru emre bağlamak için permit→iş emri eşlemesini izin gönderildiğinde saklayın.
- `event_pending: true` olduğunda Nano tamamlanma olayını tekrar yayımlayabilir. `logs` mesajını güvenilir şekilde kaydedince MES, aynı `cmd` topic’ine bağımsız `event_ack_id` alanıyla ACK komutu göndermelidir:

```json
{
  "session_id": "heartbeat-mesajindan-guncel-oturum",
  "event_ack_id": "olaydan-alinan-event_id"
}
```

Bu onay yalnızca olayın Nano günlüğündeki kaydını kapatır; yeni çevrim izni vermez. Yeni çevrim için ayrıca artan `permit_id` ile `permit: 1` gerekir. `event_ack_id` gönderirken komutta `permit` alanı olmayabilir.

Olayların yanında `at_uptime_ms` ESP32 açılışından itibaren geçen süredir, dünya saati değildir. MES alım anını kendi UTC zaman damgasıyla saklamalıdır. `bridge/status.dropped_publish` artarsa olası telemetri kaybı olarak ele alın; Nano `STATUS` sorgusu gönderip operatör/kalıcı olay kayıtlarıyla sayaç uzlaştırması yapın.

## 6. Sorgu, kalibrasyon ve hata yanıtları

Durum sorgusu ve ping, oturum gerektirmeyen okuma komutlarıdır:

```json
{"action":"STATUS"}
```

```json
{"action":"PING"}
```

Yanıtlar sırasıyla retained `status` mesajı ve `logs` üzerindeki `NANO_PONG` olayıdır.

Servo kalibrasyonu yalnız çevrim çalışmıyorken yapılmalıdır. Bu komut da canlı oturum ve artan bir `command_id` gerektirir:

```json
{
  "action": "CALIBRATE",
  "session_id": "heartbeat-mesajindan-guncel-oturum",
  "command_id": 103,
  "home_angle": 150,
  "cycle_angle": 0,
  "servo_speed_dps": 150
}
```

`home_angle` ve `cycle_angle` birbirinden farklı, 0–180 aralığında tam sayı; `servo_speed_dps` 5–360 aralığında tam sayıdır. ESP32’nin permit ve kalibrasyon komutları aynı `lastCommandId` dizisini paylaşır; `permit_id` ile `command_id` arasında **ortak artan sayaç** kullanın. Kalibrasyon onayı `logs` içindeki `NANO_ACK` / `ACK|CALIBRATE|revision=...` ve `status` içindeki ayar değerleriyle doğrulanır. Kalibrasyon EEPROM’a yazılır.

Başlıca retler `logs` üzerinde görünür:

| Olay / neden | Yapılacak işlem |
|---|---|
| `COMMAND_REJECTED`, `SESSION_SEQUENCE_OR_NANO` | Güncel heartbeat’ten `session_id` alın; Nano bağlantısını ve artan komut numarasını kontrol edin. |
| `COMMAND_REJECTED`, `PERMIT_FIELD_REQUIRED` | `permit` alanının `0`/`1` sayısı olarak verildiğini doğrulayın. |
| `COMMAND_REJECTED`, `INVALID_OR_OLD_PERMIT` | Oturumdaki en son komut numarasını bulun ve daha büyük yeni numara kullanın. |
| `NANO_COMMAND_REJECTED` | `nano_line` içindeki `NACK` nedenini okuyun; `CYCLE_BUSY`, `EVENT_PENDING`, `CONFIG_REQUIRED` gibi durumları giderin. |
| `NANO_BOOT` | Nano yeniden başlamıştır. Durumu ve sayaç uzlaştırmasını yapın; eski izni tekrar kullanmayın. |

İstasyon başına aynı anda tek yazma komutu kaynağı kullanın. MES entegrasyonu sırasında test konsolunu yalnızca gözlem için kullanın; test ekranından komut gönderecekseniz MES yazma yayınını durdurun. Aynı `permit_id` ile farklı `permit` değerini tekrar yollamak Nano’da çakışma retine yol açar.

## 7. Operatör akışı

Operatör arayüzünde izni doğrudan açan bir düğme yerine MES iş akışını izleyin:

1. İstasyon çevrimiçi ve Nano hazır olmalı.
2. Operatör vardiyayı açar.
3. Operatör MES’te iş emrini başlatır; MES iş emri/ürün reçetesinden hedef çevrim sayısını hesaplar.
4. Giyotin kontrolünde **Başlat** onayı alınır. Backend bu iş emrine ait izni verir. ESP/Nano ACK’i gelene kadar arayüz “izin bekleniyor” göstermelidir.
5. Operatör iki butonu birlikte kullanır. Her çift en çok bir çevrim üretir. MES her tamamlanmış çevrimi `event_id` ile tekilleştirip sayar; sonraki çevrim öncesi yeni tek-çevrim izni verir.
6. Duraklatma veya durdurmada MES izni kaldırır. Devam için operatör onayı ve yeni izin gerekir.
7. Hedefe ulaşınca veya iş emri/ vardiya kapanınca yeni izin verilmez; kalan aktif çevrim varsa Nano’nun bildirdiği sonuç uzlaştırılır.

Arayüzde “izin verildi” göstergesi `NANO_ACK` ve güncel Nano durumuyla doğrulanmalı. MQTT yayınının başarıyla kuyruğa alınması, fiziksel cihazın izni aldığını göstermez.

## 8. MES geliştiricisi için uygulama sırası

1. Giyotin topic ağacını MES yapılandırmasına ekleyin; beş topic’e abone olun ve JSON ayrıştırıcıyı ayrı Giyotin işleyicisine bağlayın.
2. `heartbeat` içinden canlı `session_id` alın; cihaz çevrimiçi olma kararını taze heartbeat/bridge telemetrisi ve `nano_connected` ile verin.
3. MES’te kalıcı, oturum bazında sıfırlanan fakat aynı oturum içinde geriye gitmeyen bir komut sayacı tutun. ESP32 her MQTT oturumunda `lastCommandId=0` ile başlar; yeni oturumdaki ilk numara pozitif olabilir.
4. İzin kararını vardiya, aktif iş emri, hedef ve cihaz hazır olma koşullarına bağlayın. İzin kimliğini iş emriyle eşleyin.
5. İzin komutunu `permit: 1/0` formatında, `retain=false` yayınlayın. Başlatma ve iptal ACK’lerini bekleyen durum olarak gösterin.
6. `CUT_DONE` olayını `event_id` ile tekilleştirin, kalıcı MES kaydını yazdıktan sonra `event_ack_id` gönderin. Her olay `job_id` taşımadığından, olayın geldiği andaki permit→iş emri eşlemesini kullanın.
7. Bir sonraki çevrim için yeni permit numarası üretin. Hedefe, duraklatmaya, vardiya kapanışına, bağlantı/reset hatasına veya belirsiz çevrim olayına göre izni kapatın.

### Mevcut MES koduyla uyumluluk notu

Depodaki güncel `giyotin_esp/src/main.cpp` protokol 4 biçiminde `session_id`, `permit_id`, `permit` bekliyor. Buna karşılık `mes_web/giyotin_runtime.py` şu anda eski `enabled`, `action`, `command_id`, `job_id`, sayaç ve reçete alanlarını üretiyor; bu yük ESP32’nin permit alanı gereksinimini tek başına karşılamıyor. Ayrıca mevcut Nano olay JSON’unda `job_id`/`completed_count` alanları yokken mevcut MES sayım mantığının bir kısmı bunları bekliyor. Arkadaşın MES–ESP32 entegrasyonunu tamamlarken bu iki tarafı aynı sözleşmeye uyarlamalı; bu nedenle yukarıdaki permit ve olay akışı entegrasyon hedefidir, mevcut uygulamanın bugün uçtan uca doğrulandığı iddiası değildir.

## 9. Bıçaksız kabul kontrolü

| Kontrol | Beklenen sonuç |
|---|---|
| Cihaz açılışı | `heartbeat.protocol=4`, güncel `session_id`, `nano_connected=true` ve taze bridge durumu |
| `PING` ve `STATUS` | `NANO_PONG` ve güncel retained Nano status |
| `permit: 0` | `ACK|PERMIT|...|permit=0`; `status.permit_active=false` |
| Artan yeni ID ile `permit: 1` | Eşleşen `ACK|PERMIT|...|permit=1`; Nano `WAIT_RELEASE` veya `READY` |
| Tek butona basıp bırakma | Çevrim başlamaz ve sayaç artmaz |
| İki buton geçerli zaman penceresinde | Bir `CUT_START`, bir `CUT_DONE`; izin tüketilir |
| Aynı `CUT_DONE` tekrar gelişi | MES `event_id` tekilleştirmesi nedeniyle tek kayıt; `event_ack_id` sonrası olay pending olmaktan çıkar |
| Aynı oturumda eski/tekrarlanan ID veya farklı oturum | Ret; Nano izni açılmaz |
| İzin 15 saniye içinde kullanılmaz | İzin zaman aşımına uğrar; yeni denemede yeni ID gerekir |
| Nano reseti veya `CYCLE_UNCERTAIN` | Otomatik çevrim izni yok; sayaç/sonuç uzlaştırmasından sonra yeni izin |

## 10. Kaynak dosyalar

- ESP32 MQTT/UART köprüsü: `giyotin_esp/src/main.cpp`
- ESP32 derleme ve test konsolu notları: `giyotin_esp/README.md`
- Protocol 4 Nano çevrimi ve izin denetimi: `Giyotin_kontrol/main.cpp`
- MES Giyotin durum yöneticisi: `mes_web/giyotin_runtime.py`
- MQTT topic ayarları: `mes_web/config.py`
- Eski referans belge: `MES-Entegrasyon/Giyotin-MES-Entegrasyon-Belgesi.md`

### Nano derleme hedefleri

`Giyotin Kontrol.cmd`, eski `ARM` / `DISARM` seri komutlarını kullanan `Giyotin_kontrol/pc_app/cli.py` uygulamasını açar. Varsayılan PlatformIO hedefi `nanoatmega328new`, bu akışın `Giyotin_kontrol/src/main.cpp` kaynağını derler. MES Protocol 4 için ayrı hedef kökteki `Giyotin_kontrol/main.cpp` kaynağını derler. Depo kökünden şu komutu çalıştırın.

```powershell
pio run --project-dir Giyotin_kontrol -e nanoatmega328new_protocol4
```

Komut yalnızca derleme yapar. Fiziksel Giyotin komutları MES başlatıcısında varsayılan olarak kapalıdır.
