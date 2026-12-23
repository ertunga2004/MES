# B6.1 başlatıcı kipleri ve demo bilgisayarı provası

Windows'ta depo kökünden `"Baslaticilar\MES Web.cmd" <kip>`, macOS'te
`"Baslaticilar/MES Web.command" <kip>` kullanılır. İki başlatıcı aşağıdaki
kip ayarlarını kullanır. HTTP sunucusu bu altı kipte `127.0.0.1` adresini dinler.

| Kip | HTTP portu | MQTT broker | Konveyör MQTT kökü | Kayıt dizini ve gerçek veri | Konveyör komut yayını | Giyotin yayın yetkisi | Kutu emri kaynağı | Elle komut kutusu | Paket emri kaynağı |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `demo` | 8080 | `127.0.0.1:18883` | `sau/iot/mega/konveyor` | `logs/demo/`, ayrık | Kapalı¹ | Açık, yerel broker | FERP dosyası | Kapalı | Aynı FERP dosyası |
| `demo erp` | 8080 | `127.0.0.1:18883` | `sau/iot/mega/konveyor` | `logs/demo/`, ayrık | Kapalı¹ | Açık, yerel broker | Atölye ERPNext (8081) | Kapalı | FERP dosyası, `tools/paket_emri_yukle.py` ile |
| `izle` | 8080 | `broker.emqx.io:1883` | `sau/iot/mega/konveyor` | `logs/`, gerçek | Kapalı¹ | Kapalı | FERP dosyası | Kapalı | Aynı FERP dosyası |
| `fiziksel` | 8080 | `broker.emqx.io:1883` | `sau/iot/mega/konveyor` | `logs/`, gerçek | Açık | Açık, gerçek hat | FERP dosyası | Açık | Aynı FERP dosyası |
| `fiziksel erp` | 8080 | `broker.emqx.io:1883` | `sau/iot/mega/konveyor` | `logs/`, gerçek | Açık | Açık, gerçek hat | Atölye ERPNext (8081) | Açık | FERP dosyası, `tools/paket_emri_yukle.py` ile |
| `sim` | 8090 | `broker.emqx.io:1883` | `sau/iot/sim/mega/konveyor` | `logs/sim/`, ayrık | Kapalı¹ | Açık, yalnız SİM kökü | FERP dosyası | Kapalı | Aynı FERP dosyası |

¹ **Yayın kapalı olsa da kiosk "Arıza Bildir" o kipin konveyör köküne `stop` yollar.** `izle` kipinde bu gerçek hattı durdurur ([S22](../BILINEN-SORUNLAR.md#s22-izle-kipinde-ariza-bildir-hatta-stop-gonderir-bilerek-korunur)); `demo` yerel brokera, `sim` SİM köküne yollar.

Giyotin yayın kökü `sim` için `sau/iot/sim/giyotin`, diğer kipler için
`sau/iot/giyotin` olur. Yayın yetkisi açıkken giyotinin çalışma iznini MES'in
istasyon ve cihaz kuralları belirler.

FERP iş emri dosyaları `mes_web/ferp_import/` dizinindedir. `erp` kiplerinde
**panelde İş emirlerini yeniden yükle kullanılmaz**. Bu işlem ERPNext'ten gelen
bekleyen emirlerin üzerine dosya kuyruğunu yazar. Paket emirleri için
`python tools/paket_emri_yukle.py` çalıştırılır. [ERPNext kılavuzu](../../erpnext/README.md)

`erp` verildiğinde başlatıcı MES'ten önce
`http://127.0.0.1:8081/api/method/ping` adresine bakar. Ping başarısız olursa
`ERPNext kapalı` uyarısı çıkar ve MES, ERPNext iş emri kaynağı seçili olarak açılır.
`sim erp` reddedilir.

**Ping kontrolünün sınırı** Başlatıcı HTTP sonucuna bakar. Yanıt gövdesini ve
yanıt veren servisin kimliğini doğrulamaz. 8081'de aynı adrese başarılı HTTP
yanıtı veren başka bir servis varsa `ERPNext kapalı` uyarısı görünmeyebilir.

## Doğrulama

| Kip | macOS | Windows |
| --- | --- | --- |
| `demo` | Geçici depo kopyasında çalışma denemesi | 8080'de HTTP 200, yerel broker ayarı ve `logs/demo/` doğrulandı |
| `demo erp` | Yerel 8081 yanıtıyla ve deneme amaçlı zaman aşımıyla açılış | ERPNext açıkken 8081'de `pong`, uyarısız açılış ve `connected`. Kapalıyken `ERPNext kapalı` uyarısı ve `offline`. İki koşuda da 8080'de HTTP 200 |
| `izle` | Başlatıcının hazırladığı ortam değişkenleri | 8080'de HTTP 200, `read_only`, konveyör yayını ve elle komut kapalı. Dış MQTT bağlantısı yalıtıldı |
| `fiziksel` | Başlatıcının hazırladığı ortam değişkenleri | Operatörün Windows açılış ve ayar kanıtı bekleniyor |
| `fiziksel erp` | Başlatıcının hazırladığı ortam değişkenleri | Ertunga'nın bilgisayarında birleşme sonrası prova bekleniyor |
| `sim` | Geçici depo kopyasında çalışma denemesi | 8090'da HTTP 200, `veri_ayrik=true`, `logs/sim/` ve SİM MQTT kökleri doğrulandı. `sim erp` çıkış kodu 1 ile reddedildi |

macOS ortam denemesinde Python çağrısı ortam değişkenlerini kaydeden bir deneme
betiğine yönlendirildi. `demo erp` ve `fiziksel erp` için başarılı ve başarısız ping
yanıtları bu şekilde denendi. Ayrıca `demo erp` yerel 8081 yanıt verdiğinde
uyarısız, ping için deneme amaçlı zaman aşımı üretildiğinde uyarıyla açıldı.
Her iki koşuda `/health` HTTP 200 döndü. `sim` kipinde `veri_ayrik=true` doğrulandı.
Windows koşuları PR'ın `d31e059` sürümünün ayrı bir depo kopyasında yapıldı.
`izle` ve `sim` koşularında dış MQTT erişimi engellendi. Uygulamanın
`/health` ve kip yanıtları ile başlattığı sürecin ayarları incelendi.
[Windows ekran kanıtları · PR #50](https://github.com/ertunga2004/MES/pull/50#issuecomment-7982195482).
`check_launchers.py` başlatıcı bağlantılarını denetler.

## Ertunga'nın bilgisayarındaki prova

1. Ertunga, Super MES ERPNext'i durdurur.
2. [Atölye ERPNext kılavuzuna](../../erpnext/README.md) göre `atolye-erpnext`
   kurulur, B3.2 verileri yüklenir ve 8081 ping yanıtı doğrulanır.
3. 8080'in boş olduğu doğrulanır. `"Baslaticilar\MES Web.cmd" fiziksel erp`
   çalıştırılır ve MES'in 8080'de açıldığı görülür.
4. MES ve Atölye ERPNext kapatılır. Ertunga Super MES ERPNext'i yeniden başlatır
   ve çalıştığını doğrular.

**Prova durumu** Ertunga'nın bilgisayarındaki prova, PR birleştikten sonra yapılacak.
