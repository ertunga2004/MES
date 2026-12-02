# ERP Üretim

Bir bilgisayarda sunucu olarak çalışan, aynı ağdaki diğer bilgisayarlardan tarayıcıyla açılabilen ERP üretim uygulaması. SQLite ve tek işçi yalnızca sunucu bilgisayarda çalışır; istemci bilgisayarlarda kurulum gerekmez. İlk aşama uygulama iskeletini, yerel girişi ve `GIYOTIN-01` istasyonunu sağlar.

## Windows'ta başlatma

1. Python 3.11 veya üzerini kurun.
2. `start.ps1` dosyasını PowerShell'de çalıştırın. İlk çalıştırma sanal ortamı ve sabitlenmiş paketleri kurar, sonra `.env` dosyasını oluşturur. `requirements.txt` değişince gerekli paketleri günceller.
3. `.env` içindeki `ERP_PASSWORD` ve `ERP_SESSION_SECRET` değerlerini değiştirin. Gizli anahtar üretmek için Python ile `python -c "import secrets; print(secrets.token_urlsafe(48))"` komutunu kullanabilirsiniz.
4. `start.ps1` dosyasını yeniden çalıştırın ve tarayıcıda <http://127.0.0.1:8000> adresini açın.

## Diğer bilgisayarlardan erişim

Varsayılan ayar yalnız sunucu bilgisayarın kendisinden erişime izin verir (`ERP_HOST=127.0.0.1`). Aynı güvenilir yerel ağdaki başka bilgisayarlara açmak için sunucu `.env` dosyasında `ERP_HOST=0.0.0.0` yapıp uygulamayı yeniden başlatın. Sunucu bilgisayarda `ipconfig` ile yerel IPv4 adresini bulun; diğer bilgisayarların tarayıcısında `http://SUNUCU_IP:8000` açın. Windows güvenlik duvarı sorarsa yalnız özel/aile ağı için erişime izin verin. `.env` içindeki ERP parolasını değiştirin. Bu kurulum SQLite dosyasını yalnız sunucu bilgisayarda tutar; aynı veritabanı dosyasını istemci bilgisayarlarda paylaşmayın. İnternet üzerinden erişimde VPN veya TLS kullanan bir ters proxy kurun.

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

Test simülatörünü denemek için `.env` içinde `ERP_ENVIRONMENT=test` ve `ERP_MES_GATEWAY=mock` ayarlayın, uygulamayı bir kez açıp kapatın, sonra `python -m erp_production seed-demo` (Windows'ta `.venv\Scripts\python.exe -m erp_production seed-demo`) çalıştırın. Bu komut örnek BOM, stok ve `TEST-DEMO-001` adlı PLANNED iş emrini tekrar çalıştırmaya uygun biçimde oluşturur. `seed-demo` yalnız test ortamında çalışır; production'da reddedilir. Simülatör `/dev/mes-simulator` adresinde görünür.

## Ürün, BOM ve stok

Giriş yaptıktan sonra başlangıç sayfasındaki **Stok kartları**, **BOM**, **Stok ve hareketler**, **İş merkezleri**, **Ürün rotaları** ve **Üretim emirleri** bağlantılarını kullanın. Stok kartı türleri hammadde (`raw`), yarı mamul (`semi`) ve mamul (`finished`) olarak tutulur. BOM yalnız aktif bir mamul için oluşturulur; bileşenler aktif hammadde veya yarı mamul stok kartlarından seçilir. Bileşen miktarı pozitif ondalık değerdir, birim stok kartından gelir. Rota yoksa `operation_seq` boş bırakılır; rota varsa tüketim operasyonu satırda seçilir ve boş değer ilk operasyonda tüketilir.

Stok giriş/çıkış miktarları pozitif girilir. Düzeltme miktarı artı veya eksi olabilir ve gerekçe zorunludur. Manuel hareket bakiyeyi negatife düşürecekse reddedilir. Ürün silme, yalnızca BOM bağlantısı ve stok hareket geçmişi yoksa mümkündür; aksi halde ürünü pasife alın.

Ürün rotaları form üzerinden yapılandırılmış adım alanlarıyla tanımlanır. İstasyon yönetimi `/stations`, rota yönetimi `/routes` adresindedir. Eski `/api/v1/work-centers` yolu kaldırılmıştır; yeni uç `/api/v1/stations` olup istemciler bu yolu kullanmalıdır. Tarihsel Alembic revizyonları eski şemayı kurmak için eski adları korur; yeni veritabanı geçişi bunları `stations`/`station_id` adlarına taşır.

Oturum açmış istemciler için JSON uçları `/api/v1/items`, `/api/v1/boms`, `/api/v1/stock/balances` ve `/api/v1/stock/movements` altındadır. API tanımı `/docs` adresinde sunulur.

BOM sayfası `/boms` mamul kökünü, operasyon gruplarını ve iç içe bileşenleri ağaç olarak gösterir. Bir satırın alt bileşeni varsa bu satır üretilen yarı mamuldür ve kendi üretim operasyonunu taşır. Alt bileşen yalnız operasyonu atanmış yarı mamul satırına bağlanabilir; derinlik dört seviyeyi aşamaz. Altı olan satırın BOM miktarı stoktan düşülmez; ilgili rota operasyonunun çıktısı stoğa girer. Yaprak alt bileşenler üst yarı mamulün üretim operasyonunda tüketilir. Çocuğu olmayan üst seviye satırda `operation_seq` tüketim operasyonudur; boş değer ilk operasyona karşılık gelir. Etkin ihtiyaç, kökten satıra kadar miktarların çarpımıyla hesaplanır. Bileşenler kod/ad ile aranıp stok kartından seçilir; miktar birim başınadır ve birim karttan gelir. Rota varsa bileşenler operasyonlarına göre gruplanır. API'de `GET /api/v1/boms/{id}/tree` ağaç görünümünü, `/api/v1/boms/{id}/lines` satır ekleme ve `/api/v1/boms/{id}/lines/{line_id}` satır düzenleme/silmeyi sunar. Satır değişiklikleri kullanıcı ve eski/yeni miktarla `bom_audits` tablosunda tutulur.

Geliştirme doğrulaması: `pip install -r requirements-dev.txt`, ardından `pytest` ve `ruff check .`.

İstasyon kataloğunda Giyotin, Bantlama, Konveyör ve Paketleme bulunur. Ürün rotası sayfasında istasyonlara sıralı adımlar ekleyin, her adımın iş tanımını ve girdi/çıktı ürününü belirleyin; rota ürün akışı bilinmeden otomatik oluşturulmaz. Üretim emirleri aktif mamul, BOM ve etkin rota ile oluşturulur; operasyonlar emre snapshot edilir ve rota adımları için ayrı MES kimlikleri kullanılır. `DRAFT → PLANNED` geçişi malzeme ve ilk operasyon girdisini kontrol eder. DRAFT taslakları beklenen `version` ile düzenlenir; değişiklik ve geçiş audit geçmişine eklenir.

Atölye pilot kataloğuna alınmış ürünlerin dört operasyonu `RELEASE_ROUTE` v3 ile tek seferde MES'e bırakılır. Diğer rotalar v2 ile adım adım bırakılır. Komutlar transactional outbox ile gönderilir. MES ilerleme olayları operasyon sayaçlarını günceller ve sayaç farkı kadar WIP tüketim/üretim hareketi kaydeder. Pilot yapılandırması ve saha kabulü için [ERP–MES HTTP pilotuna](../docs/ERP_HTTP_PILOT.md) bakın.

MES'in ERP'ye bildirimleri imzalı `POST /api/mes/events` veya `POST /api/mes/events/batch` uçlarına gönderilir. HMAC-SHA256, sözleşmedeki ham gövde + method + URL path + timestamp canonical formatını kullanır. `ERP_MES_EVENT_SECRET` için `.env` içinde ERP ve MES'e aynı, uzun ve ayrı bir sır verin; izin verilen saat farkı varsayılan 300 saniyedir (`ERP_MES_EVENT_MAX_SKEW_SECONDS`). Eski timestamp veya geçersiz imza inbox'a yazılmaz. Olay, sayaç farkı, BOM bileşen tüketimi, mamul girişi ve audit değişiklikleri tek transaction'da işlenir. Tekrarlanan `source_event_id` ikinci kez etkilenmez; eski sayaç yok sayılır. Tanınmayan iş emri `UNKNOWN_JOB` olarak inbox'a alınır. MES olayları ve stok/uzlaştırma uyarıları iş emri detayında görünür.

İş emri detayında **Şimdi MES ile eşitle** uzlaştırma sorgusu yapar; ayrıca arka plan görevi `ERP_RECONCILIATION_INTERVAL_SECONDS` (varsayılan 300 saniye) aralıkla açık işleri karşılaştırır. MES sayacı ERP'den yüksekse fark normal üretim hareketi olarak uygulanır. ERP sayacı daha yüksekse otomatik azaltma yapılmaz ve inceleme uyarısı açılır. MES erişilemiyorsa `UNAVAILABLE` sonucu ve açıklama geçmişe yazılır. **MES uyarıları** sayfasında bilinmeyen/uyarı olayları ve başarısız komutlar listelenir.

`ERP_MES_GATEWAY=mock` varsayılandır. HTTP adaptörü `ERP_MES_GATEWAY=http`, `ERP_MES_HTTP_BASE_URL` ve `ERP_MES_HTTP_TOKEN` ile açılır. Aynı bilgisayarda loopback HTTP, ayrı sunucularda HTTPS kullanılır. Timeout ve yollar `ERP_MES_HTTP_TIMEOUT_SECONDS`, `ERP_MES_*_PATH` ayarlarıyla verilir. HTTP yanıtı belirsizse outbox aynı istek kimliğiyle tekrar dener.

Test simülatörü yalnız `ERP_ENVIRONMENT=test` iken `/dev/mes-simulator` adresinde görünür. Test ortamı Mock MES kullanır. Event/duplicate/stale imzalı olaylar ve bir sonraki komutun `APPLIED`, `REJECTED`, `ACCEPTED` veya `TIMEOUT` sonucu burada seçilebilir. Production ortamında simülatör route'u kaydedilmez.

**Excel aktarım** ekranında stok kartı şablonunu indirip `.xlsx` veya UTF-8 CSV yükleyin. ERP önce satırları doğrular, mevcut/tekrarlı kodları ve satır hatalarını gösterir; kullanıcı onayından sonra geçerli satırlar tek transaction'da içe aktarılır ve her stok kartı için sıfır stok bakiyesi açılır. En çok 500 satır ve 5 MB kabul edilir. Hatalı satırlar varsa ayrıca geçerli satırları aktarma onayı istenir. Stok ve üretim emri raporları `/exports/stock.csv` ve `/exports/work-orders.csv` üzerinden UTF-8 BOM'lu CSV olarak indirilir.

## ERP–MES saha kabulü

Canlı pilot öncesinde katalogdaki ürün, renk, boş kutu ve WIP stok kartlarını onaylayın. İki bilgisayarlı kurulumda sabit adres, sertifika doğrulaması, güvenlik duvarı ve Wi-Fi istemci erişimini sahada test edin. Kurulum ve bir kutuluk kabul akışı [ERP–MES HTTP pilotunda](../docs/ERP_HTTP_PILOT.md) yer alır.

## Windows kabulü

Windows 10/11 üzerinde PowerShell veya VS Code terminalinde şu akış doğrulanmalıdır: `start.ps1`, giriş ve ana ekran, ürün/BOM/stok/iş emri oluşturma, Excel şablon yükleme ve onayı, CSV'yi Excel'de Türkçe karakterlerle açma, `backup.ps1` ve veritabanını yedekten geri açma. `py` bulunmayan kurulumda README'deki `python` alternatifleri kullanılmalıdır. Bu çalışma macOS ortamında yürütülüyor; Windows makinede çalıştırma doğrulaması yapılmadı.

Oturum açmış istemciler için iş emri uçları `/api/v1/work-orders` altında, MES komut kuyruğu `/api/v1/mes-outbox` altında sunulur. İmzalı MES event uçları ayrıca `/api/mes/events` ve `/api/mes/events/batch` adreslerindedir. API şeması `/docs` adresindedir.

Windows'ta veritabanı `%LOCALAPPDATA%\ERPProduction\erp.sqlite3` konumundadır. `%LOCALAPPDATA%` yoksa proje içindeki `data/erp.sqlite3` kullanılır. Veritabanını OneDrive/eşitlenen klasör veya ağ sürücüsüne taşımayın. Uygulama tek sunucu bilgisayarda ve tek uygulama örneğiyle çalışır; diğer bilgisayarlar aynı sunucuya tarayıcıyla bağlanır.

## Yapılandırma

`ERP_USERNAME`, `ERP_PASSWORD` ve `ERP_SESSION_SECRET` `.env` dosyasında tutulur. `.env` ve yerel veriler Git dışında bırakılır. `ERP_DATA_DIR` veritabanı dizinini isteğe bağlı olarak değiştirebilir.

## İş emri JSON API’si

`POST /api/v1/work-orders`, emir detayı ve operasyon listesi, operasyon istasyon kodunu `station_code` alanında döndürür. Eski bir oluşturma isteği HTTP 500 ile sonuçlandıysa tekrar göndermeden önce iş emri listesinde kaydı kontrol edin. Oluşturma işlemi yanıt hazırlanırken hata verse bile kayıt veritabanına yazılmış olabilir.

