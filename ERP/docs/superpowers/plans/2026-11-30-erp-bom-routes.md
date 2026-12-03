# ERP BOM, Miktar ve Rota Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` or `superpowers:subagent-driven-development` to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Miktar sunumunu ve rota düzenini iyileştirirken çok seviyeli BOM’u tutarlı şekilde göstermek, kontrol etmek ve stokta uygulamak.

**Architecture:** Aynı `bom_id` içindeki `BomLine` kayıtları nullable self-FK `parent_line_id` ile ağaç oluşturur. Merkezi `bom_explosion` ve `route_flow_per_unit` yardımcıları ekran, planlama, uyarı ve MES event iç tüketiminde ortak miktar hesabı sağlar. Rota formu mevcut alan adları ve JS kilitleriyle kalır; yalnız sunumu değişir.

**Tech Stack:** FastAPI, SQLAlchemy, SQLite, Alembic, Pydantic, Jinja2, pytest, Ruff.

**Spec:** `docs/superpowers/specs/2026-11-30-erp-bom-routes-design.md`

## Global Constraints

- MES sözleşmesine (`docs/erp-mes-contract.md`), outbox'a ve event uçlarına dokunma.
- `Numeric(14,4)` ve BOM `qty_per_unit > 0` kuralı değişmesin.
- Alt bileşeni olan satırın `operation_seq` değeri üretim operasyonudur; yaprak satırın tüketim operasyonudur.
- Üretilen satır BOM tüketimiyle düşülmez; stok girişi rota çıktısı `RECEIPT` hareketinden gelir.
- Uyarılar kaydı veya DRAFT → PLANNED geçişini engellemez.
- `POST /routes` işleyicisi değişmez; alan adları, `data-*`, `*-mirror` girdileri ve sayfa sonu JS davranışı korunur.
- BOM ekranı üst seviyeyi operasyonlara göre gruplar; alt bileşenler ilgili üretilen satırın altında görünür.
- Rota görünümü kart kullanmaz, nötr palet/ince çizgi/tek mavi vurgu/sayıları sağa hizalama kurallarına uyar.
- Migrasyon `0014_...py` olur, `batch_alter_table` kullanır ve `downgrade` içerir.
- ERP klasöründe Git deposu bulunmadığından bu çalışma için worktree ve commit adımı yoktur.

## Review Focus

- **Dolu eski veritabanı:** Üst bileşen satırları ve sıraları migrasyondan sonra aynı kalmalı; downgrade yeni ilişkileri kaldırmalı. Test: Alembic upgrade/downgrade testi, mevcut BOM satırlarıyla.
- **Aynı kalemin farklı dallarda kullanımı:** Aynı BOM’da iki farklı ebeveyn altında aynı kalem geçerli; aynı ebeveyn altında tekrar yasak. Test: dal bazlı ve kardeş bazlı benzersizlik.
- **Derin ağaçta operasyon devri:** Her montaj satırı kendi üretim operasyonuna, yaprak alt satır ebeveyn operasyonuna bağlanmalı. Test: dört seviyeli patlatma ve tüketim operasyonu.
- **Aynı operasyonda tekrarlanan kalem:** Birden fazla BOM yaprağı aynı kalemi gerektirirse miktar toplanıp tek hareket yazılmalı. Test: MES event stok hareket adedi ve toplamı.
- **Rota girdisi olmayan veya PASS_THROUGH adım:** Oran yardımcısı mevcut rota semantiğini korumalı ve uyarı hesabı hatasız çalışmalı. Test: rota akışı testleri ve mevcut rota davranış testi.

---

### Task 1: Miktar biçimi ve virgüllü giriş

**Files:**
- Create: `erp_production/quantities.py`
- Modify: `erp_production/app.py`, `erp_production/routes.py`, `erp_production/schemas.py`
- Modify: `erp_production/templates/boms.html`, `erp_production/templates/stock.html`, `erp_production/templates/items.html`, `erp_production/templates/routes.html`, `erp_production/templates/work_orders.html`, `erp_production/templates/work_order_edit.html`, `erp_production/templates/work_order_detail.html`
- Create: `tests/test_quantities.py`
- Modify: `tests/test_bom_tree.py`

**Interfaces:**
- Produces `format_qty(value) -> str` (Jinja filtresi adı `qty`) ve `parse_quantity(value) -> Decimal`.
- Her iki `Jinja2Templates` ortamında `qty` kaydolur. Decimal alanların Pydantic ön doğrulaması virgülü noktaya normalleştirir. FastAPI form Decimal alanlarında `Annotated` input alias aynı parser’ı Form ayrıştırmasından önce çağırır; `/routes` handler’ının gövde davranışı değişmez.

- [x] `format_qty` ve `parse_quantity` için `2.0000 → "2"`, `1.5000 → "1,5"`, `0.1000 → "0,1"`, `"2,5" → Decimal("2.5")` ve noktalı giriş testlerini yaz.
- [x] `pytest tests/test_quantities.py -q` ile testlerin beklenen eksik yardımcı/filtre sebebiyle başarısız olduğunu doğrula.
- [x] Ortak yardımcıyı ekle; Jinja filtrelerini kaydet; BOM/rota/stok form alanlarında virgüllü miktarı normalleştir. Pydantic `gt=0` ve `Numeric(14,4)` doğrulamasını koru.
- [x] BOM, stok kartı/stok hareketleri, stok kartı listesi, rota ve iş emri şablonlarındaki Decimal gösterimlerini `|qty` yap. Decimal miktar girdilerinde `step="any"` kullan; mevcut `min` değerlerini koru.
- [x] İlgili testleri ve `pytest tests/test_bom_tree.py -q` çalıştır.

### Task 2: Rota formu ve tanımlı rota görünümü

**Files:**
- Modify: `erp_production/templates/routes.html`, `erp_production/static/css/app.css`
- Modify: `tests/test_bom_tree.py`

**Interfaces:**
- Form alanları ve JS seçicileri aynı kalır: `station_id`, `operation_name`, `step_type`, `input_item_id`, `input_qty`, `output_item_id`, `output_qty`, `instructions`, `seq`; `data-*` ve `*-mirror` girdileri korunur.
- POST işlemi ve form veri sözleşmesi değişmez.

- [x] `test_route_editor_keeps_step_order_and_passthrough_controls` ve `test_defined_routes_render_as_vertical_timelines` testlerini ekle; form alanları, `data-*`/mirror seçicileri, talimat `<details>` alanı, sıra güncelleme ve PASS_THROUGH kilit işaretlerini doğrula.
- [x] `pytest tests/test_bom_tree.py::test_route_editor_keeps_step_order_and_passthrough_controls -q` ile yeni testin önce beklenen düzen/işaret eksikliği nedeniyle başarısız olduğunu doğrula.
- [x] Kart/fieldset kutuları yerine tek satırlı adım listesi ve rota başlığında durum/aksiyonlar oluştur; çıktının bir sonraki adım girdisine akışını ince bağlantı veya kısa ibareyle göster.
- [x] CSS’i dar ekranda yığılan, geniş ekranda tablo benzeri düzene uyarla; talimatları satır altında `details` ile aç.
- [x] Rota adım sırası, PASS_THROUGH kilidi, istasyon araması, ilk/son adım kilitleri ve silme davranışı testlerini çalıştır; son ekran görünümünü Task 7 seed-demo kontrolünde elle doğrula.

### Task 3: Hiyerarşik BOM modeli, migrasyon ve satır kuralları

**Files:**
- Modify: `erp_production/models.py`, `schemas.py`, `inventory.py`, `routes.py`, `routing.py`, `work_orders.py`
- Create: `alembic/versions/0014_multi_level_bom.py`
- Modify: `tests/test_bom_tree.py`
- Create: `tests/test_bom_migrations.py`

**Interfaces:**
- `BomLineInput` `parent_line_id: int | None`, `BomLineRead` ise `id` ve `parent_line_id: int | None` taşır; ağaç API yanıtı `line_id` verir.
- `add_bom_line(..., parent_line_id: int | None = None)` alt satır eklemeyi destekler; update/delete/move yalnız aynı BOM’daki doğru satıra uygulanır.
- `BomAudit` `parent_component_item_id` ile değişen/silinen satırın üst bileşenini saklar.

- [x] Alt bileşen ekleme, miktar güncelleme ve taşıma; aynı ebeveynde tekrar reddi/farklı ebeveynlerde tekrar kabulü; raw/operasyonsuz ebeveyn reddi; raw/semi çocuk kabulü; dört seviyenin kabulü/beşincinin reddi; ata veya BOM mamulü döngüsü; çocuklu ebeveyn operasyonu silme/değiştirme reddi; silmede tüm alt satır ve audit’lerin korunması için testleri yaz.
- [x] Yeni BOM testlerini çalıştırıp beklenen davranışlardan başarısız olduklarını doğrula.
- [x] `BomLine` self-FK ilişkisini ve iki kısmi benzersiz indeksi ekle; `BomAudit.parent_component_item_id` alanını ekle; migrasyonda eski unique constraint’i `batch_alter_table` ile kaldırıp nullable parent kolonunu ve `ON DELETE CASCADE` FK’yi ekle.
- [x] CRUD doğrulamasını ve audit yazımını uygula; satır uçlarının `parent_line_id` kabul etmesini ve `work_orders.py::_validate_references`’ın alt satırlardaki operasyonları doğrulamasını sağla. Üst satır silme akışında altları kodla sil ve her satırı audit et. `BomUpdate.lines` girdisini `(parent_line_id, component_item_id)` ile uzlaştır; aynı satır kimliklerini koru ve tam liste değiştirme semantiğini sürdür.
- [x] BOM API round-trip testinde satır `id` ve `parent_line_id` değerlerinin dönmesini, aynı iç içe listeyle `BomUpdate.lines` yapıldığında ağacın korunmasını doğrula. Boş veritabanında upgrade/downgrade, eski BOM verisi bulunan veritabanında upgrade/downgrade testlerini çalıştır; BOM CRUD testlerini yeşile getir.

### Task 4: BOM patlatma ve rota başına miktar yardımcıları

**Files:**
- Create: `erp_production/bom.py`
- Modify: `erp_production/routing.py`
- Modify: `tests/test_bom_tree.py`

**Interfaces:**
- `bom_explosion(lines) -> list[BomExplosionLine]`; her sonuç `line`, `effective_qty_per_unit`, `consumption_seq`, `produced`, `depth`, `parent_line` ve ebeveyn kalem bilgisini içerir.
- `route_flow_per_unit(steps) -> dict[int, RouteFlowPerUnit]`; her sıra için mamul başına girdi/çıktı miktarı döner.

- [x] Dört seviyeye kadar çarpılan etkin miktarları, her üretilen satırın kendi üretim sırasını, yaprak alt satırın ebeveyn operasyonunu devralmasını, üst seviye yaprağın kendi tüketim sırasını ve `produced` bayrağını doğrulayan testleri yaz.
- [x] Rota akışında son çıktı 1 mamul, ters oran hesabı ve PASS_THROUGH davranışı için testleri yaz; `pytest` ile beklenen eksik helper’larda RED doğrula.
- [x] Her iki yardımcıyı ekle; aşırı derinlik ve bozuk parent referanslarını sessizce tüketim kaydına çevirmeden doğrula.
- [x] Yardımcı testlerini ve mevcut rota doğrulama testlerini çalıştır.

### Task 5: Material check ve MES event stok tüketimi

**Files:**
- Modify: `erp_production/work_orders.py`, `erp_production/mes_events.py`, `erp_production/schemas.py`
- Modify: `tests/test_bom_tree.py`
- Create: `tests/test_mes_events.py`

**Interfaces:**
- `MaterialCheckRead` geriye uyumlu opsiyonel `depth`, `operation_seq`, `parent_item_id` ve `produced` alanları taşır.
- `material_check` ilk operasyonun tüketilecek yapraklerini etkin miktarla döner; üretilen satırları tüketim olarak saymaz.
- MES event handler’ın endpointi ve sözleşmesi aynı kalır; iç işlemci tüketimleri `(operation_seq, item_id)` bazında toplar.

- [x] Uçtan uca senaryoda hedef 10; Giyotin 0,1 rulo → 1 kesilmiş bant ve Bantlama 2 bant → 1 kutu olsun. İlk operasyonda 2 rulo ihtiyacı ve kesilmiş bandın BOM tüketimi dışında kalmasını doğrula. Olaylardan sonra rulo −2, bant +20/−20, boş kutu −10 ve mamul +10 olmalı. Aynı olayı tekrarlamak ikinci stok değişikliği üretmemeli. Tek seviyeli eski BOM tüketiminin aynı kaldığını da test et.
- [x] Giyotin/Bantlama olayları için stok hareketlerini, duplicate event idempotency’sini, aynı kalemin bir operasyonda birden çok BOM yaprağından gelmesini ve çift düşüm olmamasını test et.
- [x] Testleri çalıştırıp BOM patlatma veya tüketim davranışlarının eksikliği nedeniyle RED doğrula.
- [x] `material_check` ve iş emri ilk-operasyon doğrulamasını explosion çıktısına geçir; rota girdisi aynı kalemse ihtiyacı iki kez sayma.
- [x] Event iç tüketiminde yalnız `produced=False` satırları kendi `consumption_seq` değerinde etkin miktarla topla ve tek `StockMove` yaz; mevcut `consumed_ids`, çıktı `RECEIPT` ve event idempotency’sini koru.
- [x] Mavi Kutu, tek seviyeli BOM ve mevcut event testlerini çalıştır.

### Task 6: BOM ağacı, rota oranı uyarıları ve ekranlar

**Files:**
- Modify: `erp_production/routes.py`, `erp_production/work_orders.py`, `erp_production/templates/boms.html`, `erp_production/templates/work_order_detail.html`, `erp_production/static/css/app.css`
- Modify: `tests/test_bom_tree.py`
- Create: `tests/test_work_orders.py`

**Interfaces:**
- `GET /api/v1/boms/{id}/tree` bileşen başına recursive `children` ve BOM seviyesinde `warnings` verir; mevcut üst seviye operasyon grupları korunur.
- İş emri detay context’i tüm seviyelerin `Malzeme ihtiyaç ağacı` verisini sağlar.

- [x] Uyarı testleri ekle: BOM 2/rota çıktısı 3 uyarır; oran eşitliğinde uyarmaz; rota yokken uyarmaz; yaprak girdi oranı karşılaştırması doğru; üretilmeyen bileşen uyarısı üretilir; uyarı DRAFT → PLANNED geçişini engellemez.
- [x] BOM API/ağaç görünümü ve iş emri detay ihtiyaç ağacında `children`, gerekli/eldeki/eksik miktar, operasyon, üretilen notu ve satıra bağlı uyarıları doğrulayan HTML/API testleri yaz; beklenen eksik davranışta RED doğrula.
- [x] Tree API ve `_render_boms` için recursive ağacı üret; BOM satır miktarı/stok/uyarı gösterimlerini `qty` filtresine bağla. Alt satıra ekle/düzenle/sil/taşı formlarını ekle; semi alt satırların kendi alt montajı için üretim operasyonu seçmesini sağla; üst seviye operasyon gruplarını koru.
- [x] Work-order detail’de ihtiyaç ağacını iç içe göster; `produced` satırların eksiğini uyarı sayma, yaprak stok eksiklerini göster.
- [x] Aktif rota veya snapshot’tan `route_flow_per_unit` ile oran/üretilmeyen uyarılarını hesapla; uyarıları sarı bilgilendirme şeridi olarak göster ve geçiş kapısına bağlama.
- [x] İlgili API, HTML ve planlama testlerini çalıştır.

### Task 7: Demo veri, dokümantasyon ve son doğrulama

**Files:**
- Modify: `erp_production/__main__.py`, `README.md`, `docs/ui-style-guide.md`
- Modify: `tests/test_bom_tree.py`; tüm `tests/`

**Interfaces:**
- `seed-demo` test ortamında üç ekranı elle kontrol etmeye elverişli rota ve çok seviyeli BOM verisi oluşturur; yalnız `ERP_ENVIRONMENT=test`, `ERP_MES_GATEWAY=mock` ile çalışır.

- [x] Seed verisi için test kur: Mavi Kutu, Kesilmiş Mavi Bant, Mavi Bant Rulosu, Boş Kutu; Giyotin ve Bantlama rotası.
- [x] Demo testini `ERP_ENVIRONMENT=test ERP_MES_GATEWAY=mock` ile yeni geçici veri dizininde çalıştırıp örneklerin üretildiğini doğrula.
- [x] README’ye çok seviyeli BOM, üretilen/tüketilen satır, etkin stok miktarı ve bilgilendirici uyarı kurallarını ekle; ui-style-guide’a rota listesi ve dikey zaman çizelgesi düzenini yaz.
- [x] Seed-demo ile BOM, rota ve iş emri detay sayfalarını tarayıcıda kontrol et.
- [x] ERP klasöründe `.venv/bin/pytest` ve `.venv/bin/ruff check .` çalıştır; tam çıktıyı ve her iki exit code’u doğrula.
