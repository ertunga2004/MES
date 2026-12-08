# ERP–MES HTTP pilotu

ERP, ana emri ve Giyotin → Bantlama → Konveyör → Paketleme rotasını tek `POST /api/mes/work-orders/release-route` isteğinde gönderir. MES ana emri kuyruğa alır, istasyon kimliklerini kaydeder ve `APPLIED` döner. Operatör ana panelden emri başlatınca tabletler kendi istasyon emrini görür. Vardiya, kontrol listesi ve fiziksel çevrim adımları mevcut MES akışında yürür.

## Tek bilgisayarda yapılandırma

ERP ve MES'i aynı bilgisayarda ayrı süreçler olarak çalıştırın. ERP `8000`, MES ana paneli `18780` portunu kullanır.

| Akış | Ayar | Değer |
| --- | --- | --- |
| ERP → MES üretim emri | `ERP_MES_HTTP_BASE_URL` | `http://127.0.0.1:18780` |
| ERP → MES komut yolu | `ERP_MES_RELEASE_ROUTE_PATH` | `/api/mes/work-orders/release-route` |
| MES → ERP üretim olayı | `MES_WEB_ERP_EVENTS_URL` | `http://127.0.0.1:8000/api/mes/events` |

Komut anahtarını ERP'de `ERP_MES_HTTP_TOKEN`, MES'te `MES_WEB_ERP_COMMAND_TOKEN` ile tanımlayın. Olay imzası için ayrı bir sır kullanın ve bu değeri `ERP_MES_EVENT_SECRET` ile `MES_WEB_ERP_EVENT_SECRET` arasında eşleştirin. Onaylı katalog dosyasının yolunu `ERP_MES_PILOT_CATALOG_PATH` ve `MES_WEB_ERP_CATALOG_PATH` ile belirtin.

1. Yalnız bu bilgisayardan erişim için ERP'de `ERP_HOST=127.0.0.1`, MES'te `MES_WEB_HOST=127.0.0.1` ve `MES_WEB_PORT=18780` ayarlayın. Cihazsız doğrulamada `MES_WEB_MQTT_HOST` değerini boş bırakın ve `MES_WEB_PUBLISH_ENABLED=0` kullanın.
2. Depo kökünden `python -m mes_web` ile MES'i başlatın. `http://127.0.0.1:18780/health` üzerinden erişimi kontrol edin.
3. ERP'de `ERP_MES_GATEWAY=http` ayarlayın ve `ERP/` klasöründen `python -m erp_production serve` ile ERP'yi başlatın. Ayrı bir test veritabanı için `ERP_ENVIRONMENT=development` ve ayrı bir `ERP_DATA_DIR` kullanın. `ERP_ENVIRONMENT=test` Mock MES kullanır.
4. ERP'de yeni bir üretim emrini planlayıp **MES'e RELEASE_ROUTE gönder** seçeneğini kullanın. `APPLIED` sonucunu ve MES ana panelinde aynı emir numarasını kontrol edin.

ERP kendi SQLite dosyasını, MES kendi çalışma durumu dosyasını kullanır. Uygulamalar farklı bilgisayarlara taşınırsa iki yönde HTTPS adresleri kullanın. Özel sertifika otoritesi için ERP'de `ERP_MES_HTTP_CA_FILE`, MES'te `MES_WEB_ERP_CA_FILE` ayarını kullanın. `MES_WEB_ERP_TEST_MODE=1` yalnız izole testte `TEST-` önekli operasyon kimliklerine izin verir.

Depodaki örnek ERP verisi için `ERP/mes-pilot-catalog.example.json` dosyasında dokuz paket SKU’su tanımlıdır. Bu katalogla çalışan ERP ve MES süreçlerine aynı dosyayı gösterin.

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
    },
    "PKT-B-KIR": {
      "color": "red",
      "boxes_per_package": 3,
      "packaging_material_item_codes": ["AMB"],
      "outputs": {
        "giyotin": "KB-K",
        "bantlama": "P001",
        "konveyor": "P001",
        "paketleme": "PKT-B-KIR"
      }
    }
  }
}
```

## Komut ve olay teslimi

- ERP istek gövdesinde string `contract_version: "3"`, `command: "RELEASE_ROUTE"`, UUID `request_id`, UTC `issued_at`, `work_order_no`, `product_code`, `product_color`, `target_qty`, `unit` ve sıralı `operations` alanlarını gönderir. Her operasyon `operation_seq`, `mes_job_id`, `work_center_code`, `station_code`, `target_qty`, `unit`, `step_type` ve `output_item_code` taşır. Pilot `adet` birimini kullanır. Paket SKU’larında `boxes_per_package` oranı P1, P2 ve P3 için sırasıyla 1, 2 ve 3’tür. Giyotin hedefi kutu sayısının iki katı, Bantlama ve Konveyör hedefleri kutu sayısı, Paketleme hedefi paket sayısıdır. Konveyör `PASS_THROUGH`, diğer üç adım `TRANSFORM` türündedir.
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
4. 30 adet P3 emir için Giyotin, Bantlama, Konveyör ve Paketleme hedeflerinin sırasıyla 180, 90, 90 ve 30 olduğunu doğrulayın. Üç doğrulanmış kutu kapanışta bir paket kredisi oluşturur.
5. Tablet kullanılıyorsa yerel ağ açıkken internet bağlantısını kesip istasyon ekranlarının erişilebilir olduğunu ve bir kutunun tamamlanabildiğini kontrol edin.

## Tablet bağlantısı

MES her istasyonu kendi portundan sunar. Varsayılan tablet profilinde ana panel ve ERP komut ucu `18780`, Bantlama `18781`, Paketleme `18782`, Giyotin `18783`, Konveyör `18785`, Malzeme `18788` portundadır. Tabletler ortak bilgisayarın Wi-Fi IP adresini ve ilgili MES portunu kullanır. Tablet erişimi için gereken MES ekranlarını yerel ağda dinletin ve güvenlik duvarında yalnız gerekli erişime izin verin.

MES yöneticisi Kiosk Tasarımcı’dan istasyon için eşleştirme kodu oluşturur. Operatör tablette MES sunucusunun ilgili istasyon portundaki `/tablet-eslestir` sayfasına kodu girer. Eşleştirme sonrası tablet aynı portun kök adresinden açılır. Boş kutu kaydı Malzeme, koli kapanış onayı Paketleme ekranından yapılır.

## Yedekleme ve geri yükleme

1. ERP için `ERP/` klasöründe `python -m erp_production backup` çalıştırın. Komut, tutarlı SQLite kopyasını `ERP_DATA_DIR` altındaki `backups` klasörüne yazar.
2. MES’i durdurup `MES_WEB_OEE_RUNTIME_STATE_PATH` ile ayarlanan durum dosyasını kopyalayın. Varsayılan yol `logs/oee_runtime_state.json` olur. Dosya pilot rotalarını, komut yanıtlarını ve bekleyen olayları içerir. Pilot kataloğunu ve FERP mutabakat arşivini de yedekleyin.
3. Geri yüklemeyi ayrı bir veri klasöründe doğrulayın. Durdurulmuş ERP için SQLite yedeğini yeni `ERP_DATA_DIR` altına `erp.sqlite3` adıyla koyun. MES’i kopyalanmış runtime dosyasına ve onaylı kataloğa yönlendirip başlatın.
4. MES’in daha eski yedeği, ERP’nin almış olduğu olayları yeniden gönderebilir. ERP’de olay kimliği, teslim durumu ve stok hareketi sayısını karşılaştırın. Yeni stok hareketine dönüşen olay varsa sahadaki sayaç ve stok kayıtlarını inceleyin.

