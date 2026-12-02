# ERP Üretim Modülü Tasarımı

**Durum:** ERP üretim modülü için tasarım referansı; kodda mevcut özellikler ve henüz uygulanmamış v3 pilot önerileri birlikte belgelenir. `RELEASE_ROUTE` v3 ve saha bağlantısı uygulanmış kabul edilmez.  
**Sözleşme:** [`erp-mes-contract.md`](erp-mes-contract.md)

**Pilot entegrasyon notu:** Mevcut ERP v2 tasarımı operasyonları sırayla `RELEASE` eder. İncelenen MES tablet akışına göre pilot önerisi, bütün istasyon emirlerini tek `RELEASE_ROUTE` v3 komutuyla önceden yüklemektir. Bu öneri iki tarafça onaylanıp uygulanana kadar yürürlükte bir özellik değildir; pilot ERP kodu ve MES adaptörü ayrıca güncellenmelidir.

## 1. Keşif özeti

Mevcut MES, `mes_web/` altında Python tabanlı bir web uygulamasıdır. Giriş noktası `python -m mes_web`; `app.py` FastAPI kullanır, `mqtt_runtime.py` Paho MQTT ile telemetri alıp komut yayınlar. `config.py`, istasyon ve MQTT ayarlarını ortam değişkenlerinden oluşturur. Çalışma durumu dosya tabanlı runtime/store yapısında tutulur; Excel workbook'u operasyonel log ve rapor sink'i olarak kullanılır. Bu ERP'nin veri deposu veya bağımlılığı olmayacaktır.

Giyotin firmware kaynakları protokol 4'ü kullanır. Güncel `MES-giyotin/MES-Entegrasyon/Giyotin-MES-Kullanim-Kilavuzu.md`, `PERMIT`, artan `permit_id` ve olay kimliği kullanımını tarif eder. Eski `MES-giyotin/docs/Giyotin-MES-Entegrasyon-Belgesi.md` protokol 3 `START/STOP`, `job_id` ve sayaç alanlarını anlatır. Mevcut `mes_web/giyotin_runtime.py` hâlâ eski alan ve davranışlara dayanır; mevcut MES uygulamasının protokol 4 ile uçtan uca uyumlu olduğu varsayılmamalıdır.

ERP, MES'in üstünde duran bağımsız üretim planlama ve stok uygulamasıdır. ERP iş emrini ve malzeme planını yönetir. MES istasyon, çevrim izni, operatör ve sahadaki fiili ilerlemeyi yönetir. ERP'de fiziksel çevrim/izin düğmesi veya endpoint bulunmaz. ERP MQTT, ESP32/Nano, `session_id`, `permit_id` ve `command_id` kavramlarını bilmez.

## 2. Teknoloji kararları

| Konu | Karar |
|---|---|
| Python/API | Python 3.11+, FastAPI, Pydantic; Windows 10/11, PowerShell ve VS Code terminali desteklenir. README iki başlatma biçimini de anlatır: `py -m erp_production` ve `python -m erp_production` |
| Veri erişimi | SQLAlchemy 2.x ve Alembic; SQLite'a özgü iş kuralları kullanmadan PostgreSQL'e taşınabilir model |
| Veritabanı | Yerel SQLite dosyası; WAL, `busy_timeout` ve `foreign_keys=ON`; ilk sürüm outbox işçisi tek süreç/tek işçi. Windows varsayılanı `%LOCALAPPDATA%\ERPProduction\erp.sqlite3`; değer yoksa proje `data/` klasörüne düşer |
| Arayüz | Sunucu taraflı Jinja2 şablonları, gerekirse HTMX; SPA yok |
| Test/kalite | `requirements.txt` içinde doğrudan bağımlılıklar sürüme sabitlenir; pytest, httpx ve ruff; Windows'ta da tüm testler çalıştırılır. Demo ve testler varsayılan olarak `MockMesGateway` kullanır |
| Erişim | Kullanıcı girişi ve rol/yetki sistemi yoktur; UI/API erişimini ağ yapılandırması sınırlar. Form eylemleri CSRF token ile korunur |
| Zaman | Veritabanında UTC; ekranda Europe/Istanbul yerel saati; Windows'ta IANA timezone verisi için `tzdata` bağımlılığı |
| Dosya/encoding | Yol işlemleri yalnız `pathlib`; metin ve kaynak dosyaları UTF-8; CSV dışa aktarma Türkçe Excel uyumluluğu için UTF-8 BOM kullanır |
| Yapılandırma | Ortam değişkenleri ve `.env.example`; sırlar depoya girmez |
| Excel | Veritabanı değildir. Şablonlu içe aktarma doğrulama/önizleme ve kullanıcı onayıyla; rapor/dışa aktarma. Uygulama dilimlerinin en sonuncusu |
| Yedek | `python -m erp_production backup` ve Windows `backup.ps1`; SQLite çevrimiçi yedekleme API'siyle tarih damgalı kopya |
| Çalıştırma | `py -m erp_production`, `python -m erp_production` ve Windows `start.ps1`; `mes_web` modüllerine bağımlılık yok |

Windows README adımları proje dizininde `py -m venv .venv`, `.\.venv\Scripts\Activate.ps1` ve `python -m pip install -r requirements.txt` komutlarını içerir. README ayrıca `py` launcher'ı bulunmadığında `python` alternatifiyle venv/başlatma/backup adımlarını verir. `start.ps1` ve `backup.ps1` PowerShell'den çağrılır. POSIX'e özgü shell komutları veya sabit POSIX dosya yolları çalışma/backup sürecine konmaz; Python içindeki yol birleştirme `pathlib` kullanır.

SQLite dosyası yerel tek uygulama örneği içindir. WAL çoklu süreçli işçi/çok düğümlü dağıtım hedefi değildir. SQLite yazma kilidi ve timeout ayarları merkezi veritabanı işlemlerinin kısa tutulmasını gerektirir. Süreç başına ikinci outbox işçisi çalıştırılmaz.

Windows'ta veritabanı `%LOCALAPPDATA%\ERPProduction\erp.sqlite3` altında tutulur; `%LOCALAPPDATA%` yoksa proje içindeki `data/erp.sqlite3` yedeği kullanılır. Bu dosya OneDrive eşitleme klasörüne, ağ paylaşımına veya WAL kilitleme davranışı garanti edilmeyen senkronize klasöre taşınmamalıdır. `data/`, veritabanı/WAL/SHM dosyaları, `.venv/`, yedekler ve yerel sır dosyaları `.gitignore` ile dışarıda tutulur. Windows saat dilimi dönüşümü `zoneinfo` ile yapılır ve `tzdata` paketinden yararlanır.

## 3. Mimari ve veri akışları

```text
Kullanıcı ── Jinja2 UI ── FastAPI /api/v1 ── Üretim servisleri ── SQLAlchemy ── SQLite
                                  │                    │
                           MES event API          Transactional outbox
                                  │                    │
                         Inbox / audit          Tek outbox işçisi
                                                       │
                                      MesGateway: release / pause / close / progress
                                             ┌─────────┴─────────┐
                                       MockMesGateway        HttpMesGateway
```

- Ürün, BOM, stok ve iş emri kuralları domain/servis katmanında; API ve UI bu kuralları atlayamaz.
- `MesGateway` arayüzü `release_work_order`, `pause_work_order`, `close_work_order`, `get_work_order_progress` işlemlerini sunar.
- `MockMesGateway` bellek içi sahte MES'tir; demo, geliştirme ve otomatik testlerde kullanılır. Gerçek HTTP bağlantısı açıkça yapılandırılmadıkça devreye girmez.
- `HttpMesGateway` taban URL'si, yolları, istek/yanıt alan eşlemeleri, zaman aşımı ve kimlik bilgilerini tek doğrulanmış yapılandırma/şema kaynağından alır. Varsayılan mock modu gerçek MES'e trafik göndermez.
- Durum değişikliği isteği, audit kaydı ve gerekiyorsa outbox satırı aynı DB transaction'ında yazılır. Ağ çağrısı transaction içinde yapılmaz.
- Gelen MES olayı önce imza/zaman doğrulamasından geçer; inbox, sayaç, stok hareketi ve audit etkileri tek transaction'da uygulanır. Olayın tekrarı idempotent başarı yanıtı alır.
- `POST /api/mes/events` ve toplu sürümü ERP'ye gelen webhook'lardır; bunlar `/api/v1` kullanıcı CRUD API'sinden ayrı tutulur.
- `ENVIRONMENT=test` olduğunda `/dev/mes-simulator` geliştirme ekranı MockMesGateway ve aynı imzalı event endpoint'ini kullanır. Diğer tüm ortamlarda route `404` verir; HTML ekranı hiçbir koşulda fiziksel çevrim, MQTT veya izin işlemi sunmaz.

### Test MES simülatörü

`/dev/mes-simulator`, yalnız `ENVIRONMENT=test` iken sunulan HTML geliştirme aracıdır. Kullanıcı bir `mes_job_id` seçer; `PROGRESS`, `TARGET_REACHED`, `STATION_STATE` veya `ERROR` olayı kurup gönderebilir. Sayfa `source_event_id` üretir ve gönderilen kimlik/yük/zaman/imzayı görünür kılar; aynı olayı duplicate olarak tekrar gönderme, daha düşük toplamlı stale progress gönderme ve ERP'nin HTTP yanıtını görme kontrolleri bulunur. HMAC imzası sözleşmedeki HTTP method + URL path + timestamp + raw body SHA-256 digest canonical dizgesine göre backend'de hesaplanır; secret tarayıcıya verilmez.

Mock MES görünümü ERP outbox'ından gelen `RELEASE`, `PAUSE`, `CLOSE` komutlarını ve deneme bilgilerini listeler. Geliştirici her komut için `APPLIED`, seçilebilir hata kodlu `REJECTED` veya yanıt vermeyen timeout sonucu simüle edebilir. Bu akışlar gerçek MES'e HTTP çağrısı yapmaz ve yalnız mock gateway/outbox test verisini değiştirir. Test endpoint'leri ve simülatör route'u production app'te kaydedilmez veya production ortamında `404` ile kapanır.

## 4. Veri modeli ve kısıtlar

Alan tipleri uygulamada taşınabilir SQL tipleriyle saklanır. Miktarlar kayan nokta değil sabit hassasiyetli Decimal/Numeric olarak işlenir; sayaç/target adetleri pozitif tam sayıdır. Tüm `created_at`, `received_at`, `processed_at`, plan ve olay zamanları UTC'dir.

| Tablo | Önemli alanlar ve kısıtlar |
|---|---|
| `Item` | `id`, `code UNIQUE`, `name`, `uom`, `item_type` (`raw|semi|finished`), `active`; pasif kalem yeni BOM/emirde seçilemez |
| `Bom` | `id`, `product_item_id FK`, `version`, `active`; aynı ürün/sürüm benzersiz, ürün başına en fazla bir aktif BOM |
| `BomLine` | `id`, `bom_id FK`, `component_item_id FK`, `qty_per_unit > 0`, `operation_seq NULL veya rota adımı`, `position`; BOM ve bileşen çifti benzersiz |
| `BomAudit` | `id`, `bom_id`, mamul/bileşen kimlikleri, `action`, eski/yeni adet, aktör (`actor`), `created_at`; satır ekleme, düzenleme, silme ve sıralama değişiklikleri eklemeli kaydedilir |
| `Station` | `id`, `code UNIQUE`, `name`, `mes_station_key UNIQUE`, `active`; başlangıç kaydı `GIYOTIN-01` |
| `StationOperation` | `id`, `station_id FK`, sistem genelinde benzersiz `name`, `active`; her operasyon tek istasyona aittir |
| `RouteTemplateStep` | `route_template_id FK`, 10'ar artan `seq`, `operation_id FK` (rota başına benzersiz); istasyon ve operasyon adı katalog ilişkisinden türetilir. Ayrıca `instructions NULL` (2000), `TRANSFORM|PASS_THROUGH`, girdi/çıktı kalemleri, karttan gelen UOM'lar ve ayrı miktarlar |
| `WorkOrderOperation` | Rota adımı oluşturulurken istasyon, iş tanımı, talimat ve ayrı girdi/çıktı miktarları iş emrine snapshot edilir; her adımın `mes_job_id` değeri ayrıdır |
| `StockBalance` | `item_id PK/FK`, `on_hand`; bakiye stok hareketlerinin toplamıyla tutarlı tutulur |
| `StockMove` | `id`, `item_id FK`, `qty`, `move_type`, `ref_type`, `ref_id`, `reason`, `created_at`, `idempotency_key UNIQUE NULL`; indeks `(item_id, created_at)` ve `(ref_type, ref_id)` |
| `WorkOrder` | `id`, `wo_no UNIQUE`, `mes_job_id UNIQUE immutable`, `product_item_id FK`, `bom_id FK`, `station_id FK`, `target_qty > 0`, `completed_qty >= 0`, `status`, `mes_sync_status` (`PENDING|SYNCED|FAILED|WARNING`), `reconciliation_flag`, `stock_mismatch`, `target_exceeded`, `reconciled_completed_qty`, `last_reconciled_at`, `planned_start/end`, `priority`, `released_at`, `closed_at`, `version`; indeks `(status, planned_start)`, `(station_id,status)` |
| `WorkOrderEvent` | `id`, `work_order_id FK`, `from_status`, `to_status`, `reason`, `actor`, `created_at`; iş emri geçmişi eklemeli/audit amaçlıdır |
| `MesOutbox` | `id`, `request_id UUID UNIQUE`, `work_order_id FK`, `command`, `payload JSON`, `status`, `attempts`, `next_attempt_at`, `last_error`, `created_at`; indeks `(status,next_attempt_at)` ve `(work_order_id,status)` |
| `MesInbox` | `id`, `source_event_id UNIQUE`, `work_order_id NULL FK`, `payload JSON`, `received_at`, `processed_at`, `result`, `error`; indeks `(result,received_at)` |

Manuel stok düzeltmesinde `reason` zorunludur ve negatif bakiyeye yol açan düzeltme reddedilir. MES kaynaklı gerçekleşmiş üretim hareketi yetersiz stok yüzünden reddedilmez; stok negatif olabilir ve uyuşmazlık bayrağı/uyarısı oluşturur. Üretim tüketimi ve mamul girişi yalnızca yeni tamamlanan miktar farkı kadar yazılır. Her hareketin idempotency anahtarı `wo:{work_order_id}:qty:{new_total}:{item_id}:{move_type}` biçimindedir; aynı sayaç artışından oluşan farklı malzeme ve hareket türleri ayrı anahtar kullanır.

`mes_job_id`: en çok 39 karakter, yalnızca `[A-Za-z0-9._-]`, benzersiz ve üretim çalışması boyunca sabit. `ENVIRONMENT=test|production`; testte üretilen/başında `TEST-` bulunan kimlikler production ortamında reddedilir. Ortak, kimlik doğrulamasız `broker.emqx.io` test broker'ına yalnızca sentetik kimlikler gider; ERP'nin bu broker'a doğrudan erişimi yoktur.

### BOM ürün ağacı

`/boms` kökte mamulü, altında stok kartından seçilmiş bileşenleri gösterir. Bileşen miktarı birim başınadır; birimi stok kartından gelir. Ağaçta en fazla dört seviye bulunur; yalnızca operasyon atanmış yarı mamul satırı alt bileşen alabilir. Aktif rota varsa `operation_seq` adımlara göre gruplandırılır; boş değer önceki davranıştaki gibi ilk operasyonda tüketilir. Yarı mamulün aktif BOM'una bağlantı verilir; mevcut ağaç bu bağlantıyı otomatik açmaz. Kök veya bileşen satırı seçildiğinde o satıra ait sade eylem menüsü açılır. Kök menüsünde bileşen ekleme; uygun bileşen menüsünde aynı seviyeye/alt seviyeye ekleme, düzenleme, sıralama ve silme bulunur. Ekleme ve düzenleme formları seçili satırın altında açılır; mevcut POST uçları ve servis doğrulamaları kullanılır. Ağaçtaki miktar, stok ve eksik değerleri birim eki olmadan gösterilir. Ekleme/düzenleme formlarının stok kartı birim yardımı ve API birim alanları korunur. Bileşen ekleme/düzenleme/silme ve sıralama değişiklikleri `bom_audits` tablosuna kullanıcı, mamul, bileşen ve eski/yeni adet bilgisiyle yazılır. Açık iş emirleri BOM satırlarının anlık halini tüketim anında okur; BOM revizyonu mevcut iş emri davranışını değiştirmez.

## 5. İş emri durum makinesi

Geçişler tek domain servisinde açık tabloyla doğrulanır. Her mutasyon beklenen `version` ister; uyuşmazlık `409 VERSION_CONFLICT` olur. İş emri başına aynı anda en fazla bir komut outbox'ta `PENDING/IN_FLIGHT` olabilir. Bekleyen komut çözülene dek çakışan eylem reddedilir. Ağ işlemi transaction dışında yapılır.

| İstek / geçiş | Ön koşullar | Transaction içi ve MES yan etkileri |
|---|---|---|
| `DRAFT → PLANNED` | Ürün, aktif BOM, istasyon ve hedef tanımlı; hedef `>0`; plan tarihleri geçerli | Durum, `version`, `WorkOrderEvent` güncellenir; stok/outbox yok |
| `PLANNED → RELEASED` isteği | Aktif ürün/BOM, istasyon eşlemesi, `target_qty>0`, malzeme uygunluğu; eksikler alan bazında döner | Genel v2 akışında ayrı operasyon `RELEASE` komutları; pilot önerisinde bütün istasyonları içeren tek `RELEASE_ROUTE` outbox ve audit aynı transaction'da oluşturulur. Pilot rota MES'e kalıcı yazılana kadar `PLANNED`, sync `PENDING` kalır. Kesin APPLIED yanıtında progress yoksa `RELEASED`; bu sırada ilerleme geldiyse `IN_PROGRESS` korunur. Kesin red/son belirsiz deneme hatasında ilerleme yoksa `PLANNED`, sync `FAILED`; progress geldiyse yürütme durumu geriye alınmaz, sync/reconciliation uyarısı açılır. `RELEASE_ROUTE` henüz öneridir; kodda destekleniyor varsayılmaz |
| `RELEASED → IN_PROGRESS` | MES'ten geçerli ilerleme toplamı, başlangıç gösteren olay | ERP tarafından manuel başlatılmaz; ilk geçerli pozitif ilerleme olayıyla durum/audit güncellenir ve artan fark stoklanır |
| `RELEASED` veya RELEASE sync `PENDING` iken `PROGRESS` | Bilinen iş emri, geçerli imza ve toplam | Toplam/sarf/mamul farkı işlenir. Toplam pozitifse MES fiili üretim kanıtı olarak durum `IN_PROGRESS` olur; sync sonucu komut yanıtı çözülene kadar ayrı tutulur. Sonradan gelen RELEASE yanıtı durumu geriye alamaz |
| `PAUSED` iken `PROGRESS` | Bilinen iş emri ve geçerli toplam | Sayaç ve artan stok hareketleri işlenir, uyarı/audit kaydı eklenir; durum `PAUSED` kalır. `PROGRESS` tek başına `COMPLETED` yapmaz |
| `COMPLETED`, `CLOSED` veya `CANCELLED` sonrası geç `PROGRESS`/`TARGET_REACHED` | Bilinen iş emri, event tekilleştirmesinden geçmiş geçerli toplam | Daha yüksek toplam ve fark hareketleri işlenir; geç olay uyarısı ve inbox/audit sonucu kaydedilir. Terminal durum asla geri alınmaz; hedef aşımı ayrıca işaretlenir |
| `IN_PROGRESS → PAUSED` isteği | İş emri aktif, bekleyen komut yok | Durum, MES onayı gelene kadar `IN_PROGRESS` kalır; `PAUSE` outbox ve sync `PENDING`. Onayda `PAUSED`; red/son deneme hatasında `IN_PROGRESS`, sync `FAILED` |
| `PAUSED → IN_PROGRESS` (devam) | Bekleyen komut yok; hedef tamamlanandan büyük; istasyon/BOM geçerli | Güncel `target_qty` ve ERP'nin kesinleşmiş `completed_qty` değeriyle yeni `RELEASE` outbox'u. Onayda `IN_PROGRESS`; red/son deneme hatasında `PAUSED`, sync `FAILED` |
| Aktif durum → `COMPLETED` | MES `TARGET_REACHED` ve toplam `>= target_qty` bildirir | Tek operasyonlu/genel işlerde olay/inbox, artan stok farkı, durum ve audit aynı transaction'da; ek üretim/izin tetiklenmez. Pilot rotalı ana ERP emri için yalnız Paketleme `TARGET_REACHED` ve sayaç/stok mutabakatı tamamlandığında ana emir `COMPLETED` olur |
| `COMPLETED → CLOSED` isteği | `reconciliation_flag=false`; son başarılı `get_work_order_progress` kaydı var ve `reconciled_completed_qty == completed_qty`; kullanıcı eylemi ve gerekçe | `CLOSE(reason=COMPLETED)` outbox'u; onaya kadar `COMPLETED` ve sync `PENDING`; onayda `CLOSED`, `closed_at`; red/son deneme hatasında `COMPLETED`, `FAILED` |
| `DRAFT/PLANNED → CANCELLED` | Kullanıcı gerekçesi | MES'e gönderim gerekmez; durum/audit aynı transaction'da |
| `RELEASED/IN_PROGRESS/PAUSED → CANCELLED` isteği | Bekleyen komut yok; kullanıcı gerekçesi | `CLOSE(reason=CANCELLED)` outbox'u; onaya dek önceki durum korunur ve sync `PENDING`; onayda `CANCELLED`; red/son deneme hatasında önceki durum korunur ve `FAILED` |
| Zorla iptal: bekleyen komuttan `CANCELLED` | Emirde takılı `PENDING/IN_FLIGHT` outbox satırı; kullanıcı açıkça zorla iptal seçer, neden girer ve beklenen `version` verir | Outbox komutu `CANCELLED` yapılır, emir `CANCELLED`, `mes_sync_status=WARNING`; önceki durum, komut ve belirsizlik gerekçesi audit edilir. MES'in komutu daha önce uygulamış olma ihtimali UI'da gösterilir; sonradan gelen yanıt/event terminal durumu geri alamaz |
| Başka tüm geçişler | Geçiş tablosunda tanımlı değil | `409 INVALID_TRANSITION`; yan etki yok |

MES red yanıtı komutun kesin uygulanmadığını belirtmelidir. Zaman aşımı veya yanıt kaybı sonucu belirsizdir; outbox aynı gövdeyi ve aynı `request_id` ile tekrar gönderir. Deneme sınırı yapılandırılabilir; aşıldığında outbox `FAILED` ve sync `FAILED` olur, ancak sonuç hâlâ belirsiz olduğundan kullanıcı retry'si aynı body ve `request_id` ile sürer. Kesin `REJECTED` yanıtı otomatik yeniden denenmez; kullanıcı yeniden denediğinde yeni `request_id` üretilir ve yeni outbox satırı oluşturulur. Her iki yol audit edilir. Aynı MES komutunun otomatik çift etkisini MES idempotency'si engeller. Komut `ACCEPTED` (kalıcı kuyruğa alınmış, henüz uygulanmamış) yanıtı verirse emir `PENDING` kalır; Q1'deki final sonuç takip mekanizması kullanılmalıdır.

Release öncesi hedef güncellenebilir. Released iş emrinde hedef değişikliği yalnız izin verilen durumda yapılır ve MES'e güncel hedefle yeni komut iletilmesi gerekir. **Açık nokta:** mevcut komut kümesinde `RELEASE` emri işi çalıştırılabilir yapar; PAUSED emrin hedefini güncelleyip PAUSED tutan bir komut yoktur. V1'de PAUSED hedef değişikliğinin devamla aynı işlem olup olmayacağı, ya da sözleşmeye güvenli bir `UPDATE_TARGET` eklenmesi gerektiği MES ekibiyle kararlaştırılmalıdır. Bu karar verilene kadar hedef düzenleme `PLANNED` ile sınırlandırılır; devam sırasında mevcut hedef korunur.

Zorla iptal ekran eylemi ve `POST /api/v1/work-orders/{id}/force-cancel` endpoint'iyle sunulur. Gövde zorunlu `reason` ve `expected_version` alır. İstek aynı transaction'da pending outbox işini durdurur, emri `CANCELLED` yapar, sync'i `WARNING` işaretler, `WorkOrderEvent`/audit kaydı yazar ve version'ı artırır. MES'e ulaşmış olabilecek in-flight komutu geri çağırdığı iddia edilmez; uyarı, emrin MES tarafında hâlâ açık olabileceğini belirtir.

Hedefe ulaşma olayı tamamlanan toplamı aşsa bile kaydedilir ve işlenir. `completed_qty > target_qty` ise iş emrinde `target_exceeded` uyarısı gösterilir; toplam sayaç ve artan stok farkı korunur, ERP otomatik yeni izin/üretim başlatmaz. Hedefi yükseltmek gerekiyorsa kullanıcı iş emri değişikliğini yapar ve MES'e yeni hedefi iletir.

## 6. Sözleşme özeti

ERP↔MES sözleşmesinin mevcut kapsamı v1/v2'dir. v2, operasyon başına ayrı `RELEASE` kullanır. Atölye pilotu için önerilen v3 `RELEASE_ROUTE`, tüm istasyon emirlerini tek komutla önceden yükler; ekiplerin onayı ve iki tarafta uygulama gerektirir. ERP adaptörü HTTP/HTTPS JSON kullanır; ERP tarafında FastAPI HTTP API uygulamak için kullanılan framework'tür, ayrı bir taşıma protokolü değildir. MQTT yerel cihaz/telemetri iletişiminde kalır. MES→ERP olayları mevcut tasarımda `POST /api/mes/events` veya toplu endpoint ile alınır. Alanlar, örnekler, idempotency, imza, yanıtlar ve hata kodları [`erp-mes-contract.md`](erp-mes-contract.md) içindedir.

`RELEASE` iş emrini MES'te çalıştırılabilir hale getirir; çevrim izni veya fiziksel hareket anlamına gelmez. MQTT mesajı yayınlama, permit verme ve ESP32/Nano komutlama ERP/MES sözleşmesinin dışındadır; bunlar MES sorumluluğundadır.

## 7. Idempotency, sayaç ve mutabakat

- Komut idempotency anahtarı `request_id` UUID'sidir. MES aynı kimlikle aynı sonucu döndürür; aynı kimlik farklı payload ile gelirse `IDEMPOTENCY_CONFLICT` reddi verir.
- Olay idempotency anahtarı `source_event_id`'dir. Tekrar olay sayaç/stok etkisi üretmez, başarı yanıtı döner.
- Sonuç belirsiz komut (timeout/yanıt kaybı) aynı payload ve `request_id` ile yeniden gönderilir. MES'in kesin `REJECTED` yanıtından sonra kullanıcı retry yaparsa yeni `request_id` kullanılır.
- `completed_qty_total` iş emrinin kümülatif toplamıdır, artış değildir. Gelen toplam mevcut sayaçtan küçükse olay inbox'ta `IGNORED_STALE` olarak tutulur; sayaç ve stok geriye gitmez.
- Gelen toplam yüksekse fark `new_total - old_total` kadar BOM tüketimi ve mamul girişi üretilir. Stok yetersizliği olayı bloklamaz; stok negatif olabilir ve `stock_mismatch` bayrağı konur.
- Her malzeme hareketinin idempotency anahtarı `wo:{work_order_id}:qty:{new_total}:{item_id}:{move_type}` olur. Aynı toplamı bildiren farklı olaylar ikinci hareket üretmez; aynı sayaç artışının farklı item/move_type hareketleri birbirini engellemez.
- `PAUSED` durumunda gelen `PROGRESS` sayaç ve stok farkını işler ama iş emrini `IN_PROGRESS` yapmaz. `RELEASED` veya release sync `PENDING` durumunda ilerleme olayı geldiyse pozitif toplam fiili üretimi kanıtlar ve durum `IN_PROGRESS` yapılır; outbox sonucu ayrıca takip edilir.
- `COMPLETED`, `CLOSED` veya `CANCELLED` sonrasında gelen geç event daha yüksek toplam içeriyorsa sayaç/stok işlenir ve geç olay uyarısı eklenir; terminal durum geri alınmaz. Düşük toplam olağan `IGNORED_STALE` olur.
- `TARGET_REACHED`, toplam hedefe ulaştığında `COMPLETED` yapar. `CLOSED` yalnız mutabakat ardından kullanıcı eylemiyle olur.
- Periyodik iş ve iş emri ekranındaki “Şimdi eşitle” `get_work_order_progress` çağırır. MES toplamı ERP'den büyükse yeni artış normal olay kurallarıyla işlenir. ERP toplamı MES'ten büyükse otomatik düzeltme yapılmaz, `reconciliation_flag` ve kullanıcı incelemesi gerekir.
- Başarılı `get_work_order_progress` sonucu ve okuma zamanı `reconciled_completed_qty` / `last_reconciled_at` alanlarına yazılır. Bu MES toplamı ERP `completed_qty` ile eşitse `reconciliation_flag=false`; farklıysa true olur. Sonraki event toplamı değiştirirse kapanış önkoşulu, yeni bir başarılı eşitleme yapılana kadar sağlanmaz.
- `ERROR` (ör. belirsiz çevrim) inbox/audit'e alınır, uyarı üretir; sayaç artırmaz ve otomatik yeniden izin vermez.
- Bilinmeyen `mes_job_id` olayı reddedilmez; `UNKNOWN_JOB` olarak inbox/hata kuyruğunda saklanır ve `200` yanıtlanır.

## 8. Hata senaryoları

| Senaryo | ERP davranışı |
|---|---|
| MES erişilemiyor/zaman aşımı | Outbox `PENDING`, üstel geri çekilme ile aynı `request_id` tekrar denenir; emir önceki geçerli durumunda ve sync `PENDING` kalır. Deneme sınırı sonrası manuel retry de aynı ID'yi korur |
| MES komutu reddetti | Belirsiz olmayan redde göre eylem geri alınır; önceki durum korunur, sync `FAILED`, neden ve retry görünür |
| Komut yanıtı kayıp/zaman aşımı | Sonucun belirsiz olduğu kabul edilir; aynı payload ve `request_id` ile tekrar gönderilir; MES idempotent sonucu döndürür |
| Kullanıcı kesin ret sonrası retry | Önceki outbox `FAILED` kalır; yeni outbox satırı/yeni `request_id` üretilir |
| Aynı olay iki kez | İkinci kayıt `DUPLICATE`; başarı yanıtı; stok ve sayaç bir kez etkilenir |
| Eski/düşük toplamlı olay | Inbox `IGNORED_STALE`; sayaç/stok düşmez |
| `PAUSED` iken ilerleme | Sayaç ve stok farkı işlenir; uyarı kaydı; iş emri `PAUSED` kalır |
| `RELEASED`/release `PENDING` iken ilerleme | Sayaç ve stok farkı işlenir; pozitif progress durumunu `IN_PROGRESS` yapabilir; release sync sonucu ayrı kalır |
| `COMPLETED`/`CLOSED`/`CANCELLED` sonrası geç olay | Yüksek toplam ve stok farkı işlenir, late-event uyarısı; terminal durum korunur |
| Bekleyen komutla takılı iş emri, zorla iptal | Bekleyen outbox `CANCELLED`, emir `CANCELLED`, sync `WARNING`, sebep/önceki durum audit edilir |
| `COMPLETED → CLOSED` mutabakat şartı yok | `409 RECONCILIATION_REQUIRED`; son başarılı MES toplamı ERP ile eşit ve `reconciliation_flag=false` olana kadar kapatma yok |
| Bilinmeyen iş emri | Inbox `UNKNOWN_JOB`; hata kuyruğunda çözüm bekler, HTTP `200` |
| Belirsiz çevrim (`ERROR`) | Olay ve uyarı kaydedilir; sayaç ve durum otomatik ilerlemez, izin tetiklenmez |
| Hedef aşımı | Gerçekleşen toplam ve stok farkı işlenir; uyarı eklenir; yeni üretim tetiklenmez |
| Üretim geri bildirimi sırasında stok yetersiz | Olay işlenir, stok negatif olabilir; stok uyuşmazlığı işareti ve hareket/audit oluşur |
| Hatalı HMAC imzası | `401/403`; inbox'a üretim olayı olarak alınmaz |
| Eski webhook timestamp | İzin verilen pencere dışıysa reddedilir; replay penceresi yapılandırılır |
| Version çakışması/geçiş geçersiz | `409` tutarlı hata gövdesi; hiçbir kısmi yazım yapılmaz |
| SQLite kilit/ağ hatası | Kısa transaction, `busy_timeout`; dış çağrı transaction dışında; işçi uygun beklemeyle tekrar dener |

## 9. Güvenlik ve emniyet sınırları

- ERP'de “izin ver”, “çevrim başlat”, MQTT publish, cihaz session/permit/command id veya fiziksel kontrol endpoint'i yoktur.
- MES'e RELEASE yalnızca iş emrini çalıştırılabilir kılar. Operatör ve yerel istasyon koşullarına göre fiziksel çevrim kararını MES/Nano verir.
- Hedef, istasyon, BOM, iş emri durumu ve `version` kontrolleri sunucuda zorunludur.
- Uygulamada kullanıcı girişi yoktur. Uygulamaya erişebilen herkes veriyi görüntüleyebilir ve değiştirebilir. `ERP_HOST=127.0.0.1` yalnız sunucu bilgisayara erişim sağlar; `ERP_HOST=0.0.0.0` yalnız güvenilir, kapalı yerel ağda kullanılmalı ve internete açılmamalıdır.
- `SessionMiddleware` form CSRF token'larını oturum çerezinde tutar. MES webhook'ları HMAC ve timestamp ile doğrulanır; sır ortam değişkenindedir.
- `MES_BASE_URL`, API anahtarı, HMAC sırrı ve `ERP_SESSION_SECRET` repoya girmez. HTTP adaptörünün gerçek bağlantısı varsayılan olarak kapalıdır.
- `broker.emqx.io` ortak, kimlik doğrulamasız test broker'ıdır; gerçek üretim kimlikleri bu broker'a gönderilmez.
- Entegrasyon, bıçaksız servo prototipi içindir. Bu tasarım ve yazılım sertifikalı makine emniyeti çözümü, risk analizi, acil durdurma veya operatör güvenlik önlemi değildir.
- Geliştirme simülatörü `ENVIRONMENT=test` ile sınırlıdır. Production'da `/dev/mes-simulator` `404` verir ve mock komut yanıtlarını uygulama yüzeyinden değiştirmek mümkün olmaz.

## 10. Dilim planı ve kabul kriterleri

| Dilim | Kapsam | Kabul/test ölçütü |
|---|---|---|
| 1 | Paket, sabitlenmiş bağımlılıklar, Windows/PowerShell başlangıç iskeleti, config, SQLite/WAL, Alembic, ana ekran, `GIYOTIN-01` | Windows 10/11'de PowerShell/VS Code terminalinde `py` ve `python -m erp_production` çalışır; `start.ps1`, `backup.ps1`; `.venv`; `%LOCALAPPDATA%` varsayılanı ve `.gitignore`; migrasyon/örnek istasyon; sırlar env'den |
| 2 | Ürün, BOM, stok, hareket API/UI | CRUD ve FK/unique doğrulamaları; nedenli düzeltme; manuel işlem negatif stok oluşturamaz |
| 3 | İş emri durum makinesi, malzeme kontrolü, audit | Geçerli/geçersiz geçişler; eksik malzeme listesi; version çakışması; her geçiş audit |
| 4 | Gateway, Mock, outbox, retry/FAILED | Mock ile release tek komut; retry idempotent; red/FAILED önceki duruma döner; outbox atomik |
| 5 | MES event API, inbox, sayaç, stok bildirimi | Çift/eskimiş/bilinmeyen olay; 0→1→3 kümülatif sayaç ve stok; yetersiz stokta olay kabulü; hedef aşımı |
| 6 | Mutabakat, hata kuyruğu, uyarılar | MES>ERP güvenli artış; ERP>MES otomatik düzeltme yok; manuel/periyodik eşitleme |
| 7 | Ekranların tamamı, Http gateway config, backup ve test MES simülatörü | Ekran/API durumları tutarlı; config şema doğrulaması; HTTP bağlantısı varsayılan kapalı; backup açılabilir; test ortamında olay/duplicate/stale/HMAC ve mock command yanıtları; production route `404` |
| 8 | Excel içe/dışa aktarma | Şablon, doğrulama/önizleme, kullanıcı onayı, toplu hata raporu; CSV UTF-8 BOM; Türkçe Excel/Windows açılımı; stok/iş emri rapor export |
| 9 | README, seed data, açık sorular ve Windows kabulü | Windows venv/kurulum/başlatma/yedekleme ve `py`/`python` komutları; yerel SQLite/OneDrive uyarısı; UTF-8 ve test desteği; örnek BOM/stok ve `TEST-` iş emri |

Otomatik kabul kapsamı: geçerli release/outbox; malzeme yetersizliği; duplicate/stale sayaç; sayaç artışına göre item/move_type başına tekil hareket; geri bildirime rağmen negatif stok ve bayrak; hedef aşımı; hedefte tamamlanma fakat kullanıcı kapatmadan `CLOSED` olmama; `ACCEPTED` sırasında pending kalma ve final yanıt; MES timeout/retry aynı ID; kesin ret sonrası retry yeni ID; geç olay ve her durum davranışı; zorla iptalin outbox/audit/sync uyarısı; mutabakat olmadan close ret, eşit sayaçla close kabul; geçersiz geçiş/version; 39 karakter/karakter kümesi ve test kimliği ortam kuralı; bilinmeyen iş emri; HMAC ve eski timestamp; aynı `mes_job_id` ile tekrarlı RELEASE'in state/sayaç davranışı; yeni üretim çalışmasında yeni kimlik. Bütün testler Mock ile çalışır, pytest tek komut ve ruff temiz olmalıdır.

Durum bazlı olay testleri tek tek olmalıdır: (1) `PAUSED` iken yüksek `PROGRESS` toplamı sayaç/stoku artırır ve status'u `PAUSED` tutar; (2) `RELEASED` ve RELEASE `PENDING` iken `PROGRESS` uygulanır, pozitif miktar `IN_PROGRESS` yapar ve sonradan komut yanıtı durumu geriye almaz; (3) `COMPLETED`, `CLOSED`, `CANCELLED` sonrası geç `PROGRESS/TARGET_REACHED` fark ve uyarı üretir, terminal durum korunur. Her birinde düşük/stale toplamın sayacı azaltmadığı da doğrulanır.

Windows kabulü ayrıca PowerShell/VS Code terminalinde pytest ve ruff çalıştırmayı; `start.ps1`, `backup.ps1`, `py -m ...` ve `python -m ...` komutlarını; Windows timezone `tzdata` kullanımını; UTF-8/Türkçe CSV BOM çıktısını; production simülatör URL'sinin 404 olduğunu kapsar. Bu destek yalnızca README beyanı değildir, Windows CI veya Windows makinede çalıştırılan testlerle doğrulanır.

## 11. Numaralı varsayımlar ve açık sorular

**Varsayımlar (A):**

- **A1.** MES→ERP olay aktarımı JSON REST webhook'tur; event API sözleşme sürümü `1`'dir.
- **A2.** Webhook kimliği paylaşılan sırla HMAC-SHA256 ve timestamp başlığı kullanır.
- **A3.** Üretim tüketimi, MES'ten gelen toplam sayaç artışı başına BOM miktarı kadar gerçekleşir; mamul girişi de aynı artışta yazılır.
- **A4.** İlk istasyon `GIYOTIN-01`'dir; veri modeli birden çok istasyona açık kalır.
- **A5.** Kullanıcı girişi ve rol/yetki sistemi yoktur; UI/API erişimi ağ yapılandırmasıyla sınırlandırılır ve audit kayıtlarında aktör `local-user` olur.
- **A6.** SQLite ilk dağıtım veritabanıdır; SQLite WAL ile tek süreç/tek outbox worker kullanılır.
- **A7.** UI yerel saat dilimi Europe/Istanbul'dur; depolama/kontrat UTC kullanır.
- **A8.** Her olay zarfında `mes_job_id` alanı bulunur. `STATION_STATE` iş emrine bağlı değilse alan `null` olabilir; diğer event türlerinde zorunlu ve doludur.
- **A9.** HMAC replay penceresi başlangıçta ±300 saniye olarak yapılandırılır; deployment ortamına göre ayarlanabilir.
- **A10.** Windows varsayılan SQLite yolu `%LOCALAPPDATA%\ERPProduction\erp.sqlite3`; bu environment değeri yoksa yerel proje `data/` klasörü kullanılır.
- **A11.** Doğrudan Python bağımlılıkları `requirements.txt` içinde tam sürümle sabitlenir; `tzdata` da sabitlenmiş bağımlılıktır.
- **A12.** Geliştirme simülatörü sadece `ENVIRONMENT=test`'te kullanılabilir; imza üretimi backend'de yapılır ve HMAC secret browser'a açılmaz.

**Açık sorular (Q):**

- **Q1.** Pilot `RELEASE_ROUTE` isteğinin kesin endpoint'i ve v3 şeması ERP/MES ekiplerince onaylanmalıdır. MES import endpoint'i bugün `accepted` döndürür; kalıcı kayıt doğrulanıp senkron `APPLIED/REJECTED` dönmesi sağlanmalı. Senkron yanıt yoksa aynı request ID ile status query veya callback/event yolu seçilmelidir.
- **Q2.** Pilot hedefleri ve ürün/WIP eşlemeleri: Giyotin 2 kesim/iyi kutu, diğer istasyonlar 1 kutu önerisi; Bantlama'nın boş kutu + iki şerit tüketimi, ilgili stok kodları ve paketleme mamul girişi ERP BOM'u ile doğrulanmalıdır. Konveyörün `PASS_THROUGH` olup olmadığı onaylanmalıdır.
- **Q3.** MES olaylarının kalıcı outbound kuyruğu ve ERP HMAC teslim onayı/tekrar denemesi iki sistemde uygulanıp doğrulanmalıdır; `event_uid`/`source_event_id` eşlemesi sabit kalmalıdır.
- **Q4.** Ayrı bilgisayarlı LAN kurulumu için ERP HTTPS sertifikası, adres/bind/port, güvenlik duvarı ve Wi-Fi istemci izolasyonu gerçek saha ağında doğrulanmalıdır. İnternet çalışma zamanı bağımlılığı olmamalıdır.
- **Q5.** PAUSED iş emrinde hedef değiştirme pilot kapsamı dışıdır. İleride devam semantiği veya `UPDATE_TARGET` gerekiyorsa ayrı sözleşme kararı verilmelidir.
- **Q6.** Malzeme uygunluğu yalnızca anlık kontrol mü olacak, yoksa aynı stoka talip emirler için rezervasyon gerekir mi? İlk sürüm varsayılanı rezervasyonsuz anlık kontroldür.
- **Q7.** Tamamlanan adet için fire/ıskarta/kalite ayrımı ve stok etkisi gerekir mi? İlk sürümde tek `completed_qty_total` iyi mamul toplamı kabul edilir.
- **Q8.** İş emri hedefi ve BOM miktarlarının birimleri/tam hassasiyeti için ilk kullanımda adet tam sayı, BOM sarfı ondalıklı Decimal kabul edilir; farklı ürünler eklenirse kurallar doğrulanmalıdır.
- **Q9.** Outbox en yüksek deneme sayısı ve retry gecikmesi config varsayılanları uygulama başlamadan belirlenmelidir.

## 12. Protokol 3/4 çelişkisinin ERP'ye etkisi

Protokol 3'teki `START/STOP/enabled/job_id/target_count/completed_count` ile protokol 4'ün `PERMIT/permit_id/permit` akışı ve Nano olay alanları ERP'ye taşınmaz. ERP yalnızca `mes_job_id`, istasyon, ürün/hedef ve kümülatif iş emri ilerlemesi üzerinden sürümlü ERP↔MES sözleşmesini uygular. MES, içerde hangi Giyotin protokolüyle çalıştığından sorumludur. Mevcut MES kodunun hâlâ eski akışa bağlı olması gerçek bağlantıyı erteleme nedenidir; ERP sözleşmesini Giyotin firmware ayrıntılarıyla değiştirme gerekçesi değildir.
