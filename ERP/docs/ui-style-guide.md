# ERP arayüzü stil rehberi

- Ortak layout Jinja `base.html`, ortak stiller `static/css/app.css` dosyasındadır.
- Nötr palet ve tek lacivert/mavi vurgu CSS değişkenleriyle tanımlanır.
- Durum renkleri yalnız küçük, metin etiketli rozetlerde ve uyarı şeritlerinde kullanılır.
- Sayfalar kart sarmalayıcı olmadan; başlık, içerik ve ince ayırıcılarla düzenlenir.
- Tablolar tam genişliklidir; kapsayıcıda çerçeve, zebra şeridi veya gölge bulunmaz.
- Tablo satırları ince çizgilerle ayrılır, hover sırasında hafifçe vurgulanır.
- Başlık ve gövde metinleri için sistem fontları kullanılır; harici font yüklenmez.
- Boşluk ölçeği 4, 8, 12, 16, 24 ve 32 px CSS değişkenlerinden oluşur.
- Form alanları ince kenarlıklıdır; odak durumu mavi vurgu halkasıyla görünür.
- Birincil düğme dolu mavi, ikincil düğme çerçeveli, tehlikeli eylemler kırmızı çizgilidir.
- Hata ve uyarılar sol kenar çizgili tek satır şerit olarak gösterilir.
- Sayısal hücreler sağa hizalıdır ve tabular rakam kullanır.
- Durum metni ve ton eşlemesi `templates/macros/ui.html` içindeki `status_badge` makrosundadır.
- Stok, iş emri, entegrasyon ve geçmiş tabloları aynı tablo bileşenlerini kullanır.
- Dar ekranda formlar tek sütuna iner; geniş tablolar kendi kapsayıcısında kaydırılır.


Ürün rotaları JSON metniyle değil, sade ve düz bir adım listesiyle düzenlenir. Satırlarda sıra, istasyon, iş tanımı, işlem türü, girdi/çıktı kalemi ve ayrı miktarlar bulunur; miktar birimleri stok kartından gösterilir. Tanımlı rota, her operasyonun numarasını daire içinde gösteren dikey bir zaman çizelgesidir; adımlar ince çizgiyle bağlanır, girdi/çıktı akışı kısa bir metinle anlatılır ve talimatlar satır altında açılır. Rota ekranında kart sarmalayıcı kullanılmaz; nötr yüzey, ince ayırıcı ve tek mavi vurgu korunur. Dar ekranda satır içeriği dikey yığılır.

BOM ve iş emri malzeme ihtiyaçları iç içe listeler olarak sunulur. Üretilen yarı mamul satırı kendi üretim operasyonunu belirtir; yaprak satır tüketim operasyonunu üst satırından devralır. Gerekli, mevcut ve eksik miktarlar sağa hizalanır; üretilen yarı mamulde eksik stok değeri gösterilmez. Rota oranı uyarıları ilgili bileşen satırının altında sarı, kısa bir bilgi şeridiyle görünür ve işlem eylemlerini gizlemez.

Mevcut rota sürümleri yeni sürüm oluşturarak düzenlenir veya silinir. İstasyon ekranında varsayılan iş tanımı dışında yeni alan eklenmez.
