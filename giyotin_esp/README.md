# B5.3 Giyotin ESP32 köprüsü

`src/secrets.example.h` dosyasını `src/secrets.h` olarak kopyalayıp ağ ayarlarını yerel olarak doldurun. `secrets.h` Git dışında kalır; örnek değerlerle derleme yapılabilir ancak hatta bağlanmaz.

- Derleme: `pio run -d giyotin_esp -e mhetesp32devkit`
- Kabul bayrağı: `pio run -d giyotin_esp -e kabul`
- Masaüstü komut testi: `c++ -std=c++11 giyotin_esp/test/komut_test.cpp -o /tmp/giyotin-komut-test && /tmp/giyotin-komut-test`
- Kabul sürümünde USB seri monitörü 115200 baud: `TEST KUYRUK` ve `TEST DOLU`. Bu testler gerçek kart ve Nano üzerinde B5.5 kapsamında yapılır.

Seri görev ağ çağrılarından ayrıdır; `HB`, izin bekçisi ve zorunlu kapama seri görevde yürütülür. MQTT'den gelen `IZIN|0` kuyruk dolu olsa bile kapama isteğidir; bağlantı nesli değişince eski komutlar atılır. Tekrarlanan `IZIN|1` Nano'ya gönderilmese de MES'ten alınma zamanı bekçiyi yeniler.

PubSubClient gelen mesajın retained bayrağını callback'e sunmaz; yeniden abonelikte eski retained `IZIN|1` yeni komut olarak görülebilir. UART'a daha önce teslim edilmiş baytlar geri çekilemez. Seri zamanlaması, fiziksel pinler, kuyruk ve kopma davranışı derleme veya masaüstü komut testiyle doğrulanmış sayılmaz; B5.5'te Ertunga gözetiminde fiziksel kabul gerekir.
