# Açık sorular ve varsayımlar

- [x] Uygulama ve veritabanı adlandırması MES ile aynı kapsamda `Station` / `station_id` / `stations` olarak değiştirildi. MES protokolündeki `work_center_code` alanı geriye uyumluluk için korunur; MES anahtarı `mes_station_key` olarak kalır.
- [x] Önceki karar: rota adımları serbest `operation_name` tutuyordu. 2026-11-30 tarihli İstasyona Bağlı Operasyon Kataloğu tasarımıyla bu alan kaldırıldı; rota operasyonu `operation_id` ile seçilir ve istasyon katalogdan türetilir.
- [x] Operasyon adları sistem genelinde benzersizdir. Bir operasyona yalnızca tek istasyon bağlanır; aynı operasyon aynı rota içinde yinelenemez.
- [x] BOM operasyon seçimlerinde rota adımı sırası (`operation_seq`) korunur ve seçenek etiketi gerçek operasyon adını gösterir.
- [x] Arayüzde konveyör istasyonu seçildiğinde `PASS_THROUGH` varsayılanı gelir; kullanıcı adım türünü değiştirebilir.
- [x] Eski `/api/v1/work-centers` yolu kaldırıldı. API tüketicileri `/api/v1/stations` yoluna geçmelidir.

# ASSUMPTION

- “MES’teki adlandırma” dahili model ve arayüzde `Station` / “İstasyon” anlamına gelir. Mevcut MES payload alan adları değiştirilmez.
- `instructions` alanının MES’e gönderilen kopyası ilk 500 karakterle sınırlıdır; ERP’de en çok 2000 karakter saklanır.

- [x] Eski Alembic revizyonları tarihsel şema kurulumunu yeniden üretmek için özgün `WorkCenter`/`work_centers` adlarını korur; yeni `0010` revizyonu bunları `Station`/`stations` olarak taşır.

- [x] Kaplama istasyonu, geçerli üretim emri veya rota adımına bağlı olmadığı doğrulandıktan sonra `0012` geçişiyle istasyon kataloğundan kaldırıldı.
- [x] Her rota adımı girdi ve çıktı miktarını ayrı saklar; miktar alanlarının birimi seçilen stok kartının `uom` değeridir. Eski `input_qty_per_output` alanı API uyumluluğu için hesaplanan oran olarak korunur.

## ERP–MES pilotu: açık kararlar ve doğrulamalar

- [ ] Pilot için v3 `RELEASE_ROUTE` komutu iki ekipçe onaylanmalı: kesin endpoint, request/response şeması, sürüm ve idempotency davranışı.
- [ ] MES import adaptörü, `status: accepted` yanıtından sonra rotanın kalıcı kaydedildiğini doğrulayıp pilot için kesin `APPLIED` veya `REJECTED` döndürmeli. `ACCEPTED` başarı kabul edilmez. Senkron sonuç mümkün değilse aynı request ID ile durum sorgusu ya da callback seçilmeli.
- [ ] ERP uygulama kodunun komut sürümü doğrulaması bugün v1/v2 kapsamındadır; v3 ancak ERP ve MES tarafı uygulandıktan sonra etkinleştirilmeli.
- [ ] Eşlemeler kesinleştirilmeli: ERP `work_order_no` ↔ MES `order_id`; ERP operasyon `mes_job_id` ↔ MES `station_order_id`; ERP istasyon kodu ↔ MES `station_code`; ürün, renk, birim ve hedef miktarlar.
- [ ] Pilot önerisi: iyi kutu başına Giyotin 2 kesim, Bantlama 1 kutu, Konveyör 1 kutu, Paketleme 1 kutu. Bantlama'nın bir boş kutu ve iki kesilmiş şerit tüketmesi ERP stok/BOM kodlarıyla doğrulanmalı. Konveyör yalnız aktarım yapıyorsa `PASS_THROUGH` olmalı.
- [ ] MES'in kalıcı outbound event kuyruğu ve ERP'ye HMAC teslimi uygulanmalı. Aynı `event_uid` → `source_event_id` ve aynı event body tekrar gönderimlerde korunmalı; ERP stok hareketlerini yalnız tekilleştirilmiş olaylardan üretmeli.
- [ ] Pilot ana emir, Paketleme `TARGET_REACHED` olayı ve sayaç/stok mutabakatı tamamlanmadan ERP'de tamamlanmamalı.
- [ ] Ayrı bilgisayarlı saha kurulumunda yerel host/IP, port ve bind ayarları, ERP HTTPS sertifika doğrulaması, Windows güvenlik duvarı ve Wi-Fi client isolation kontrol edilmeli. İnternet yalnız geliştirme/kurulum için gerekebilir; üretim çalışma zamanı yerel ağda kalmalı.
- [ ] İlk kabul denemesi bir kutuyu Giyotin → Bantlama → Konveyör → Paketleme akışından geçirmeli; internet kesintisi, ERP/MES geçici kapanması, ağ erişimi kesilmesi, kuyruktan tekrar teslim, çift komut/event ve stok mutabakatı senaryoları kayıt altına alınmalı.
- [ ] PAUSED hedef güncelleme, `UPDATE_TARGET`, sonradan asenkron `ACCEPTED` işleme ve pilot dışı operasyon türleri kapsam dışıdır; ihtiyaç oluşursa ayrı sözleşme revizyonu gerekir.
