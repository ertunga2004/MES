# Konveyör PlatformIO ayarları

| Proje | Kart | Derlenen kaynak | Başarılı derlemede çözülen sürümler |
|---|---|---|---|
| `konveyor-mega` | `megaatmega2560` | [`CPP/mega.cpp`](../CPP/mega.cpp) | Atmel AVR `5.3.0`, Servo `1.3.0` |
| `konveyor-esp32` | `mhetesp32devkit` | [`CPP/esp32.cpp`](../CPP/esp32.cpp) | Espressif 32 `8.0.0`, PubSubClient `2.8.0` |

## Derleme

Depo kökünden çalıştır ve her iki çıktıda `SUCCESS` sonucunu doğrula.

```sh
pio run -d donanim/konveyor-mega
pio run -d donanim/konveyor-esp32
```

## Seri port

İki projede de seri monitör hızı `115200`. PlatformIO uygun portu otomatik seçebilir. Birden fazla seri aygıt bağlıysa `pio device list` ile kartın portunu bulup seri monitörde `--port <port>` ile seçebilirsin. B1.9 derlemesi için seri port gerekmez.

## Nano ayarı

Nano için [depodaki PlatformIO ayarı](../Giyotin_kontrol/platformio.ini) kullanılır. Eski Atölye kopyasındaki `nanoatmega328new_protocol4` ortamı ve kaynak filtreleri bu ayarda yer almaz. Kart `nanoatmega328new`, yükleme hızı `57600` ve Servo bağımlılığı aynıdır.

[Eski giyotin ESP32 ayarı](giyotin-esp32-eski/platformio.ini) arşiv amaçlıdır. B5.3, [konveyör ESP32 ayarını](konveyor-esp32/platformio.ini) temel alır.
