# ERP Üretim

Bir bilgisayarda sunucu olarak çalışan, aynı ağdaki diğer bilgisayarlardan tarayıcıyla açılabilen ERP üretim uygulaması. SQLite ve tek işçi yalnızca sunucu bilgisayarda çalışır; istemci bilgisayarlarda kurulum gerekmez. Uygulama `GIYOTIN-01` istasyonuyla gelir.

## ERP ve MES’i aynı bilgisayarda başlatma

1. Python 3.11 veya üzerini kurun.
2. Windows’ta `ERP/start.cmd`, macOS’ta depo kökündeki `start-erp-mes.command` dosyasını açın. İlk çalıştırma iki uygulamanın Python paketlerini kurar.
3. ERP hazır olduğunda tarayıcı açılır. MES paket kurulumu ve başlangıcı arka planda devam eder. Başlatıcı `ERP–MES: HTTP` yazdığında ERP’den MES’e emir gönderebilirsiniz. Varsayılan adresler ERP için `http://127.0.0.1:8000`, MES için `http://127.0.0.1:18780` olur. Uygulamaları durdurmak için başlatıcı penceresinde Ctrl+C kullanın.

Windows’ta `ERP/start.cmd`, ERP portunu `ERP/.env` dosyasındaki `ERP_PORT` değerinden alır. Bu ayar yoksa `8000` kullanılır.

Başlatıcı ERP’yi HTTP modunda açar, iki uygulamaya ortak pilot kataloğunu verir ve eksik anahtarları makineye özel olarak `.local/erp-mes-secrets.json` dosyasında oluşturur. Mevcut `ERP/.env` dosyasındaki katalog yolu, anahtarlar ve veri klasörü kullanılabilir. Windows’un varsayılan `ERPProduction` klasöründe mevcut bir veritabanı varsa o dosya kullanılır. Yeni kurulumun çalışma verisi `.local/erp-data` altında oluşturulur.

Bu başlatıcı ERP ve MES’i loopback üzerinden açar ve MES cihaz haberleşmesini kapalı tutar. Çalışan ERP bulunursa mevcut sayfa açılır. Yeni bağlantı ayarlarının yüklenmesi için mevcut süreçleri kapatıp başlatıcıyı yeniden açın. MES başlangıcında sorun olursa ERP sayfası açık kalır ve hata başlatıcı penceresinde görünür. Simülasyonda daha önce onaylanan bir emir için gerçek MES’e gönderilecek yeni bir emir planlayın. ERP’yi tek başına veya simülatörle açmak için Windows’ta `ERP/start.ps1 -OpenBrowser` kullanın.

## Diğer bilgisayarlardan erişim

Bu sürümde kullanıcı girişi yoktur. Uygulamaya erişebilen herkes veriyi görebilir ve değiştirebilir. `ERP_HOST=127.0.0.1` iken yalnız sunucu bilgisayardan erişilir. `ERP_HOST=0.0.0.0` yapılırsa yalnız güvenilir, kapalı bir yerel ağda kullanın, internete açmayın. Yerel ağ erişimi için sunucu bilgisayarda `ipconfig` ile IPv4 adresini bulun ve diğer bilgisayarlarda `http://SUNUCU_IP:8000` adresini açın; güvenlik duvarında yalnız özel ağ erişimine izin verin. SQLite dosyasını sunucu bilgisayar dışında paylaşmayın.

Sanal ortamı elle hazırlamak için:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
py -m erp_production
```

`py` launcher'ı yoksa `python` komutunu kullanın. İlk uygulama açılışında Alembic migrasyonu çalışır.

## Yedekleme

Uygulamayı kapatmadan `backup.ps1` çalıştırın. SQLite çevrimiçi yedekleme API'siyle tarih damgalı kopya, veritabanının bulunduğu dizindeki `backups/` klasörüne yazılır. Komut satırından `python -m erp_production backup` da kullanılabilir.

## Test demo verisi

Test simülatörünü denemek için `.env` içinde `ERP_ENVIRONMENT=test` ve `ERP_MES_GATEWAY=mock` ayarlayın, uygulamayı bir kez açıp kapatın, sonra `python -m erp_production seed-demo` (Windows'ta `.venv\Scripts\python.exe -m erp_production seed-demo`) çalıştırın. Komut **Mavi Kutu**, **Kesilmiş Mavi Bant**, **Mavi Bant Rulosu**, **Boş Kutu**, Giyotin → Bantlama rotası ve `TEST-DEMO-001` adlı 10 adet hedefli DRAFT iş emrini tekrar çalıştırmaya uygun biçimde oluşturur. `seed-demo` hem test ortamını hem de `ERP_MES_GATEWAY=mock` ayarını ister; production'da reddedilir. Simülatör `/dev/mes-simulator` adresinde görünür.

## Ürün, BOM ve stok

Başlangıç sayfasındaki **Stok kartları**, **BOM**, **Stok ve hareketler**, **İstasyonlar**, **Ürün rotaları** ve **Üretim emirleri** bağlantılarını kullanın. Stok kartı türleri hammadde (`raw`), yarı mamul (`semi`) ve mamul (`finished`) olarak tutulur. BOM yalnız aktif bir mamul için oluşturulur; bileşenler aktif hammadde veya yarı mamul stok kartlarından seçilir. Miktarlar pozitif ondalık değerlerdir; ekranda gereksiz sıfırlar kaldırılır, Türkçe virgülle gösterilir ve miktar alanlarında `2,5` kabul edilir. Birim stok kartından gelir.

Stok giriş/çıkış miktarları pozitif girilir. Düzeltme miktarı artı veya eksi olabilir ve gerekçe zorunludur. Manuel hareket bakiyeyi negatife düşürecekse reddedilir. Ürün silme, yalnızca BOM bağlantısı ve stok hareket geçmişi yoksa mümkündür; aksi halde ürünü pasife alın.

İstasyon yönetimi `/stations`, rota yönetimi `/routes` adresindedir. Her istasyona birden fazla operasyon tanımlanabilir; operasyon adları sistem genelinde benzersizdir. Rota adımında operasyon seçilir ve bağlı istasyon otomatik belirlenir. BOM operasyon seçimleri gerçek operasyon adını gösterir; saklanan `operation_seq` rota adımını işaret eder. Tek operasyonlu iş emri API'si `operation_id`, rota tabanlı iş emri `route_template_id` alır. Eski `/api/v1/work-centers` yolu kaldırılmıştır; yeni uç `/api/v1/stations` olup istemciler bu yolu kullanmalıdır. Tarihsel Alembic revizyonları eski şemayı kurmak için eski adları korur; yeni veritabanı geçişi bunları `stations`/`station_id` adlarına taşır.

JSON uçları `/api/v1/items`, `/api/v1/boms`, `/api/v1/stock/balances` ve `/api/v1/stock/movements` altındadır. API tanımı `/docs` adresinde sunulur.

BOM sayfası `/boms` mamul kökünü, operasyon gruplarını ve iç içe bileşenleri ağaç olarak gösterir. Kök ürün veya bileşen satırına tıklamak satıra özel eylem menüsünü açar. Kökten bileşen eklenir; bileşen satırında aynı seviyeye bileşen ekleme, geçerli yarı mamulde alt bileşen ekleme, düzenleme, yukarı/aşağı taşıma ve silme seçenekleri bulunur. Ekleme ve düzenleme formları satır altında açılır. Enter/Space menüyü açar, ok tuşları seçenekler arasında ilerler; Escape ve menü dışına tıklama menüyü kapatır. BOM ağacında miktar, stok ve eksik değerleri yalnız sayı olarak gösterilir; stok kartından gelen birim seçim formunda yardımcı bilgi olarak kalır ve API yanıtı değişmez.

Bir satırın alt bileşeni varsa bu satır üretilen yarı mamuldür ve kendi üretim operasyonunu taşır. Alt bileşen yalnız operasyonu atanmış yarı mamul satırına bağlanabilir; derinlik dört seviyeyi aşamaz. Altı olan satırın BOM miktarı stoktan düşülmez; ilgili rota operasyonunun çıktısı stoğa girer. Yaprak alt bileşenler üst yarı mamulün üretim operasyonunda tüketilir. Çocuğu olmayan üst seviye satırda `operation_seq` tüketim operasyonudur; boş değer ilk operasyona karşılık gelir. Etkin ihtiyaç, kökten satıra kadar miktarların çarpımıyla hesaplanır. Örneğin bir kutu iki kesilmiş bant, her bant da 0,1 rulo gerektiriyorsa bir kutu için 0,2 rulo gerekir.

Rota çıktısı ile üretilen BOM miktarı, aynı operasyondaki rota girdisi ile BOM yaprak girdisi 0,0001 toleransla karşılaştırılır. Miktar uyumsuzluğu veya rota çıktısıyla eşleşmeyen üretilen bileşen sarı bilgilendirme uyarısı olarak görünür; rota yoksa oran uyarısı gösterilmez. Bu uyarılar BOM kaydını ya da `DRAFT → PLANNED` geçişini engellemez. Planlama ilk operasyonda tüketilecek yapraklerin stok ihtiyacını kontrol eder; aynı kalem birden fazla BOM dalında bulunursa ihtiyaçlar toplanır ve rota girdisi aynı kalemse ikinci kez sayılmaz.

API'de `GET /api/v1/boms/{id}/tree` her bileşenin `children` listesini ve satıra bağlı `warnings` değerlerini sunar. `/api/v1/boms/{id}/lines` `parent_line_id` ile alt satır eklemeyi; `/api/v1/boms/{id}/lines/{line_id}` satır düzenlemeyi ve silmeyi destekler. Üst satır silinince altları da silinir ve her satır `bom_audits` geçmişine kaydedilir. İş emri detayındaki **Malzeme ihtiyaç ağacı** bütün seviyeleri, gerekli/mevcut/eksik miktarı ve üretim/tüketim operasyonunu gösterir; üretilen yarı mamul satırları stok eksiği olarak sayılmaz.

Geliştirme doğrulaması: `pip install -r requirements-dev.txt`, ardından `pytest` ve `ruff check .`.

İstasyon kataloğunda Giyotin, Bantlama, Konveyör ve Paketleme bulunur. Ürün rotası sayfasında istasyonlara sıralı adımlar ekleyin, her adımın iş tanımını ve girdi/çıktı ürününü belirleyin; rota ürün akışı bilinmeden otomatik oluşturulmaz. Üretim emirleri aktif mamul, BOM ve etkin rota ile oluşturulur; operasyonlar emre snapshot edilir ve rota adımları için ayrı MES kimlikleri kullanılır. `DRAFT → PLANNED` geçişi malzeme ve ilk operasyon girdisini kontrol eder. DRAFT taslakları beklenen `version` ile düzenlenir; değişiklik ve geçiş audit geçmişine eklenir.

Mevcut ERP v2 tasarımı rota operasyonlarını ayrı `RELEASE` komutlarıyla sırayla gönderir. Ancak incelenen MES tablet akışında istasyon kimliklerinin iş başlamadan önce hazır olması gerektiğinden, atölye pilotu için öneri bu sırayı kullanmayıp tek `RELEASE_ROUTE` komutuyla tüm istasyon emirlerini önceden yüklemektir. Bu v3 sözleşmesi iki ekipçe onaylanıp uygulanana kadar yalnızca plandır; mevcut ERP/MES özelliği olarak kabul edilmemelidir. Komutlar transactional outbox ile gönderilir. MES ilerleme olayları operasyon sayaçlarını günceller ve sayaç farkı kadar WIP tüketim/üretim hareketi kaydeder. MES'e emir bırakmak fiziksel çevrim izni vermez.

MES'in ERP'ye bildirimleri imzalı `POST /api/mes/events` veya `POST /api/mes/events/batch` uçlarına gönderilir. HMAC-SHA256, sözleşmedeki ham gövde + method + URL path + timestamp canonical formatını kullanır. `ERP_MES_EVENT_SECRET` için `.env` içinde ERP ve MES'e aynı, uzun ve ayrı bir sır verin; izin verilen saat farkı varsayılan 300 saniyedir (`ERP_MES_EVENT_MAX_SKEW_SECONDS`). Eski timestamp veya geçersiz imza inbox'a yazılmaz. Olay, sayaç farkı, BOM bileşen tüketimi, mamul girişi ve audit değişiklikleri tek transaction'da işlenir. Tekrarlanan `source_event_id` ikinci kez etkilenmez; eski sayaç yok sayılır. Tanınmayan iş emri `UNKNOWN_JOB` olarak inbox'a alınır. MES olayları ve stok/uzlaştırma uyarıları iş emri detayında görünür.

İş emri detayında **Şimdi MES ile eşitle** uzlaştırma sorgusu yapar; ayrıca arka plan görevi `ERP_RECONCILIATION_INTERVAL_SECONDS` (varsayılan 300 saniye) aralıkla açık işleri karşılaştırır. MES sayacı ERP'den yüksekse fark normal üretim hareketi olarak uygulanır. ERP sayacı daha yüksekse otomatik azaltma yapılmaz ve inceleme uyarısı açılır. MES erişilemiyorsa `UNAVAILABLE` sonucu ve açıklama geçmişe yazılır. **MES uyarıları** sayfasında bilinmeyen/uyarı olayları ve başarısız komutlar listelenir.

`ERP_MES_GATEWAY=mock` varsayılandır ve dış ağa komut göndermez. HTTP adaptörü ancak `ERP_MES_GATEWAY=http`, HTTPS `ERP_MES_HTTP_BASE_URL`, `ERP_MES_HTTP_TOKEN` ve gerekiyorsa endpoint path değerleri yapılandırıldığında açılır; timeout ve yollar `ERP_MES_HTTP_TIMEOUT_SECONDS`, `ERP_MES_*_PATH` ayarlarıyla verilir. HTTP yanıtı belirsizse outbox aynı request ID ile tekrar dener. Gerçek MES'e bağlamadan önce sözleşme alanlarını ve açık kararları MES tarafıyla netleştirin.

Test simülatörü yalnız `ERP_ENVIRONMENT=test` iken `/dev/mes-simulator` adresinde görünür. Test ortamı Mock MES kullanır. Event/duplicate/stale imzalı olaylar ve bir sonraki komutun `APPLIED`, `REJECTED`, `ACCEPTED` veya `TIMEOUT` sonucu burada seçilebilir. Production ortamında simülatör route'u kaydedilmez.

**Excel aktarım** ekranında stok kartı şablonunu indirip `.xlsx` veya UTF-8 CSV yükleyin. ERP önce satırları doğrular, mevcut/tekrarlı kodları ve satır hatalarını gösterir; kullanıcı onayından sonra geçerli satırlar tek transaction'da içe aktarılır ve her stok kartı için sıfır stok bakiyesi açılır. En çok 500 satır ve 5 MB kabul edilir. Hatalı satırlar varsa ayrıca geçerli satırları aktarma onayı istenir. Stok ve üretim emri raporları `/exports/stock.csv` ve `/exports/work-orders.csv` üzerinden UTF-8 BOM'lu CSV olarak indirilir.

## ERP–MES planı ve açık kararlar

- Pilot için önerilen `RELEASE_ROUTE` v3 komutunun endpoint'i, gövdesi, istasyon kodları ve kalıcı kaydetme yanıtı iki ekipçe onaylanmalıdır. MES'in mevcut `POST /api/modules/{module_id}/work-orders/import` ucu `status: accepted` döndürüyor; tek başına rotanın kalıcı kaydedildiğini kanıtlamaz.
- Pilot bu yanıtı senkron biçimde doğrulayıp `APPLIED` veya `REJECTED` dönmelidir. Senkron sonuç mümkün olmazsa aynı request ID ile durum sorgusu veya callback kararlaştırılmalıdır; `ACCEPTED` başarı sayılmaz.
- ERP uygulama kodunda mevcut komut sürümü doğrulaması v1/v2'yi kapsar. v3 `RELEASE_ROUTE`, MES adaptörü ve istasyon/ürün/renk/birim eşlemesi uygulanıp doğrulanmadan etkin kabul edilmemelidir.
- Giyotin hedefinin her iyi kutu başına 2 kesim, Bantlama/Konveyör/Paketleme hedeflerinin 1 kutu olması pilot önerisidir. Bantlama boş kutu ve iki kesilmiş şerit tüketimi ile WIP stok kartı kodları doğrulanmalıdır. Konveyör yalnız taşıma yapıyorsa `PASS_THROUGH` olmalıdır.
- MES'in kalıcı outbound olay kuyruğu, `event_uid` → ERP `source_event_id` eşlemesi ve HMAC imzalı event teslim/tekrar denemesi uygulanmalıdır. Ana ERP emri yalnız Paketleme `TARGET_REACHED` ve stok/sayaç mutabakatından sonra tamamlanır.
- PAUSED işte hedef güncelleme ve `UPDATE_TARGET` pilot kapsamı dışındadır. İleride gerekirse ayrı sözleşme kararı verilir.
- İki bilgisayarlı kurulumda ERP/MES host adresleri, ERP HTTPS sertifika doğrulaması, bind adresleri, firewall ve Wi-Fi istemci izolasyonu gerçek yerel ağda doğrulanmalıdır.

## Windows kabulü

Windows 10/11 üzerinde PowerShell veya VS Code terminalinde şu akış doğrulanmalıdır: `start.ps1`, ana sayfayı açma, ürün/BOM/stok/iş emri oluşturma, Excel şablon yükleme ve onayı, CSV'yi Excel'de Türkçe karakterlerle açma, `backup.ps1` ve veritabanını yedekten geri açma. `py` bulunmayan kurulumda README'deki `python` alternatifleri kullanılmalıdır. Bu çalışma macOS ortamında yürütülüyor; Windows makinede çalıştırma doğrulaması yapılmadı.

İş emri uçları `/api/v1/work-orders` altında, MES komut kuyruğu `/api/v1/mes-outbox` altında sunulur. İmzalı MES event uçları ayrıca `/api/mes/events` ve `/api/mes/events/batch` adreslerindedir. API şeması `/docs` adresindedir.

Windows'ta veritabanı `%LOCALAPPDATA%\ERPProduction\erp.sqlite3` konumundadır. `%LOCALAPPDATA%` yoksa proje içindeki `data/erp.sqlite3` kullanılır. Veritabanını OneDrive/eşitlenen klasör veya ağ sürücüsüne taşımayın. Uygulama tek sunucu bilgisayarda ve tek uygulama örneğiyle çalışır; diğer bilgisayarlar aynı sunucuya tarayıcıyla bağlanır.

## Yapılandırma

Formların CSRF koruması için kullanılan `ERP_SESSION_SECRET` ile MES olay imzalarında kullanılan `ERP_MES_EVENT_SECRET` `.env` dosyasında tutulur. `.env` ve yerel veriler Git dışında bırakılır. `ERP_DATA_DIR` veritabanı dizinini isteğe bağlı olarak değiştirebilir.

