# ERP–MES Entegrasyon Kararı ve Pilot Planı

**Amaç:** ERP ile MES’i ortak Wi-Fi/LAN üzerinde çalıştırmak; üretim sırasında internet veya ücretli bulut servisine ihtiyaç duymamak.  
**MES inceleme kaynağı:** [`at-zeze/pre-sql-two-station`](https://github.com/ertunga2004/MES/tree/at-zeze/pre-sql-two-station), 29 Kasım 2026 tarihinde incelenen `9ba3aa1` commit'i.  
**Durum:** Tek bilgisayarlı pilot, ERP v3 rota gönderimini ve MES’in imzalı olay teslimini kullanır. İzole yazılım doğrulamasında 30 adet P3 emri `APPLIED` ile onaylandı ve dört operasyonuyla MES kuyruğunda göründü.

## 1. Karar özeti

- ERP ve MES aynı bilgisayarda ayrı işlemler ve portlarla çalışır. Operatör tabletleri aynı Wi-Fi üzerinden MES ekranlarına bağlanır.
- İş emri ve üretim olayları bilgisayar içinde loopback HTTP üzerinden JSON olarak iletilir. İleride uygulamalar ayrı bilgisayarlara taşınırsa iki yön için HTTPS kullanılır.
- **FastAPI**, HTTP API sunmak için kullanılan Python framework'üdür. HTTP API ile FastAPI birbirinin alternatifi değildir; FastAPI ile HTTP endpoint'leri oluşturulur.
- MQTT yerel cihazlar, ESP32/firmware telemetrisi ve cihaz komutları içindir. ERP ile MES arasındaki iş emri ve stok/üretim kayıtlarının ana entegrasyon yolu MQTT topic'i değildir.
- ERP ve MES kendi veritabanı/runtime dosyalarının sahibidir. SQLite, workbook veya çalışma dosyaları ortak ağ klasöründe paylaşılmaz.
- Mosquitto gibi ücretsiz yerel MQTT broker'ı kullanılır. Ücretli SaaS broker/veritabanı gerekmez. İnternet kesilse de LAN, uygulamalar ve MQTT çalışmayı sürdürmelidir.

## 2. Bilgisayar ve ağ yerleşimi

| Yön | Tam istek adresi | Gönderen uygulamanın ayarı |
| --- | --- | --- |
| ERP → MES iş emri | `POST http://127.0.0.1:18780/api/mes/work-orders/release-route` | ERP’de `ERP_MES_HTTP_BASE_URL=http://127.0.0.1:18780` |
| MES → ERP üretim olayı | `POST http://127.0.0.1:8000/api/mes/events` | MES’te `MES_WEB_ERP_EVENTS_URL=http://127.0.0.1:8000/api/mes/events` |

Pilot, MES ana panelinin `18780` portunu kullanan tablet profiliyle çalışır. Operatör tabletlerinde `127.0.0.1` yerine ortak bilgisayarın yerel IP adresi kullanılır. İstasyon portları Bantlama `18781`, Paketleme `18782`, Giyotin `18783`, Konveyör `18785`, teknisyen `18786`, kalite `18787` ve malzeme `18788` olarak belgelenmiştir. Tablet erişimi gerekiyorsa ilgili MES ekranlarını yerel ağda dinletin ve güvenlik duvarında yalnız gerekli tablet erişimine izin verin.

Komut anahtarı, olay imza sırrı ve pilot katalog ayarları için [tek bilgisayarlı HTTP kurulumunu](ERP_HTTP_PILOT.md#yapılandırma) kullanın.

## 3. ERP → MES: tüm rotayı önceden yükleme

### Mevcut durum

ERP, v1/v2 operasyon komutlarının yanı sıra pilot için v3 `RELEASE_ROUTE` gönderimini destekler. İncelenen MES dalındaki `POST /api/modules/{module_id}/work-orders/import` genel iş emri içe aktarma ucudur. Pilot, rotanın kalıcı kaydını `APPLIED` ile onaylayan v3 komut ucunu kullanır.

### Tam rota pilotu

MES tablet akışının iş başlamadan önce istasyon sipariş kimliklerini hazır beklemesi nedeniyle, pilot emrinde operasyonları sırayla serbest bırakmak yerine ana emir ve bütün rota istasyonlarını **tek bir `RELEASE_ROUTE` v3 komutuyla** MES'e önceden yükleyelim. Aynı pilot emrinde v2 sıra ile `RELEASE` ve v3 `RELEASE_ROUTE` birlikte kullanılmamalıdır.

Önerilen eşlemeler:

- ERP `work_order_no` → MES `order_id` (ana emir)
- ERP operasyon `mes_job_id` → MES `station_order_id` (istasyon emri)
- ERP `work_center_code` → MES `station_code`
- ERP ürün kodu/renk, hedef miktar ve birim → MES ana emir/istasyon emirleri

Komut ana emir numarası, final ürün kodu, hedef kutu miktarı, birim, doğrulanmış renk ve sıralı rota adımlarını taşır. Her adımda sıra numarası, değişmeyen `mes_job_id`, istasyon kodu, hedef, birim ve `step_type` bulunur. Pilot başlatıldıktan sonra emir/rota kimlikleri ve hedefleri sabit tutulur.

MES adaptörü rotayı kendi `station_orders` modeline çevirir. Aynı `request_id` ve aynı gövde tekrar gelirse ilk sonucu döndürür; aynı kimlikle farklı gövde `409 IDEMPOTENCY_CONFLICT` verir. Pilot yanıtı kalıcı yazma doğrulandıktan sonra senkron `APPLIED` veya kesin hata halinde `REJECTED` olmalıdır. `ACCEPTED`, yalnız kuyruğa alındığını ifade eder ve başarı sayılmaz. Senkron sonuç verilemiyorsa aynı request ID ile durum sorgusu veya callback kararlaştırılmalıdır.

`APPLIED`, rotanın MES'te saklandığı ve operatör ekranına hazır olduğu anlamındadır; fiziksel makineye çevrim izni vermez. Makine izni ve cihaz akışı MES'te kalır. Pilot kapsamına `PAUSE`, `RESUME`, hedef güncelleme ve `CLOSE` komutları alınmaz.

## 4. İstasyon hedefleri ve stok anlamı

Bir iyi kutu için pilot hedef önerisi:

| İstasyon | Önerilen istasyon hedefi | Not |
| --- | ---: | --- |
| Giyotin | 2 kesim | Bir kutuya girecek iki kesilmiş şerit |
| Bantlama | 1 kutu | Bir boş kutu ve iki kesilmiş şerit tüketimi/WIP eşlemesi doğrulanmalı |
| Konveyör | 1 kutu | Yalnız taşıma/izleme ise `PASS_THROUGH` |
| Paketleme | 1 kutu | ERP mamul girişi ve ana emrin tamamlanması için son istasyon |

Bu hedefler mevcut saha stok kodları ve MES sayaç birimleriyle doğrulanacak öneridir. Bantlama girdi/çıktı stok kartları ve BOM'u netleşmeden otomatik WIP stok hareketi açılmamalıdır. Sayım adedi, kesim adedi ve kutu adedi karıştırılmamalıdır.

## 5. MES → ERP: üretim olayları ve çevrimdışı dayanıklılık

ERP'nin mevcut olay sözleşmesi imzalı `POST /api/mes/events` ve batch endpoint'i üzerinden operasyon başına kümülatif `completed_qty_total` alır. MES `event_uid` değeri ERP tarafında `source_event_id` tekilleştirme anahtarı olmalıdır. Olaylarda en az `mes_job_id`, `work_order_no`, `operation_seq`, `work_center_code`, event türü, kümülatif toplam, birim ve UTC olay zamanı bulunmalıdır.

MES yerel kalıcı outbound kuyrukta olayları saklamalıdır. ERP erişilemiyorsa aynı event kimliği ve gövde ile yeniden göndermeli; gönderim denemesinde HMAC timestamp/imzasını güncel üretmelidir. ERP aynı `source_event_id` değerini ikinci kez stok hareketine çevirmemelidir. MES'in mevcut paketleme dışa aktarım JSON'u eşleme/geri kazanım referansı olabilir; nihai teslim/alındı protokolü ayrıca uygulanmalıdır.

ERP resmi stok ve WIP hareketlerinin sahibidir. MES fiziksel gerçekleşmeyi ve istasyon olaylarını kaydeder; ERP stok bakiyesini doğrudan değiştirmez. Ana ERP emri, Paketleme `TARGET_REACHED` bildirimi geldikten ve sayaç/stok mutabakatı tamamlandıktan sonra `COMPLETED` olur. ERP'de `CLOSED` ayrı kullanıcı eylemi ve mutabakat gerektirir.

## 6. İnternet ve ücretler

Üretim çalışma zamanı ortak Wi-Fi/LAN içinde kalır. Yerel ERP/MES web arayüzleri, ERP–MES HTTP(S) trafiği ve yerel Mosquitto internet olmadan çalışacak şekilde yapılandırılır. Ücretsiz Python bileşenleri, SQLite ve yerel ağ kullanılır. Kurulum/paket indirme, uzaktan güncelleme veya dış yedekleme internet isteyebilir; bunlar normal üretim akışının bağımlılığı yapılmamalıdır.

## 7. Uygulama sırası

1. Pilot ürün/renk, stok kodları, birimler, WIP ve BOM'u sahadaki akışla doğrulamak.
2. ERP ve MES ekiplerinin `RELEASE_ROUTE` v3 endpoint/şemasını, idempotency ve `APPLIED/REJECTED` yanıtını ortak onaylaması.
3. ERP tarafında v3 outbox/adapter ve MES tarafında tam rota import adaptörünü uygulamak; mevcut sürüm doğrulamasını güncellemek.
4. MES kalıcı outbound event kuyruğu ile ERP HMAC event teslimini ve tekrar denemeyi uygulamak.
5. Tek bilgisayarda `8000` ve `18780` portlarıyla bir kutuluk pilotu ve MES olay tesliminin kesinti sonrası toparlanmasını doğrulamak.
6. Operatör/tablet bağlantısı, yedekleme ve geri yükleme adımlarını yazılı hale getirmek.

## 8. Pilot kabul koşulları

- Tek `RELEASE_ROUTE` ile Giyotin, Bantlama, Konveyör ve Paketleme kimlikleri iş başlamadan MES'te hazır görünür.
- Aynı route isteği tekrarlandığında ikinci emir/istasyon kaydı veya yan etki oluşmaz; aynı request ID ile farklı gövde reddedilir.
- Bir kutu tüm rotadan geçer; istasyon hedefleri ve birimleri mutabıktır.
- Aynı MES olayı tekrar gönderildiğinde ERP ikinci kez stok hareketi oluşturmaz.
- İnternet kesilince LAN üretimi sürer. ERP/MES uygulama erişimi geçici kesilirse MES olay kuyruğunda veri korunur ve erişim gelince teslim edilir.
- Wi-Fi tamamen koparken MES'e ulaşmamış fiziksel üretim otomatik olarak ERP'de var sayılmaz; bağlantı geri gelince operatör/sorumlu sayaç mutabakatı yapar.
- ERP ve MES aynı bilgisayarda loopback üzerinden haberleşir. Tablet kullanılıyorsa istasyon ekranları ortak bilgisayarın yerel IP adresinden açılır.
- Paketleme hedef olayı ve mutabakat ERP ana emrini tamamlar; stok/WIP hareketleri izlenebilir ve tekrarsızdır.

## 9. Kaynaklar

- [MES branch](https://github.com/ertunga2004/MES/tree/at-zeze/pre-sql-two-station)
- [MES FERP JSON sözleşmesi](https://github.com/ertunga2004/MES/blob/at-zeze/pre-sql-two-station/docs/FERP_JSON_CONTRACT.md)
- [ERP sözleşmesi](erp-mes-contract.md)
- [ERP uygulama planı](erp-mes-uygulama-plani.md)
