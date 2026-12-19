# B2.4 · Kutu izleme

`GET /api/v2/izleme/{box_id}` kutunun iş emri kimliğini ve kesimden konveyör kararına kadar eldeki kayıtlarını gösterir. Uç önceki emirlerin kutularını da okuyabilir. Örnek kutu kimliği `WO-1-K001`.

| Yanıt alanı | Kaynak ve anlamı |
| --- | --- |
| `box_id`, `order_id` | Bantlamada verilen kutu kimliği ve iş emri |
| `kesim` | Aynı iş emrinin kesim durumu, adedi ve zamanları. Kayıt yoksa `null`. |
| `bantlama` | Kutunun durumu ve tamamlanan adımları. Olay kaydı saklanmamışsa adım zamanı `null`. |
| `konveyor` | `item_id`, `queued_at` ve varsa `measure_id`, ardından `onay` veya `hurda` kararı. `okunan` konveyörde görülen rengi, `beklenen` iş emrinin rengini gösterir. Kayıp kutunun `neden` değeri `kayip` olabilir ve konveyör kimlikleri `null` kalabilir. |

Konveyör çevrimi `item_id` ile `queued_at` birlikte okunarak tanınır. Yeniden başlayan Mega aynı `item_id` değerini kullanabilir. `kopuk=true`, daha önce eşlenen çevrimin MES durum kaydında artık bulunmadığını gösterir. İzleme zinciri konveyör kararıyla biter. Paketleme kayıtları kutunun `item_id` değerini taşımaz.

Kimliği bilinen eski teslim kayıtlarında mevcut iş emri bağı gösterilir. Bantlama adımları zaman damgaları olmadan kalabilir. Bilinmeyen kutu için uç `404 KUTU_BULUNAMADI` döndürür.

- [Bantlama kimliği ve adım kaydı](../../mes_web/stations/bantlama.py)
- [Konveyör eşleme ve karar kaydı](../../mes_web/stations/izleyici.py)
- [Uçtan uca izleme testi](../../tests/test_stations_trace.py)
