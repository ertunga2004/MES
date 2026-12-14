# B3.2 · ERPNext verileri ve K6 doğrulaması

**14 Aralık 2026 · Windows / WSL2 · Atölye ERPNext 16.62.0 · K6 geçti.** Prova ayrı `atolye-erpnext` projesinde `127.0.0.1:8081` üzerinden yapıldı.

`01_kurulum_sihirbazi.py`, `ATL` kısaltmalı **Atolye Konveyor** şirketini Türkiye ve TRY ayarlarıyla oluşturdu. `03_seed_atolye_hatti.py` 7 stok kalemi, 3 operasyonsuz BOM, 4 operasyon ve 4 iş istasyonu, bir açılış stoğu kaydı ve 4 örnek iş emri oluşturdu. İki betik ikinci koşuda kayıtları `var` olarak raporladı ve yeni kayıt üretmedi.

- Seed tekrar denemesi: `MFG-WO-2026-00001` emrinin `mes_notification_id` alanı geçici bir `-CLOSE` kimliğiyle değiştirildi. Betik aynı emri buldu ve değiştirilmiş kimliği korudu. İş emri sayısı **5 → 5** kaldı.

## K6 · Tek Manufacture kaydı

ERPNext arayüzünde `MES-ATL K6` açıklamasıyla iki kırmızı kutuluk bir iş emri açılıp onaylandı. **Skip Material Transfer to WIP Warehouse** seçili olduğundan ERPNext doğrudan **Finish** işlemini gösterdi. Finish ile oluşturulan tek `Manufacture` kaydı arayüzde onaylandı. [ERPNext iş emri rehberi](https://docs.frappe.io/erpnext/work-order)

| Doğrulama | Sonuç |
|---|---|
| İş emri | `MFG-WO-2026-00005` · `Completed` · 2/2 kutu |
| BOM | `BOM-ATL-KUTU-RED-001` · 1 renksiz kutu + 2 kırmızı bant · 0 operasyon |
| Bağlı stok kayıtları | Yalnızca `MAT-STE-2026-00002` · `Manufacture` · `Submitted` |
| Stok hareketi | `Stores - ATL` deposundan 2 renksiz kutu ve 4 kırmızı bant kullanıldı. `Finished Goods - ATL` deposuna 2 kırmızı kutu girdi. |
| İş kartları ve transfer | 0 Job Card, 0 ayrı malzeme transferi |
| B3.7 için ayrılan emir | `MFG-WO-2026-00004` · `MES-TEST` · 3 kutu · 0 üretim ve 0 bağlı stok kaydı |

- [Onaylanan Manufacture kaydı](erpnext-k6-manufacture.png)
- [Tamamlanan iş emri](erpnext-k6-is-emri.png)
