# İstasyona Bağlı Operasyon Kataloğu

## Amaç

İstasyonlar birden fazla operasyon tanımlayabilsin. Rota ve BOM akışları serbest iş tanımı kullanmasın; katalogdaki operasyonu seçsin. Rota adımında istasyon, seçilen operasyondan türesin.

## Kapsam

- Her operasyon tek bir istasyona bağlı, sistem genelinde benzersiz bir ada sahip olur.
- İstasyon ekranında operasyon eklenir ve yönetilir.
- Rota formu yalnız operasyon seçtirir; aynı operasyon aynı rota içinde ikinci kez kullanılamaz.
- API rota oluşturma/güncelleme girişleri de katalog operasyon kimliği kullanır; serbest `operation_name` kabul edilmez.
- Tek istasyonlu iş emri API'si de `station_id` yerine `operation_id` alır; istasyon seçilen operasyondan türetilir.
- BOM operasyon seçimleri gerçek operasyon adını gösterir ve mevcut rota adımı sırasına (`operation_seq`) bağlı kalır.
- Eski rota adları katalog kayıtlarına geçirilir. Var olan iş emri operasyonları kendi ad/istasyon anlık görüntülerini korur.

## Yaklaşımlar

1. **Ayrı ilişkisel operasyon kataloğu (seçilen):** `StationOperation` tablosu tek istasyon sahipliğini ve benzersiz adları güvenceye alır. Rota adımı operasyon kimliğini saklar; istasyon katalog ilişkisinden türetilir. Rota, BOM ve API için tutarlı kimlik sağlar.
2. **İstasyon kaydında operasyon metin listesi:** İlk değişiklik daha küçük olur; ancak her operasyonu rota adımlarına güvenilir biçimde bağlamak ve başka kayıtlardan kullanmak zorlaşır.
3. **Rota üzerindeki serbest metni doğrulamak:** Mevcut yapıyı korur; operasyon kaydı/kimliği oluşturmadığı için istenen katalog davranışını sağlamaz.

## Kayıtlar ve uyumluluk

- `StationOperation`: istasyon FK'si, operasyon adı ve etkinlik durumu içerir. Operasyon adı global olarak benzersizdir.
- `RouteTemplateStep`, operasyon FK'si kullanır. İstasyon ve operasyon adı rota/API okumalarında bu FK'den türetilir.
- İş emri operasyonlarındaki `station_id` ve `operation_name` geçmiş üretim anlık görüntüsü olarak kalır; katalog adı değişikliği/eski operasyonu devre dışı bırakma geçmişi değiştirmez.
- İstasyondaki eski varsayılan operasyon metni kaldırılır; geçişte varsayılan adlar ve mevcut rota operasyon adları kataloğa aktarılır. Farklı istasyonlarda aynı ada rastlanırsa geçiş tahminle yeniden adlandırmak yerine çakışan adları bildirerek durur; adlar netleştirildikten sonra yeniden çalıştırılır.
- Geri alma, eski şemanın istasyon başına tek operasyonu temsil edebilmesini önceden doğrular; bir istasyonda birden fazla veya pasif katalog operasyonu varsa veri kaybetmemek için herhangi bir DDL uygulamadan durur.

## Başarı ölçütü ve sınırlar

İstasyonda birden fazla operasyon tanımlanabilmeli; rota adımında ve tek istasyonlu iş emrinde yalnız katalogdan operasyon seçilebilmeli ve seçilen operasyonun istasyonu otomatik gelmeli; yinelenen operasyon rota/API doğrulamasında reddedilmeli; BOM seçimlerinde operasyon adı görünmeli. BOM'un `operation_seq` veri anlamı ve mevcut iş emri geçmişi değişmez. Bu çalışma stok, operasyon yürütme ve MES olay akışını yeniden tasarlamaz.

## Uygulama tercihleri

Operasyon kimliği yeni rota şablonlarının kaynağı olur; eski rota verisi geçişte katalogla eşleştirilir. API şeması da serbest metin yerine `operation_id` bekleyecek şekilde güncellenir. İstasyon operasyonlarının silinmesi yerine devre dışı bırakılması, geçmiş ve rota referanslarını korur.
