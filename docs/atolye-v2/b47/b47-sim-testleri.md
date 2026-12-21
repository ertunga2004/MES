# B4.7 · AnyLogic test planı koşuları (T01-T16) ve SİM MES zinciri

Koşu 21 Aralık 2026'da Ertunga'nın Windows bilgisayarında yapıldı. Zincir: AnyLogic 8.9.8 Professional modeli (başsız, `MesEngineBridge`, hız 10, `uretim_modu=TEST`) → `live/live-state.json` → `tools/sim_hat.py --izle --hazirla` → `sau/iot/sim/...` → SİM MES (`MES Web.cmd sim`, 8090, `logs/sim/`). Her senaryo temiz bir SİM MES oturumunda, kendi `B47-Txx` emriyle (qty = kutu sayısı, kırmızı) koşuldu; senaryo bitince SİM MES kapatıldı. Gerçek hat, gerçek `logs/` ve gerçek ERPNext kullanılmadı. Plan: [AnyLogic_Test_Plani.xlsx](../../../simulation/anylogic/AnyLogic_Test_Plani.xlsx). Genel B4.7 kaydı: [b47-sim-kosusu.md](b47-sim-kosusu.md).

## Özet

**11 geçti, 3 kaldı, 2 uygulanamaz** (16 senaryo). SİM MES zinciri koşulan her senaryoda eksiksiz çalıştı: AnyLogic'in ürettiği her kutu için `QUEUE=ENQ`, `RELEASED` ve `PICKPLACE_DONE` MES'e ulaştı, her giyotin çevrimi olay 40 olarak sayıldı, renk sayaçları AnyLogic sonucuyla aynı çıktı.

| Test | Konu | Kutu sırası | Beklenen son K/M/S | AnyLogic gerçekleşen | Hüküm | Giyotin `n` | MES konveyör K/M/S | Excel olay 40 / `queue_enq` | Süre (sn) | Not |
|---|---|---|---|---|---|---|---|---|---|---|
| T01 | Tek kırmızı | K | K:1 M:0 S:0 | K:1 M:0 S:0 | **Geçti** | 1 | K:1 M:0 S:0 | 1 / 1 | 82 |  |
| T02 | Tek mavi | M | K:0 M:1 S:0 | K:0 M:1 S:0 | **Geçti** | 1 | K:0 M:1 S:0 | 1 / 1 | 85 |  |
| T03 | Tek sarı | S | K:0 M:0 S:1 | K:0 M:0 S:1 | **Geçti** | 1 | K:0 M:0 S:1 | 1 / 1 | 82 |  |
| T04 | Ardışık kırmızı | K → K | K:2 M:0 S:0 | K:2 M:0 S:0 | **Geçti** | 2 | K:2 M:0 S:0 | 2 / 2 | 151 |  |
| T05 | Ardışık mavi | M → M | K:0 M:2 S:0 | K:0 M:2 S:0 | **Geçti** | 2 | K:0 M:2 S:0 | 2 / 2 | 148 |  |
| T06 | Ardışık sarı | S → S | K:0 M:0 S:2 | K:0 M:0 S:2 | **Geçti** | 2 | K:0 M:0 S:2 | 2 / 2 | 148 |  |
| T07 | Karışık sıra | K → M → S | K:1 M:1 S:1 | K:1 M:1 S:1 | **Geçti** | 3 | K:1 M:1 S:1 | 3 / 3 | 214 |  |
| T08 | Karışık sıra, tam dolum | S → K → M → S → K → M | K:2 M:2 S:2 | K:2 M:2 S:2 | **Geçti** | 6 | K:2 M:2 S:2 | 6 / 6 | 454 |  |
| T09 | Kırmızı kapasite aşımı | K → K → K | K:2 M:0 S:0 | K:3 M:0 S:0 | **Kaldı** | 3 | K:3 M:0 S:0 | 3 / 3 | 214 | Model üçüncü kutuyu da depoya aldı; dolu depo kuralı (kapasite 2) uygulanmıyor. |
| T10 | Mavi kapasite aşımı | M → M → M | K:0 M:2 S:0 | K:0 M:3 S:0 | **Kaldı** | 3 | K:0 M:3 S:0 | 3 / 3 | 211 | Model üçüncü kutuyu da depoya aldı; dolu depo kuralı (kapasite 2) uygulanmıyor. |
| T11 | Sarı kapasite aşımı | S → S → S | K:0 M:0 S:2 | K:0 M:0 S:3 | **Kaldı** | 3 | K:0 M:0 S:3 | 3 / 3 | 211 | Model üçüncü kutuyu da depoya aldı; dolu depo kuralı (kapasite 2) uygulanmıyor. |
| T12 | Kamera süresi | K → M → S | K:1 M:1 S:1 | K:1 M:1 S:1 | **Geçti** | 3 | K:1 M:1 S:1 | 3 / 3 | 214 |  |
| T13 | Konum ve robot | K → M → S | K:1 M:1 S:1 | K:1 M:1 S:1 | **Geçti** | 3 | K:1 M:1 S:1 | 3 / 3 | 211 |  |
| T14 | Hızlı karışık geliş | K → M → S → K → M → S | K:2 M:2 S:2 | K:2 M:2 S:2 | **Geçti** | 6 | K:2 M:2 S:2 | 6 / 6 | 409 |  |
| T15 | Kırmızı doluyken diğer renkler | M → S | K:2 M:1 S:1 | model reddetti | **Uygulanamaz** | - | - | - | 13 | Model "dolu başlangıç deposu gerektiriyor" diyerek başlamıyor (başlangıç stoğu desteklenmiyor). |
| T16 | Yer açılınca devam (koşullu) | K | K:2 M:0 S:0 | model reddetti | **Uygulanamaz** | - | - | - | 13 | Model "dolu başlangıç deposu gerektiriyor" diyerek başlamıyor (başlangıç stoğu desteklenmiyor). |

"Süre", hız 10'da gerçek (duvar) süredir. Excel sayaçları SİM Excel dosyasında senaryolar arasında birikimli göründü; tablo her senaryonun farkını verir.

## Bulgular

1. **T09, T10, T11 kaldı (depo kapasitesi).** Plan "ilk 2 kutu kabul, üçüncü depoya alınmaz" diyor. Model üç kutuyu da depoladı ve sonuç metni `TAMAMLANDI` dedi; sonuçla beklenen değeri kendisi karşılaştırmıyor. MES tarafı AnyLogic'in gönderdiği üç kutuyu da doğru sayıyor, yani sorun modelin depo kapasitesi kuralında. MES veya `sim_hat` değişikliği gerektirmez. Model `.alp` arşivden birebir taşındığı için (B4.1) düzeltme ayrı bir iş.
2. **T15, T16 uygulanamaz.** Model, başlangıç stoğu dolu senaryoları bilerek reddediyor (`Bu senaryo dolu baslangic deposu gerektiriyor. Once T01-T14 kullanin.`). Plandaki "T16 koşullu" notuyla uyumlu; kabul kapsamı dışı.
3. **MES yanı sağlam.** T08 (6 kutu, 454 sn) ve T14 (6 kutu, 1 sn geliş aralığı, 409 sn) dahil hiçbir koşuda olay sırası kopmadı, kutu kaybolmadı veya iki kez sayılmadı.
4. **Emir kapanışı.** Emir yalnız `T01`, `T04` ve `T09` koşularında onaya düştü (`pending_approval`), çünkü yalnız bu koşular kırmızı emre uygun kutu üretti. Mavi ve sarı kutular kırmızı emir için hurda adayıdır ve bantlama ile kalite adımları AnyLogic'ten gelmez; bu yüzden diğer koşularda emir `active` kaldı. Beklenen sınır, hata değil.

## Sınırlar

- Başsız koşu; AnyLogic arayüzünde (F5) elle koşu yapılmadı.
- Ortak `broker.emqx.io` kullanıldı; koşular sırayla yapıldı.
- Plan dosyasındaki sarı "gerçekleşen" sütunları bu dosyada tutuldu, `.xlsx` değiştirilmedi (B4.1 arşivle birebir ölçütü).
