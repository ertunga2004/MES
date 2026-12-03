# Atölye ERP ↔ Atölye MES sözleşmesi ve geçiş planı

3 Aralık 2026. Çalışma dalı `at-zeze/pre-sql-two-station`. Mevcut davranış `fc03f2f` üzerinden incelendi. Hedef sözleşme ekip incelemesine sunulan **v4 taslağıdır**. Ürün ve iş merkezi kodları, rulo tüketim oranı ve açılış stokları için Zehra'nın Atölye ERP test verisi kullanılacak.

- [Mesaj örnekleri](ATOLYE_ERP_MES_MESAJ_ORNEKLERI.json) içinde `current` çalışan kaynak koddan yakalanan sentetik mesajları, `target` v4 için önerilen test girdilerini ve beklenen sonuçları içerir.
- [Proje devir dosyası](AT-ZEZE_ZEYNEP_DEVIR_TASLAGI.md) fiziksel akışı, kioskları, parametre ekranını, saha kabulünü ve eğitim hedeflerini tanımlar.

## 1. Sorumluluklar ve iş akışı

| Sistem | Sorumluluk |
| --- | --- |
| **Atölye ERP** | Üretim emri ve istasyon iş emirleri, ürün reçetesi, operasyon rotası, plan önceliği, stok hareketleri ve ticari kapanış. |
| **Atölye MES** | İstasyon kuyruğu ve yönetici müdahalesi, operatör ve vardiya, fiziksel teslim ve sarf kaydı, kesim izni, cihaz telemetrisi, üretim ve hurda olayları. |
| **Fiziksel kontrol** | Giyotin ve konveyörün uygulama içindeki kontrolü Atölye MES üzerinden yürür. ERP'den emrin alınması makineye hareket izni vermez. Konveyör kumandası gerçek sahada Zeynep'in dalındaki Konveyör kioskunda doğrulanır. İlk kabulde renk sensörü kullanılır. |
| **Benzetim ve dijital ikiz** | AnyLogic senaryo üretir. Babylon fiziksel ya da benzetim kaynağını açıkça gösterir. Fiziksel ERP stoğu yalnız gerçek çalışma alanındaki doğrulanmış olaylardan güncellenir. |

Ana akış Depo → Giyotin → Bantlama → Konveyör ve robot → Paketleme → Depo. Konveyör bir taşıma operasyonudur. Depo teslimi paketlenmiş ürünü ikinci kez üretmez. Yeni entegrasyon HTTP ve JSON kullanır. Excel, Atölye MES kayıt ve raporlarında şimdilik korunur. FERP şablonları yeni akışın bağımlılığından çıkar.

## 2. Bugün çalışan mesajlar ve değişecek kurallar

| Konu | Mevcut `fc03f2f` | Hedef v4 |
| --- | --- | --- |
| Emir bırakma | `RELEASE_ROUTE` v3 dört istasyon kimliğini bir istekte taşır. MES kalıcı kayıttan sonra `APPLIED` döner. | Aynı kimlik zinciri korunur. Rota ve reçete revizyonu ile ERP önceliği açık taşınır. |
| Sıralama | Rota sırası ve MES ana emir kuyruğu var. Tek aktif ana emir modeli kullanılıyor. | İşler istasyon bazında bekler ve yürür. ERP varsayılan önceliği, MES ana sıra ayarı ve MES istasyon sıra ayarı ayrı tutulur. |
| MES olayları | v2 `PROGRESS` ve `TARGET_REACHED`, kümülatif gerçekleşme iletiliyor. | İlerleme, istasyon kapanışı ve üretim emri kapanışı ayrı olaylar. Sağlam ve hurda miktarları ayrı. |
| Stok | Bazı operasyonlarda gerçekleşme artarken stok hareketi yazılıyor. | İstasyon kapanışı başına tek stok işlemi. İlerleme yalnız sayaç ve log günceller. |
| Eksik kapanış | Pilot, tüm operasyonlar sağlam hedeflerine ulaştığında ana emri tamamlıyor. | `CLOSED_SHORT` ile 10 hedef, 9 sağlam, 1 hurda gibi sonuçlar kapanabilir. Kalan miktar için yöneticiye yeni ERP talebi uyarısı gösterilir. |

Mevcut ERP'nin outbox kaydından çıkan sentetik v3 komutu gerçek MES API işleyicisine verildi. `200 APPLIED` alındı ve aynı istek tekrarı aynı yanıtı verdi. MES v2 olayları yerel testin sahte HTTP alıcısında yakalandı. Bu iki mevcut örnek ayrı test emirlerinden gelir. v4 örnekleri tasarım girdisidir. [Mevcut pilot](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/docs/ERP_HTTP_PILOT.md) · [Mevcut ERP kapanışı](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/ERP/erp_production/pilot_route.py#L114-L153)

## 3. Hedef mesajlar

| Gönderen → alıcı | Uç ve mesaj | Gövdenin taşıdığı bilgi |
| --- | --- | --- |
| ERP → MES | `POST /api/mes/work-orders/release-route`, `RELEASE_ROUTE` | `contract_version: "4"`, `request_id`, `issued_at`, `work_order_no`, ürün ve renk, hedef/birim, `route_revision`, `bom_revision`, `priority`, `priority_revision`, sıralı `operations`. |
| ERP → MES | `POST /api/mes/work-orders/priority`, `UPDATE_PRIORITY` | `contract_version`, `request_id`, `issued_at`, `work_order_no`, yeni `priority` ve `priority_revision`. Bu uç v4 önerisidir. |
| MES → ERP | `POST /api/mes/events`, `PROGRESS` | Ortak olay kimlikleri ile kümülatif `good_qty` ve `scrap_qty`. |
| MES → ERP | Aynı uç, `OPERATION_CLOSED` | Ortak olay kimlikleri, kesin sağlam ve hurda adedi, kapanış sonucu, fiilî `inputs` ve `outputs`. Taşıma adımı için `transfer`. Eksik sonuçta gerekçe ve varsa hurda ayrıntıları. |
| MES → ERP | Aynı uç, `ORDER_CLOSED` | Ana emir kimliği, hedef, sağlam, hurda ve eksik adet, birim, kapanış sonucu ve beklenen istasyon kapanış olaylarının kimlikleri. |
| ERP → MES | `GET /api/mes/work-orders/{mes_job_id}/progress` | Mutabakat için iş emrinin gerçekleşmesi ve son durumu. Mevcut ERP'de yapılandırılan bu yolun hedef yanıtta sağlam, hurda, kapanış kimliği ve zamanını taşıması önerilir. |
| MES → ERP | `GET /api/mes/event-status/{source_event_id}` | V4 önerisi. Kalıcı kabul edilmiş bir olayın `posting_state` ve nihai işleme sonucunu sorgular. MES, bekleyen stok veya kapanış bilgisini bu uçtan yeniler. |

Her operasyon `operation_seq`, `mes_job_id`, `station_code`, `work_center_code`, `target_qty`, `unit`, `step_type` ve `output_item_code` taşır. `work_order_no` ana emirdir, `mes_job_id` istasyon işidir. Bunlar iş boyunca değişmez. ERP emri bırakırken reçete ve rota sürümlerini anlık görüntü olarak saklar. Sonraki katalog düzenlemesi açık emrin tüketim beklentisini değiştirmez.

Her MES olayının üst bilgisi `contract_version`, benzersiz `source_event_id`, `work_order_no`, `event_type` ve UTC `occurred_at_utc` alanlarını içerir. İstasyon olaylarında `mes_job_id`, `operation_seq`, `work_center_code` ve `unit` zorunludur. Üretim adetleri tamsayıdır. Rulo gibi kesirli miktarlar ondalık metin ve açık birimle taşınır. Her giriş/çıkış satırı `item_code`, `lot_id`, `quantity` ve `unit` alır. Üretilen ara ürünün girdisinde `source_mes_job_id` zorunludur.

## 4. Kuyruk ve iki aktarım modu

Operasyon sırası ürünün izleyeceği rotadır. Öncelik ise çalışmaya hazır bekleyen işler arasındaki seçimdir. Öneri, küçük ERP öncelik sayısının önce gelmesi ve eşitlikte kabul sırasının korunmasıdır. Geçerli bir istasyon sıra düzeni o istasyonda, ana MES sıra düzeni geri kalanında uygulanır. MES'te yerel ayar bulunmayan emirler ERP önceliğine göre sıralanır. ERP'nin yeni öncelik sürümü alt sırayı günceller, açık yerel düzeni silmez. Yönetici yerel düzeni kaldırarak ERP sırasına dönebilir. Eski revizyon ve eşzamanlı sıra çakışmaları kayda alınır.

Başlamış iş yerinde kalır. Farklı ana emirlere ait işler farklı istasyonlarda eşzamanlı çalışabilir. MES aynı fiziksel makinede eşzamanlı iki izin vermeden istasyonun aktif işini, önceki operasyonları, eldeki malzemeyi ve fiziksel teslimi kontrol eder. Geçerli iş emri olmadan Giyotin üretim izni almaz. Kuyruk değişikliği kutunun rota sırasını değiştirmez.

| Mod | Giyotin hedefi 6 şeritken Bantlama |
| --- | --- |
| `AS_AVAILABLE` · Hazır oldukça aktar | İki sağlam şerit teslim edilmiş ve bir boş kutu hazırsa ilk kutu başlayabilir. |
| `AFTER_BATCH_CLOSE` · Parti tamamlanınca aktar | Giyotin emri kapanır ve şeritler teslim edilir, ardından Bantlama başlayabilir. |

Önerilen kapsam, yöneticinin modu ana emir başlamadan seçmesi ve seçimin emirle kalıcı kaydedilmesidir. İki modda aynı ERP stok kuralı geçerlidir. Erken aktarımda MES fiziksel teslimi ve tüketilen lotu kaydeder. Aynı şerit tekrar harcanamaz. Bantlama kapanışı Giyotin kapanışından önce ERP'ye ulaşırsa ERP olayı kalıcı kabul eder, stok kaydını üretici işin kapanışı ve lot girişi doğrulanana kadar bekletir.

## 5. Stok ve eksik kapanış

**İlerleme** stok hareketi oluşturmaz. **İstasyon kapanışı**, doğrulanmış sayaç, fiilî sarf ve iyi çıktıya göre o istasyon işini kapatır. Örnek bir 6 şerit Giyotin emrinde reçete kadar rulo düşer ve 6 kesilmiş şerit eklenir. Bantlama, tüketilen şerit ve renksiz kutuları düşer, sağlam bantlı kutuları ekler. Konveyör `PASS_THROUGH` olduğundan üretim girişi yazmaz. Paketleme, kullanılabilir mamulü bir kez stoğa alır. Hurdanın tükettiği malzeme gerçek sarfta kalır. Hurda kullanılabilir mamul girişi oluşturmaz. Adedi, istasyonu ve gerekçesi ayrıca izlenir.

ERP, reçete anlık görüntüsüyle fiilî sarfı karşılaştırır. Açıklanamayan miktar, birim, lot veya stok farkı mutabakata düşer. Bekleyen kapanışların muhasebeleşmesi ve sıra denetimi ERP'de kalıcıdır. Fiziksel bitiş ve ERP stok kaydı durumları kullanıcıya ayrı gösterilir. ERP muhasebeleştirirken kendi hareket kimliğini iş, malzeme/lot ve hareket türüne bağlar. İşletim yeniden başlasa veya yanıt kaybolsa da ikinci stok fişi yazılmaz.

**Tam kapanış** `CLOSED_FULL`, **eksik kapanış** `CLOSED_SHORT`. Örnekte hedef 10, sağlam 9, hurda 1 ve açık miktar 1. Atölye MES, emre ait işler tamamlanıp açık iş ve bekleyen ürün kalmadığında kesinleşmiş sonucu ve istasyon kapanış kimliklerini yollar. Atölye ERP ilgili kapanışlar ve stok hareketleri uzlaşınca ana emri 9/10 ile kapatır. Atölye MES eksik 1 adet için yöneticiye yeni üretim talebi uyarısı verir. Talebi yönetici açar. Önceki emrin hedefi ve gerçekleşmesi geçmişte korunur.

## 6. Yanıt, tekrar ve güvenli geçiş

- ERP komutunda `200 APPLIED`, kabulün MES'de kalıcı olduğunu gösterir. MES başlatma ve vardiya izinlerini ayrıca uygular. Aynı `request_id` ve aynı gövde önceki sonucu döndürür. Farklı içerikle tekrar kullanılan kimlik `409 IDEMPOTENCY_CONFLICT` alır.
- MES olayında `200 PROCESSED` sonuç uygulanmış, `202 RECORDED` olay kalıcı alınmış ve stok etkisi bağımlılık veya inceleme bekliyor demektir. Durum `posting_state` ile görünür. Aynı olay tekrarı `200 DUPLICATE` ile güncel işleme durumunu döndürür. Eksik öncül nedeniyle beklemek için alıcıda kalıcı kayıt gerekir. Sözleşmeye uymayan veri açık hata alır. Üretici iş kapanmış olmasına rağmen beklenen lot bulunmuyorsa sonuç mutabakat gerektirir.
- Ağ hatası, zaman aşımı ve geçici sunucu hatasında gönderici aynı kimliği ve gövdeyi kullanır. Her gönderim denemesinde imza zamanı yenilenir. ERP veya MES yeniden açıldığında bekleyen olaylar kalıcı kayıttan devam eder. HTTP POST tekrarları için bu iş kuralları uygulama katmanında tanımlıdır. [HTTP tekrar semantiği](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2)
- Saha API trafiği HTTPS kullanır. Mevcut ERP komut yetkilendirmesi ve MES olay HMAC doğrulaması korunur. İmza mevcut yöntemle ham gövde, metot, yol ve zaman üzerinden oluşturulur. Önerilen durum sorgusunda da MES olay imzalama yetkisi kullanılır. GET için imza, GET metodu ve boş gövdenin SHA-256 özetiyle üretilir. JSON örnekleri erişim bilgisi içermez. Cihaz MQTT trafiğiyle ERP HTTP sözleşmesi ayrı bağlantılardır.
- Pilot emir, bırakıldığı sözleşme sürümünde tamamlanır. Önceden ilerleme sırasında stok işlemiş emirleri doğrudan kapanış-temelli v4 kuralıyla yeniden yürütmek yerine sürüm bazında tamamlayın veya stok mutabakatıyla aktarın. İlk v4 kabulü yalıtılmış test verisiyle yapılır. Gerçek stokla geçişten önce yedek ve önceki ERP şema geçişi sınanır.

## 7. Uygulama sırası ve bağımsız testler

| Aşama | Zeynep · Atölye MES | Zehra · Atölye ERP | Ortak çıkış |
| --- | --- | --- | --- |
| **1. Başlangıç** | Mevcut v3 emir örneğiyle emir eşlemesi ve kiosk görünümü. Mevcut saha MQTT ve parametre envanteri. | Gerçek ERP test emri, ürün ağacı, stok başlangıcı ve beklenen hareketleri çıkarma. | Koda dayanılarak hazırlanan v3/v2 örnekleri ve ortak ERP test verisi. |
| **2. Bağımsız geliştirme** | v4 rota, istasyon kuyruğu, iki aktarım modu ve olay çıkışı. Konveyör kiosku, parametre alanı ve giyotin izin zinciri. | v4 emir ve öncelik çıkışı, kapanışta stok, bekleyen bağımlılık, normal ve eksik kapanış. | MES örnek ERP mesajlarını alır. ERP örnek MES olaylarını işler. |
| **3. Yerel entegrasyon** | Aynı iş ve lot kimlikleriyle gerçek ERP'ye olay yollar. | Aynı sözleşme sürümüyle MES'e emir verir ve mutabakatı gösterir. | Normal ve eksik kapanış, olayın tekrar gönderilmesi, geç ulaşan önceki operasyon ve yeniden başlatma geçer. |
| **4. Fiziksel ve eğitim kabulü** | Kendi dalından gerçek tablette iş, giyotin izni, konveyör kumandası ve parametre teyidi. AnyLogic koşusunu Babylon'da ve gerçek veriye dönüşü gösterir. | Gerçek deneme emrinde kapanışları ve reçeteye göre hareketleri öğretilebilir şekilde gösterir. | Öğrenci çalıştırma adımları, saha erişim profili, örnek veri ve beklenen sonuçla gösterimi tekrar edebilir. |

Test senaryoları ayrı başlangıç verisiyle çalışır. Zehra ve Zeynep, mevcut JSON'daki test örneklerini aynı commit üzerinden kullanır. Saha kabulünde yayımlanmış bir sürüm ve bir örnek emir referans alınır.

| Kabul testi | Beklenen sonuç |
| --- | --- |
| Normal kapanış | 3 kutu hedefinde 6 şerit kesilir. İlerleme stok yazmaz. Dört kapanış sırayla kaydedilir ve mamul stoğu 3 artar. |
| Eksik kapanış | 10 hedef, 9 sağlam, 1 hurda. Mamul stoğu 9 artar, 1 eksik görünür, yeni talep uyarısı çıkar. |
| İki aktarım modu | Aynı örnek emirde hazır oldukça aktarımda iki şeritle Bantlama başlar. Parti modunda kapanış beklenir. |
| İki ana emir ve yerel sıra | Farklı emirler farklı hazır istasyonlarda çalışabilir. İstasyon önceliği yalnız o istasyona etki eder. |
| Olaylar ters sırayla gelir | Bantlama kapanışı önce gelirse kalıcı bekler. Giyotin kapanınca bekleyen stok hareketi bir kez uygulanır. |
| Aynı olay, aynı kimlik | Kayıt tekrarı yeni stok hareketi veya eksik adet üretmez. Farklı içerikle aynı kimlik reddedilir. |
| Gerçek hat ve sayısal görünüm | Renk sensörü, robot ve paketleme aynı kutuya bağlanır. AnyLogic ve Babylon aynı koşuyu gösterir. Fiziksel görünüm gerçek kaynağa döner. |

## 8. Onaylanacak tasarım kararları ve devir sırası

Ortak sürüm numarası `4`, daha küçük önceliğin önce gelmesi, yönetici aktarım modunun emir başında kilitlenmesi, gerekçeli yerel sıranın ERP güncellemesinde korunması ve bekleyen kapanış yanıt biçimi bu taslağın teknik önerileridir. Zehra ile Zeynep, örnek ERP reçetesi ve stok verisini verdiğinde bunları birlikte teyit eder. Saha broker'ı, cihaz teyidi biçimi ve izin politikası ayrı saha referansından doğrulanır.

Önerilen GitHub aktarımı, proje dalına sözleşme ve sentetik örnekler için bir dokümantasyon PR'ı, ardından Zeynep ve Zehra için ayrı kabul görevleridir. Zeynep'in ilk çalışma oturumunda doğru dal, mevcut ve hedef sürüm ayrımı, fiziksel yetkiler ve ortak örnek veri kaynağı kontrol edilir. Uygulama ve saha yetkileri ekip tarafından belirlenir.
