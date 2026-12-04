# Atölye ERP ve Atölye MES — Zeynep için devir taslağı

3 Aralık 2026. Ürün adları **Atölye ERP** ve **Atölye MES**. Belgelerde ve uygulama ekranlarında bu adları kullanın. Hedef dal `at-zeze/pre-sql-two-station`, incelenen commit `fc03f2f`. Fiziksel sistem için kaynak referansı `main` üzerindeki `19d1e2b` ve atölyenin teyit ettiği çalışan saha kurulumu.

Uygulama ekipleri ortak başvuru olarak [Atölye ERP–MES sözleşmesi ve geçiş planını](ATOLYE_ERP_MES_SOZLESMESI.md) ve [test mesajları ile beklenen sonuçları](ATOLYE_ERP_MES_MESAJ_ORNEKLERI.json) kullanır.

## 1. Amaç ve teslim sorumluluğu

Zeynep bitirme projesi kapsamında kendi dalından başlatılan Atölye MES'i, gerçek istasyon kioskları, parametre ekranı ve fiziksel konveyör kumandasıyla uçtan uca çalıştırır. `main` saha davranışının referansı ve geri dönüş seçeneğidir. Proje kabulü güncel atölye dalında yapılır.

Atölyenin aktardığı saha durumuna göre Zehra'nın fiziksel taraftaki hazırlığı tamamlanabilecek seviyededir. Sistem bağlantıya hazırdır. Öncelikli açık, Atölye MES'in mevcut fiziksel sistemle uyumlu geliştirilmesidir. Zeynep ekranların ve MES entegrasyonunun tasarımını üstlenir. Zehra Atölye ERP tarafını ve ortak sözleşmeyi Zeynep ile doğrular. Atölye danışmanlık ve saha kabulü sağlar.

Düzenek sonraki öğrencilere devredilebilen küçük bir üretim laboratuvarıdır. Öğrenciler aynı üretim emri üzerinden ERP'nin plan ve stok, MES'in icra ve cihaz izni, logların izlenebilirlik, benzetim ve dijital ikizin analiz ve gözlem rollerini öğrenir. Fiziksel kabul, mevcut sahada çalışan gerçek bir üretim akışı üzerinden yapılır.

## 2. Fiziksel akış

| Aşama | Girdi | Yapılan iş ve çıktı |
| --- | --- | --- |
| Malzeme deposu | Rulo bant, renksiz kutu | Ruloyu Giyotin'e, renksiz kutuyu Bantlama'ya verir. Teslim iş emri ve lotla ilişkilendirilir. |
| Giyotin | Rulo bant | Doğrulanan kesilmiş şeritleri üretir ve Bantlama'ya verir. Rulo tüketim oranını Atölye ERP reçetesi belirler. |
| Bantlama | İki uygun şerit ve bir renksiz kutu | Bir bantlanmış kutu üretir. Kutu kimliği konveyöre teslimde korunur. |
| Konveyör ve robot | Bantlanmış kutu | Renk sensörünün okuması kutuya bağlanır. İlk fiziksel kabulde sensörün doğru ölçtüğü varsayılır ve kamera kapsam dışındadır. Robotun taşıma sonucu aynı kutuya işlenir. |
| Paketleme ve depo | Doğrulanmış ve taşınmış kutu | Paketleme iş emri kapanır, paketlenmiş ürün depoya gider. Depo teslimi izlenebilir bir olaydır. |

## 3. Atölye ERP, Atölye MES ve iş sırası

Atölye ERP üretim siparişinin, ürün ağacının, rotanın ve stok defterinin sahibidir. Ana üretim emrini ve Giyotin, Bantlama, Konveyör ile Paketleme iş emirlerini Atölye MES'e gönderir. Her istasyon emrinin ayrı kimliği, hedefi ve birimi vardır. Atölye MES ilgili işi ilgili kioska düşürür ve sahadaki gerçekleşmeleri Atölye ERP'ye geri bildirir.

ERP rota sırası, bir kutunun hangi işlemlerden geçeceğini belirler. ERP önceliği, hazır işler arasındaki varsayılan kuyruk sırasını belirler. MES yönetim ekranındaki **ana emir sırası** bütün kioskların varsayılan sırasını etkiler. **İstasyon sırası** yalnız seçilen kioskun bekleyen işlerini etkiler. Girdi ve önceki operasyon koşulları sağlandığında farklı ana emirler farklı istasyonlarda aynı anda çalışabilir. Başlamış işler ve kutunun işlem bağımlılıkları korunur. Sıra değişikliğinde önceki ve yeni sıra, operatör, gerekçe ve zaman kaydedilir.

Mevcut `RELEASE_ROUTE` v3 sözleşmesi ve imzalı MES olayları başlangıç noktasıdır. Dört istasyonlu rota ve ana emir kuyruğu kodda var. ERP önceliğinin iletilmesi, istasyona özel sıra ve farklı istasyonlarda eşzamanlı aktif emirler geliştirme ve kabul kapsamındadır. Mevcut tek `activeOrderId` modeli eşzamanlı istasyon çalışmasını karşılamıyor. [Mevcut ERP–MES sözleşmesi](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/docs/ERP_HTTP_PILOT.md)

### Yönetici tarafından seçilen ara ürün aktarımı

| Mod | Giyotin hedefi 6 şeritken Bantlama ne zaman başlayabilir? |
| --- | --- |
| **Hazır oldukça aktar** | İki sağlam ve uygun şerit fiziksel olarak teslim edildiğinde, bir renksiz kutu da hazırsa ilk kutu başlayabilir. Giyotin emri üretime devam edebilir. |
| **Parti tamamlanınca aktar** | Altı şeritlik Giyotin emri kapanıp malzeme teslim edilene kadar Bantlama bekler. |

Önerilen kapsam, yöneticinin modu üretim emri başlamadan seçmesi ve seçimle birlikte emir kaydına yazmasıdır. Aynı koşullardaki iki denemede ilk Bantlama başlangıcı, toplam bekleme ve bitiş süresi karşılaştırılır. Her iki modda da Atölye ERP stok hareketi istasyon kapanışında oluşur. Hazır oldukça aktarımda, Atölye MES teslim edilmiş ara ürünü emir ve lot bazında izler ve aynı şeridin iki kez kullanılmasını engeller. ERP'ye kapanışlar, girdiyi üreten emrin kapanışından sonra stok etkisi oluşturacak şekilde uzlaştırılır.

## 4. İş emri kapanışı ve stok

Her istasyonun doğrulanmış hedefi tamamlanınca Atölye MES ilgili istasyon iş emrinin tamamlandığını otomatik bildirir. Atölye ERP aynı emri kapatır ve reçeteye göre o kapanışın girdi ve çıktı hareketlerini bir kez işler. Örnek bir Giyotin emri altı şerit hedefler. Altıncı sağlam kesim doğrulandığında Giyotin emri otomatik kapanır. Atölye ERP reçete kadar rulo bant düşer ve **6 kesilmiş bant** ekler. Bantlama kapanışında tüketilen şeritler ve renksiz kutular düşer, üretilen bantlı kutular eklenir. Konveyör kapanışında taşıma ve varsa yer değişikliği kaydedilir. Aynı kutu için ikinci bir üretim girişi oluşmaz. Paketleme kapanışında paketlenmiş mamul stoğa girer. Sonraki depo teslimi, varsa konum ve teslim kaydını günceller.

İlerleme olayları sahadaki sayaçları günceller. Stok hareketinin tek tetikleyicisi doğrulanmış istasyon kapanışıdır. Kapanışın bağlantı kesintisi nedeniyle yeniden gönderilmesi aynı emri ve stok hareketini tekrarlamaz. Mevcut ERP kodu artan miktar farkında stok hareketi oluşturabiliyor. Bu davranış yeni kapanış kuralıyla karşılaştırılarak düzeltilmeli ve geçmişte işlenmiş miktar ikinci kez stoğa yazılmamalı. [Mevcut ERP olay işleyicisi](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/ERP/erp_production/mes_events.py#L218-L316)

Yeni akış Atölye ERP ile Atölye MES arasında HTTP ve JSON üzerinden yürür. FERP şablon ve dosyaları yeni emir veya kapanışın bağımlılığı olmaktan çıkarılır. MES raporları ve deneme kayıtları şimdilik Excel'e yazılır. Gelecekte SQLite'a geçerken iş emri, kutu, transfer ve olay kimlikleri korunur.

**Hurda ve eksik kapanış.** Örneğin üretim emrinin hedefi 10 kutu, sonucu 9 sağlam ve 1 hurda ise Atölye MES kapanışta Atölye ERP'ye bu üç değeri ve hurda kaydını iletir. Atölye ERP emri 9/10 gerçekleşmeyle eksik tamamlanmış olarak kapatır. Yalnız 9 sağlam mamul kullanılabilir stoğa girer. Gerçek tüketim ile hurdanın istasyonu ve gerekçesi kayıtta kalır. Atölye MES, eksik 1 adet için yöneticiye Atölye ERP'de yeni üretim talebi açılması gerektiğini gösterir. Yeni talebi yönetici açar. Aynı kapanış tekrar gelirse stok ve eksik miktar iki kez işlenmez. Mevcut pilot tüm operasyonların sağlam hedefe ulaşmasını beklediği için eksik kapanışın sözleşmeye ve ERP'ye eklenmesi gerekir. [Mevcut ERP kapanış kuralı](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/ERP/erp_production/pilot_route.py#L114-L122)

## 5. Fiziksel kumanda, ekranlar ve parametreler

- **Giyotin.** İş emri seçilmeden fiziksel butonların üretim çevrimi başlatmaması istenen davranıştır. Geçerli istasyon emri, vardiya, operatörün Başlat işlemi ve cihazdan izin teyidi ayrı gözlenir. Üretim çevrimini mevcut yerel fiziksel kumanda başlatır. Geçerli emir seçildikten sonra izin gelmiyorsa zincirin hangi aşamasında eksik kaldığı tablet, MES, ESP32 ve Nano kayıtlarıyla gösterilir. [Giyotin entegrasyonu](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/mes_web/README.md#L404-L410)
- **Konveyör.** Zeynep'in dalındaki Konveyör kiosku normal Başlat/Durdur'u ve önceki ana ekrandaki konveyör, renk algılama ve robot işlevlerini kapsar. Önce mevcut fiziksel MQTT ve mesaj sözleşmesine uyum sağlanır. İncelenen dalda yeni kontrolün broker ve komut teyidi koşulları mevcut saha kurulumuyla karşılaştırılmalı. Yeni broker veya firmware değişikliği ancak gerçek bir uyumsuzluk kanıtı ve atölye kararıyla gündeme gelir. İlk saha kabulünde kutu eşlemesi ve renk doğrulaması mevcut renk sensörüyle yapılır. Kamera bağlantısı bu kabul için gereklilik oluşturmaz. [Saha MQTT kılavuzu](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/docs/conveyor-mqtt-site.md)
- **Parametre ekranı.** Konveyör hızı, sensörden robot koluna geçişle ilgili doğrulanmış gecikme parametreleri, Mega/robot ayarları ve giyotin başlangıç/çevrim açıları ile hareket hızı için tek bir erişim noktası bulunur. Zeynep önce her parametrenin cihazını, anlamını, birimini, geçerli aralığını, değerin cihazdan okunup okunamadığını, yazma teyidini ve yeniden başlatmada kalıcılığını envanterler. Konveyör için `main` dalındaki `CPP/` ve eski `mes_web/`, giyotin için atölye dalındaki Nano, ESP32 ve `giyotin_runtime.py` kaynakları incelenir. Kaynakta ispatlanamayan ayar veya sınır ayrı doğrulanır. [Mega kaynağı](https://github.com/ertunga2004/MES/blob/19d1e2b/CPP/mega.cpp) · [Giyotin çalışma zamanı](https://github.com/ertunga2004/MES/blob/fc03f2f/mes_web/giyotin_runtime.py)
- **Ekran tasarımı ve saha yetkisi.** Bilgi hiyerarşisi, sayfa düzeni ve sadeleştirme Zeynep'in tasarım alanıdır. Atölye, operatörün günlük işini kolay bulmasını ve ayarların anlaşılır olmasını değerlendirir. Parametre değişikliği, cihazdan okunan değer, teyit sonucu ve eski/yeni değerle kayda alınır. Hassas ayar yetkisi sunucuda denetlenir. Fiziksel acil durdurma ayrı doğrulanır ve hareketle ilgili kabul denemesi saha görevlisi gözetiminde yürür. [İş ekipmanı güvenliği rehberi](https://www.hse.gov.uk/work-equipment-machinery/puwer-overview.htm)

## 6. AnyLogic, Babylon ve loglar

Önce gerçek sistemde aynı üretim emrinin sahadaki akışı çalıştırılır. Babylon'un fiziksel görünümü gerçek MES olaylarını ve son veri zamanını gösterir. AnyLogic bir senaryo koşar, Babylon o koşuyu benzetim kaynağı olarak gösterir. Ekranda kaynak ve koşu kimliği görünür. T07, benzetim ve Babylon bağlantısı için örnek koşudur. Fiziksel üretim ve stok kayıtları sahadan gelen olaylarla güncellenir. [AnyLogic modeli](https://github.com/ertunga2004/MES/blob/fc03f2f02aae5fcfad50e86b37228e06eaa61713/simulation/anylogic/README.md)

Üretim emri, istasyon emri, kutu/lot, olay kimliği, kaynak ve hedef, miktar/birim, operatör, zaman ve sonuç aynı iz üzerinde ilişkilendirilir. Bekleme, taşıma, arıza, hurda, parametre değişikliği ve ERP'ye yeniden gönderim kayıtları incelenebilir. Sonraki öğrenciye çalıştırma talimatı, cihaz ve firmware envanteri, örnek emir, beklenen sonuç ve örnek benzetim koşusu bırakılır.

## 7. Kabul senaryoları

| Senaryo | Görülecek kanıt |
| --- | --- |
| Gerçek üretim | Zehra'nın hazırladığı örnek emir Atölye ERP'den gelir. Giyotin kendi emrini otomatik kapatır, ERP fiilî miktarı reçeteye göre işler. Bantlama, renk sensörü, robot ve paketleme aynı emir üzerinden izlenir. Paketleme kapanışında mamul girişi bir kez kaydedilir. |
| İki aktarım modu | Aynı örnek Giyotin ve Bantlama akışı her modda gösterilir. Hazır oldukça aktarımda ilk iki teslim edilmiş şerit Bantlama'yı açar. Parti modunda Giyotin kapanana kadar bekleme görülür. |
| Hurda ve eksik kapanış | Bir emirde 10 hedef, 9 sağlam ve 1 hurda ayrı görünür. Atölye ERP 9/10 ile kapatır ve 9 sağlam mamulü stoğa alır. Atölye MES yöneticiye kalan 1 adet için yeni üretim talebi uyarısını gösterir. |
| İki ana emir | Emirler hazır olduklarında farklı istasyonlarda eşzamanlı çalışabilir. Ana sıra, kiosk varsayılanlarını değiştirir. İstasyon sırası yalnız seçilen kuyruğu etkiler. Bir öncelik değişikliği malzeme ve operasyon bağımlılıklarını atlamaz. |
| Kiosk ve parametreler | Geçerli iş emri giyotin iznini tetikler. Konveyör Zeynep'in dalındaki kiosktan çalışır. Onaylı bir ayar için ilk değer, ayar değişikliği, cihaz teyidi ve geri dönüş kaydı gösterilir. Günlük operatör akışı sade olarak tamamlanır. |
| Kesinti ve tekrar | Bağlantı kesildiğinde kapanış olayı korunur. Tekrar geldiğinde iş emri ve stok hareketi bir kez işlenir. |
| Veri kaynakları | AnyLogic ve Babylon aynı örnek koşuyu gösterir. Fiziksel görünüme dönülünce gerçek olaylar ve veri güncelliği görülür. |

## 8. Kalan bilgi ve doğrulamalar

1. **Parametre ve donanım referansı.** Yüklü firmware kimlikleri, broker profili, renk sensörü olay biçimi ve cihazın gerçekten geri okuyabildiği parametreler birlikte doğrulanmalı. Önce kaynak envanteri, sonra Zeynep'in ekran tasarımı.
2. **Öncelik güncellemesi ve kapanış teyidi.** ERP'den yeni öncelik gelirse MES'teki gerekçeli yerel sıranın nasıl ele alınacağı ortak sözleşmede yazılmalı. Eksik kapanışta henüz sonuçlanmamış istasyon işlerinin ne zaman kapanacağı ve hurda nedeninin hangi aşamada onaylanacağı örnek senaryoda gösterilmeli.
### Zehra'ya iletilecek örnek emir talebi

Atölye ERP test ortamında Zeynep'le birlikte kullanabileceğimiz bir üretim emri ve ona bağlı istasyon iş emirlerini hazırlar mısın? Ürün ve reçete kodlarını, açılış stoklarını, rota ve istasyon kodlarını ve her kapanışta beklenen stok hareketlerini paylaş. Aynı referansta normal kapanışı ve 10 hedef, 9 sağlam, 1 hurda ile eksik kapanışı gösterebilelim. Rulo tüketim oranı ve örnek veri seti Atölye ERP tarafından verilsin.

Yerel `main` üzerinde 200 test, atölye dalında 34 çekirdek MES testi geçti. Sahte Mega ile MQTT komut teyidi ve eski mesaj biçiminde salt okunur telemetri yerelde doğrulandı. Zeynep'in dalından gerçek fiziksel kumanda ve ortak Atölye ERP stok kapanışı devreye alma kabulünde gösterilecek. AnyLogic ve Babylon köprü testleri geçti. Bu bilgisayarda AnyLogic dışa aktarımı tamamlanmadığı için gerçek motor koşusu ayrıca gösterilecek.
