# ERP BOM, Miktar ve Rota Tasarımı

## Niyet

ERP üretim ekranlarında miktarları okunur hale getirmek, rota tanımını adım akışı olarak sadeleştirmek ve yarı mamul BOM satırlarının alt bileşenlerini stok kontrolü ile MES olay tüketiminde doğru seviyeye kadar hesaba katmak.

## Hedefler

- Jinja `qty` filtresi gereksiz ondalık sıfırları atar ve ondalık ayırıcıyı Türkçe virgül gösterir. BOM, stok, rota ve iş emri miktar görünümleri bu filtreden geçer. Miktar girdileri `step="any"` kullanır; sunucu ondalık virgülü noktaya çevirir. `Numeric(14,4)` ve pozitif miktar doğrulaması korunur.
- Rota formu ve tanımlı rotalar ince çizgili, kart kullanmayan, mobilde yığılan satır/zaman çizelgesi düzenine geçer. Mevcut alan adları, `data-*` işaretleri, gizli mirror girdileri ve form sonu JS davranışları korunur.
- Aynı BOM içindeki alt satırlar `parent_line_id` ile bağlanır. Alt bileşenler yalnız rota operasyonu atanmış semi satırlara eklenebilir; ham veya yarı mamul olabilir, derinlik en çok 4’tür ve ata/mamul kalemlerine döngü kurulamaz.
- Tek `bom_explosion` yardımcısı satır başına yol çarpımı, etkin tüketim operasyonu, üretilen bayrağı, derinlik ve ebeveyn bilgisini üretir. Ekran, material check ve stok tüketimi aynı sonucu kullanır.
- Üretilen satırların BOM miktarı stoktan düşülmez; rota çıktısının `RECEIPT` hareketi stoğa ekler. Yapraklar devralınan tüketim operasyonunda etkin miktarla düşer. Aynı operasyon/kalem için tek stok hareketi yazılır ve mevcut idempotency ile `consumed_ids` davranışı korunur.
- Rota oranı ve üretilmeyen bileşen uyarıları yalnız bilgilendiricidir; iş emri geçişini engellemez.
- API ağaç yanıtı `children` ve ağaç seviyesi `warnings` verir; BOM denetim kaydı ekleme, değiştirme, silme ve taşıma işlemlerini üst kalem bilgisiyle izler.
- README çok seviyeli BOM’un anlamını, stok düşümünü ve uyarıların etkisini açıklar; UI rehberi rota satır listesini kapsar.

## Hedef dışı

- `docs/erp-mes-contract.md`, outbox şeması/işleyişi ve MES event uçlarının istek/yanıt sözleşmesi değiştirilmez.
- Şema miktar hassasiyeti ve BOM pozitif miktar kuralı değiştirilmez.
- Uyarılar stok bakiyesi veya DRAFT → PLANNED kararını bloke etmez.
- Yeni üretim emri/outbox protokolü veya harici bağımlılık eklenmez.

## Yaklaşımlar

1. **Aynı BOM’da ebeveyn/çocuk satırları ve ortak patlatma yardımcısı (seçilen; görev metni bunu tarif ediyor).** `parent_line_id` aynı BOM’un hiyerarşisini saklar. Oran ve tüketim anlamı tek yardımcıda belirlenir. Ekran ve stok davranışı aynı ağaçtan türetilir.
2. **Yarı mamul başına ayrı BOM sürümlerini zincirlemek.** Mevcut iş emri tek BOM’a ve aynı BOM kimliğini taşıyan satırlara göre çalıştığı için ek sürüm seçimi, audit ve rota bağlama kararları gerektirir; istenen `parent_line_id` veri modeline de uymaz.
3. **Alt ihtiyaçları düzleştirilmiş kopya satırlara yazmak.** Patlatma miktarı kolay okunur; fakat ağaç, üst satır silme, ebeveyn audit bilgisi ve `produced` satır semantiği kaybolur.

## Tasarım kararları

- Var olan `BomLine` modeline nullable, kendine referanslı ve `ON DELETE CASCADE` `parent_line_id` eklenir. Üst seviyede `(bom_id, component_item_id)`, alt seviyede `(parent_line_id, component_item_id)` kısmi benzersiz indeksleri kullanılır. Uygulama silme akışı da alt satırları açıkça siler ve audit eder.
- `bom_explosion(lines)` girdi satırlarından ağaç sırasını koruyan düzleştirilmiş kayıtlar üretir. Her kaydın `effective_qty_per_unit`, `consumption_seq`, `produced`, `depth` ve ebeveyn satır bilgisi bulunur. `produced`, satırın çocukları bulunmasına bağlıdır. Çocuğu olan her semi satır kendi `operation_seq` üretim operasyonunu ister; daha derin bir alt montaj da kendi operasyonunu taşır. Yaprak alt satırlar kendi operasyonunu taşımaz ve doğrudan ebeveyninin üretim operasyonunda tüketilir. Yaprağı olmayan operasyonlu satır ise kendi `operation_seq` tüketim operasyonunda tüketilir. Üretilen satırın BOM miktarı ayrıca düşülmez.
- `material_check` yalnız ilk operasyonda tüketilecek patlatılmış yaprakları engelleyici stok kontrolüne alır; rota girdisi ayrıca kontrol edilir ve BOM satırıyla aynıysa çift sayılmaz. İş emri detayındaki ihtiyaç ağacı tüm seviyeleri gösterir; üretilen satır stok eksiği uyarısı üretmez.
- MES event iç işlemcisi patlatılmış yaprakları operasyon ve kalem bazında toplar; rota çıktısı `RECEIPT` olarak kalır. Event endpointleri, outbox ve MES sözleşmesi değişmeden kalır.
- `route_flow_per_unit(steps)` son adımın çıktısını bir mamul kabul edip oranları geriye doğru hesaplar. Şablon adımları ve snapshot operasyonları aynı helper girdisine çevrilir. BOM üretilen satır miktarı rota çıktısıyla, aynı kalemli yaprak rota girdisiyle 0,0001 toleransla karşılaştırılır.
- BOM satırı operasyonu çocukları varsa üretim operasyonudur. Çocuk satırın kendi çocukları da varsa o satır kendi üretim operasyonunu taşır; doğrudan yaprak çocuklar operasyon seçmez, tüketim operasyonunu ebeveynlerinden devralır. Çocuğu olmayan üst seviye yaprakta `operation_seq` tüketim operasyonudur. Alt bileşen yalnız operasyon atanmış semi satıra eklenebilir; raw satırın veya operasyonsuz satırın altı olmaz.
- Rota uyarıları BOM sayfasında aktif rota, iş emri detayında operasyon snapshot’ı ve BOM tree API’de aktif rota üzerinden hesaplanır. İlgili rotanın bulunmaması uyarı üretmez.
- Rota formunun görsel yapısı değişir; `station_id`, `operation_name`, `step_type`, `input_item_id`, `input_qty`, `output_item_id`, `output_qty`, `instructions`, `seq` adları ve mevcut kilitleme/arama/sıralama/silme JS davranışı değişmez.
- Son aşamada demo veri ile BOM, rota ve iş emri ekranları test ortamında elle kontrol edilir. Otomatik kabul `pytest` ve `ruff check .` çıktısıdır.

## Kısıtlar ve uygulayıcı kararları

- Uygulama FastAPI, Jinja, SQLAlchemy, SQLite ve Alembic üzerinde mevcut kalır. Yeni migrasyon `0014_...` olur ve boş/dolu SQLite veritabanında upgrade/downgrade sınanır.
- Çocuk satır ekleme/düzenleme/silme/taşıma web formu ile API satır uçları üzerinden yapılır; API şemalarında `parent_line_id` geriye dönük uyumlu opsiyonel alandır.
- BOM audit satırında üst bileşen bilgisi bulunur; miktar ve eylem tarihçesi mevcut biçimde korunur.
- `ERP/` klasöründe Git metadata bulunmadığından bu değişiklik için git worktree veya commit adımı uygulanabilir değildir.
