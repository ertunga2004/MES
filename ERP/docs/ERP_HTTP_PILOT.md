# ERP–MES HTTP pilotu

ERP, ana emri ve Giyotin → Bantlama → Konveyör → Paketleme rotasını tek `POST /api/mes/work-orders/release-route` isteğinde gönderir. MES ana emri kuyruğa alır, istasyon kimliklerini kaydeder ve `APPLIED` döner. Operatör ana panelden emri başlatınca tabletler kendi istasyon emrini görür. Vardiya, kontrol listesi ve fiziksel çevrim adımları mevcut MES akışında yürür.

## Yapılandırma

| MES ortam değişkeni | Değer |
| --- | --- |
| `MES_WEB_ERP_EVENTS_URL` | ERP tekil olay adresi, örneğin `https://erp.atolye.lan/api/mes/events` |
| `MES_WEB_ERP_COMMAND_TOKEN` | ERP’nin MES’e isteklerinde `Authorization: Bearer …` başlığıyla gönderdiği anahtar |
| `MES_WEB_ERP_EVENT_SECRET` | ERP’nin gelen MES olaylarını doğrulamak için kullandığı HMAC sırrı |
| `MES_WEB_ERP_CATALOG_PATH` | Onaylı ürün, renk, iş merkezi ve çıktı kodlarını içeren UTF-8 JSON |
| `MES_WEB_ERP_CA_FILE` | Özel CA kullanılıyorsa ERP sertifikasını doğrulayacak PEM dosyası |
| `MES_WEB_ERP_TEST_MODE` | İzole testte `TEST-` önekli operasyon kimliklerine izin vermek için `1` |

İlk dört değişken birlikte ayarlanır. ERP’de `ERP_MES_GATEWAY=http` ve `ERP_MES_HTTP_BASE_URL` ile MES’in ana API adresini ayarlayın. `ERP_MES_HTTP_TOKEN` değerini MES komut anahtarıyla, `ERP_MES_EVENT_SECRET` değerini MES olay sırrıyla eşleştirin. Her iki uygulamaya onaylı kataloğun yerel kopyasını verin. ERP yolu `ERP_MES_PILOT_CATALOG_PATH` değişkeninden okur. MES özel bir sertifika otoritesi kullanıyorsa ERP’de `ERP_MES_HTTP_CA_FILE` ayarlayın.

Pilot aynı bilgisayarda iki ayrı portta loopback HTTP ile denenebilir. İki bilgisayarlı kurulumda ERP ve MES ana API adresleri HTTPS kullanır. Tablet portları ile ana API portu ayrı erişim yüzeyleridir. ERP kendi SQLite veritabanını, tek MES süreci kendi yerel runtime dosyasını kullanır. MES cihaz bağlantısı için `MES_WEB_MQTT_HOST` ve `MES_WEB_MQTT_PORT` değerlerini yerel broker’a yönlendirin. İki sunucunun saatini eşitleyin.

Gerçek HTTP adaptörünü bir bilgisayarda sınarken ERP’yi `ERP_ENVIRONMENT=development` ve izole `ERP_DATA_DIR` ile başlatın. `ERP_ENVIRONMENT=test` ERP’nin Mock MES simülatörünü kullanır.

Aşağıdaki katalog sözleşmedeki örnek değerleri gösterir. Pilot öncesinde ERP’deki gerçek ürün ve çıktı kodlarını, BOM/yarı mamul eşlemelerini ve yerel iş merkezi kodlarını teyit edin.

```json
{
  "work_centers": {
    "GIYOTIN-01": "giyotin",
    "BANTLAMA-01": "bantlama",
    "KONVEYOR-01": "konveyor",
    "PAKETLEME-01": "paketleme"
  },
  "products": {
    "KUTU-MAVI": {
      "color": "blue",
      "empty_box_item_code": "KUTU-BOS",
      "outputs": {
        "giyotin": "BANT-KESILMIS",
        "bantlama": "KUTU-BANTLI",
        "konveyor": "KUTU-BANTLI",
        "paketleme": "KUTU-MAVI"
      }
    }
  }
}
```

## Komut ve olay teslimi

- ERP istek gövdesinde string `contract_version: "3"`, `command: "RELEASE_ROUTE"`, UUID `request_id`, UTC `issued_at`, `work_order_no`, `product_code`, `product_color`, `target_qty`, `unit` ve sıralı `operations` alanlarını gönderir. Her operasyon `operation_seq`, `mes_job_id`, `work_center_code`, `station_code`, `target_qty`, `unit`, `step_type` ve `output_item_code` taşır. Pilot `adet` birimini kullanır. Giyotin hedefi kutu hedefinin iki katıdır. Konveyör `PASS_THROUGH`, diğer üç adım `TRANSFORM` türündedir.
- Yanıt kaybolursa ERP aynı `request_id` ve gövdeyle tekrar gönderir. MES aynı sonucu döndürür. Farklı içerikle tekrar kullanılan kimlik `409 IDEMPOTENCY_CONFLICT` alır. `503` bir yazma belirsizliğidir. Kesin `REJECTED` sonrası düzeltilen komut yeni kimlikle gelir.
- MES, her operasyonun iyi miktarını kümülatif tutar. Hedefe ilk ulaşan doğrulanmış kayıt `TARGET_REACHED`, diğer artışlar `PROGRESS` üretir. Olaylar `contract_version: "2"` ile gönderilir. ERP her olayda `source_event_id`, `mes_job_id`, `work_order_no`, `operation_seq`, `work_center_code`, `unit`, `event_type`, `occurred_at_utc` ve `payload.completed_qty_total` alanlarını alır.
- ERP planlanmış pilot emri bırakırken rota ve malzeme yeterliliğini doğrular. Bantlama için iki kesilmiş şerit rota girdisi, bir boş kutu ise BOM bileşenidir. ERP, bırakma anındaki tüketim oranlarını komutla birlikte saklar. Konveyör stok hareketi üretmez.
- MES üretim olayıyla birlikte gönderilecek gövdeyi yerel runtime dosyasına yazar. ERP bağlantısı kesildiğinde aynı gövde ve kimlik otomatik tekrar gönderilir. Her deneme yeni `X-ERP-Timestamp` ve `X-ERP-Signature` üretir. MES yalnız aynı `source_event_id` için geçerli ERP yanıtı gelince teslimi kaydeder. `UNKNOWN_JOB` ve `WARNING` ERP’de mutabakat gerektirir.
- ERP bir uyarı alındısının tekrarında `DUPLICATE` ile birlikte önceki `UNKNOWN_JOB` veya `WARNING` değerini `original_result` alanında bildirir. Böylece ilk yanıt kaybolsa da MES operatöre mutabakat uyarısı gösterir.
- Paketleme tableti HTTP teslim durumunu gösterir. Pilot emirlerin FERP kapanış JSON’u mutabakat için `ferp_exports/http-audit` klasörüne yazılır. ERP stok hareketleri imzalı olaylardan oluşur. ERP, dört operasyon hedefi ve stok defteri uyuştuğunda Paketleme hedef olayıyla emri tamamlar. Uyuşmazlıkta stok ve sayaçları düzeltip üretim emri ayrıntısından gerekçeli mutabakat yapın.

## Pilot kabulü

1. Tek rota komutu gönderip ana panelde emri başlatın ve dört tabletin operasyon kimliklerini kontrol edin. Aynı komutu tekrar gönderip tek emir oluştuğunu doğrulayın.
2. ERP bağlantısını geçici olarak durdurun ve bir test kutusunu tamamlayın. MES’in kapanışı kaydedip ERP teslimini beklemede gösterdiğini kontrol edin.
3. ERP’yi geri açın. Kesim hedefinin iki, diğer operasyonların hedefinin bir adet olduğunu, Paketleme olayının bir kez mamul hareketi oluşturduğunu ve ERP mutabakatından sonra emrin tamamlandığını doğrulayın.
4. ERP sunucusu ile MES sunucusunu sahadaki yerel ağda ayrı bilgisayarlardan açın. Dört istasyonun tablet erişimini, ERP–MES HTTPS trafiğini ve internet bağlantısını kesip yerel ağ açıkken bir kutunun tamamlanmasını kontrol edin.

## Tablet bağlantısı

MES her istasyonu kendi portundan sunar. Varsayılan tablet profilinde ana panel ve ERP komut ucu `18780`, Bantlama `18781`, Paketleme `18782`, Giyotin `18783`, Konveyör `18785`, Malzeme `18788` portundadır. Wi-Fi ağında ERP ve MES sunucularının adreslerini sabitleyin. Güvenlik duvarında ERP–MES erişimini iki sunucuya, istasyon ekranlarını yetkili tabletlerin yerel erişimine açın.

MES yöneticisi Kiosk Tasarımcı’dan istasyon için eşleştirme kodu oluşturur. Operatör tablette MES sunucusunun ilgili istasyon portundaki `/tablet-eslestir` sayfasına kodu girer. Eşleştirme sonrası tablet aynı portun kök adresinden açılır. Boş kutu kaydı Malzeme, koli kapanış onayı Paketleme ekranından yapılır.

## Yedekleme ve geri yükleme

1. ERP için `ERP/` klasöründe `python -m erp_production backup` çalıştırın. Komut, tutarlı SQLite kopyasını `ERP_DATA_DIR` altındaki `backups` klasörüne yazar.
2. MES’i durdurup `MES_WEB_OEE_RUNTIME_STATE_PATH` ile ayarlanan durum dosyasını kopyalayın. Varsayılan yol `logs/oee_runtime_state.json` olur. Dosya pilot rotalarını, komut yanıtlarını ve bekleyen olayları içerir. Pilot kataloğunu ve FERP mutabakat arşivini de yedekleyin.
3. Geri yüklemeyi ayrı bir veri klasöründe doğrulayın. Durdurulmuş ERP için SQLite yedeğini yeni `ERP_DATA_DIR` altına `erp.sqlite3` adıyla koyun. MES’i kopyalanmış runtime dosyasına ve onaylı kataloğa yönlendirip başlatın.
4. MES’in daha eski yedeği, ERP’nin almış olduğu olayları yeniden gönderebilir. ERP’de olay kimliği, teslim durumu ve stok hareketi sayısını karşılaştırın. Yeni stok hareketine dönüşen olay varsa sahadaki sayaç ve stok kayıtlarını inceleyin.

