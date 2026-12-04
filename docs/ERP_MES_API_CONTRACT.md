# ERP–MES API Sözleşmesi

**Belge amacı:** ERP ve MES geliştiricilerinin iş emri, istasyon rotası ve üretim olayı arayüzünü aynı alan adları ve sonuç kurallarıyla uygulaması.  
**Sözleşme sürümleri:** `"1"` tek istasyon; `"2"` rota operasyonu/operasyon olayı; `"3"` tam rota bırakma pilotu.  
**İncelenen MES dalı:** `at-zeze/pre-sql-two-station`.  
**Durum:** ERP tarafındaki kanonik alan ve davranışları açıklar. MES dalındaki mevcut iş emri import endpoint'i ile ERP'nin v3 komut endpoint'i aynı arayüz değildir; uyumluluk bölümü uygulanacak adaptörü belirtir.

## 1. Kısa karar

- ERP–MES uygulama mesajları yerel ağda **REST HTTP API + UTF-8 JSON** ile taşınır. Gerçek iki sunuculu kurulumda **HTTPS** kullanılır.
- ERP, MES'e `Authorization: Bearer <token>` ile komut gönderir. MES'in ERP'ye gönderdiği üretim olayları paylaşılan sırla **HMAC-SHA256** imzalanır.
- ERP–MES arasındaki iş emri mesajları MQTT değildir. MQTT, MES'in saha cihazları/ESP32/MEGA ile kendi içindeki haberleşme yolu olarak kalır.
- Bu, özel alan adlarına sahip bir uygulama sözleşmesidir; **ISA-95/B2MML uyumlu bir tel protokolü iddiası değildir**. ISA-95 kavramları için ana üretim emri ve operasyon eşlemesi kullanılabilir.
- ERP stok ve BOM kayıtlarının; MES ise istasyon yürütme, operatör ve saha olay kayıtlarının sahibidir. MES, ERP veritabanını doğrudan değiştirmez.

## 2. Sistem sınırı ve iş sahipliği

| Veri/karar | Yetkili sistem | MES/ERP sınırı |
|---|---|---|
| Ana üretim emri, ERP numarası, ürün, plan hedefi, rota sırası | ERP | ERP emir ve operasyon kimliklerini MES'e iletir. |
| İstasyonun çalışabilir durumu, operatör başlatma/durdurma, cihaz izni | MES | ERP'nin `RELEASE` mesajı yalnız MES iş emrini hazırlar; fiziksel çevrimi başlatmaz. |
| İstasyon üretim sayacı ve gerçekleşen olaylar | MES | MES, her istasyon operasyonunun kümülatif sayacını olay olarak ERP'ye yollar. |
| BOM, resmi hammadde/WIP/mamul bakiyesi ve stok hareketleri | ERP | ERP olay sayacındaki yeni farkı kendi BOM/rota kurallarıyla stok hareketine çevirir. |
| MQTT topic'leri ve cihaz komutları | MES/saha katmanı | ERP bu topic'lere emir, sayaç veya permit yayınlamaz. |

## 3. Kimlikler ve alan eşlemesi

Tam rotada tek ana emir ve her operasyon için ayrı, sabit MES kimliği kullanılır.

| ERP alanı | MES karşılığı | Kural |
|---|---|---|
| `work_order_no` | `order_id` | Ana üretim emri kimliği; rota boyunca değişmez. |
| Operasyon `mes_job_id` | `station_order_id` | Her istasyon adımı için ayrı kimlik; yeniden gönderim ve olaylarda aynen korunur. |
| `work_center_code` | Katalogdaki `station_code` | Örn. `GIYOTIN-01 → giyotin`. Bu iki kod aynı alan değildir. |
| `product_code` | Ana emirde `stock_code` | ERP stok kartı kodu. |
| `product_color` | Ana emir rengi | Katalogda doğrulanmış `blue`, `red` veya `yellow`. |
| Ana emir `target_qty` ve `unit` | MES `quantity` ve `unit` | Pilot birimi `adet`. |
| `operation_seq` | İstasyon adımı sırası | ERP rotasındaki sıra korunur; pilotta tipik sıra 10, 20, 30, 40'tır. |
| Operasyon `target_qty` | MES istasyon emri `target_qty` | Her istasyonun sayım birimi ve hedefi ayrıdır. |
| `step_type` | Operasyon türü | `TRANSFORM` ürün/stok dönüşümü; `PASS_THROUGH` stok dönüşümsüz geçiştir. |
| `output_item_code` | İstasyon çıktı kalemi | ERP stok kartı kodudur; pilot kataloğundaki istasyon çıktısıyla eşleşir. |

Pilot rota bir kutu için şu hedef ve istasyon anahtarlarını kullanır:

| Sıra | ERP iş merkezi örneği | MES `station_code` | Hedef | Tür |
|---:|---|---|---:|---|
| 10 | `GIYOTIN-01` | `giyotin` | Ana kutu hedefinin 2 katı | `TRANSFORM` |
| 20 | `BANTLAMA-01` | `bantlama` | Ana kutu hedefi | `TRANSFORM` |
| 30 | `KONVEYOR-01` | `konveyor` | Ana kutu hedefi | `PASS_THROUGH` |
| 40 | `PAKETLEME-01` | `paketleme` | Ana kutu hedefi | `TRANSFORM` |

Kodlar örnektir; üretimden önce iki sistemdeki katalog aynı ürün, iş merkezi, renk, çıktı ve birim değerleriyle eşleştirilmelidir. Operasyon hedefleri birbirine eklenmez: iki kesim sayısı, bir kutu sayısıyla aynı sayaç değildir.

## 4. Taşıma ve güvenlik

### Ortak JSON kuralları

- `contract_version` JSON string olarak gönderilir: `"1"`, `"2"` veya `"3"`.
- `request_id` bir UUID'dir. `source_event_id` MES'in her olay için ürettiği sabit, boş olmayan ve en çok 128 karakterli kimliktir.
- `mes_job_id` bir üretim çalışması boyunca değişmez ve yeniden kullanılmaz; operasyon rotasında her istasyonun kimliği ayrıdır.
- Zaman alanları ISO 8601 UTC ve `Z` son eki taşır. `occurred_at_utc`, MES'in olayı aldığı/kaydettiği zamandır; cihaz `uptime_ms` alanı bu zaman yerine kullanılamaz.
- Hedef ve kümülatif miktarlar negatif olmayan tam sayıdır; yeni `RELEASE` hedefi sıfırdan büyük olmalıdır. Her sayaç kendi istasyon birimindedir.

### ERP → MES

- Gövde: UTF-8 JSON; başlıklar `Content-Type: application/json` ve `Accept: application/json`.
- Kimlik doğrulama: `Authorization: Bearer <MES komut token'ı>`. Token URL/query içine koyulmaz.
- Aynı bilgisayardaki izole geliştirme/pilot HTTP olabilir. Ayrı bilgisayarlar ve saha kullanımı HTTPS + sertifika doğrulaması kullanır.
- ERP yapılandırması: `ERP_MES_GATEWAY=http`, `ERP_MES_HTTP_BASE_URL`, `ERP_MES_HTTP_TOKEN`. Özel CA varsa `ERP_MES_HTTP_CA_FILE`.
- ERP'nin varsayılan ağ geçidi `mock`'tur; bu kip dış MES'e istek göndermez. Gerçek entegrasyonda `ERP_MES_GATEWAY=http` açıkça ayarlanmalıdır.

### MES → ERP

MES olayları `ERP_MES_EVENT_SECRET` ile HMAC imzası taşır. MES tarafındaki `MES_WEB_ERP_EVENT_SECRET` aynı sırrın kopyasıdır. Sır kaynak koda, belgeye veya URL'ye yazılmaz.

| HTTP başlığı | Değer |
|---|---|
| `X-ERP-Timestamp` | Unix epoch saniyesi, UTC |
| `X-ERP-Signature` | `v1=` + küçük harf hex HMAC-SHA256 |

İmzalanan içerik, aşağıdaki dört satırın tek `LF` karakteriyle birleştirilmiş halidir; sonunda ek satır sonu yoktur:

~~~text
BÜYÜK_HARF_HTTP_METHOD
URL_PATH (query string olmadan, URL'deki percent-encoded biçimde)
X-ERP-Timestamp değeri
küçük_harf_hex(SHA256(raw_HTTP_body))
~~~

HMAC anahtarı, UTF-8 olarak `ERP_MES_EVENT_SECRET` değeridir. İmza `v1=` önekiyle gönderilir. JSON gövdesi imzadan sonra yeniden serileştirilmemelidir. Başlangıç timestamp penceresi ±300 saniyedir. Tek olay ve batch isteği aynı imza kuralını kullanır; batch'te imzalanan byte dizisi JSON array gövdesinin tamamıdır.

MES tarafındaki ilgili değişkenler: `MES_WEB_ERP_EVENTS_URL` (ERP event URL'si), `MES_WEB_ERP_EVENT_SECRET`, `MES_WEB_ERP_COMMAND_TOKEN`, `MES_WEB_ERP_CATALOG_PATH` ve gerekiyorsa `MES_WEB_ERP_CA_FILE`. Komut token'ı MES'e gelen ERP komutlarında; event sırrı MES'ten ERP'ye giden olaylarda kullanılır.

## 5. ERP → MES komutları

### 5.1 Tam rota pilotu: `RELEASE_ROUTE` v3

ERP, pilot iş emrini ve dört istasyon adımını **tek mesajda** gönderir. Varsayılan endpoint:

~~~http
POST /api/mes/work-orders/release-route
~~~

Örnek istek:

~~~json
{
  "contract_version": "3",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "command": "RELEASE_ROUTE",
  "issued_at": "2026-11-30T08:15:30Z",
  "work_order_no": "WO-2026-000123",
  "product_code": "KUTU-MAVI",
  "product_color": "blue",
  "target_qty": 1,
  "unit": "adet",
  "operations": [
    {
      "operation_seq": 10,
      "mes_job_id": "WO-2026-000123-KES",
      "work_center_code": "GIYOTIN-01",
      "station_code": "giyotin",
      "target_qty": 2,
      "unit": "adet",
      "step_type": "TRANSFORM",
      "output_item_code": "BANT-KESILMIS"
    },
    {
      "operation_seq": 20,
      "mes_job_id": "WO-2026-000123-BNT",
      "work_center_code": "BANTLAMA-01",
      "station_code": "bantlama",
      "target_qty": 1,
      "unit": "adet",
      "step_type": "TRANSFORM",
      "output_item_code": "KUTU-BANTLI"
    },
    {
      "operation_seq": 30,
      "mes_job_id": "WO-2026-000123-KNV",
      "work_center_code": "KONVEYOR-01",
      "station_code": "konveyor",
      "target_qty": 1,
      "unit": "adet",
      "step_type": "PASS_THROUGH",
      "output_item_code": "KUTU-BANTLI"
    },
    {
      "operation_seq": 40,
      "mes_job_id": "WO-2026-000123-PKT",
      "work_center_code": "PAKETLEME-01",
      "station_code": "paketleme",
      "target_qty": 1,
      "unit": "adet",
      "step_type": "TRANSFORM",
      "output_item_code": "KUTU-MAVI"
    }
  ]
}
~~~

MES'in başarı yanıtı rotayı ve idempotency sonucunu kalıcı olarak yazdıktan sonra dönmelidir:

~~~json
{
  "contract_version": "3",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "result": "APPLIED",
  "work_order_no": "WO-2026-000123",
  "work_order_state": "RELEASED",
  "applied_at_utc": "2026-11-30T08:15:31Z"
}
~~~

ERP v3 yanıtında en az `contract_version`, aynı `request_id`, `result=APPLIED`, `work_order_no` ve `work_order_state=RELEASED` değerlerini doğrular. `APPLIED`, ana emrin ve tüm istasyon emirlerinin MES'te kaydedildiğini ve tablet akışına hazır olduğunu söyler; operatörün MES'te başlatması ve MES'in kendi saha kontrolleri ayrıca gerekir.

MES kesin olarak uygulamadıysa `REJECTED` ve hata kodu döndürür:

~~~json
{
  "contract_version": "3",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "result": "REJECTED",
  "work_order_no": "WO-2026-000123",
  "error": {
    "code": "WORK_CENTER_UNKNOWN",
    "message": "GIYOTIN-01 için MES istasyonu bulunamadı.",
    "details": {"work_center_code": "GIYOTIN-01"}
  }
}
~~~

Uygulama kuralları:

1. MES, tüm istasyon kimliklerini operatör/tablet akışında kullanılmadan önce hazır etmelidir.
2. Rota ve sonuç tek kalıcı işlem olarak yazılmalı; kalıcı kayıt olmadan `APPLIED` dönülmemelidir.
3. Aynı `request_id` + aynı gövde tekrarında ilk sonucu dön; ikinci ana emir/istasyon emri oluşturma.
4. Aynı `request_id` farklı gövdeyle gelirse HTTP `409` ve `IDEMPOTENCY_CONFLICT` döndür.
5. Zaman aşımı veya bağlantı kopması belirsiz sonuçtur: ERP aynı ID ve aynı body ile tekrar yollar. Kesin `REJECTED` sonrası düzeltilen yeni deneme yeni `request_id` alır.
6. Bu pilotta senkron `APPLIED`/`REJECTED` kullanılır. `ACCEPTED` final başarı değildir. Asenkron sonuç gerekirse ayrı durum sorgusu veya imzalı callback sözleşmesi belirlenmelidir.
7. `RELEASE_ROUTE` fiziksel başlatma, cihaz izni, permit, vardiya açma veya operatör onayı değildir.

### 5.2 Mevcut MES import şekline eşleme

MES deposundaki [FERP JSON sözleşmesi](https://github.com/ertunga2004/MES/blob/at-zeze/pre-sql-two-station/docs/FERP_JSON_CONTRACT.md), ana emirde `station_orders` kullanan import JSON'unu tanımlar. Bu mantıksal modele eşleme şu şekildedir:

~~~json
{
  "replace_existing": false,
  "orders": [
    {
      "order_id": "WO-2026-000123",
      "stock_code": "KUTU-MAVI",
      "product_color": "blue",
      "quantity": 1,
      "unit": "adet",
      "station_orders": [
        {
          "station_code": "giyotin",
          "station_order_id": "WO-2026-000123-KES",
          "operation_seq": 10,
          "work_center_code": "GIYOTIN-01",
          "target_qty": 2,
          "unit": "adet",
          "step_type": "TRANSFORM",
          "output_item_code": "BANT-KESILMIS"
        }
      ]
    }
  ]
}
~~~

Yukarıdaki import şekli **MES içi eşleme örneğidir**; v3 HTTP komutunun dış zarfı değildir. MES adaptörü `operations[]` listesini bir ana `orders[]` kaydına ve sıralı `station_orders[]` kayıtlarına dönüştürmelidir. MES runtime'ı olayların ERP'ye doğru dönebilmesi için operasyon sırası, ERP iş merkezi kodu, istasyon kodu, birim, adım türü ve çıktı kalemi eşlemesini korumalıdır.

### 5.3 Tek istasyon ve adım adım rota uyumluluğu

ERP'nin geriye uyumlu tek istasyon/ayrı operasyon komutları `POST /api/mes/work-orders/release` endpoint'ine gider.

Tek istasyon v1 örneği:

~~~json
{
  "contract_version": "1",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "command": "RELEASE",
  "mes_job_id": "WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "issued_at": "2026-11-30T08:15:30Z",
  "product_code": "PLATE-01",
  "target_qty": 100,
  "completed_qty": 12,
  "planned_start": "2026-11-30T09:00:00Z",
  "planned_end": "2026-11-30T13:00:00Z",
  "operation_name": "Kesim",
  "instructions": "İş emri talimatı"
}
~~~

v2 rota mesajında ERP her operasyonu ayrı `RELEASE` ile gönderir. Her mesaj `contract_version`, `request_id`, `mes_job_id`, `work_order_no`, `operation_seq`, `operation_total`, `operation_name`, `instructions`, `step_type`, `work_center_code`, `output_item_code`, `product_code`, `target_qty`, `completed_qty` ve `issued_at` alanlarını taşır.

~~~json
{
  "contract_version": "2",
  "request_id": "5c9be807-576e-4e96-8bb8-7691ae773ddc",
  "command": "RELEASE",
  "mes_job_id": "WO-2026-000123-KES",
  "work_order_no": "WO-2026-000123",
  "operation_seq": 10,
  "operation_total": 4,
  "operation_name": "Kesim",
  "instructions": null,
  "step_type": "TRANSFORM",
  "work_center_code": "GIYOTIN-01",
  "output_item_code": "BANT-KESILMIS",
  "product_code": "KUTU-MAVI",
  "target_qty": 2,
  "completed_qty": 0,
  "issued_at": "2026-11-30T08:15:30Z"
}
~~~

Bu yol, MES tüm rota kimliklerini baştan bekleyen dört istasyonlu pilot rotasının yerine kullanılmamalıdır. Bir pilot emrinde v2 adım adım `RELEASE` ile v3 `RELEASE_ROUTE` karıştırılmaz. ERP, v2'de önceki operasyon `COMPLETED` olmadan sonraki adımı bırakmaz.

Tek istasyonlu v1 akışında ayrıca `PAUSE` ve `CLOSE` komutları vardır. Varsayılan yollar:

| Komut | Yöntem ve yol |
|---|---|
| `RELEASE` | `POST /api/mes/work-orders/release` |
| `PAUSE` | `POST /api/mes/work-orders/pause` |
| `CLOSE` | `POST /api/mes/work-orders/close` |
| İlerleme sorgusu | `GET /api/mes/work-orders/{mes_job_id}/progress` |

Pilot v3 rotasında duraklatma, devam ettirme, hedef güncelleme ve kapatma ilk kabul kapsamı dışındadır. İlerleme sorgusu tek istasyonlu emir içindir; rotalı emirlerde operasyon olayları esas alınır.

## 6. MES → ERP üretim olayları

### 6.1 Endpoint ve olay zarfı

- Tek olay: `POST /api/mes/events`
- Batch: `POST /api/mes/events/batch`; gövde JSON array olur, her olay ayrı sonuç alır.
- Tek istasyon olayı `contract_version="1"`; rota operasyon olayı `contract_version="2"` kullanır.
- Rota operasyon olaylarında `mes_job_id`, `work_order_no`, `operation_seq`, `work_center_code` ve `unit`, bırakılan rotadaki aynı operasyonu göstermelidir.

Operasyon olayı örneği:

~~~json
{
  "contract_version": "2",
  "source_event_id": "mes-giyotin-01:evt:00000421",
  "mes_job_id": "WO-2026-000123-KES",
  "work_order_no": "WO-2026-000123",
  "operation_seq": 10,
  "work_center_code": "GIYOTIN-01",
  "unit": "adet",
  "event_type": "PROGRESS",
  "occurred_at_utc": "2026-11-30T09:21:12Z",
  "payload": {"completed_qty_total": 1}
}
~~~

`completed_qty_total` artış miktarı değil, **bu istasyon operasyonunun MES'teki kümülatif toplamıdır**. Aynı operasyon için sayaç 1'den 2'ye çıktığında toplam 2 gönderilir. ERP önceki toplamla farkı hesaplar. MES retry sırasında aynı `source_event_id` ve aynı olay içeriğini korur.

Event türleri:

| `event_type` | `payload` | ERP davranışı |
|---|---|---|
| `PROGRESS` | `{"completed_qty_total": n}` | Artan kümülatif toplamı ve yalnızca fark kadar hareketi uygular. |
| `TARGET_REACHED` | `{"completed_qty_total": n}` | Operasyon toplamı hedefe ulaştı/aştı bildirimidir. |
| `STATION_STATE` | `{"state":"online"}` veya `{"state":"offline"}` | İstasyon snapshot'ını günceller; stok/sayaç değiştirmez. |
| `ERROR` | `{"code":"...","message":"..."}` | Inbox/audit uyarısı oluşturur; kendiliğinden üretim miktarı eklemez. |

Pilot olaylarında `completed_qty_total` MES'in o operasyon için doğruladığı **iyi miktardır**. Hurda miktarı bu iyi toplamına eklenmez. Mevcut event şemasında ayrı hurda miktarı alanı yoktur; hurda bildirimi gerekiyorsa sözleşme genişletilmelidir. Bir sayaç artışı hatalı/şüpheliyse miktarı sessizce düzeltmek yerine `ERROR` ve saha mutabakatını kullanın.

İstasyon durumu örneği; aktif emir yoksa `mes_job_id` anahtarı `null` olur:

~~~json
{
  "contract_version": "2",
  "source_event_id": "mes-giyotin-01:state:00000422",
  "mes_job_id": null,
  "work_order_no": null,
  "operation_seq": null,
  "work_center_code": "GIYOTIN-01",
  "unit": null,
  "event_type": "STATION_STATE",
  "occurred_at_utc": "2026-11-30T09:22:00Z",
  "payload": {"state": "online"}
}
~~~

### 6.2 ERP alındısı, tekilleştirme ve retry

Tek olay endpoint'i olay başına `source_event_id` ve `result` içeren JSON yanıtı döndürür. MES, geçerli `200` yanıtındaki `source_event_id` kendi gönderdiği kimlikle aynıysa alındıyı işler.

| ERP sonucu | MES gönderim kuyruğu davranışı |
|---|---|
| `PROCESSED` | Olay uygulandı; teslim edildi olarak işaretle. |
| `DUPLICATE` | Aynı olay daha önce işlendi; teslim edildi olarak işaretle, yeniden uygulama bekleme. |
| `IGNORED_STALE` | ERP'de daha yeni toplam var; teslim edildi olarak işaretle ve eski sayacı tekrar tekrar gönderme. |
| `UNKNOWN_JOB` | Olay ERP inbox'ına ulaştı, emir eşleşmedi; otomatik retry dışında operatör/entegrasyon eşlemesi gerekir. |
| `WARNING` | Olay incelenmeli; uyarıyı MES kullanıcı/operatörüne görünür kıl. `DUPLICATE` yanıtındaki `original_result` de kontrol edilir. |

- MES olay gövdesini kalıcı outbox'a yazmadan teslim edilmiş saymamalıdır.
- Ağ hatası, timeout, `401/403`, `422` veya geçersiz alındıda olay teslim edilmiş olarak işaretlenmez. Aynı kimlik/gövde kuyrukta kalır; her yeni HTTP denemesi için güncel timestamp ve imza üretilir.
- Aynı `source_event_id` aynı gövdeyle tekrarlanırsa ERP `DUPLICATE` döner ve ikinci stok hareketini üretmez.
- Aynı `source_event_id` farklı içerikle tekrar kullanılırsa ERP ikinci olayı uygulamaz; mutabakat uyarısı üretir. MES her fiziksel olay için kimliği bir kere üretmeli ve tekrar kullanmamalıdır.
- Batch gönderiminde ERP `{"results":[...]}` yanıtında her olayı ayrı raporlar. MES yalnız yanıt içinde eşleşen her kimliğin sonucuna göre ilgili outbox kayıtlarını günceller.

ERP progress kuralları:

- Gelen toplam ERP'deki toplamdan küçükse `IGNORED_STALE`; sayaç/stoğu geriye çekmez.
- Eşit toplam ikinci hareket oluşturmaz.
- Büyük toplamda yalnızca pozitif fark işlenir. BOM tüketimi ve çıktı girişi ERP'deki emir/operasyon tanımından hesaplanır.
- Tanınmayan `mes_job_id` `UNKNOWN_JOB` ile inbox'a alınır; HTTP yanıtı hatasız olsa bile eşleşme çözülmeden entegrasyon uyarısı olarak kalır.
- `TARGET_REACHED` toplamı istasyon hedefinin altındaysa ERP sayacı düşürmez; inceleme uyarısı bırakır.
- Pilot ana emir ancak rota operasyon hedefleri ve ERP stok mutabakatı birlikte sağlandığında tamamlanır. MES'in Paketleme ekranını kapatması tek başına ERP stok mutabakatı anlamına gelmez.

### 6.3 Batch imzası

Batch endpoint'inin gövdesi JSON array olmalıdır; `{"events":[...]}` zarfı değildir. İmza her olay için değil, HTTP isteğinin tüm ham array gövdesi için bir kez hesaplanır. Retry'da array'in her olayı aynı kimlik ve içerikle korunur.

## 7. Komut yanıtı ve durum geçişi

| Sonuç | Outbox | ERP operasyon/emir |
|---|---|---|
| `APPLIED` | `APPLIED` | Komutun amaçladığı MES durumu kesinleşir; v3'te ana emir `RELEASED`, istasyon emirleri hazırdır. |
| `ACCEPTED` | `ACCEPTED` / beklemede | Nihai uygulama onayı değildir; pilot v3'te kullanılmaz. |
| `REJECTED` | `FAILED` | ERP önceki durumunu korur; düzeltme sonrası yeni deneme yeni `request_id` kullanır. |
| Ağ timeout'u/5xx | Retry veya belirsiz | Aynı kimlik ve body ile tekrar edilir; MES duplicate kontrolü yapar. |

ERP'de komut eylemi transactional outbox kaydı oluşturur. Bu nedenle MES ağ geçici olarak erişilemiyorsa ERP'deki kullanıcı eylemi kaybolmaz; arka plan göndericisi yeniden dener. MES'in de ERP'ye giden olaylar için kalıcı outbox tutması gerekir.

## 8. İlerleme sorgusu, duraklatma ve kapatma

Tek iş emri v1 için progress sorgusunun varsayılan yolu:

~~~http
GET /api/mes/work-orders/{mes_job_id}/progress
~~~

Başarılı yanıtın ana alanları `contract_version`, `mes_job_id`, `work_center_code`, `work_order_state`, `completed_qty_total` ve `reported_at_utc` olur. `completed_qty_total` yine kümülatif toplamdır.

~~~json
{
  "contract_version": "1",
  "mes_job_id": "WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "work_order_state": "IN_PROGRESS",
  "completed_qty_total": 13,
  "reported_at_utc": "2026-11-30T09:22:00Z"
}
~~~

Tek istasyon komutları `POST /api/mes/work-orders/pause` ve `POST /api/mes/work-orders/close` yollarında `mes_job_id` ile hedeflenir. `CLOSE` için `final_completed_qty` ve `reason` (`COMPLETED` veya `CANCELLED`) gerekir. Rotalı pilotta pause/resume/close akışları bu v3 pilot sözleşmesinin dışında kalır; bu komutları tüm rota davranışı kararlaştırılmadan kullanmayın.

## 9. Mevcut MES endpoint'iyle uyumluluk kontrolü

MES dalındaki mevcut `POST /api/modules/{module_id}/work-orders/import` endpoint'i `orders` ve `replace_existing` alır; mevcut yanıtı `status: "accepted"` ve sayaç/uyarı alanlarıdır. Bu arayüz FERP/import içindir. ERP'nin v3 adaptörü ise `POST /api/mes/work-orders/release-route` çağırır ve `result: "APPLIED"` veya `result: "REJECTED"` bekler.

Bunlar aynı endpoint/yanıt sözleşmesi değildir. MES geliştiricisi şu iki yoldan birini seçip ERP geliştiricisiyle ortak onaylamalıdır:

1. Önerilen: `/api/mes/work-orders/release-route` ekleyin; v3 mesajını doğrulayın, `orders/station_orders` modeline eşleyin, rota + request sonucu kalıcı yazıldıktan sonra `APPLIED` döndürün.
2. Alternatif: ERP ve MES'in endpoint, auth, alan eşlemesi, senkron kalıcılık ve yanıt kodlarını birlikte değiştirerek mevcut import endpoint'ini ortak komut API'si olarak belirlemesi.

Yalnızca `status: "accepted"` değerini ERP `APPLIED` sonucu saymayın. MES'in paketleme kapanışında yazdığı `ferp_mes_export.v1` dosyası da ERP'nin imzalı üretim olaylarının yerine geçmez; kapanış/dışa aktarma dosyası ayrı bir veri teslimidir.

## 10. Saha öncesi ortak kabul listesi

- [ ] MES v3 endpoint'i ve ERP'nin HTTPS/Bearer yapılandırması aynı ana API adresinde denenir.
- [ ] Katalogdaki ürün kodu, renk, istasyon eşlemeleri, dört çıktı kalemi, BOM/WIP girdileri ve birimler iki ekipçe onaylanır.
- [ ] Bir ana emir için tek `RELEASE_ROUTE` sonrası dört istasyon kimliği tabletlerde görünür.
- [ ] Aynı request ID/body tekrarında ikinci emir oluşmaz; aynı ID farklı body ile `409 IDEMPOTENCY_CONFLICT` alınır.
- [ ] MES, rotayı kalıcılaştırdıktan sonra yanıtlar; ERP yanıt korelasyonunu ve `work_order_state=RELEASED` değerini doğrular.
- [ ] Emir bırakma operatör başlatması veya fiziksel çevrim izni üretmez.
- [ ] Her istasyon için olayda aynı `mes_job_id`, ERP ana emir no, operasyon sırası, ERP iş merkezi, birim ve kümülatif sayaç vardır.
- [ ] Aynı olay tekrar gönderildiğinde ikinci sayaç/stok hareketi oluşmaz; eski toplam `IGNORED_STALE` olur.
- [ ] HMAC doğru ham byte'lar, URL path ve güncel timestamp ile üretilir; yanlış imza ve replay reddedilir.
- [ ] ERP geçici olarak kapalıyken MES olayları kalıcı kuyrukta kalır ve bağlantı dönünce aynı olay kimlikleriyle teslim edilir.
- [ ] Giyotin hedefi kesim adedi, sonraki adımlar kutu adedi olarak doğrulanır; sayaçlar birbirine eklenmez.
- [ ] Pilot üretim sonrasında ERP sayaçları ve stok hareketleri mutabık olur; uyarı varsa emir kapanışı tamamlanmış sayılmaz.
- [ ] İki bilgisayarlı yerel ağ kurulumunda HTTPS sertifikası doğrulanır; internet ve bulut bağımlılığı olmadan LAN akışı çalışır.

## 11. İlgili kaynaklar

- [ERP–MES HTTP pilotu](https://github.com/ertunga2004/MES/blob/at-zeze/pre-sql-two-station/docs/ERP_HTTP_PILOT.md)
- [MES FERP JSON sözleşmesi](https://github.com/ertunga2004/MES/blob/at-zeze/pre-sql-two-station/docs/FERP_JSON_CONTRACT.md)
- [ERP tarafındaki tam alan/validasyon sözleşmesi](https://github.com/ertunga2004/MES/blob/at-zeze/pre-sql-two-station/ERP/docs/erp-mes-contract.md)
- [ERP uygulama kodu ve testleri](https://github.com/ertunga2004/MES/tree/at-zeze/pre-sql-two-station/ERP/erp_production)
