# OEE Hesabi

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7). Satir numaralari o gunku koda goredir; bolum 2 ve 6 2026-12-24'te guncellendi.
Hesabin tamami tek fonksiyondadir: `build_live_snapshot` (`mes_web/oee_state.py:2969-3106`). Panel, kiosk ve trend hep bunu kullanir.

## 1. OEE nedir (bir cumle)

OEE = Kullanilabilirlik x Performans x Kalite. Uc oran da 0 ile 1 arasindadir.

## 2. Sayaclar nereden gelir (en onemli kural)

OEE'nin "toplam / iyi / yeniden islem / hurda" sayilari **konveyorde tamamlanan urunlerden** gelir ([KARARLAR.md](KARARLAR.md) K26). Tek kaynak `_recompute_item_counts` (`mes_web/oee_state.py`): `itemsById` icindeki urunlerden asagidaki kosullari saglayanlari sayar.

| Kosul | Nereden gelir |
|---|---|
| `completed_at` dolu | `_complete_runtime_item`: kol kutuyu birakinca yazilir |
| `count_in_oee=True` | `_complete_runtime_item`: vardiya acikken biten urunde `True`, vardiya disinda `False`. `oee_scope="konveyor"` |
| `completed_at` vardiya baslangicindan once degil | `shift.startedAt` |
| `classification` | `GOOD` baslar; kalite duzeltmesi `REWORK` / `SCRAP` yapar ve sayac yeniden kurulur |

Renk kirilimi (`counts.byColor`) ayni urunlerin rengidir; renklerin toplami her zaman `counts.total`'a esittir.

Eski durum dosyasindaki paketleme cevrimleri (`station2.cyclesById`) ve surum 5'ten tasinan urunler sayilmaz.

## 3. Sureler

Vardiya acik degilse tum sureler 0'dir (`:2978-2982`).

| Ad | Hesap | Satir |
|---|---|---|
| Gecen sure (`elapsed`) | simdi - vardiya baslangici | `:2982` |
| Vardiya penceresi | plan bitisi - vardiya baslangici (A: 08-16, B: 16-00, C: 00-08) | `:2983-2991`; vardiyalar `:26-30` |
| Planli durus toplami | panelden girilen `plannedStopMs` (pencereyi asamaz) + acik kapanis listesinin suresi + biten kapanis listelerinin suresi (`closingChecklistDurationMs`) | `:2996-3011` |
| Planli durus butcesi | toplam planli durus x (gecen / pencere). Yani planli durus vardiyaya esit yayilir | `:3012-3018` |
| Planli uretim suresi | gecen - butce | `:3020` |
| Plansiz durus | kapanan arizalarin toplami (`unplannedDowntimeMs`) + su an acik arizanin suresi | `:3021`; acik ariza `:673-684` |
| Calisma suresi (`runtime`) | planli uretim - plansiz durus | `:3022` |

Hangi sure nereye sayilir:

| Olay | Siniflama | Neden (kod) |
|---|---|---|
| Acilis kontrol listesi | OEE disi | Vardiya, liste **bittikten sonra** baslar (`:3930-3934`). Liste suresi vardiya penceresinin disinda kalir |
| Kapanis kontrol listesi | Planli durus | Liste vardiya acikken surer; suresi planli durusa eklenir (`:2994`, `:3010`, `:3936-3939`) |
| Kiosk arizasi | Plansiz durus | Ariza kapaninca suresi `unplannedDowntimeMs` ve `manualFaultDurationMs`'e eklenir (`:1814-1817`) |
| Eski tablet arizasi (`tablet/log`) | Plansiz durus (varsa) | `countsTowardUnplanned` bayragina gore (`:677`, `:1814`) |
| Panelden girilen planli durus | Planli durus | `:2996-3007` |

Vardiya baslarken sayaclar, ariza gecmisi, plansiz durus, trend ve kapanis listesi suresi sifirlanir (`:3359-3384`).

## 4. Oranlar

| Oran | Formul | Satir |
|---|---|---|
| Kullanilabilirlik | calisma / planli uretim suresi (planli uretim 0 ise 0) | `:3023` |
| Kalite | iyi / toplam (toplam 0 ise 1,0) | `:3024` |
| Performans, `TARGET` kipi (varsayilan) | toplam / beklenen; beklenen = hedef adet x (planli uretim suresi / planli uretim toplami) | `:3047-3056` |
| Performans, `IDEAL_CYCLE` kipi | toplam / (calisma / ideal cevrim) | `:3043-3046` |
| Performans tavani | 0 ile 1 arasina kirpilir (hedefin onundeyken %100) | `:3058` |
| OEE | kullanilabilirlik x performans x kalite | `:3059` |
| Kayip yuzdesi | (hurda + yeniden islem) / toplam x 100 | `:3060` |

## 5. Trend ve Excel

- Vardiya acikken en az 30 sn'de bir trend noktasi eklenir (`OEE_TREND_INTERVAL_SEC` `:34`; `tick` `:5735-5758`). Urun tamamlanmasi, ariza ve kalite duzeltmesi aninda nokta ekler.
- En fazla 120 nokta tutulur (`:35`, `:3167`).
- Trend `5_OEE_Anliklari` sayfasina esitlenir (`mes_web/excel_runtime.py:1559`).

## 6. Is emri bazli metrikler

`build_work_order_snapshot` (`mes_web/oee_state.py:3200-3314`) her is emri icin performans, kalite ve plansiz durus hesaplar. Sayilar emre baglanan urunlerden gelir; ideal cevrim emrin `cycleTimeMs` degeri, yoksa panelin ideal cevrimidir. Bu metrikler `7_Is_Emirleri` sayfasina yazilir. Emir satirina yazilan kopyalari (`goodQty`, `performance` ...) dosyaya kalici olarak girmez ([BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) S6).

## 7. Eski tablet kanali

`.../tablet/log` konusundan gelen `Tablet|OEE|...` satirlari panelin OEE kartini dogrudan doldurabilir (`mes_web/store.py:517-545`). Repoda bu konuya yayin yapan bir program yok ([mqtt-topics.md](mqtt-topics.md)). Durum dosyasi varsa panel OEE'yi durum dosyasindan alir (`mes_web/store.py:564-604`).
