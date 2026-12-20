# B6.1 başlatıcı kipleri ve demo bilgisayarı provası

Windows'ta depo kökünden `"Baslaticilar\MES Web.cmd" <kip>`, macOS'te
`"Baslaticilar/MES Web.command" <kip>` kullanılır. İki başlatıcı aşağıdaki
kip ayarlarını kullanır. HTTP sunucusu bu altı kipte `127.0.0.1` adresini dinler.

| Kip | HTTP portu | MQTT broker | Konveyör MQTT kökü | Kayıt dizini ve gerçek veri | Konveyör komut yayını | Giyotin yayın yetkisi | Kutu emri kaynağı | Elle komut kutusu | Paket emri kaynağı |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `demo` | 8080 | `127.0.0.1:18883` | `sau/iot/mega/konveyor` | `logs/demo/`, ayrık | Kapalı | Açık, yerel broker | FERP dosyası | Kapalı | Aynı FERP dosyası |
| `demo erp` | 8080 | `127.0.0.1:18883` | `sau/iot/mega/konveyor` | `logs/demo/`, ayrık | Kapalı | Açık, yerel broker | Atölye ERPNext (8081) | Kapalı | FERP dosyası, `tools/paket_emri_yukle.py` ile |
| `izle` | 8080 | `broker.emqx.io:1883` | `sau/iot/mega/konveyor` | `logs/`, gerçek | Kapalı¹ | Kapalı | FERP dosyası | Kapalı | Aynı FERP dosyası |
| `fiziksel` | 8080 | `broker.emqx.io:1883` | `sau/iot/mega/konveyor` | `logs/`, gerçek | Açık | Açık, gerçek hat | FERP dosyası | Açık | Aynı FERP dosyası |
| `fiziksel erp` | 8080 | `broker.emqx.io:1883` | `sau/iot/mega/konveyor` | `logs/`, gerçek | Açık | Açık, gerçek hat | Atölye ERPNext (8081) | Açık | FERP dosyası, `tools/paket_emri_yukle.py` ile |
| `sim` | 8090 | `broker.emqx.io:1883` | `sau/iot/sim/mega/konveyor` | `logs/sim/`, ayrık | Kapalı | Açık, yalnız SİM kökü | FERP dosyası | Kapalı | Aynı FERP dosyası |

¹ **`izle` kipinde Arıza Bildir hattı durdurur.** [Bilinen sorunlar, S22](../BILINEN-SORUNLAR.md#s22-izle-kipinde-ariza-bildir-hatta-stop-gonderir-bilerek-korunur)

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
| `demo` | Geçici depo kopyasında çalışma denemesi | Başlatıcı metni, çalışma denemesi bekliyor |
| `demo erp` | Yerel 8081 yanıtıyla ve deneme amaçlı zaman aşımıyla açılış | Başlatıcı metni, çalışma denemesi bekliyor |
| `izle` | Başlatıcının hazırladığı ortam değişkenleri | Başlatıcı metni, çalışma denemesi bekliyor |
| `fiziksel` | Başlatıcının hazırladığı ortam değişkenleri | Başlatıcı metni, çalışma denemesi bekliyor |
| `fiziksel erp` | Başlatıcının hazırladığı ortam değişkenleri | Başlatıcı metni, Ertunga'nın bilgisayarında prova bekliyor |
| `sim` | Geçici depo kopyasında çalışma denemesi | Başlatıcı metni, çalışma denemesi bekliyor |

macOS ortam denemesinde Python çağrısı ortam değişkenlerini kaydeden bir deneme
betiğine yönlendirildi. `demo erp` ve `fiziksel erp` için başarılı ve başarısız ping
yanıtları bu şekilde denendi. Ayrıca `demo erp` yerel 8081 yanıt verdiğinde
uyarısız, ping için deneme amaçlı zaman aşımı üretildiğinde uyarıyla açıldı.
Her iki koşuda `/health` HTTP 200 döndü. `sim` kipinde `veri_ayrik=true` doğrulandı.
Windows'ta ERPNext kapalıyken `demo erp` uyarı verdi ve MES `/health` için HTTP 200
döndürdü. Bu sonuç incelemede bildirildi. Zeynep'in kendi Windows çalışma
kanıtlarını PR'a eklemesi ve tablonun Windows sütununu güncellemesi bekleniyor.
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
