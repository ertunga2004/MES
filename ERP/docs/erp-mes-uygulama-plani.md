# ERP–MES Entegrasyon Uygulama Planı

Bu plan, ERP’nin MES’in mevcut istasyon iş akışına uyarlanarak atölye LAN’ında çalıştırılmasını tarif eder. MES referansı [`at-zeze/pre-sql-two-station`](https://github.com/ertunga2004/MES/tree/at-zeze/pre-sql-two-station), incelenen commit `9ba3aa1`’dir. ERP kaynak kodundaki gerçek uygulama durumu geliştirme başlamadan önce doğrulanmalıdır.

**Durum:** Plan güncellendi; pilot komut sözleşmesi `RELEASE_ROUTE` iki ekipçe onaylanıp uygulanana kadar öneri niteliğindedir.  
**Pilot:** Bir ürün, bir renk, bir sağlam kutu; Giyotin → Bantlama → Konveyör → Paketleme.

## 1. Mimari ve ağ kararı

ERP ve MES aynı bilgisayarda pilotlanabilir veya iki ayrı bilgisayara kurulabilir. Her ikisi de aynı Wi‑Fi/LAN üzerinde kalıcı yerel IP/adres kullanır. Sunucular kendi veritabanlarını ve dosyalarını yerel disklerinde tutar; SQLite, workbook ve runtime dosyaları ağ paylaşımında ortak kullanılmaz.

```text
Operatör tabletleri ── Wi‑Fi/LAN ──> MES FastAPI
ERP FastAPI ── HTTPS/JSON ─────────> MES FastAPI adaptörü
ERP FastAPI <── HTTPS/HMAC JSON ─── MES entegrasyon kuyruğu
ESP32 / saha cihazları ── MQTT ────> Yerel Mosquitto
```

- FastAPI uygulamaları HTTP/HTTPS uçlarını sunar; ERP–MES için ayrı bir API ürünü veya servis kurulmaz.
- HTTP/HTTPS iş emri, onay ve olay alışverişi içindir. MQTT, MES ile saha cihazlarının telemetrisi/mesajları içindir; ERP makine komutu göndermez.
- Üretim sırasında internet gerekmez. Mosquitto, internetteki ortak broker yerine yerel sunucuda çalışır.
- ERP’nin mevcut HTTP gateway’i `HTTPS` taban adresi bekler. Ayrı PC kurulumunda iki yönde TLS sertifikası güvenilir olmalı; HMAC saat kontrolü için sunucular UTC saatini eşlemelidir.
- ERP web varsayılan portu `8000`; MES tek-panel varsayılanı `8080`’dir. MES’in istasyon tablet profili ana panel için `18780`, Bantlama `18781`, Paketleme `18782`, Giyotin `18783`, Konveyör `18785`, Malzeme `18788` kullanır. Bu profilde Tekniker `18786`, Kalite `18787`’dir. ERP bind/port ayarı gerçek kurulumda doğrulanmalıdır.
- MES ve ERP ağdan erişim için loopback dışına bind edilir; güvenlik duvarı yalnız gerekli LAN trafiğine izin verir. İnternetten port yönlendirmesi açılmaz. Wi‑Fi AP/client isolation sunucular arası veya tablet–sunucu trafiğini engelliyorsa yerel erişim kuralı düzenlenir.

## 2. MES’in mevcut durumu ve gerekli adaptör

MES iş emri girişinde `orders[]` ve ana emrin altındaki `station_orders[]` modelini kullanır. Mevcut import uç yolu `POST /api/modules/{module_id}/work-orders/import`; yanıtı `status: accepted` şeklindedir. Bu yanıt tek başına emrin kalıcı kaydedildiği anlamına gelmez. MES’e ERP kimlik doğrulaması, `request_id` idempotency kaydı, kalıcı sonuç ve `APPLIED/REJECTED` cevabı veren bir adaptör eklenmelidir.

MES her istasyon üretim kaydında `event_uid`, `production_order_id`, `station_order_id`, `station_code`, `event_type_code`, `quantity`, `unit` ve zaman taşır. Paketleme kapanışında şu an `ferp_mes_export.v1` JSON dosyası üretilebilir; bu dosya alan eşlemesi/yerel kurtarma kuyruğu için korunabilir, fakat ERP’ye teslim onayı vermediği için canlı iki yönlü entegrasyonun tek taşıması olamaz.

## 3. ERP → MES rota komutu (pilot önerisi)

ERP v2 mevcut tasarımında her operasyonu ayrı `RELEASE` ile sırayla MES’e bırakır. MES’in tablet akışı ise üretim başlamadan rota istasyon kimliklerini beklediği için pilotta bu dizi kullanılmayacaktır. Öneri: `contract_version: "3"` ve tek `RELEASE_ROUTE` komutuyla ana emir ile bütün istasyon emirlerini önceden yüklemek. Bu pilot emrinde v2 operasyon bazlı `RELEASE` ile `RELEASE_ROUTE` karıştırılmaz.

Önerilen uç: `POST /api/mes/work-orders/release-route`. Kesin uç, `contract_version` değeri ve gövde ERP/MES ekiplerinin ortak onayıyla sabitlenir. Rota gövdesi en az:

- ortak: `contract_version`, `request_id` (UUID), `command`, `issued_at` (UTC)
- ana emir: `work_order_no`, ERP ürün kodu, doğrulanmış `product_color`, nihai hedef ve birim
- her operasyon: `operation_seq`, benzersiz/sabit `mes_job_id`, ERP `work_center_code`, MES `station_code`, `target_qty`, `unit`, `step_type`, dönüşüm varsa `output_item_code`

Kimlik eşlemesi:

- ERP `work_order_no` → MES ana `order_id`
- her ERP operasyon `mes_job_id` → MES `station_order_id`
- ERP `work_center_code` → yapılandırılmış MES `station_code`

MES adaptörü bu veriyi var olan canonical JSON modeline çevirip `replace_existing: false` ile içe alır. `APPLIED`, rotanın MES runtime’ında kalıcı kaydedildiğini ve operatör akışına açılabildiğini belirtir; fiziksel üretimin başladığı anlamına gelmez. Mesaj tekrarı aynı gövde/ID ile aynı sonucu döndürür; farklı gövdeli aynı `request_id` `409 IDEMPOTENCY_CONFLICT` alır. Üretim başladıktan sonra pilotta rota, hedef ve istasyon kimlikleri sabit kalır.

Bir sağlam kutuluk önerilen sayaçlar: Giyotin 2 kesilmiş bant, Bantlama 1 kutu, Konveyör 1 kutu, Paketleme 1 kutu. ERP BOM’unda Giyotin ve Bantlama WIP ürünleri, boş kutu tüketimi ve `output_item_code` eşleşmesi doğrulanmadan stok dönüşümleri canlıya açılmaz. MES’in mevcut davranışı Bantlama’nın bir boş kutu ve uygun renkte iki kesim gerektirdiğini belirtiyor.

İlk pilot yalnız senkron `APPLIED`/kesin `REJECTED` cevabı kullanır; `ACCEPTED` sonrası asenkron sonuç takibi, `PAUSE`, devam, hedef güncelleme ve `CLOSE` pilot kapsamı dışındadır. Bunlar sonraki sürümde komut durum sorgusu/callback ve ortak onayla eklenir.

## 4. MES → ERP olayları ve stok

MES adaptörü her istasyon olayı için ERP’nin imzalı `POST /api/mes/events` veya batch API’sine gönderim yapar. ERP event formatında:

- `source_event_id`, MES’in sabit `event_uid` kimliğinden gelir; retry’de olay kimliği ve body değişmez.
- `contract_version: "2"` operasyon olayında `mes_job_id`, `work_order_no`, `operation_seq`, `work_center_code`, `event_type`, `occurred_at_utc` ve `payload.completed_qty_total` bulunur.
- `completed_qty_total`, ilgili istasyon operasyonunun **kümülatif** tamamlanan adedidir. Tekil MES `quantity` kayıtları adaptörde istasyon/operasyon bazında toplanır; birim dönüşümü açık eşleme ile yapılır.
- `PROGRESS` sayaç farkını ERP’ye uygulatır. `TARGET_REACHED`, operasyon hedefi sağlanınca gönderilir. Ana ERP emri ancak Paketleme `TARGET_REACHED` ve son sayaç/stok mutabakatı tamamlanınca `COMPLETED` olabilir.
- HMAC-SHA256 başlıkları `X-ERP-Timestamp` ve `X-ERP-Signature` kullanır. Secret yalnız ortam değişkeninde saklanır. ERP inbox aynı `source_event_id` olayını bir kez uygular.
- MES, ERP erişilemiyorsa olayları yerel kalıcı outbound kuyruğunda tutar. ERP inbox onayı gelmeden teslim edildi işaretlenmez. Ağ hatası/timeout aynı olayla yeniden denenir.

Önerilen pilot operasyon sınıfları: Giyotin ve Bantlama `TRANSFORM`; yalnız taşıma/izleme yapan Konveyör `PASS_THROUGH`; Paketleme nihai mamul girişine dönüşür. Fire/rework sağlam sayaçlara eklenmez. Mamul girişi ve ara WIP stok kodlarının hangi MES olayıyla üretileceği ERP BOM/rota sahibiyle doğrulanır.

ERP sonucu `PROCESSED`, `DUPLICATE`, `IGNORED_STALE`, `UNKNOWN_JOB` veya `WARNING` olabilir. `UNKNOWN_JOB` HTTP 200 dönse de ERP inbox’ında eşleme kuyruğunda kalır; tekrar teslim edilince otomatik temizlenmez. Aynı olayın tekrarı veya eski toplam yeni stok hareketi üretmez.

## 5. Uygulama sırası

1. **Sözleşme mutabakatı:** `RELEASE_ROUTE` komut adı, v3 sürümü, kesin uç ve gövde alanlarını ERP/MES ekipleri onaylar. `work_order_no → order_id`, `mes_job_id → station_order_id`, istasyon ve renk eşlemeleri tablo olarak yazılır.
2. **ERP rota snapshot/outbox:** ERP rota operasyonlarını tek gövdeye snapshot eder; outbox’tan aynı `request_id` ve aynı body ile gönderir. Bu pilot route için tek outbox komutu oluşur.
3. **MES import adaptörü:** HTTPS doğrulaması ve servis kimliği eklenir; mevcut import modeli kullanılır; kalıcı uygulama sonucu ve idempotency kaydı ile `APPLIED/REJECTED` döner. Aynı kimliğe farklı body reddedilir.
4. **ERP operasyon olayları:** MES üretim olaylarını kalıcı kuyruktan HMAC ile yollar. ERP event inbox `station_order_id/mes_job_id` eşleşmesini doğrular; kümülatif operasyon sayacı, BOM farkı ve audit tek transaction’da işlenir.
5. **Yerel dağıtım:** Önce tek PC’de pilot, ardından ERP ve MES ayrı PC’lerde aynı LAN üzerinden deneme. DHCP rezervasyonu, HTTPS güveni, firewall, Mosquitto auth/ACL, Wi‑Fi izolasyonu ve yedek/restore adımları kontrol edilir.
6. **Bir kutu saha kabulü:** Giyotin’den Paketleme’ye tek sağlam kutu geçer; hedefler, ölçü birimleri, istasyon kimlikleri, WIP ve mamul hareketleri birebir karşılaştırılır. Pilot sırasında rota/target değişikliği yapılmaz.

## 6. Pilot kabul ölçütleri

- Aynı `request_id`/body tekrar gönderildiğinde rota ikinci kez oluşturulmaz; aynı ID farklı body ile `409` alınır.
- MES’in `APPLIED` yanıtı restart sonrası da aynı kalır ve rota/istasyon kimlikleri korunur.
- Her `event_uid` ERP’de bir kere uygulanır; retry stok ve sayaçları çoğaltmaz.
- Bir kutu için Giyotin 2, diğer üç üretim istasyonu 1’er adet raporlar; çevrim/adet birimleri ERP ile mutabıktır.
- Bantlama’dan Konveyör’e teslim ve Konveyör çıkış doğrulaması gerçekleşmeden Paketleme kapanışı kabul edilmez.
- ERP yalnız Paketleme kapanışı ve mutabakat sonrası mamul girişini tamamlar; rework/fire sağlam mamul sayılmaz.
- İnternet kesilse de LAN erişimi, yerel API ve Mosquitto çalışır. MES/ERP uygulama erişimi kesintisinde kayıtlı mesajlar kaybolmaz ve aynı kimlikle yeniden gönderilir.
- Tek PC ve iki PC senaryolarında tabletler MES ekranına; yetkili kullanıcılar ERP’ye yerel ağdan erişir.

## 7. Açık kararlar ve doğrulama gerektirenler

- ERP geliştiricisi koduyla mevcut `mes_sync_status`, outbox geçişleri, HTTP gateway HTTPS kontrolü ve event alanları bu planla karşılaştırılmalı; bu doküman kodun tamamlandığını iddia etmez.
- `RELEASE_ROUTE` için v3 ve endpoint karşılıklı onaylanmalı; MES’in mevcut import endpoint’i tek başına bu komut sözleşmesi değildir.
- ERP’nin yerel HTTPS adı/sertifikası ve ERP web bind/port bilgisi gerçek Windows kurulumunda doğrulanmalı.
- BOM satırlarında boş kutu, kesilmiş bant ve nihai ürün kodları ile girdi/çıktı WIP zinciri onaylanmalı.
- MES `station_order_id` olaylarından operasyon başına kümülatif sayaç çıkarma ve fire/rework ayrımı saha verisiyle doğrulanmalı.
- Pilot sonrası asenkron `ACCEPTED`, pause/resume, hedef değiştirme ve close/cancel komutları için ayrı sözleşme kararı verilmeli.

## Kaynaklar

- [MES branch/commit](https://github.com/ertunga2004/MES/commit/9ba3aa124cbc4ab29690e3982f6bf073eaeddc6b)
- [MES FERP/istasyon JSON sözleşmesi](https://github.com/ertunga2004/MES/blob/9ba3aa124cbc4ab29690e3982f6bf073eaeddc6b/docs/FERP_JSON_CONTRACT.md)
- [MES tablet rota üretim kodu](https://github.com/ertunga2004/MES/blob/9ba3aa124cbc4ab29690e3982f6bf073eaeddc6b/mes_web/tablet_production.py)
- [MES ağ/tablet portları](https://github.com/ertunga2004/MES/blob/9ba3aa124cbc4ab29690e3982f6bf073eaeddc6b/mes_web/README.md)
- [ERP–MES wire sözleşmesi](erp-mes-contract.md)
- [ERP tasarım kararı](erp-production-design.md)
