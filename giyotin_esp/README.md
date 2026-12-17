# B5.3 Giyotin ESP32 köprüsü

`src/secrets.example.h` dosyasını `src/secrets.h` olarak kopyalayıp ağ ayarlarını yerel olarak doldurun. `secrets.h` Git dışında kalır; örnek değerlerle derleme yapılabilir ancak hatta bağlanmaz.

- Derleme: `pio run -d giyotin_esp -e mhetesp32devkit`
- Kabul bayrağı: `pio run -d giyotin_esp -e kabul`
- Masaüstü komut testi: `c++ -std=c++11 giyotin_esp/test/komut_test.cpp -o /tmp/giyotin-komut-test && /tmp/giyotin-komut-test`
- Kabul sürümünde USB seri monitörü 115200 baud: `TEST KUYRUK` ve `TEST DOLU`. Bu testler gerçek kart ve Nano üzerinde B5.5 kapsamında yapılır.

Seri görev ağ çağrılarından ayrıdır; `HB`, izin bekçisi ve zorunlu kapama seri görevde yürütülür. MQTT'den gelen `IZIN|0` kuyruk dolu olsa bile kapama isteğidir; bağlantı nesli değişince eski komutlar atılır. Tekrarlanan `IZIN|1` Nano'ya gönderilmese de MES'ten alınma zamanı bekçiyi yeniler.

PubSubClient retained bayrağını callback'e sunmaz. Abonelikten sonraki ilk MQTT loop dönüşünden sonra 3000 ms boyunca `IZIN|1` reddedilir; `IZIN|0` her zaman işlenir. Pencere sonrasında gecikmiş bir retained `IZIN|1` kabul edilebilir. Başka bir izin mesajı bekçiyi yenilemezse köprü 10 saniye sonra kapamayı başlatır. Kesim için Nano yine iki el basışı ister. MES kapalıyken `IZIN|1` komutunu retain bayrağıyla yayınlamayın. UART'a daha önce teslim edilmiş baytlar geri çekilemez. Seri zamanlaması, fiziksel pinler, kuyruk ve kopma davranışı derleme veya masaüstü komut testiyle doğrulanmış sayılmaz; B5.5'te Ertunga gözetiminde fiziksel kabul gerekir.

Kapalı durumda Nano kapandığını bildirmediyse `IZIN|0` her saniye tekrarlanır. UART tamponunda yer yoksa kapama bekletilir ve diğer komutlardan önce gönderilir; izin bekçisi yalnız kuyruğa alınan izinlerle yenilenir. Masaüstü test: `c++ -std=c++11 giyotin_esp/test/kopru_test.cpp -o /tmp/kopru-test && /tmp/kopru-test`.

Kopuk veya önceki bağlantı neslinde okunan Nano satırları yeni bağlantıda yayımlanmaz. Bağlantı sınırını aşan bir `STATE|izin=1` satırı bu nedenle kuyruktan atılabilir. Köprü nesil değiştiğinde kapamayı yerel olarak başlatır ve sonraki canlı `STATE` MES’te durum görünürlüğünü geri getirir. UART tamponunda henüz okunmamış baytların gerçek üretim zamanı bilinemez; hat ve tazelik davranışı B5.5 fiziksel kabulünde doğrulanır. Kapalıyken yinelenen `IZIN|0`, kuyruktaki yeni `IZIN|1` komutunu silebilir; MES iki saniyelik yenilemede yeniden yollar.
