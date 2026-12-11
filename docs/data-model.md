# Veri Modeli

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7). Satir numaralari bu daldaki koda goredir.

MES verisini uc yerde tutar:

| Yer | Dosya | Ne icin | Kim yazar |
|---|---|---|---|
| Canli durum | `logs/oee_runtime_state.json` | Su anki vardiya, urunler, is emirleri, ariza, OEE girdileri | `mes_web/oee_state.py` (`write_runtime_state_file` `:3547-3564`) |
| Gunluk kayit | `logs/MES_Konveyor_Veritabani_GG-AA-YYYY.xlsx` | Olay gunlugu, rapor, denetim | `mes_web/excel_runtime.py` (arka plan is parcacigi `:1302-1398`) |
| ERP ciktisi | `logs/ferp_exports/pending/<export_id>/` | Kapanan is emri icin FERP XLS dosyalari | `mes_web/ferp_xls_export.py:335` |

Klasik SQL veritabani yok. Excel bugun "gecici veritabani"dir ([KARARLAR.md](KARARLAR.md) K11).

## 1. Kimlikler

| Kimlik | Nereden gelir | Kural | Kanit |
|---|---|---|---|
| `item_id` | Mega (`ITEM_ID=`) | Tamsayi metni. `0` ve `-` bos sayilir. Mega yeniden baslarsa ayni numara tekrar gelebilir; eski kayit arsivlenir | `mes_web/parsers.py:41-45`; `mes_web/oee_state.py:2764-2822` |
| `measure_id` | Mega (`MEASURE_ID=`) | Olcum anini gosterir. `item_id` yoksa anahtar `measure:<id>` olur | `mes_web/oee_state.py:5140` |
| `orderId` | Is emri JSON'u | Bircok alan adindan okunur (`order_id`, `lblMMFB0_NUMBER` ...) | `mes_web/oee_state.py:1286-1300` |
| `cycleId` | Paketleme | `PKG-<orderId>-0001` | `mes_web/oee_state.py:2489-2491` |
| `device_id` | Kiosk/teknisyen URL'sinin son parcasi | Cihaz kaydi bununla tutulur | `mes_web/app.py:991-1022` |
| `station1`, `station2` | Koda gomulu | `station1` = "Konveyor / Renk Dogrulama", `station2` = "Paketleme Istasyonu". Dokunulmaz (D8) | `mes_web/oee_state.py:99-133` |
| `module_id` | Ayar | Her zaman `konveyor_main` | `mes_web/config.py:48` |

## 2. Canli durum dosyasi (`oee_runtime_state.json`)

### 2.1 Ust duzey anahtarlar

Kaynak: `default_runtime_state` (`mes_web/oee_state.py:154-235`), surum `6`.

| Anahtar | Ne tutar |
|---|---|
| `version` | Sema surumu (6). Surum 5 dosyasi okunurken istasyon bloklarina gocurulur (`:1733-1735`) |
| `shiftSelected`, `performanceMode`, `targetQty`, `idealCycleMs/Sec`, `plannedStopMs/Min` | Panelden secilen vardiya ayarlari (varsayilan `SHIFT-A`, `TARGET`, 14 adet, 10 sn, 0 dk) |
| `operationalState` | `idle_ready`, `opening_checklist`, `shift_active_running`, `manual_fault_active`, `closing_checklist`. Dosyadan okunmaz, her seferinde yeniden hesaplanir (`:687-698`) |
| `shift` | Acik/kapali vardiya: `active`, `code`, `startedAt`, `endedAt`, `planStart`, `planEnd` ve vardiya basindaki ayarlarin kopyasi |
| `counts` | OEE sayaclari: `total`, `good`, `rework`, `scrap`, `byColor`. Paketleme kalitesinden hesaplanir ([OEE.md](OEE.md) bolum 2) |
| `itemsById` | Konveyordeki/tamamlanan her urun. Ic alanlari serbest tutulur (sozluk aynen saklanir) |
| `queueOrder` | Konveyor kuyrugundaki urun anahtarlari |
| `recentItemIds` | Son urunler (kalite duzeltme listesi) |
| `station1` | Konveyor istasyonu sayaclari: `transferCount`, `byColor`, `componentBuffer`, `transferHistory` (son 50) |
| `station2` | Paketleme: `activeCycleId`, `pendingQualityCycleId`, `cyclesById`, `cycleHistory` (son 50), `qualityCounts` |
| `workOrders` | Is emirleri (2.3) |
| `maintenance` | Acilis/kapanis kontrol listesi oturumlari, `openingChecklistDurationMs`, `closingChecklistDurationMs`, gecmis (50) |
| `helpRequest` | Teknisyen cagrilari: `requestsByKey`, `history` |
| `deviceRegistry`, `deviceSessions` | Kiosk/teknisyen cihazlari |
| `stations` | atolye-v2 istasyonlari (kesim, bantlama): istasyon is emri durumu, ara stok, olaylar (2.5). Ic alanlari aynen saklanir |
| `activeFault`, `faultHistory` | Acik ariza ve son 20 ariza |
| `unplannedDowntimeMs`, `manualFaultDurationMs` | Kapanan arizalarin toplam suresi |
| `trend` | 30 sn'lik OEE noktalar (en fazla 120) |
| `qualityOverrideLog`, `qualityOverrideResetAt` | Kalite duzeltme gecmisi (20) |
| `earlyPickRejectLog`, `processedVisionEventKeys`, `vision` | Kamera ile ilgili (kamera kullanilmiyor) |
| `lastSnapshotLoggedAt`, `lastEventSummary`, `lastTabletLine`, `lastUpdatedAt` | Ozet metin ve zaman damgalari |

### 2.2 Yeni anahtar eklemenin kurali (onemli)

Dosya her **okunusta** ve her **yazilista** `ensure_runtime_state_shape` (`mes_web/oee_state.py:1600-1793`) fonksiyonundan gecer (`read_runtime_state_file` `:3527-3544`, `write_runtime_state_file` `:3547-3564`). Bu fonksiyon bos bir varsayilan durumdan baslar ve **yalniz tanidigi anahtarlari** eski dosyadan kopyalar.

Sonuc:

- Ust duzeyde yeni bir anahtar yazarsaniz, bir sonraki okuma/yazmada **sessizce silinir**. Hata vermez.
- Ayni kural `station1`, `station2` (`:1907-1961`, yalniz bilinen ic anahtarlar) ve is emri satirlari (`_normalize_work_order_row` `:1283-1463`) icin de gecerlidir.
- Ic alanlari aynen saklanan sozlukler: `itemsById` icindeki urunler, `maintenance`, `helpRequest`, `deviceRegistry`, `deviceSessions`, `trend`.

Dogrulama (2026-12-10, `.venv` Python ile, dosyaya yazmadan): `ensure_runtime_state_shape` ust duzeye eklenen `yeniAnahtar`'i ve is emri satirindaki `goodQty`, `performance` alanlarini sildi. Gercek `logs/oee_runtime_state.json` icinde `goodQty` hic gecmiyor. Bu bir yan etkiye yol aciyor: [BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) S6.

Yeni alan eklemek icin dort adim:

1. `default_runtime_state` icine varsayilan degeriyle ekle.
2. `ensure_runtime_state_shape` icinde eski dosyadan kopyala (yoksa varsayilan kalsin).
3. Bir test yaz: alani yaz, `write_state` + `read_state`, alan hala orada mi?
4. Mevcut anahtari silme, yeniden adlandirma (dokunulmaz sozlesme D8).

`oee_state.py` `atolye-mes-v2` dalinda kilitli dosyadir; bu degisikligi yalniz Atolye yapar ([../AGENTS.md](../AGENTS.md)). Yeni istasyonlar kendi verisini tek anahtar altinda tutar: `stations` (B1.4, 2.5). Bu anahtarin altina ogrenci yeni alt anahtar ekleyebilir; cekirdege dokunmak gerekmez.

### 2.3 Is emirleri (`workOrders`)

Blok alanlari (`default_work_order_state` `:60-77`): `toleranceMs` (varsayilan 15 dk), `ordersById`, `orderSequence`, `activeOrderId`, `lastCompletedOrderId`, `lastCompletedAt`, `inventoryByProduct` (depo), `transitionLog`, `completionLog`, `source` (`folder`, `file`, `loadedAt`).

Is emri durumlari: `queued` -> `active` -> `pending_approval` -> `completed` (`:32`). `active` ve `pending_approval` "bloklayan" durumlardir: biri varken baska emir baslatilamaz (`:33`, `:4506-4507`).

Is emri satirinda saklanan alanlar (`_normalize_work_order_row` `:1404-1461`): kimlik ve FERP bilgisi (`orderId`, `erpType`, `ferpObject`, `ferpLabels`, `systemNo`, `sequenceNo` ...), urun (`stockCode`, `stockName`, `productCode`, `productColor`, `matchKey`), miktarlar (`quantity`, `completedQty`, `productionQty`, `inventoryConsumedQty`, `remainingQty`), sureler (`setupTimeMs`, `cycleTimeMs` ve saniye karsiliklari), zamanlar (`queuedAt`, `startedAt`, `autoCompletedAt`, `completedAt`), operator (`startedBy`, `startedByName`, `transitionReason`), `requirements` (renk kalemleri), `materials`, `operations`, `routeId`, `stationPlan`, `erpnext` (atolye-v2 B1.5: ERPNext meta verisi icin serbest sozluk, aynen saklanir).

Eksik uretimle kapama (atolye-v2 B1.5): `close_active_work_order_short(reason, expected_order_id=)` yalniz aktif emir `expected_order_id` ise (degilse `ACTIVE_ORDER_MISMATCH`, durum degismez) `active` ya da `pending_approval` emri `completed` yapar, `completionLog`'a `eventType=completed_short` yazar. Ayni emre ikinci cagri no-op'tur (`already_closed: True`). Ogrenci kodu bunu `erpnext.kapi.kapat_kisa` uzerinden cagirir. `goodQty` dosyaya yazilmaz (2.2); kalici olan `completedQty` ve ondan yeniden hesaplanan anlik goruntudur. `drop_queued_orders(order_ids)` yalniz `queued` emirleri siradan cikarir (ERPNext'te iptal edilenler icin).

Iki tur is emri vardir:

| Tur | Nasil taninir | Nasil ilerler |
|---|---|---|
| Bilesen (kutu) emri | Paket emri degilse | Konveyorden gelen ve rengi kaleme uyan urunlerle (`:2654-2692`) |
| Paket emri | `materials` dolu, ya da `stationId=station2` operasyonu var, ya da urun kodu `PKT-` ile basliyor (`:1200-1209`) | Kioskta paketleme cevrimi kalitesiyle (`:2435-2476`) |

### 2.4 Is emri JSON'u (iceri aktarma bicimi)

Kaynak klasor: `MES_WEB_WORK_ORDERS_DIR`, yoksa `mes_web/ferp_import/`, o da yoksa `mes_web/work_orders/` (`mes_web/config.py:115-123`). Acilista durumda hic is emri yoksa klasordeki en yeni `.json` yuklenir (`mes_web/runtime.py:104-116`). Dosya ya bir liste ya da `{"orders": [...]}` olabilir (`mes_web/oee_state.py:4429`).

Kisa ornek (FERP etiketli, `mes_web/ferp_import/ferp_work_orders.json`'dan sadelestirildi):

```json
{
  "orders": [
    {
      "ferp_object": "mym4004",
      "ferp_screen": "Is Emirleri",
      "cycle_time_sec": 15,
      "ferp_labels": {
        "lblMMFB0_NUMBER": "TEST-FERP-001",
        "lblMMFB0_QTY": 1,
        "lblMTM00_CODE": "BOX-RED",
        "lblMTM00_NAME": "Kirmizi Test Kutusu"
      },
      "requirements": [
        {"line_id": "RED-BOX", "lblMTM00_CODE": "BOX-RED", "lblMMFB0_QTY": 1}
      ]
    }
  ]
}
```

Paket emri ayrica `materials` (`itemType`: `box`, `bead`, `package`, `label`, `consumable`; `:1097`) ve `operations` (`stationId: "station2"`, `standardTimeSec`) tasir. Renk `product_color`, `color`, `renk` veya stok kodu/adindan cikarilir (`:1301-1309`).

### 2.5 Istasyonlar (`stations`, atolye-v2)

Yalniz `mes_web/stations/` yazar; yazim `OeeRuntimeStateManager.edit_stations` (dosya kilidi altinda) ile olur. Yeni kod (`stations/`, `erpnext/`, `tools/`) Excel'e yalniz `stations/kayit.py` `Kayit.kaydet` ile yazar; tek istisna kilitli `erpnext/kapi.py`'nin kisa kapama sonrasi `record_work_order_state` cagrisi. Excel gonderimi en-fazla-bir-kez'dir: durum yazilir, sonra Excel kuyruguna konur; bu arada surec cokerse satir kaybolabilir, ayni `request_id` ile tekrar `yinelenen` doner ve Excel'e yeniden gitmez.

| Alt anahtar | Ne tutar |
|---|---|
| `orders[<orderId>][<istasyon>]` | `durum` (`bekliyor` / `basladi` / `bitti`), `adet`, `basladi_at`, `bitti_at`; bantlamada `kutular` (sayilan `box_id`'ler). Kesim `adet`'i olay 40 (`kesim_kaydi`), bantlama `adet`'i olay 41 (`kutu_bitti_kaydi`) ile artar. Istasyon kimlikleri `kesim`, `bantlama` (`station1`/`station2` kullanilmaz) |
| `ara_stok[<renk>]` | Fazla kesilmis bant. Kesim bitince `adet - minimum` eklenir. Minimum = kutu adedi x 2, ara stok minimumdan dusulmez |
| `events` | Son 200 istasyon olayi (`seq`, `ts`, `kod`, `event_type_id`, `istasyon`, `order_id`, `request_id`, ek alanlar) |
| `receipts` | `request_id` -> olay (son 500); ayni istek ikinci kez sayilmaz |
| `seq` | Son olay sira numarasi |

Eski (bolumsuz) dosya acilinca `stations` = `{}`. Kural: `stations`'i bilmeyen eski bir MES surumu dosyayi acarsa bolumu siler; `atolye-v2` ile `main` ayni `logs/` klasorunu paylasmaz.

## 3. Gunluk Excel

Sablon: repo kokundeki `MES_Konveyor_Veritabani_Sablonu.xlsx`. Kokte `MES_Konveyor_Veritabani_Sablonu_v2.xlsx` varsa o once secilir (`mes_web/config.py:101-106`). Gunluk dosya yoksa sablondan kopyalanir (`mes_web/excel_runtime.py:1448-1450`). Eksik sayfa kendiliginden acilir (`:1318-1326`).

Sayfa adlari ve sutun sirasi `SHEET_COLUMNS` (`mes_web/excel_runtime.py:100-111`) ile sabittir ve dokunulmazdir (D8). Yeni sutun yalniz sona eklenir.

| Sayfa | Ne yazilir | Sutun listesi |
|---|---|---|
| `0_Tanimlamalar` | Ana veri (operator, istasyon, ariza nedeni, bakim adimi). Sablondan gelir, kod yalniz okur | `mes_web/masterdata.py` |
| `1_Olay_Logu` | Her anlamli olay, bir satir | `EVENT_LOG_COLUMNS` `:28-34` |
| `2_Olcumler` | Renk olcum ayrintisi | `MEASUREMENT_COLUMNS` `:35-43` |
| `3_Arizalar` | Kiosk arizalari (durumdan esitlenir) | `FAULT_COLUMNS` `:80-84` |
| `4_Uretim_Tamamlanan` | Tamamlanan urun; kalite duzeltmesi ayni satiri gunceller | `COMPLETED_COLUMNS` `:44-52` |
| `5_OEE_Anliklari` | OEE trend noktalari | `OEE_SNAPSHOT_COLUMNS` `:53-57` |
| `6_Vision` | Kamera olaylari (kamera kullanilmiyor) | `VISION_COLUMNS` `:58-63` |
| `7_Is_Emirleri` | Is emirlerinin son hali (upsert) | `WORK_ORDER_COLUMNS` `:68-75` |
| `8_Depo_Stok` | Depo (hurda haric) | `INVENTORY_COLUMNS` `:76-79` |
| `9_Bakim_Kayitlari` | Kontrol listesi adimlari | `MAINTENANCE_COLUMNS` `:85-90` |
| `99_Raw_Logs` | Her MQTT satiri ham haliyle; gizli sayfa | `RAW_LOG_COLUMNS` `:64-67` |

Eski adlar (`8_Is_Emirleri`, `9_Depo_Stok`, `7_Raw_Logs`) acilista yeni adlara tasinir (`:1400-1406`).

Dikkat: Excel'deki `station_id` sutunu `station1`/`station2` kimligiyle ayni sey degildir. Olay tipine gore 1 (olcum), 2 (kuyruk), 3 (robot), 4 (kiosk/bakim/yardim), 5 (diger), 6 (vision) ya da `station2` (paketleme) yazilir (`:155-182`).

### 3.1 Olay tipleri (`EVENT_TYPE_IDS`)

Kaynak: `mes_web/excel_runtime.py:115-149`. Numara 1 kullanilmiyor.

| No | Kod | Kaynak |
|---|---|---|
| 2 | `measurement_decision` | Mega renk karari |
| 3 | `queue_enq` | Mega kuyruga aldi |
| 4 | `arm_position_reached` | Robot kol hazir |
| 5 | `pickplace_done` | Alma-birakma bitti |
| 6 | `pick_command_rejected` | Erken alma reddi |
| 7 | `pick_released` | Kol birakti |
| 8-10 | `pick_return_started`, `pick_return_reached`, `pickplace_return_done` | Kol donusu |
| 11-12 | `vision_event`, `early_pick_request` | Kamera |
| 13-14 | `tablet_oee_snapshot`, `tablet_fault` | Eski tablet kanali |
| 15-18 | `oee_control`, `shift_start`, `shift_stop`, `counts_reset` | Sistem |
| 19-20 | `pickplace_started`, `pick_drop_reached` | Robot |
| 21-24 | `maintenance_opening_started`, `maintenance_step_completed`, `maintenance_completed`, `maintenance_closing_started` | Kiosk bakim |
| 25-26 | `kiosk_fault_started`, `kiosk_fault_cleared` | Kiosk ariza |
| 27-29 | `help_requested`, `help_acknowledged`, `help_resolved` | Teknisyen |
| 30-34 | `station2_package_started`, `station2_package_finished`, `station2_quality_good/rework/scrap` | Paketleme |

Kural: 2-34 numaralari kaymaz. atolye-v2 istasyon olaylari **40'tan** baslar ([KARARLAR.md](KARARLAR.md) K19). Tek kaynak `mes_web/stations/table.py` `OLAYLAR`; `excel_runtime.py` bunlari `EVENT_TYPE_IDS`'e ekler (B1.4). `notes` sutunu `order=...;<alanlar>;seq=...` tasir.

| No | Kod | Kaynak | `notes` alanlari |
|---|---|---|---|
| 40 | `giyotin_kalkti` | giyotin `UP` = 1 kesim (1 bant). Kesim baslamamisken gelen `UP` de kaydedilir ama sayilmaz (`durum=izinsiz`) | `n`, `boot`, `kaynak`, `durum` (`sayildi`/`izinsiz`), `neden` |
| 41 | `bantlama_kutu_bitti` | bantlama 5. adim "Konveyore ver" | `box_id` |
| 42 | `giyotin_buton` | giyotin `BTN` | `n`, `boot` |
| 43 | `giyotin_indi` | giyotin `DOWN` | `n`, `boot` |
| 44 | `giyotin_izin_acildi` | MES | - |
| 45 | `giyotin_izin_kapandi` | MES | `neden` (`is_emri_bitti`, `vardiya_kapandi`, `baglanti_koptu`, `mes_yeniden_basladi`) |
| 46 | `istasyon_basladi` | tablet "Basla" | - |
| 47 | `operasyon_tamamlandi` | tablet "Isi bitir" (ERP kapisi) | `erp_op`, `adet`, `fazla` |
| 48 | `konveyor_onay` | B2.8 | `box_id`, `item_id`, `renk` |
| 49 | `konveyor_hurda` | B2.8 | `box_id`, `item_id`, `okunan`, `beklenen` |
| 50 | `bantlama_kutu_basladi` | bantlama 1. adim, kutu kimligi dogar | `box_id` |
| 51 | `bantlama_adim` | bantlama 2-4. adim | `box_id`, `adim` |

60 deneme numarasidir (B2.6), birlestirilmez.

## 4. Sure alanlari

Ic sureler once milisaniye (`...Ms`) tutulur. Saniye/dakika alanlari (`...Sec`, `...Min`) geriye uyum icin ms'den turetilir (`mes_web/oee_state.py:255-278`). Eski bir dosyada yalniz dakika varsa ms'ye cevrilir (`:1612-1623`).

| Alan | Anlam | OEE'de nereye |
|---|---|---|
| `openingChecklistDurationMs` | Acilis kontrol listesi suresi | OEE disi (vardiya liste bitince baslar) |
| `closingChecklistDurationMs` | Kapanis kontrol listesi suresi | Planli durus |
| `manualFaultDurationMs` | Kiosk arizalarinin toplami | Plansiz durus (`unplannedDowntimeMs` icinde) |
| `unplannedDowntimeMs` | Tum plansiz durus | Plansiz durus |
| `plannedStopMs` | Panelden girilen planli durus butcesi | Planli durus |
| `idealCycleMs` | Ideal cevrim | Performans (IDEAL_CYCLE kipinde) |
| `toleranceMs` | Iki is emri arasi izin verilen bosluk | Asilirsa baslatmada sebep zorunlu (`:4522-4530`) |

Hesap ayrintisi: [OEE.md](OEE.md).

## 5. Ekranlara giden veri (snapshot)

| Snapshot | Uretildigi yer | WebSocket mesaj tipi |
|---|---|---|
| Panel | `mes_web/store.py:1284` (`get_dashboard_snapshot`) | `dashboard_snapshot` |
| Kiosk | `mes_web/app.py:566-730` (`_build_kiosk_snapshot`) | `kiosk_snapshot` |
| Teknisyen | `mes_web/app.py:863-943` (`_build_technician_snapshot`) | `technician_snapshot` |

Bu uc yapi tarayici JS'ine gomuludur; alan silmek ekrani bozar. Alan eklemek serbesttir.
