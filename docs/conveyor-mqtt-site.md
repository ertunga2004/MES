# Konveyörün saha MQTT bağlantısı

Konveyör tableti `18785`, MES ana paneli `18780` portunda çalışır. Fiziksel komut akışı MES → MQTT → ESP32 → UART → Arduino Mega şeklindedir. MQTT konu kökü `sau/iot/mega/konveyor`. Başlatma ve durdurma, Mega’nın komut kaydı ile ardından gelen hat durumu üzerinden doğrulanır. Başlat onayı otomatik modun kabul edildiğini bildirir. Bant durumu kioskta ayrı gösterilir. Bağlantı koptuğunda veya durum verisi eskidiğinde önceki onay temizlenir.

## Atölye brokerı

MQTT’yi atölye cihazlarının bulunduğu ağda TCP 1883’e bağla. Mosquitto yapılandırmasında atölye ağ arayüzünün adresini ve gerçek parola ile erişim listesi dosyalarının mutlak yollarını kullan. TCP 1883’ü atölye ağıyla sınırla.

```conf
listener 1883 <broker-atolye-ip>
allow_anonymous false
password_file <parola-dosyasi>
acl_file <erisim-listesi>
```

`mosquitto_passwd` ile `mes` ve `conveyor-esp32` için ayrı parolalar oluştur. İlk hesap için `-c` kullanıp ikinci hesabı aynı dosyaya ekle. Erişim listesine aşağıdaki kuralları ekle.

```text
user mes
topic read sau/iot/mega/konveyor/#
topic write sau/iot/mega/konveyor/cmd

user conveyor-esp32
topic read sau/iot/mega/konveyor/cmd
topic write sau/iot/mega/konveyor/status
topic write sau/iot/mega/konveyor/logs
topic write sau/iot/mega/konveyor/heartbeat
topic write sau/iot/mega/konveyor/bridge/status
```

İlk devreye almada yeni bir broker veri dizini kullan. Mevcut broker kullanılıyorsa, ESP32’yi bağlamadan önce komut konusunda kayıtlı bir MQTT mesajı bulunmadığını doğrula. Giyotin ve Raspberry Vision aynı broker’a taşınıyorsa, kurulumda kullandıkları konular için kendi hesaplarını ve gerekli MES izinlerini ekle.

## MES ve ESP32

- MES başlatıcısının çalıştığı ortamda `MES_WEB_MQTT_HOST`, `MES_WEB_MQTT_PORT=1883`, `MES_WEB_MQTT_USERNAME=mes`, `MES_WEB_MQTT_PASSWORD` ve `MES_WEB_CONVEYOR_CONTROL_ENABLED=1` ayarlarını tanımla. `MES_WEB_PUBLISH_ENABLED` ve komut izinleri Başlat ile Durdur’a izin vermeli. Bu ayarlarla `Baslaticilar/MES Web.cmd` dosyasını çalıştır.
- ESP32 koduyla aynı klasördeki `CPP/conveyor_mqtt_site.h` dosyasında aşağıdaki ayarları oluştur. Broker ağ adresini MES ile eşleştir ve ESP32 hesabının parolasını kullan. Dosya Git tarafından yok sayılır. `CPP/esp32.cpp` kodunu ESP32’ye yükle. Mega’nın yazılımı mevcut `status`, `start` ve `stop` komutlarını kullanır.

```cpp
#pragma once
constexpr const char* CONVEYOR_MQTT_HOST = "<broker-atolye-ip>";
constexpr uint16_t CONVEYOR_MQTT_PORT = 1883;
constexpr const char* CONVEYOR_MQTT_USER = "conveyor-esp32";
constexpr const char* CONVEYOR_MQTT_PASSWORD = "<esp32-mqtt-parolasi>";
```

## Saha kabulü

1. Konveyör tabletinin sabit IP’sini `MES_WEB_WORKSPACE_TABLET_IPS` içinde `konveyor` istasyonuna kaydet. Tablette doğrudan `18785/` adresini aç ve MQTT broker, ESP32 ve Mega için **Bağlı** durumunu gör.
2. Konveyör adımı olan iş emrini etkinleştir. Tablet vardiyasını aç ve sensör ile acil durdurma kontrolünü kaydet. Boş hat ve operatör gözetiminde **Başlat** ve **Durdur** komutlarını sınayarak tablet ve fiziksel durumun uyumunu doğrula.
3. Hat dururken broker bağlantısını kes ve geri getir. Kioskta cihazların durumunu kontrol et. Hat komut verilene kadar duruyor olmalı.

Mosquitto ayarları için [Eclipse Mosquitto yapılandırma belgeleri](https://mosquitto.org/man/mosquitto-conf-5.html).
