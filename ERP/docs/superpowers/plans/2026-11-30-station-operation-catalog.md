# İstasyona Bağlı Operasyon Kataloğu Uygulama Planı

> **Uygulama notu:** Plan adım adım uygulanmalı. Bu oturumun talimatı gereği test eklenmeyecek veya çalıştırılmayacak.

**Amaç:** Operasyonları tek istasyona bağlı katalog kayıtları yapmak; rota, tek istasyonlu iş emri ve BOM seçimlerini bu katalogla sınırlamak.

**Mimari:** SQLAlchemy'de `StationOperation` kataloğu ve Alembic veri geçişi eklenecek. Rota adımları `operation_id` saklayacak ve istasyonu katalog ilişkisinden gösterecek. Tek istasyonlu iş emirleri de `operation_id` alacak; iş emri operasyonlarının istasyon/ad alanları üretim anındaki değişmez anlık görüntü olarak kalacak.

**Teknoloji:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, Jinja2 ve mevcut HTML/JavaScript.

**Tasarım:** `../specs/2026-11-30-station-operation-catalog-design.md`

## Genel kısıtlar

- Her operasyon bir istasyona bağlıdır ve adı sistem genelinde tektir.
- Rota adımı için `operation_id` zorunludur; API serbest `operation_name` veya bağımsız `station_id` almaz.
- Tek istasyonlu iş emri `operation_id` alır; rota tabanlı iş emri `route_template_id` alır.
- Aynı operasyon kimliği bir rotada en fazla bir kez bulunur.
- BOM `operation_seq` değerleri rota adımına bağlı kalır; ekranda operasyonun gerçek adı görünür.
- Eski iş emri operasyonlarının `station_id` ve `operation_name` anlık görüntüleri korunur.
- Oturum talimatı nedeniyle test dosyası eklenmeyecek/değiştirilmeyecek ve test komutu çalıştırılmayacak.

## İnceleme odağı

- Eski istasyon varsayılanı veya rota adları farklı istasyonlarda çakışırsa geçiş veri değiştirmeden durmalı; bu, geçiş görevinin kabul incelemesinde kontrol edilir.
- Devre dışı operasyon yeni rota/iş emrinde kullanılamamalı; katalog ve rota servislerinin kabul incelemesinde kontrol edilir.
- Operasyonun istasyonu formdan/API'den değiştirilememeli; rota seçimi ve okuma eşlemesi incelenir.
- Aynı `operation_id` rota içinde ikinci kez reddedilmeli; rota doğrulaması incelenir.
- Operasyon adı sonradan değişse/devre dışı kalsa da eski iş emri anlık görüntüsü korunmalı; snapshot oluşturma ve okuma kodu incelenir.

---

### Görev 1: Operasyon veri modeli ve güvenli geçiş

**Dosyalar:**
- Değiştir: `erp_production/models.py`
- Değiştir: `erp_production/schemas.py`
- Oluştur: `alembic/versions/0016_station_operation_catalog.py`

**Arayüzler:**
- Üret: `StationOperation(id, station_id, name, active)` ilişkisel modeli; `Station.operations` ilişkisi.
- Üret: `RouteTemplateStep.operation_id` zorunlu FK ve `RouteTemplateStep.operation` ilişkisi.
- Üret: `UniqueConstraint(route_template_id, operation_id)` ile rota başına aynı operasyonu veritabanı düzeyinde de tekilleştir.
- Kaldır: `Station.default_operation_name`, `RouteTemplateStep.station_id` ve serbest `RouteTemplateStep.operation_name` alanları. İstasyon/ad rota okumalarında `operation.station` ve `operation.name` üzerinden türetilir.
- Üret: `StationOperationCreate(name)` ve `StationOperationUpdate(name?, active?)` giriş şemaları ile `StationOperationRead(id, station_id, station_code, station_name, name, active)` okuma şeması.
- Değiştir: `StationRead`, operasyon listesini içersin; `StationCreate`/`StationUpdate` serbest varsayılan operasyon adı almasın.

- [x] **Adım 1: Model ve migration yapısını ekle.** Operasyon adında veritabanı benzersizliği ve istasyon FK'si kullan. Migration, DDL uygulamadan önce eski istasyon varsayılanı ve rota adlarındaki istasyonlar-arası ad çakışmalarını tespit etsin; çakışmada ad/istasyonları belirten açık hata ile dursun. Çakışma yoksa eski adları istasyon başına tekilleştirerek kataloğa al, rota adımlarına `operation_id` ata ve eski serbest alanları kaldır.
- [x] **Adım 2: Geri alma davranışını belirle.** Downgrade eski alanları geri kurup rota ad/istasyon değerlerini operasyon ilişkilerinden doldursun; katalog ilişkisi olmayan rota adımı bırakmasın. Bir istasyonda birden fazla veya pasif operasyon varsa eski şema bunları temsil edemediğinden DDL başlamadan açık hata vererek dursun.
- [x] **Adım 3: Kaydedilen dosyaları incele.** Model ve migration, eski iş emri operasyon tablosundaki anlık görüntü sütunlarına dokunmamalı; şema değişikliği yalnız istasyon/rota şablonu katalog sınırında kalmalı.

### Görev 2: İstasyon ekranı ve operasyon kataloğu API'si

**Dosyalar:**
- Değiştir: `erp_production/routing.py`
- Değiştir: `erp_production/routes.py`
- Değiştir: `erp_production/templates/stations.html`

**Arayüzler:**
- Üret: `operation_query()` ve `create_station_operation(db, station, data)`; adın global tekilliği doğrulanır. Pasif istasyonda da operasyon tanımlanabilir; rota kullanımı istasyonun aktif olmasını ayrıca doğrular.
- API: `POST /api/v1/stations/{station_id}/operations`, `PATCH /api/v1/stations/{station_id}/operations/{operation_id}`. İkinci endpoint ad ve/veya `active` günceller.
- UI: istasyon satırında birden fazla operasyon listesi, operasyon ekleme formu, ad güncelleme ve devre dışı bırakma.

- [x] **Adım 1: Operasyon servislerini ve API uçlarını ekle.** Olmayan istasyon için 404, başka istasyona ait operasyon kimliği için 404, yinelenen global ad için 409 döndür. Operasyon fiziksel olarak silinmez; pasife alınır.
- [x] **Adım 2: İstasyon sayfasını katalog yönetimine çevir.** Eski “varsayılan iş tanımı” alanını kaldır. Her istasyonda birden fazla operasyon tanımlanabilsin ve pasif kayıtların durumu görülsün.
- [x] **Adım 3: İstasyon listesi okuma sözleşmesini güncelle.** API ve ekran listesi operasyonları istasyonla birlikte yüklesin; eski `default_operation_name` alanı yanıtlanmasın.

### Görev 3: Rota adımlarını operasyon kimliğine bağla

**Dosyalar:**
- Değiştir: `erp_production/schemas.py`
- Değiştir: `erp_production/routing.py`
- Değiştir: `erp_production/routes.py`
- Değiştir: `erp_production/templates/routes.html`

**Arayüzler:**
- `RouteStepInput`: `seq`, `operation_id`, `instructions`, `step_type`, kalem ve miktar alanları; `station_id`/`operation_name` kabul etmez.
- `RouteTemplateStep` oluşturma, etkin operasyon kaydından `operation_id` kullanır. API rota okuması geriye `operation_id`, operasyon adı ve türetilmiş istasyon alanlarını sunar.
- `validate_route(db, product_item_id, steps)` yinelenen operasyon kimliklerini reddeder ve tüm seçili operasyonların etkinliğini doğrular.

- [x] **Adım 1: Rota giriş ve çıkış şemalarını dönüştür.** Rota adımında katalog operasyonu zorunlu yap; istasyon ve adın seçimden türetilmesini sağla. Aynı ID tekrarını açık 422 yanıtıyla reddet.
- [x] **Adım 2: Rota servisinde katalog doğrulaması uygula.** Operasyon pasifse veya bulunmuyorsa rota oluşturma/etkinleştirme başarısız olsun. Work-order snapshot kopyası operasyon adını ve istasyonunu ilişkiden alsın.
- [x] **Adım 3: Rota formunu güncelle.** İstasyon arama ve serbest iş tanımı alanlarını tek operasyon seçimine çevir. Seçenek metninde operasyon adı ve bağlı istasyon birlikte gösterilsin; istasyon ayrıca seçilmesin. Aynı operasyon seçilmiş diğer satırlarda yeniden seçilemesin.
- [x] **Adım 4: Rota API form listesini güncelle.** `/api/v1/route-templates` okumaları seçilen operasyonu ve türetilmiş istasyonu göstersin; oluşturma yalnız `operation_id` kabul etsin.

### Görev 4: İş emri ve BOM akışlarını kataloğa bağla

**Dosyalar:**
- Değiştir: `erp_production/schemas.py`
- Değiştir: `erp_production/work_orders.py`
- Değiştir: `erp_production/routing.py`
- Değiştir: `erp_production/outbox.py`
- Değiştir: `erp_production/routes.py`
- Değiştir: `erp_production/templates/boms.html`
- Değiştir: `erp_production/templates/work_orders.html`
- Değiştir: `erp_production/templates/work_order_edit.html`
- Değiştir: `erp_production/__main__.py`
- Değiştir: `README.md`
- Değiştir: `docs/open-questions.md`
- Değiştir: `docs/erp-production-design.md`

**Arayüzler:**
- `WorkOrderCreate` ve `WorkOrderUpdate`: rota tabanlı iş emri için `route_template_id`, tek operasyonlu iş emri için `operation_id`; bu iki alan karşılıklı dışlayıcıdır.
- İş emri ana kaydının `station_id` değeri seçilen tek operasyonun istasyonundan veya rotanın ilk operasyonundan türetilir.
- BOM HTML/API operasyon seçenekleri `seq` değerini korur ve etikette rota adımının gerçek operasyon adını gösterir.

- [x] **Adım 1: Tek operasyonlu iş emri girişini değiştir.** `station_id` seçimi yerine etkin `operation_id` kabul et. Doğrulama, iş emri snapshot'ı ve güncelleme akışı istasyonu/adı katalog kaydından alsın. Rota tabanlı iş emri açılırken rotadaki tüm operasyonların da etkin olduğunu doğrula.
- [x] **Adım 2: Serbest varsayılan ad fallback'ini kaldır.** Yeni iş emri operasyon snapshot'ı olmayan bir iş emri MES'e serbest etiketle bırakılmasın; snapshot yoksa açık iş kuralı hatası dönsün. Eski satırlar migration 0011 ve geçişte korunan snapshot'ları kullanmaya devam etsin.
- [x] **Adım 3: BOM seçenek etiketlerini düzelt.** Ürün ağacı HTML'sindeki üretim/tüketim operasyon seçimleri `seq · operation.name` göstersin. BOM ağaç API'sindeki `operation` etiketi de istasyon adı yerine operasyon adını kullansın; `operation_seq` değeri değişmesin.
- [x] **Adım 4: Demo seed'i kataloğa uyarla.** İstasyon seed'lerinden operasyon kaydı oluştur; demo rota adımlarını `operation_id` ile kur.
- [x] **Adım 5: Kapsam eşlemesini gözden geçir.** Şema geçişi, istasyon yönetimi, rota, tek operasyonlu iş emri, BOM ve geçmiş snapshot maddelerini tasarımla karşılaştır. Test komutu çalıştırma.

---

## Kapsam kontrolü

- Bir istasyonda birden fazla operasyon ve her operasyonda tek istasyon sahipliği: Görev 1–2.
- Serbest metin operasyon girişi olmaması, istasyonun otomatik türemesi ve rotada tekrar yasağı: Görev 3.
- Tek istasyonlu iş emrinde katalog operasyon seçimi: Görev 4, Adım 1.
- BOM seçeneğinde gerçek operasyon adının görünmesi ve sıra kimliğinin korunması: Görev 4, Adım 3.
- Eski rota adlarının kataloğa alınması, çakışmada veri güvenliği, iş emri geçmişinin korunması: Görev 1 ve Görev 4, Adım 2.
