# ERP ↔ MES İş Emri Sözleşmesi

**Sözleşme sürümleri:** `1` (tek istasyon), `2` (operasyon rotası), `3` (tam rota bırakma — pilot önerisi)  
**Durum:** v1/v2 ERP sözleşmesinde tanımlıdır. v3 `RELEASE_ROUTE` pilot önerisidir; ERP ve MES ekipleri endpoint/şema üzerinde anlaşana ve iki taraflı uygulayana kadar destekleniyor sayılmaz.  
**İlgili tasarım:** [`erp-production-design.md`](erp-production-design.md)

## 1. Amaç ve sınır

Bu sözleşme ERP ile MES arasında iş emri seviyesinde veri alışverişini tanımlar. ERP iş emrini, hedefi, malzeme planını ve stok kayıtlarını yönetir. MES istasyonun fiili durumunu ve üretim ilerlemesini yönetir.

ERP bu sözleşme üzerinden bir iş emrini MES'te çalıştırılabilir kılabilir, duraklatabilir veya kapatabilir. **`RELEASE` fiziksel çevrim izni değildir.** ERP sözleşmesinde çevrim başlatma, permit, MQTT, ESP32/Nano komutu, `session_id`, `permit_id` veya `command_id` bulunmaz. İstasyon/operatör koşulları ve her türlü fiziksel çevrim kararı MES'in iç sorumluluğudur.

Bu sözleşme Giyotin MQTT protokol 3 ve 4'ten bağımsızdır. MES her ikisinden gelen telemetriyi kendi içinde normalize eder. Depodaki Giyotin düzeneği bıçaksız servo prototipidir; bu sözleşme sertifikalı makine emniyeti çözümü değildir.

## 2. Ortak biçim kuralları

- JSON UTF-8, `Content-Type: application/json`.
- v1 mesajlarında `contract_version` string olarak tam `"1"`; operasyon rotası mesajlarında `"2"` olmalıdır. Aşağıdaki pilot önerisi `RELEASE_ROUTE` için `"3"` kullanır. v3 henüz ortak onaylı/uygulanmış değildir. Desteklenmeyen sürüm `UNSUPPORTED_CONTRACT_VERSION` ile reddedilir.
- Zamanlar ISO 8601 UTC biçiminde `Z` son ekiyle verilir; örnek `2026-11-28T10:15:30Z`. MES olay alanı `occurred_at_utc`, cihazın saati değil MES'in olayı aldığı/kaydettiği UTC zamandır.
- `request_id` UUID'dir. Sonucu belirsiz ağ/transport tekrarında aynı body ve ID korunur; MES'in kesin `REJECTED` yanıtından sonra kullanıcı yeni deneme başlatırsa yeni ID üretilir.
- `source_event_id` MES tarafından üretilen, en çok 128 karakterlik boş olmayan ve bir olay için sabit kalan benzersiz kimliktir.
- `mes_job_id` v1/v2 komutlarında en çok 39 karakter, `[A-Za-z0-9._-]` kümesinden; benzersiz, tek üretim çalışması boyunca değişmez ve yeniden kullanılmaz. v3 rota komutunda her operasyon kendi `mes_job_id` değerini taşır. Test kimlikleri `TEST-` ile başlar; ERP `ENVIRONMENT=production` iken bu öneki reddeder.
- v1 `work_center_code` ERP'deki istasyon kodudur (örnek `GIYOTIN-01`); v2 olaylarında istasyon kodu veya eşlenmiş MES istasyon anahtarı kullanılabilir. v3'te her operasyon ERP `work_center_code` ve MES `station_code` eşlemesini taşır. `product_code`, ERP `Item.code` değeridir.
- Adet hedefi/tamamlanan toplamı negatif olmayan tam sayıdır; RELEASE hedefi `>0` olmalıdır.
- Bilinmeyen JSON alanları v1'de yoksayılır. Zorunlu alan eksik/yanlış tipteyse `VALIDATION_ERROR` döner.

## 3. Kimlik doğrulama ve tekrar saldırısı koruması

MES, ERP'nin event endpoint'ine istekleri paylaşılan ortam sırrıyla imzalar. İmza HTTP yöntemi, path, timestamp ve ham gövdenin SHA-256 özetiyle hesaplanır. JSON yeniden serileştirilmez.

| Başlık | Anlam |
|---|---|
| `X-ERP-Timestamp` | Unix epoch saniyesi, UTC |
| `X-ERP-Signature` | `v1=` öneki ardından küçük harf hex HMAC-SHA256 |

Canonical dizge şu dört satırdan oluşur; satırlar tek `LF` (`\n`) ile ayrılır, sonda yeni satır yoktur:

```text
UPPERCASE_HTTP_METHOD + "\n" + URL_PATH + "\n" + timestamp + "\n" + lowercase_hex(SHA256(raw_request_body))
```

`URL_PATH`, query string olmadan, URL'deki percent-encoded path biçimidir (ör. `/api/mes/events`). Timestamp başlıktaki Unix saniye değeri olarak canonical dizgeye aynen eklenir. HMAC anahtarı ortam sırrının UTF-8 byte'larıdır; HMAC-SHA256 çıktısı küçük harf hex'e çevrilir ve `v1=` ile öneklenir.

Örnek hesap. Örnek anahtar yalnız dokümantasyon/test içindir; üretim sırrı değildir.

```text
method = POST
path = /api/mes/events
timestamp = 1795860930
raw_body = {"contract_version":"1","source_event_id":"sim-1","mes_job_id":null,"event_type":"STATION_STATE","occurred_at_utc":"2026-11-28T10:15:30Z","payload":{"state":"online"}}
SHA256(raw_body) = 8f5c8e2cd0d7b3fa026ccd88ad56b81e381a5723efedf95fbd6edb3531685c21
canonical = POST\n/api/mes/events\n1795860930\n8f5c8e2cd0d7b3fa026ccd88ad56b81e381a5723efedf95fbd6edb3531685c21
HMAC_SHA256(key="dev-only-example-secret", message=canonical)
X-ERP-Signature = v1=b54084e79d31fbcdb80f35eef3d2fd5dd809d96da449bc04521733fd9a20ecfc
```

Başlangıç replay penceresi ±300 saniyedir ve yapılandırılabilir. Eksik/yanlış imza `401` veya `403 INVALID_SIGNATURE`; pencere dışı timestamp `401/403 STALE_TIMESTAMP` olur. Geçersiz imzalı veya eski istek inbox'a olay olarak alınmaz. Secret yalnız ortam değişkeninde tutulur. ERP→MES komutlarında MES'in HTTP kimlik bilgileri/anahtarı HTTPS taşıması üzerinden yapılandırılır; secret veya token URL'ye eklenmez.

## 4. ERP → MES komutları

### 4.1 Ortak komut zarfı

Her komut JSON'u şunları içerir:

| Alan | Tip | Açıklama |
|---|---|---|
| `contract_version` | string | v1 komutlarında `"1"`; v2 rota operasyonu komutlarında `"2"`; pilot `RELEASE_ROUTE` önerisinde `"3"` |
| `request_id` | UUID string | Bu komutun idempotency anahtarı |
| `command` | string | Mevcut komutlarda `RELEASE`, `PAUSE` veya `CLOSE`; pilot önerisinde `RELEASE_ROUTE` |
| `mes_job_id` | string | v1/v2 için sabit ERP–MES emir/operasyon kimliği; `RELEASE_ROUTE` ana zarfında bulunmaz, her rota adımında bulunur |
| `work_center_code` | string | v1/v2 komutlarında istasyon eşleme kodu; `RELEASE_ROUTE` ana zarfında bulunmaz, her rota adımında bulunur |
| `issued_at` | UTC datetime | ERP'nin komutu oluşturduğu zaman |

HTTP endpoint varsayılanları örnektir; ERP'nin HTTP adaptöründe yollar, alan eşlemeleri, taban URL ve timeout tek yapılandırma/şema kaynağından okunur. Sözleşmenin mantıksal mesaj alanları sabittir.

### 4.2 RELEASE

ERP, yeni emri bırakırken veya PAUSED emri devam ettirirken `RELEASE` gönderir. MES bu komutu emri çalıştırılabilir iş emri olarak kaydetmek/güncellemek için kullanır. Bu komut tek başına fiziksel çevrim başlatmaz veya izin üretmez.

Varsayılan HTTP yolu: `POST /api/mes/work-orders/release`.

Ek alanlar:

| Alan | Tip | Kural |
|---|---|---|
| `product_code` | string | ERP ürün kodu |
| `target_qty` | integer | Pozitif hedef toplamı |
| `completed_qty` | integer | ERP'nin bildiği kesinleşmiş toplam; sayaç sıfırlamak için değil, MES/Nano yeniden başlatma sonrası toplamı eşlemek için |
| `planned_start` | UTC datetime/null | Planlanan başlangıç |
| `planned_end` | UTC datetime/null | Planlanan bitiş |
| `operation_name` | string/null | İstasyon iş tanımı; bilgilendirme amaçlı, en çok 80 karakter |
| `instructions` | string/null | Bilgilendirme amaçlı düz talimat; ERP ilk 500 karakteri gönderir |

Örnek:

```json
{
  "contract_version": "1",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "command": "RELEASE",
  "mes_job_id": "TEST-WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "issued_at": "2026-11-28T10:15:30Z",
  "product_code": "PLATE-01",
  "target_qty": 100,
  "completed_qty": 12,
  "planned_start": "2026-11-28T11:00:00Z",
  "planned_end": "2026-11-28T15:00:00Z"
}
```

#### Aynı `mes_job_id` için tekrarlanan RELEASE

- Aynı `request_id` ve aynı body tekrar geldiyse bu aynı HTTP komutunun retry'sidir: MES ilk sonucu döndürür ve komutu ikinci kez uygulamaz.
- Aynı `mes_job_id` için farklı `request_id` ile RELEASE gelmesi ikinci bir iş emri oluşturmaz; mevcut MES iş emri kaydını günceller (upsert).
- MES emri zaten `RELEASED` veya `IN_PROGRESS` ise tekrarlanan RELEASE tekrar başlatma değildir: MES'in kalıcı tamamlanan toplamı sıfırlanmaz, mevcut durum korunur ve kesinleşmiş toplam `max(MES'in kalıcı toplamı, ERP completed_qty)` olur.
- MES emri `PAUSED` ise RELEASE devam komutudur: MES işi çalıştırılabilir duruma alır ve mevcut sayaç korunur. MES toplamı ve ERP `completed_qty` farklıysa daha büyük doğrulanmış toplam korunur; sayaç geriye alınmaz.
- MES süreci/istasyon kontrolcüsü yeniden başladığında aynı üretim çalışması aynı `mes_job_id` ile sürer. MES kalıcı sayaç ve olay kayıtlarını kullanır; bunlar kayıpsa ERP'nin `completed_qty` değeri kurtarma tabanıdır. RELEASE sıfırdan yeni üretim başlatmaz.
- Baştan yeni bir üretim çalışması başlatmak için yeni ve benzersiz `mes_job_id` gerekir. `CLOSED` veya `CANCELLED` iş emri aynı kimlikle yeniden açılamaz; `INVALID_WORK_ORDER_STATE` döner.
- RELEASE sırasında target güncellemesi, MES'te hedefi uygular. PAUSED işte RELEASE'in devam ettirme etkisi vardır; hedefi güncelleyip işi paused tutma davranışı Q2 kararıdır.

**Açık karar:** RELEASE'in PAUSED emri devam ettirme anlamı MES tarafında aynı olmalıdır. RELEASE ile hedefi değiştirip emri PAUSED tutma semantiği v1'de tanımlı değildir. Bu yüzden ERP tasarımı bu konuda Q2 kararını bekler; sessizce RELEASE ile devam ettirme varsayımı yapmaz.

### 4.2.1 Tam rota bırakma (v3 pilot önerisi)

MES'in üretim tabletleri işe başlamadan önce rotadaki istasyon kimliklerini beklediği için ilk pilotta mevcut operasyon-bazlı `RELEASE` dizisi kullanılmaz. Önerilen `RELEASE_ROUTE`, ana emri ve bütün istasyon operasyonlarını tek komutla MES'e aktarır. MES rotayı kalıcı kaydeder ve yerel kurallarına göre istasyon geçişlerini yönetir. Bu komut operatör ekranında emri hazır eder; makineye çevrim izni vermez.

Önerilen yol `POST /api/mes/work-orders/release-route` olup MES ekibiyle kesinleştirilmelidir. Mevcut MES `POST /api/modules/{module_id}/work-orders/import` ucu `orders` ve `station_orders` JSON'unu alır; `status: accepted` yanıtı tek başına kalıcı rota uygulamasını ispatlamaz. MES adaptörü import sonucunu ve kalıcı durum kaydını doğrulamadan ERP'ye `APPLIED` dönmemelidir. İçe aktarmada `replace_existing: false` kullanılır.

Önerilen gövde:

```json
{
  "contract_version": "3",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "command": "RELEASE_ROUTE",
  "issued_at": "2026-11-29T08:15:30Z",
  "work_order_no": "WO-2026-000123",
  "product_code": "KUTU-MAVI",
  "product_color": "blue",
  "target_qty": 1,
  "unit": "adet",
  "operations": [
    {"operation_seq": 1, "mes_job_id": "WO-2026-000123-KES", "work_center_code": "GIYOTIN-01", "station_code": "giyotin", "target_qty": 2, "unit": "adet", "step_type": "TRANSFORM", "output_item_code": "BANT-KESILMIS"},
    {"operation_seq": 2, "mes_job_id": "WO-2026-000123-BNT", "work_center_code": "BANTLAMA-01", "station_code": "bantlama", "target_qty": 1, "unit": "adet", "step_type": "TRANSFORM", "output_item_code": "KUTU-BANTLI"},
    {"operation_seq": 3, "mes_job_id": "WO-2026-000123-KNV", "work_center_code": "KONVEYOR-01", "station_code": "konveyor", "target_qty": 1, "unit": "adet", "step_type": "PASS_THROUGH", "output_item_code": "KUTU-BANTLI"},
    {"operation_seq": 4, "mes_job_id": "WO-2026-000123-PKT", "work_center_code": "PAKETLEME-01", "station_code": "paketleme", "target_qty": 1, "unit": "adet", "step_type": "TRANSFORM", "output_item_code": "KUTU-MAVI"}
  ]
}
```

Bu bir pilot taslağıdır. MES `work_order_no` değerini ana `order_id` olarak, her `mes_job_id` değerini ilgili `station_order_id` olarak kullanır. ERP istasyon kodu ile MES `station_code` eşlemesi açık konfigürasyondan gelir. Ürün-renk eşlemesi doğrulanmış olmalıdır. Giyotin hedefi bir kutu başına iki kesimdir; Bantlama, Konveyör ve Paketleme hedefleri bir kutu başına birdir. `output_item_code` ve BOM/WIP dönüşümleri ERP stok kartlarıyla eşleşmeden canlı rota gönderilmez.

Bir rota ve `request_id` aynı gövdeyle tekrar gönderilirse ilk sonuç döndürülür; tekrar iş emri/stock hareketi üretmez. Aynı `request_id` farklı gövdeyle gelirse `409 IDEMPOTENCY_CONFLICT` döner. Üretim başladıktan sonra hedef, rota ve operasyon kimlikleri bu pilotta değiştirilmez. İki taraflı onaydan sonra `APPLIED`, rotanın MES'te kalıcı kaydedildiği ve operatöre açılabildiği anlamına gelir; fiziksel üretimin başladığını göstermez.

İlk pilot yalnızca senkron `APPLIED` veya kesin `REJECTED` yanıtı kullanır. `ACCEPTED` bu pilot kapsamında kullanılmaz. İleride asenkron sonuç gerekirse status sorgusu veya callback ayrıca sözleşmeye eklenir. `PAUSE`, devam ettirme, hedef değiştirme ve `CLOSE` ilk pilot kabul kapsamı dışındadır.

### 4.3 PAUSE

Varsayılan HTTP yolu: `POST /api/mes/work-orders/pause`.

Ortak zarfa ek alan gerekmez; `mes_job_id` hedef emri belirler. Mesaj MES'te emri duraklatır. `ACCEPTED` ERP'yi `PENDING` bırakır; yalnız `APPLIED` yanıtı ERP iş emrini `PAUSED` yapar.

```json
{
  "contract_version": "1",
  "request_id": "2b780928-1f21-4f0e-93bc-22995e51e9e3",
  "command": "PAUSE",
  "mes_job_id": "TEST-WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "issued_at": "2026-11-28T11:35:00Z"
}
```

### 4.4 CLOSE

Varsayılan HTTP yolu: `POST /api/mes/work-orders/close`.

Ek alanlar:

| Alan | Tip | Kural |
|---|---|---|
| `final_completed_qty` | integer | ERP'nin mutabık kaldığı kesinleşmiş toplam |
| `reason` | enum | `COMPLETED` veya `CANCELLED` |

```json
{
  "contract_version": "1",
  "request_id": "39fd1ea8-8874-4788-9e4a-d1563752882d",
  "command": "CLOSE",
  "mes_job_id": "TEST-WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "issued_at": "2026-11-28T15:20:00Z",
  "final_completed_qty": 100,
  "reason": "COMPLETED"
}
```

İptal örneğinde `reason` `CANCELLED` ve `final_completed_qty` son bilinen toplamdır. ERP kullanıcı kapatma eyleminde `reconciliation_flag=false` ve en son başarılı `get_work_order_progress` sonucu ERP sayacına eşitse `CLOSE(COMPLETED)` oluşturur. `CLOSE(CANCELLED)` normal iptal yoludur. Her iki halde de `ACCEPTED` pending, yalnız `APPLIED` finaldir; ERP sonucu gelmeden `CLOSED/CANCELLED` durumunu kesinleştirmez. Zorla iptal, ERP içi audit'li outbox eylemidir; MES'e ayrıca bir komut göndermez.

```json
{
  "contract_version": "1",
  "request_id": "7b79cd82-57d3-47e9-bf3e-c04aa137ff6a",
  "command": "CLOSE",
  "mes_job_id": "TEST-WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "issued_at": "2026-11-28T12:30:00Z",
  "final_completed_qty": 13,
  "reason": "CANCELLED"
}
```

### 4.5 Komut yanıtı ve idempotency

Komut sonucu üç ayrı anlam taşır:

- `APPLIED`: MES komutu kalıcı kaydetmiş ve istenen MES iş emri durumunu uygulamıştır. ERP geçişi tamamlayabilir.
- `REJECTED`: MES komutu kesin olarak uygulamamıştır. ERP önceki ERP durumunu korur ve `FAILED` gösterir. Kullanıcı yeniden denerse yeni `request_id` üretilir.
- `ACCEPTED`: MES komutu kalıcı olarak kuyruğa almıştır, fakat henüz uygulandığını bildirmemektedir. `ACCEPTED` bir başarı/uygulama onayı değildir; ERP `PENDING` kalır ve iş emrini `RELEASED/PAUSED/CLOSED` olarak kesinleştirmez.

`APPLIED` ve `REJECTED` final yanıtlarıdır. `202 Accepted`/`result=ACCEPTED` örneği:

```json
{
  "contract_version": "1",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "result": "ACCEPTED",
  "mes_job_id": "TEST-WO-2026-000123",
  "message": "Komut kalıcı kuyruğa alındı; uygulama sonucu henüz belli değil."
}
```

**Q1 — sonuç takibi:** ACCEPTED sonrası ERP'nin final `APPLIED/REJECTED` sonucunu aynı request ID ile komut durum sorgusundan mı, yoksa MES callback/event'iyle mi alacağı uygulama öncesi kararlaştırılmalıdır. Sözleşme bu yol netleşene kadar ACCEPTED yanıtını yalnız pending kabul eder; ERP bu sonucu zaman aşımıyla eş anlamlı sayıp yeni ID üretmez.

Ağ timeout'u veya yanıt kaybı sonucu belirsiz sayılır; ERP aynı body ve aynı `request_id`'yi tekrar yollar. Kesin `REJECTED` sonrası kullanıcı retry'si aynı transport retry'si değildir ve yeni ID taşır.

Uygulama örneği:

```json
{
  "contract_version": "1",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "result": "APPLIED",
  "mes_job_id": "TEST-WO-2026-000123",
  "work_order_state": "RELEASED",
  "completed_qty_total": 12,
  "applied_at_utc": "2026-11-28T10:15:30Z"
}
```

Ret yanıtı:

```json
{
  "contract_version": "1",
  "request_id": "40d5a9d0-5fa7-4a60-9be1-e4ad0a2a66be",
  "result": "REJECTED",
  "error": {
    "code": "WORK_CENTER_UNKNOWN",
    "message": "İstasyon MES'te tanımlı değil.",
    "details": {"work_center_code": "GIYOTIN-01"}
  }
}
```

Kurallar:

- Aynı `request_id` ve aynı komut gövdesi tekrarlanırsa MES ikinci kez uygulamaz; ilk `APPLIED/REJECTED/ACCEPTED` sonucunu veya güncel final sonucu döndürür.
- Aynı `request_id` farklı gövdeyle gelirse `409 IDEMPOTENCY_CONFLICT` döner.
- MES, komut sonucunu idempotency kaydıyla birlikte kalıcılaştırır. Yeniden başlatma bu kaydı silmez.
- ERP'de outbox `PENDING/IN_FLIGHT` veya `ACCEPTED` iken iş emri geçişi tamamlanmış sayılmaz. Final yanıt sonucunda outbox ve iş emri durumu transaction'la güncellenir.
- Belirsiz sonuçta aynı `request_id` ve body tekrar edilir. Kesin `REJECTED` sonrasında yeni kullanıcı denemesi yeni `request_id`/outbox satırı üretir; eski kayıt audit için korunur.

## 5. MES → ERP olayları

### 5.1 Endpoint ve zarf

- Tek olay: `POST /api/mes/events`
- Toplu olay: `POST /api/mes/events/batch`
- Toplu istek tek HTTP imzası taşır; imza ham JSON array gövdesine uygulanır.
- Her olay zarfında `contract_version`, `source_event_id`, `mes_job_id`, `event_type`, `occurred_at_utc`, `payload` alanlarının tümü bulunur.
- `mes_job_id`, `STATION_STATE` dışında boş olmayan ve tanınan iş emri kimliğidir. Aktif iş emri olmadan gelen istasyon durumu için alan yine bulunur ve `null` değeri taşır.

Örnek zarf:

```json
{
  "contract_version": "1",
  "source_event_id": "giyotin-01:evt:00000421",
  "mes_job_id": "TEST-WO-2026-000123",
  "event_type": "PROGRESS",
  "occurred_at_utc": "2026-11-28T12:01:12Z",
  "payload": {"completed_qty_total": 13}
}
```

`occurred_at_utc` MES'in cihaz/telemetri olayını aldığı ve MES olayını oluşturduğu UTC andır. ERP ayrıca kendi `received_at` zamanını kaydeder. Giyotin `uptime_ms`/`at_uptime_ms` değerleri dünya saati değildir; doğrudan bu alana koyulmaz.

### 5.2 Event türleri

| `event_type` | `payload` şeması | Etki |
|---|---|---|
| `PROGRESS` | `{"completed_qty_total": integer >= 0}` | Toplam sayaç bildirimi; ERP yalnız artan farkı işler |
| `TARGET_REACHED` | `{"completed_qty_total": integer >= 0}` | Sayaç bildirimi; toplam hedefe eşit/aşmışsa ERP iş emrini `COMPLETED` yapar |
| `STATION_STATE` | `{"state":"online"}` veya `{"state":"offline"}` | Bilgilendirme; stok/sayaç veya iş emri durumu değiştirmez |
| `ERROR` | `{"code":"CYCLE_UNCERTAIN","message":"Çevrim sonucu operatör doğrulaması bekliyor."}` | Inbox/audit ve uyarı; kendiliğinden tamamlanma/sayaç artışı yok |

`PROGRESS.completed_qty_total` çevrime göre artış değil, o iş emrindeki kümülatif toplamdır. Telemetri kaybı sonrası sayı 12'den 15'e sıçrayabilir; ERP farkı 3 olarak işler. `TARGET_REACHED` olayında toplam `target_qty` altındaysa olay saklanır fakat otomatik `COMPLETED` yapılmaz; inceleme uyarısı üretilir.

Her olayın etkisi, olayın işlendiği andaki ERP iş emri durumuna göre belirlenir:

| Mevcut ERP durumu | `PROGRESS` davranışı |
|---|---|
| `PAUSED` | Yeni toplam ve ilgili stok hareketleri uygulanır, uyarı/audit eklenir, durum `PAUSED` kalır. Yalnızca `PROGRESS` ile `IN_PROGRESS` veya `COMPLETED` geçişi yapılmaz. |
| `RELEASED`, sync `PENDING` dahil | Yeni toplam/stok farkı uygulanır. Pozitif toplam MES'in çalıştığına kanıttır ve durum `IN_PROGRESS` yapılabilir; sync pending kalır, komut sonucu ayrı izlenir. Gecikmiş release yanıtı durumu geri alamaz. |
| `COMPLETED`, `CLOSED`, `CANCELLED` | Daha yüksek toplam ve stok farkı işlenir; `LATE_PROGRESS_AFTER_TERMINAL` uyarısı kaydedilir. Durum terminal kalır ve geri açılmaz. Düşük toplam `IGNORED_STALE` olur. |
| `IN_PROGRESS` | Kümülatif toplam kurallarıyla sayaç/stok uygulanır; durum değişmez. |

`TARGET_REACHED`, hedefe ulaşma bildiriminin açık işareti olduğundan toplam `>= target_qty` ise aktif (`RELEASED`, `IN_PROGRESS`, `PAUSED`) emri `COMPLETED` yapabilir. `COMPLETED/CLOSED/CANCELLED` durumlarından hiçbiri bu olayla geriye alınmaz; terminal durumdan sonra gelirse aynı geç olay uyarısı kullanılır.

Örnek hedefe ulaşma (`TARGET_REACHED`):

```json
{
  "contract_version": "1",
  "source_event_id": "mes-giyotin-01:evt:00000508",
  "mes_job_id": "TEST-WO-2026-000123",
  "event_type": "TARGET_REACHED",
  "occurred_at_utc": "2026-11-28T14:58:00Z",
  "payload": {"completed_qty_total": 100}
}
```

Örnek istasyon durumu (`STATION_STATE`; aktif iş emri yoksa `mes_job_id` anahtarı zorunlu olarak `null`):

```json
{
  "contract_version": "1",
  "source_event_id": "mes-giyotin-01:evt:00000509",
  "mes_job_id": null,
  "event_type": "STATION_STATE",
  "occurred_at_utc": "2026-11-28T14:59:00Z",
  "payload": {"state": "online"}
}
```

Örnek hata (`ERROR`):

```json
{
  "contract_version": "1",
  "source_event_id": "mes-giyotin-01:evt:00000510",
  "mes_job_id": "TEST-WO-2026-000123",
  "event_type": "ERROR",
  "occurred_at_utc": "2026-11-28T14:59:10Z",
  "payload": {
    "code": "CYCLE_UNCERTAIN",
    "message": "Çevrim sonucu operatör doğrulaması bekliyor."
  }
}
```

### 5.3 Tekilleştirme ve sayaç kuralları

- `source_event_id` benzersizdir. Aynı olay ikinci kez gelirse tekrar uygulanmaz ve `200` başarı yanıtı döner (`DUPLICATE`).
- Aynı kimlikle farklı içerik gelirse olay ikinci kez uygulanmaz; `IDEMPOTENCY_CONFLICT` sonucu operatör hata kuyruğuna alınır. (İlk payload kayıtlı kalır.)
- Bilinmeyen `mes_job_id` olayları reddedilmez. Inbox'a `UNKNOWN_JOB` sonucu ile yazılır ve `200` yanıtlanır; entegrasyon ekranında insan eşlemesi/incelemesi gerekir.
- Gelen toplam ERP'deki `completed_qty` değerinden düşükse inbox `IGNORED_STALE` olur. Sayaç veya stok geri gitmez.
- Gelen toplam eşit veya yüksekse yalnızca pozitif `delta` kadar hareket yazılır. Delta sıfırsa üretim hareketi üretilmez.
- Birim başına BOM bileşen miktarı `qty_per_unit` ise tüketim `delta * qty_per_unit`; mamul girişi `delta` olur. Her hareket idempotency anahtarı `wo:{work_order_id}:qty:{new_total}:{item_id}:{move_type}` biçimindedir. Aynı toplam artışından türetilen farklı item/move_type hareketleri ayrı ayrı kaydedilir.
- Stok eksiye düşecek olsa da MES olayı ve sayaç işlenir; hareket stoğu negatif yapabilir, `stock_mismatch` uyarısı konur.
- Hedef aşılırsa gerçek MES toplamı tutulur ve aşım uyarısı gösterilir. ERP yeni izin veya üretim komutu üretmez.
- MES `ERROR` olayı iş emrini otomatik ilerletmez. Gerekli fiziksel/operatör mutabakatından önce yeni çevrim kararı MES'e aittir.

### 5.4 Olay yanıtları

Tek olay başarılı/dupe/bilinmeyen iş emri için `200 OK`:

```json
{
  "source_event_id": "giyotin-01:evt:00000421",
  "result": "PROCESSED",
  "mes_job_id": "TEST-WO-2026-000123",
  "completed_qty_total": 13
}
```

Olası `result`: `PROCESSED`, `DUPLICATE`, `IGNORED_STALE`, `UNKNOWN_JOB`, `WARNING`. Hatalı şema `422 VALIDATION_ERROR`; imza/timestamp `401/403`; desteklenmeyen sürüm `422 UNSUPPORTED_CONTRACT_VERSION`.

Batch yanıtı her olayı ayrı raporlar ve endpoint gövdesini başarıyla alıp işlemişse `200 OK` döner:

```json
{
  "results": [
    {"source_event_id":"giyotin-01:evt:00000421","result":"PROCESSED"},
    {"source_event_id":"giyotin-01:evt:00000420","result":"IGNORED_STALE"}
  ]
}
```

## 6. İlerleme sorgusu ve mutabakat

MesGateway `get_work_order_progress(mes_job_id)` için varsayılan MES yolu `GET /api/mes/work-orders/{mes_job_id}/progress` olur; gerçek yol/alan eşlemesi adapter config'inden gelir.

Başarılı yanıt:

```json
{
  "contract_version": "1",
  "mes_job_id": "TEST-WO-2026-000123",
  "work_center_code": "GIYOTIN-01",
  "work_order_state": "IN_PROGRESS",
  "completed_qty_total": 13,
  "reported_at_utc": "2026-11-28T12:02:00Z"
}
```

`completed_qty_total` kesinleşmiş kümülatif toplamdır. MES sayacı ERP'den yüksekse fark, event ile aynı stok/idempotency kuralları kullanılarak uygulanır. ERP sayacı MES'ten yüksekse ERP otomatik olarak düşürülmez; `reconciliation_flag` açılır ve insan kararı istenir. MES erişilemezse mutabakat sonucu `UNAVAILABLE` kaydedilir; açık iş emri değişmeden kalır.

## 7. Hata biçimi ve kodları

ERP ve MES hata yanıtları mümkün olduğunca şu ortak biçimdedir:

```json
{
  "error": {
    "code": "WORK_CENTER_UNKNOWN",
    "message": "İstasyon tanınmadı.",
    "details": {"work_center_code": "GIYOTIN-99"}
  }
}
```

| Kod | Anlam |
|---|---|
| `VALIDATION_ERROR` | Zorunlu alan, tip veya değer kuralı geçersiz |
| `UNSUPPORTED_CONTRACT_VERSION` | Sözleşme sürümü desteklenmiyor |
| `WORK_ORDER_UNKNOWN` | Komut veya progress sorgusunda MES tarafında bilinmeyen iş emri |
| `UNKNOWN_JOB` | ERP event inbox sonucu; olay HTTP `200` ile alınır, hata kuyruğunda görünür |
| `WORK_CENTER_UNKNOWN` | İstasyon MES'te tanımlı değil |
| `ITEM_UNKNOWN` | Ürün MES eşlemesinde yok |
| `INVALID_WORK_ORDER_STATE` | Komut mevcut MES iş emri durumu için geçersiz |
| `TARGET_INVALID` | Hedef/tamamlanan toplam alanları geçersiz |
| `TARGET_BELOW_COMPLETED` | Yeni hedef, kesinleşmiş toplamdan düşük |
| `IDEMPOTENCY_CONFLICT` | Aynı idempotency kimliği farklı içerikle tekrar kullanıldı |
| `REQUEST_ID_UNKNOWN` | Komut sonucu sorgusunda bilinmeyen request ID |
| `INVALID_SIGNATURE` / `STALE_TIMESTAMP` | Webhook kimliği geçersiz veya replay penceresi dışında |
| `MATERIALS_INSUFFICIENT` | ERP release önkoşulu; eksik item ve miktarları `details` içinde döner |
| `MES_JOB_ID_INVALID` / `TEST_JOB_ID_FORBIDDEN` | ERP iş emri kimliği biçimi geçersiz veya test kimliği production ortamında kullanılmış |
| `INVALID_TRANSITION` / `VERSION_CONFLICT` | ERP iş emri geçiş tablosu veya iyimser kilit reddi |
| `RECONCILIATION_REQUIRED` | ERP'de kapanış önkoşulu sağlanmadı; ERP API yanıtı |
| `MES_UNAVAILABLE` | Ağ/transport hatası; HTTP uygulama yanıtı yok, ERP sonucu belirsiz kabul edip aynı request ID ile tekrarlar |
| `INTERNAL_ERROR` | Beklenmeyen sunucu hatası; ayrıntı secret/veri sızdırmaz |

HTTP dışı event sonuçları `PROCESSED`, `DUPLICATE`, `IGNORED_STALE`, `UNKNOWN_JOB`, `WARNING`'dır. `LATE_PROGRESS_AFTER_TERMINAL` bir inbox warning code'udur. `APPLIED`, `ACCEPTED`, `REJECTED` hata kodu değil komut sonuç değeridir. Timeout/bağlantı kopması HTTP hata gövdesi değil, transport belirsizliğidir.

## 8. HTML MES simülatörü (geliştirme aracı)

ERP içindeki `/dev/mes-simulator` yalnız `ENVIRONMENT=test` iken kaydedilir; diğer ortamlarda `404` verir. Bu sayfa sözleşmeyi geliştirme/test amacıyla uygular ve gerçek MES bağlantısı kurmaz.

- Kullanıcı `mes_job_id` seçip `PROGRESS`, `TARGET_REACHED`, `STATION_STATE` veya `ERROR` olayı gönderebilir.
- Sayfa `source_event_id` üretir ve tam event JSON'unu gösterir. Gönderilen event'in tekrarını (`DUPLICATE`) ve eski toplamlı progress'i (`IGNORED_STALE`) tek tıkla yeniden gönderebilir.
- Sayfa event'in HTTP yöntemi/path/timestamp/body digest alanlarıyla sözleşmedeki canonical HMAC imzasını backend'de üretir ve imzayı gösterir. HMAC secret browser'a gönderilmez. Event, gerçek MES gibi ERP'nin imzalı event endpoint'ine gider; ERP yanıtı sayfada görünür.
- Mock MES paneli ERP outbox'ından gelen `RELEASE`, `PAUSE`, `CLOSE` komutlarını listeler. Geliştirici her komutu `APPLIED`, seçilebilir kodlu `REJECTED` veya yanıt vermeyen timeout olarak işaretleyebilir. Timeout sonucu belirsiz kalır ve retry aynı `request_id` kullanmalıdır; kesin ret sonrası kullanıcı retry'si yeni ID taşır.
- Simülatör hiçbir durumda fiziksel çevrim, MQTT veya izin kavramı/eylemi içermez. Production ortamında sayfa ve yardımcı endpoint'leri erişilemez.

## 9. Sorumluluk özeti

| ERP yapar | MES yapar |
|---|---|
| Ürün, BOM, stok ve iş emrini yönetir | İş emrini istasyon/operasyon akışına eşler |
| Malzeme uygunluğu ve ERP iş emri geçişlerini doğrular | Sahadaki iş emri/istasyon ve operatör durumunu yönetir |
| Sürüm/kimlikli release, pause, close komutlarını outbox'tan gönderir | Komutları idempotent uygular, sonuç/ret döndürür |
| İş emri toplam sayaç olaylarını tekilleştirir; stok hareketlerini farktan üretir | Firmware/MQTT telemetrisini normalize edip kümülatif ilerlemeyi yayınlar |
| HMAC, inbox/outbox, audit ve mutabakatı uygular | Fiziksel çevrim izinleri ve istasyon emniyet/işleyiş koşullarını kendi sınırında ele alır |

ERP hiçbir durumda fiziksel çevrim izni veya makine hareketi üretmez. Giyotin protokol 4'e geçiş, MES tarafının uygulama işidir ve ERP sözleşme alanlarını değiştirmez.

## 10. Operasyon rotası ve WIP sözleşmesi (v2)

ERP istasyon kataloğundaki `giyotin`, `bantlama`, `konveyor` ve `paketleme` anahtarlarını rota adımlarına bağlar. Tekniker, kalite ve malzeme destek işlevleridir; bu üretim rotasının istasyonları değildir. Rota adımları iş emri oluşturulurken snapshot edilir ve her adım için ayrı, değişmez `mes_job_id` kullanılır.

Genel v2 akışında rota kullanan iş emri için her operasyon ayrı `RELEASE` gövdesi ve ayrı `mes_job_id` taşır. İlk pilotta bu sıralı bırakma dizisi kullanılmayacaktır; pilot için önerilen v3 `RELEASE_ROUTE` bütün `station_orders` kayıtlarını birlikte önceden yükler. Aynı pilot emrinde iki yöntem karıştırılmaz.

`operation_name` (en çok 80 karakter) ve `instructions` (ERP'de en çok 2000 karakter, MES'e en çok 500 karakter; ERP ilk 500 karakteri gönderir) RELEASE içinde yalnızca bilgilendirme alanlarıdır. MES bunları yok sayabilir veya operatör ekranında gösterebilir; akış, durum makinesi, stok hesabı, imza ve idempotency davranışını değiştirmez. `contract_version` aynı kalır (`1` tek adımlı, `2` rota operasyonu). Wire alanı `work_center_code` önceki MES istemcileriyle uyumluluk için korunmuştur; ERP ekranı ve veri modeli “istasyon” adını kullanır.

v2 `PROGRESS` ve `TARGET_REACHED` olayları ortak event alanlarına ek olarak `work_order_no`, `operation_seq` ve `work_center_code` taşır. ERP bu değerleri ilgili operasyonun `mes_job_id` kaydıyla doğrular. v3 tam rota komutu onaylanırsa pilot olayları da operasyon başına aynı v2 event gövdesini kullanır; `source_event_id`, MES `event_uid` değerinden türetilir ve retry'de değişmez. `completed_qty_total` istasyon operasyonunun kümülatif sayacıdır. ERP yalnızca artan farkı uygular. MES'in tekil istasyon olaylarını toplama/kümülatif sayaca dönüştürme yöntemi adaptör sözleşmesinde doğrulanmalıdır.

Pilot hedefleri bir sağlam kutu başına Giyotin `2 adet`, Bantlama `1 adet`, Konveyör `1 adet`, Paketleme `1 adet` olarak önerilir. Giyotin/Bantlama WIP ürün kodları ve Bantlama BOM tüketimleri ERP stok kartlarıyla doğrulanmadan otomatik stok dönüşümü etkinleştirilmez. Konveyör yalnız taşıma/izleme yapıyorsa `PASS_THROUGH` olur. Ana ERP emri, ancak son Paketleme `TARGET_REACHED` olayı ve sayaç/stok mutabakatı tamamlandıktan sonra `COMPLETED` olur. `CLOSED` ayrı kullanıcı onayı ve mutabakat gerektirir.

v2 `STATION_STATE` olayı iş emri olmasa da gönderilebilir ve `work_center_code` zorunludur. `payload.state` `online` veya `offline` olur. ERP her istasyon için en yeni olay zamanını saklar; daha eski istasyon olayları yok sayılır. Ana sayfa bu durum, aktif operasyon ve iş emri ilerlemesini gösterir.

Operasyon ıskartası ERP'de gerekçe ve idempotency kimliğiyle kaydedilir, stoktan düşülür ve iyi miktar hesabına yansır. Çok adımlı rotalarda eski iş emri düzeyi progress-reconciliation sorgusu kullanılamaz; bu akışta MES operasyon olayları referanstır. v1, mevcut tek merkezli iş emirleriyle geriye uyumluluk için korunur.
