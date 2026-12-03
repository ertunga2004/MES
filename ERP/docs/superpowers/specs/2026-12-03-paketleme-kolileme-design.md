# Paketleme (Kolileme) Tasarımı

## Niyet

Kutuları renge ve paket boyutuna göre stoklanan P1/P2/P3 mamullerine dönüştürmek, bu paketleri tek bir paket mamulü iş emrinin rotasında üretmek ve sevkiyatı kutu eşdeğeri üzerinden planlamak. Operatör paketleme miktarını MES ekranında elle bildirir. Barkod ve sensör kapsam dışıdır.

## Mevcut yapı ve etkisi

- `Item` bugün `raw`, `semi`, `finished` türlerinden birini taşır. İş emri mamulü ve BOM ürünü `finished` olmalıdır. BOM bileşenleri ile rota girdileri `raw`/`semi` olmalıdır.
- Rota adımları aynı iş emrinde sıralıdır; `snapshot_operations` hedefleri sonraki adımların girdi/çıktı oranlarından geriye doğru hesaplar. Bu, 10 adet P2 iş emrinde paketleme öncesi hedefi 20 kutuya çıkarmak için kullanılabilir.
- MES ilerleme olayları operasyon BOM girdilerini tüketir, rota çıktısını stoğa alır ve yinelenen olayları tekilleştirir. Bantlanmış tek kutuyu `semi` yapmak, mevcut üretim akışıyla uyumludur.
- İş emri planlaması bugün yalnızca ilk operasyondaki malzeme uygunluğunu engelleyici olarak kontrol eder. Paketleme adımındaki ambalaj stokunun iş emri planlanırken nasıl doğrulanacağı değişiklik planına alınmalıdır.
- ERP’de müşteri siparişi/sevkiyat kaydı yoktur. Sevkiyat bileşimi geçmişi ve gerçek paket çıkışını kaydetmek için küçük bir sevkiyat kaydı ve ekranı gerekir.

## Hedefler

- Her kutu ailesi/renk için küçük, orta ve büyük olmak üzere üç ayrı `finished` paket stok kartı bulunur. Kodlar kullanıcı tarafından belirlenir ve iş kuralları kod adından türetilmez.
- Bantlanmış kutu `semi` ara ürünüdür. Bir pakette yalnızca aynı aile/renkteki kutular bulunur.
- Paket stok kartı paket boyutunu, kutu ailesini (bantlanmış kutu stok kartına FK), kutu eşdeğerini (1/2/3) ve minimum stok değerini taşır. Paket olmayan stok kartlarında paket alanları boş olur. Kutu eşdeğeri boyuttan türetilir ve kullanıcı tarafından değiştirilemez.
- Paketleme istasyonunda küçük/orta/büyük için sabit oranlı katalog operasyonları bulunur. Operasyon boyutu ve oranı yapılandırılmış veriyle tutulur; operasyon adının metninden çıkarılmaz.
- Paket mamulünün rotası kutu üretim adımlarını ve en son Paketleme adımını tek iş emrinde kapsar. Ayrı kutu iş emri oluşturulmaz.
- Paketleme adımında yarı mamul kutu tüketilir, ambalaj hammaddeleri tüketilir ve paket `finished` çıktısı üretilir. Tamamlanan rotanın sonunda serbest kutu bakiyesi kalmaz; ara operasyonlar arasındaki bantlanmış kutu bakiyesi üretim WIP’idir ve sevkiyat kullanılabilir stoğuna katılmaz.
- Paket planı; kullanıcı onayından sonra paket SKU’ları için iş emirleri açar. Sevkiyat kutu adedi ve renge göre talep edilir, stok paket SKU’larından tahsis edilir ve gerçekleşen sevkiyat kaydedilir.
- Paket önerisi geçmiş gerçekleşmiş sevkiyat karışımını kullanır; geçmiş yoksa düzenlenebilir başlangıç oranlarına düşer. P1/P2 minimum stok hedefleri öneride dikkate alınır.

## Kapsam dışı

- Sensör, barkod ve otomatik koli sayımı.
- Paket açma, yeniden paketleme, renk karıştırma veya paket stokunu kutu stokuna geri çevirme.
- Müşteri kartı, fiyatlandırma, fatura ve muhasebe. Sevkiyat kaydı tahsis/gerçek çıkış ve geçmiş paket karışımı için gereken asgari alanlarla sınırlıdır.
- Standart süre/maliyet alanları. İstasyon operasyonunda mevcut sistemde karşılığı olmayan yeni maliyet modeli eklenmez.

## Başarısızlık sayılacak durumlar

- Paket boyutu, kutu eşdeğeri, operasyon oranı, BOM kutu miktarı veya renk/ürün ailesi ilişkisi uyuşmadığı halde rota ya da iş emri planlanabilmesi.
- Aynı renk ailesinin kutu girdisi yerine başka bir rengin girdisinin kullanılabilmesi.
- Bir stok/rezervasyon hesabında yarı mamul WIP’in sevke hazır paket stoğuyla birleştirilmesi.
- Sevkiyat tahsisinin istenenden fazla kutu eşdeğeri ayırması veya eldeki kombinasyon daha çok kutuyu karşılayabilecekken gereksiz eksik göstermesi.
- MES’in aynı paketleme gerçekleşmesini tekrar bildirmesiyle ambalaj veya kutu stoğunun ikinci kez düşmesi.

## Yaklaşımlar

1. **Tek paket iş emri ve uçtan uca rota (seçilen).** KKP/KMP/BKP iş emri kutu üretim operasyonlarıyla başlar ve Paketleme ile biter. Bantlanmış kutu rota içinde `semi` olarak üretilir, son operasyonda tüketilir. Bu, kullanıcının netleştirdiği “tek iş emri, tek rota; ayrı kutu iş emri yok” akışıdır ve mevcut rota/operasyon snapshot yapısına uyar. Paket varyantları kendi BOM/rota kayıtlarını gerektirir; BOM kopyalama bu girişi azaltır.
2. **Paket iş emrinden bağlı kutu iş emri üretmek.** Mevcut kutu BOM/rotası tekrar kullanılabilir; buna karşılık iş emirleri arasında ebeveyn/çocuk bağı, sıra bağımlılığı, stok rezervasyonu ve iptal davranışı gerekir. Kullanıcının seçtiği tek rota yaklaşımına göre daha geniş iş emri değişikliği doğurur.
3. **Paket SKU’su yerine yalnız sevkiyat kolisi kaydı.** Paketler önceden stoklanacak ayrı SKU’lar olacağı için seçilen ticari/üretim modelini karşılamaz.

## Tasarım kararları

### Stok kartı ve operasyon

- `Item` tablosuna nullable paket boyutu, paket ailesi/kutu `Item` FK’si, türetilmiş kutu eşdeğeri ve tam sayı minimum stok alanları eklenir. Paket boyutu null ise ürün paket ürünü değildir. Paket SKU’su `finished`, paket ailesindeki bantlanmış kutu `semi` olmalıdır.
- `StationOperation` tablosuna yalnız Paketleme istasyonunda kullanılabilen paket boyutu/sabit kutu adedi metaverisi eklenir. Küçük=1, orta=2, büyük=3; çıktı miktarı 1’dir. Standart süre ve maliyet bu değişiklikte eklenmez.
- Ürün boyutu ile operasyon boyutu eşleşmelidir. Paket SKU rotasında Paketleme operasyonu son adım olmalı; girdi paket ailesindeki `semi` kutu, çıktı ilgili `finished` paket SKU’su olmalıdır. Sunucu doğrulaması oranları kilitler; arayüz ön doldurup salt okunur gösterir.

### BOM, rota ve iş emri

- Paket BOM’unun kutu bileşeni ilgili ailedeki `semi` kutudur; miktarı kutu eşdeğeri ve tüketim operasyonu son Paketleme adımıdır. Ambalaj kartları `raw` olarak aynı operasyona atanır. Üretim rotasının önceki adımlarındaki hammadde/yarı mamul bileşenleri kendi operasyonlarına atanır.
- Paket varyantı BOM kopyalama, kaynak paket reçetesini hedef pakete çoğaltır; hedef kutu ailesi, paket boyutu/eşdeğeri ve boyuta özgü ambalaj stok kartları doğrulama/yenileme adımında gösterilir. Renk veya boyut değişince eski kutu/ambalaj kalemleri sessizce korunmaz.
- Bir BOM tanımının tamamı tek işlemle silinebilir; bu, BOM satırlarını ve alt satır ağacını da kaldırır. Bir iş emrinin referans verdiği BOM fiziksel olarak silinmez, pasife alınabilir; böylece iş emri malzeme ağacı ve üretim geçmişi bozulmaz. Kullanılmamış BOM’lar topluca temizlenebilir; silme öncesi etkilenecek BOM sayısı gösterilip onay alınır. BOM audit kayıtları geçmiş izi olarak korunur.
- Paket kutu miktarı, paket eşdeğeri ve rota oranı eşit olmalıdır. Paket ürünlerindeki uyuşmazlıklar yalnız bilgilendirici uyarı bırakılmaz: BOM/rota kaydı veya aktivasyonu ve iş emri planlaması engellenir; arayüz beklenen ve girilen değerleri açıklar. Paket dışı mevcut BOM/rota oranı uyarıları eski davranışında kalır.
- İş emri hedefi paket adedidir. Önceki operasyon hedefleri rota oranlarından geriye doğru ölçeklenir; küçük/orta/büyük eşleşmesi ve son adım oranı paket kartıyla sunucu tarafında tekrar doğrulanır.
- MES paketleme onayı kümülatif tamamlanan paket adedi olarak iletilir. Stok hareketi yalnız yeni sayaç farkı kadar, aynı event/idempotency kurallarıyla uygulanır. Paketleme çıktısı paket mamulüne `RECEIPT`; kutu ve ambalaj tüketimi ilgili girdilere `ISSUE` yazar. Gerçekleşmiş MES üretimi stok eksikliği nedeniyle geri çevrilmez; negatif/uyuşmazlık mevcut ERP uyarı yaklaşımına göre görünür.
- Paket BOM kopyalama dışında, kullanıcı aynı kutu ailesinin boyutları için rota/operasyonları elle tanımlar. Her rotada paketleme son adımı ve eşleşmesi doğrulanır.

### Paket planı, stok ve sevkiyat

- Paket stoku SKU bazında kalır. Aile/renk bazında karşılanabilir kutu eşdeğeri, yalnız küçük/orta/büyük paket bakiyelerinden hesaplanır; bantlanmış `semi` WIP dahil edilmez.
- P1/P2 min. stok değerleri paket SKU’sunda tutulur. Plan önerisi önce minimum stok açıklarını gözetir, ardından hedef hacmi paket boyutlarına dağıtır.
- Geçmiş karışımın kaynağı gerçek sevkiyat kalemleridir; öneri veya üretim emri sevk edilmiş sayılmaz. Geçmiş yoksa ayarlar ekranındaki yüzde karışımı kullanılır.
- Sevkiyat talebi bir kutu ailesi/renk ve tam sayı kutu adedidir. Tahsis, paket SKU’larından en çok istenen kutu eşdeğerini karşılayan kombinasyonu bulur, asla talebi aşmaz; eşit sonuçlarda büyük paket sayısını artıran sonucu seçer. Bu, basit “önce mevcut tüm büyükleri al” greedy yönteminden farklıdır; örneğin 4 kutu talebinde 1 büyük + 2 orta stok varsa doğru sonuç iki orta paketle tam karşılamadır.
- Kullanıcı sevkiyatı onayladığında ayrılan her paket SKU’su için stok çıkışı ve sevkiyat geçmişi aynı transaction’da kaydedilir. Eksik miktar istenen ve karşılanan kutu sayısıyla gösterilir. Paket stokunda negatif bakiye oluşturulmaz.

### Açık planlama varsayımı

Paket yüzdeleri üretilecek toplamı tek başına belirlemez. Paket önerisi için renge/kutu ailesine göre bir kutu eşdeğeri hedefi veya kapsanacak dönem/öngörülen talep gerekir. Önerilen ilk sürüm girdisi, kullanıcı tarafından belirlenen renk başına toplam kutu eşdeğeri hedefidir; min P1/P2 stok açıkları hedefe ek mi dahil mi olacağı kullanıcı onayına bağlıdır. Yüzdelerin “paket adedi payı” mı yoksa “kutu eşdeğeri hacim payı” mı olacağı da ürün karışımını etkiler; varsayılan öneri kutu eşdeğeri hacim payıdır.

## Etkilenen veri ve ekranlar

- **Migration:** `items` alanları; `station_operations` paket oranı metaverisi; paket karışım ayarları; sipariş kutu talebi, tahsis satırları ve gerçekleşmiş sevkiyat için gereken asgari tablolar. Mevcut `stock_moves` paket giriş/çıkışlarını referansla kaydeder; paket bakiyesi `stock_balances` içinde SKU bazında sürer.
- **Stok kartları:** paket boyutu, paket ailesi/kutu ürünü, kutu eşdeğeri ve minimum stok.
- **İstasyonlar:** paketleme operasyonu tipi/oranı (küçük/orta/büyük).
- **BOM:** paket reçetesi kopyalama, aile/renk/boyut eşlemesi, kutu eşdeğeri doğrulaması.
- **BOM yönetimi:** bir BOM’u tüm alt satırlarıyla silme ve kullanılmayan BOM’ları topluca temizleme; iş emri tarafından referans verilen tarihsel BOM’ları koruma.
- **Ürün rotaları:** operasyon seçince oranların kilitlenmesi, son paketleme adımı, paket SKU–operasyon eşleşmesi.
- **İş emirleri/MES:** paket hedefi, önceki adımlara kutu eşdeğeri ölçekleme, MES’te elle kümülatif paket onayı.
- **Stok/plan/sevkiyat:** aile bazında paket kutu eşdeğeri, min stok ve öneri, tahsis/eksik gösterimi ve gerçekleşmiş sevk geçmişi.

## Kabul senaryoları

1. Bir kutu ailesinin P1/P2/P3 ürünlerinde paket boyutu, aile ve kutu eşdeğeri doğru; farklı renk girdisi reddedilir.
2. Operasyon boyutu ve çıktı paketi eşleşir; yanlış operasyon, yanlış oran ve yanlış BOM miktarı engellenir.
3. 10 P2 hedefinde paketleme hedefi 10, önceki kutu üretim hedefi 20 olur.
4. Tek iş emri rotasında yarı mamul kutu üretilip Paketleme’de tüketilir; tam rota sonunda sevke hazır kutu eşdeğeri yalnız paket SKU stokundan sayılır.
5. 10 paketleme onayı gerekli kutu/ambalaj stokunu bir kez düşer; yinelenen MES olayı ikinci hareket oluşturmaz.
6. Aile/renk kutu eşdeğeri paket SKU bakiyelerinden hesaplanır; yarı mamul WIP hesaba katılmaz.
7. Tahsis isteneni aşmaz, mümkün olan en çok kutuyu karşılar, eşit sonuçlarda büyük paketleri tercih eder; eksik açık gösterilir ve stok negatif olmaz.
8. Gerçek sevkiyat karışımı sonraki önerilere kaynak olur; geçmiş yoksa ayar oranı ve min stok kuralı uygulanır.
9. Paketleme onayı MES ekranında elle verilir ve ERP’ye kümülatif miktar/idempotent event olarak ulaşır.

## Uygulayıcıya bırakılanlar

- Yeni migration adı ve sıra numarası mevcut Alembic geçmişinden seçilir.
- UI, mevcut Jinja/HTMX yaklaşımını sürdürür; paket alanları sade ve kullanıcının seçtiği stok kodlarıyla çalışır.
- Sevkiyat ekranında müşteri adı/numarası zorunlu yapılmaz; bu mevcut kapsamın dışında kalır.
