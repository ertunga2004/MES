# GOAL · Atölye MES v2: ERPNext merkezli büyük revize

Dal: `v2/buyuk-revize` (taban `0494903`). Yedek demo dalı: `yedek/demo-24-aralik`. Teslim: 25 Aralık 2026. Hat denemesi: 24 Aralık akşamı.
Bu dosya oturum devridir: yeni oturum önce "İlerleme" tablosunu, sonra sıradaki faz kartını okur.

## Hedef
ERPNext üretim emri → her istasyon için Job Card → MES → istasyon kioskları → Job Card gerçekleşmeleri ve mamul girişi → ERPNext. FERP yok, ayrı paket emri yok.

## Kararlar (Ertunga, 24 Aralık)
1. Hiçbir iş teslim sonrasına kalmaz. Kilitli dosya kuralı bu revizede yalnız "Korunan" bölümündekiler için geçerlidir.
2. İstasyonlar aynı anda farklı emirlerde çalışabilir. Bir emir giyotin → bantlama → konveyör → paketleme sırasıyla gider.
3. FERP bu daldan silinir; `main` değişmez.
4. Paketleme ERPNext'te yalnız operasyondur; paket ve kılavuz stoktan düşmez.
5. Paket bölme: önce 2'lik, kalan 1'lik (1→1, 2→2, 3→2+1).
6. Vardiya ilk "İşe başla" ile açılır. Akış: İşe başla → istasyon kontrol listesi → günün emirleri → tek ana düğme.
7. Hurda yerine yeni kutu yapılmaz; emir sağlam adetle sürer. Rework hurda sayılmaz.
8. `fiziksel` kip ağa açıktır, PIN yok.

## Korunan
MQTT konuları ve yükleri, `CPP/*`, `Giyotin_kontrol/src/main.cpp`, `tests/test_contract_*`, `tests/test_mega_seal.py`, `tests/test_golden_replay.py`, `tests/fixtures/*`. Excel sayfa/sütunları silinmez. `logs/` elle değişmez. Hatta komutu yalnız Ertunga verir.

## ERPNext sözleşmesi (canlı kanıt: 24 Aralık, v16.62.0, 8081)
| Senaryo | Emir | Sonuç |
|---|---|---|
| 3 sağlam | MFG-WO-2026-00011 | 4 onaylı kart, Stock Entry 3, `Completed`, üretilen 3 |
| 2 sağlam + 1 hurda | MFG-WO-2026-00012 | `Completed`, üretilen 2, `process_loss_qty` 1; malzeme 3 kutu + 6 bant düştü |
| 3 hurda | MFG-WO-2026-00013 | Paketleme kartı reddedildi; `close_work_order` → `Closed` |

Kurallar:
- Emir onaylanınca operasyon başına 1 taslak Job Card oluşur. MES aynı taslağı doldurup onaylar, yeni kart açmaz.
- Karta yazılanlar: `time_logs=[{from_time,to_time,completed_qty}]`, `process_loss_qty = for_quantity - completed`, `mes_notification_id`. Kayıp yazılmazsa HTTP 417.
- Hurdadan sonraki Paketleme kartına da `for_quantity(3) - 2 = 1` yazılır; ERPNext bunu üst operasyonun kaybı sayıp kartı 2/0'a indirir.
- Aynı iş istasyonunda zaman çakışırsa HTTP 417. Saatler `YYYY-MM-DD HH:MM:SS` ve yereldir; başlangıç, önceki işin bitişinden önce olamaz.
- Kartlar operasyon sırasıyla onaylanır. Mamul girişi: `make_stock_entry(qty=emir adedi)`; şablon kaybı kendisi yazar.
- Bütün kutular hurdaysa: Paketleme kartı ve mamul girişi atlanır, emir `Closed` yapılır.
- Operasyon açıklaması `Paketleme`de satır satır adım listesidir. "Kutuyu koy" satırı kutu sayısı kadar tekrarlanır.
- REST ile emir açılırken `operations` satırları gönderilir; ERPNext BOM'dan kendisi almaz.

## MES veri sözleşmesi
```
state["stations"]["aktif"]    = {"kesim": oid, "bantlama": oid, "konveyor": oid, "paketleme": oid}
state["stations"]["orders"][oid] = {akis: 2, erp_iptal?, istasyon: {durum: bekliyor|basladi|bitti, adet, basladi_at, bitti_at, atlandi?}}
state["stations"]["oturum"][istasyon] = {vardiya, operator_id, tamam_at}
state["stations"]["kutular"][box_id]  = {order_id, durum, karar: ""|onay|hurda, okunan, beklenen, rework, ...}
state["stations"]["belirsiz"] = [{measure_id, at, order_id, durum: yeni|bekliyor|rework|yerlesti|yinelendi|hurda|fazla, box_id, neden: okunamadi|kuyruk_dolu}]
state["stations"]["paketler"][oid]    = [{no, boyut: 2|1, adim, adimlar, kutular, durum}]
```
- `workOrders.activeOrderId` yalnız konveyörün emridir. `start_work_order` konveyör başlarken çağrılır.
- Konveyör bitince çekirdek emri kapanır ve serbest kalır; ERPNext mamul girişi paketleme bitince gider.
- `akis: 2` taşımayan eski emirler listelenmez ve ERPNext'e bildirilmez.
- Emirdeki ERPNext alanları: `order["erpnext"] = {name, creation, bom_no, planlanan_baslangic, paketleme_adimlari: [...]}`.
- ERPNext bildirimi istasyon satırlarından türetilir (biten istasyon + `akis: 2`), ayrı bir çağrıya bağlı değildir. MES kapanıp açılsa da kayıp olmaz.
- Hepsi hurdaysa `orders[oid]["paketleme"] = {durum: bitti, adet: 0, atlandi: true}`.
- Her yazma `stations/kayit.py` `Kayit.kaydet` ile, `request_id` tekrar korumasıyla yapılır.
- OEE adetleri konveyör kararlarından gelir (`classification`, `count_in_oee`).

## Uçlar
| Uç | İş |
|---|---|
| `GET /api/v2/istasyonlar?istasyon=<id>` | `progress`: `order` (istasyonun aktif emri), `emirler` (günün listesi, `siradaki` istasyonla), `aktif`, `oturum` (basladi, tamam, adimlar), `ara_stok` |
| `POST /api/v2/istasyonlar/<id>/ise-basla`, `/kontrol` {adimlar}, `/basla` {order_id}, `/bitir` | dört istasyonda aynı; hepsinde `request_id` |
| `GET /api/v2/paketleme`, `POST /api/v2/paketleme/adim` {paket, adim} | paket adımları |
| `GET /api/v2/kalite` | kutular (`saglam, rework, hurda, bantta, bekliyor, belirsiz, rework_bekleniyor, uyusmazlik, bag_koptu`), `fazla`, `kuyruk`, `bitir_acik` |
| `POST /api/v2/kalite/karar` {order_id, box_id, karar: saglam/rework/hurda}, `/kalite/kayip` {order_id} | operatör kararı |

## Tuzaklar (her biri testli olacak)
- [x] `drop_queued_orders`: kesimi başlamış ama çekirdekte `queued` emir silinmez.
- [x] `kutulari_bagla`: yalnız konveyörün emrindeki kutular eşlenir.
- [x] `_consume_inventory_for_order`: ERPNext emri eski stoktan tamamlanmaz.
- [x] Giyotin izni `aktif["kesim"]`e bakar.
- [x] ERPNext iptali sahadaki her emirde işlenir.
- [x] Yeniden başlatmada istasyon emri ve yarım adım korunur.
- [x] Eski çevrimler yeni emirde sayılmaz.

## Faz kartları
**0 · Zemin.** Tohum operasyonlu BOM, canlı kanıt, yedek dal. Kapı: yukarıdaki tablo.

**1 · FERP ve paket emri temizliği.** Sil: `mes_web/ferp_*.py`, `mes_web/ferp_import/`, `docs/FERP_XLS/`, FERP belgeleri, `tests/test_mes_web_ferp_labels.py`, `tools/paket_emri_yukle.py`. Temizle: `oee_state.py`, `app.py`, `config.py`, `runtime.py`, başlatıcılar, `routes_ikiz.py`, ikiz `model.js`. SİM ve demo için sade `mes_web/ornek_emirler.json`. Kapı: `ferp` araması yalnız tarihî belgelerde sonuç verir; silinen testler aşağıda listelenir.

**2 · İstasyon çekirdeği.** `table.py`, `bridge.py`, `giyotin.py`, `bantlama.py`, `routes.py`, yeni `paketleme.py`; `oee_state.py` paket emri/station2 yolu çıkar. Uçlar: `ise-basla`, `kontrol`, `basla`, `bitir`, günün emir listesi. Kapı: iki emir aynı anda iki istasyonda, testle.

**3a · ERPNext.** `client.py`, `mapper.py`, `source.py`, `reporter.py`, `outbox.py`, `kapi.py`, `tools/erpnext_smoke.py`. İş sırası emir içinde kart1 → kart4 → mamul girişi/kapanış; bir işin hatası başka emri durdurmaz. Kapı: çift gönderim, kesinti, iptal, hurda, hepsi hurda.

**3b · Konveyör kalite.** `izleyici.py`, `routes_kutu.py`. Uyuşmazlık operatör seçmeden kapanmaz; belirsiz FIFO; fazla kutu emre yazılmaz; Mega kuyruğu 6. Kapı: 6 kutu, uyuşmazlık, belirsiz.

**4a · Ortak ekran, giyotin, bantlama, paketleme.** `kiosk-ortak.js`, `istasyon.*`. **4b · Konveyör kiosku.** `kiosk.*`. Kapı: tarayıcıda tam akış.

**5 · Ağ ve belgeler.** Başlatıcılar, ikiz, SİM, `AGENTS.md`, `kilit_denetimi.py`, mimari ve veri belgeleri. Kapı: `MISSING = 0`.

**6 · Kabul.** Demo kipinde uçtan uca, sonra hat listesi.

## Hat kabul listesi (Ertunga)
Açılış: ERPNext (8081) açıkken `cmd /c "Baslaticilar\MES Web.cmd" fiziksel erp`. Kiosk adresleri pencerede yazar. Windows Güvenlik Duvarı sorarsa özel ağ için izin verilir.
Emirler: 00008 kırmızı, 00009 sarı, 00010 mavi; hepsi 3 kutu.
- [x] Üç emir (00008-00010) dört istasyondan geçti; ERPNext'te 12 onaylı kart, 3 mamul girişi, üçü de `Completed`. 24 Aralık 14:31-15:08.
- [x] Toplu besleme ve fazla kutu: 00010'da 4 kutu geçti, dördüncüsü "fazla" sayıldı (S25).
- [x] Bir hurda (00008: 2 üretilen + 1 kayıp). Arıza ve teknisyen kapanışı (200 sn duruş, kullanılabilirlik düştü).
- [x] İki emir aynı anda: 00008 bantlamadan çıkmışken giyotin 00009 ve 00010'u kesti.
- [ ] Belirsiz/rework gerçek hatta denenmedi (yalnız demo).
- [ ] Performans hesabı: K28, karar bekliyor.

## İlerleme
| Faz | Durum | Not |
|---|---|---|
| 0 | Bitti | Kanıt tablosu yukarıda. 00004 ve 00006 kapatıldı; 00008-00010 açık örnek emirler |
| 1 | Bitti | FERP ve paket emri yolu çıktı |
| 2 | Bitti | Codex 8 bulgu verdi; 4'ü düzeltildi: yarım başlatma, izin + kontrol listesi, fazla kutunun OEE'si, tek yazımda eşleşme |
| 3a | Bitti | Canlı 4 senaryo geçti: tam, hurda, hepsi hurda, çift gönderim (`tools/erpnext_smoke.py`) |
| 3b | Bitti | Tarayıcıda uyuşmazlık, belirsiz ve rework denendi |
| 4a | Bitti | `kiosk-ortak.js`, `istasyon.*`; demo kipinde tarayıcıda tam akış |
| 4b | Bitti | `kiosk.*`; panelden emir yönetimi ERPNext kaynağında kapalı |
| 5 | Bitti | Ağ, başlatıcılar, kilit listesi, belgeler; ikiz bant rengini giyotinin emrinden alır. macOS başlatıcısı yalnız metin, macOS'te denenmedi |
| 6 | Hat kabulü geçti | `demo erp` provası geçti: 00018, 2 sağlam + 1 hurda, iki ERPNext kesintisi → 4 onaylı kart, tek mamul girişi, `Completed`. Codex'in 4 bulgusu düzeltildi. 459 test yeşil |

## Silinen testler
Faz 1 (FERP ve paket emri temizliği). Değişen beklenen değerler yalnız konveyör ürününün artık OEE'ye sayılmasından gelir.

| Dosya | Test | Neden |
|---|---|---|
| `test_mes_web_ferp_labels.py` | Dosyanın 15 testi | FERP etiketi, içe ve dışa aktarma silindi |
| `test_mes_web_oee_state.py` | `test_package_cycle_happy_path_counts_station2_final_product` | Paket çevrimi silindi |
| | `test_package_cycle_rejects_invalid_state_transitions` | Paket çevrimi silindi |
| | `test_package_cancelled_cycle_does_not_count_in_oee` | Paket çevrimi silindi |
| | `test_package_start_blocks_when_target_completed` | Paket çevrimi silindi |
| | `test_sample_work_order_pool_imports_all_variants` | FERP'li örnek havuzu silindi; yerine `test_sample_orders_file_imports_three_box_orders` |
| `test_mes_web_kiosk_app.py` | `test_kiosk_package_endpoints_complete_station2_final_product` | Uçlar silindi |
| | `test_kiosk_package_endpoint_error_codes_are_explicit` | Uçlar silindi |
| | `test_kiosk_bootstrap_exposes_package_recipe_and_station_buffer_warning` | Paket paneli silindi |
| | `test_kiosk_package_panel_uses_next_package_recipe_while_component_order_is_active` | Paket paneli silindi |
| | `test_kiosk_package_start_requires_package_recipe_in_active_order` | Paket paneli silindi |
| | `test_work_order_folder_reload_skips_slow_ferp_label_validation` | FERP doğrulaması silindi; yerine `test_work_order_reload_loads_sample_orders_file` |
| `test_mes_web_config.py` | `test_default_work_order_source_prefers_ferp_import_folder`, `test_default_ferp_paths_point_to_docs_folder`, `test_work_order_source_env_override_wins_over_ferp_import_default` | FERP yolları silindi; yerine `MES_WEB_ORNEK_EMIRLER` için iki test |
| `test_erpnext_source.py` | `test_package_loader_sends_only_packages_and_keeps_erp_queue` | `tools/paket_emri_yukle.py` silindi |
| `test_renk_kirilimi.py` | `test_karisik_renkli_paket_yalniz_genel_toplama_girer` | Karışık renkli paket kalmadı |
| `test_kesim_emir_secimi.py` | `test_paket_emri_dogrudan_istekle_baslatilamaz` | Paket emri kalmadı |

Kutu emriyle yeniden yazılan ya da adı değişenler: `test_import_work_orders_maps_production_fields`, `test_pickplace_done_counts_conveyor_item_in_oee`, `test_conveyor_item_outside_shift_moves_order_to_pending_without_oee_count`, `test_kiosk_bootstrap_shows_conveyor_item_as_quality_candidate_and_counts_it`, `test_kalite_karari_kutunun_rengine_yazilir`, `test_kesim_sirasi_kuyruk_sirasiyla_emir_bilgilerini_verir`, `test_poll_keeps_active_file_and_unlisted_erp_orders`.

Faz 2 ve 3b: `test_stations_kalite.py` yeniden yazıldı. Otomatik hurda, `kapat-eksik` ucu, iptalde kendiliğinden kapanma ve tampon düşme testleri çıktı; o davranışlar artık yok. Yerlerine operatör kararı, belirsiz/rework, fazla kutu, kuyruk ve kayıp testleri geldi. `test_erpnext_source.py`de tek aktif emir iptali testi yerine sahadaki bütün emirlerin iptali sınanır.

Faz 3a: `kapi.py` ve `hooks.report` silindi, bildirim istasyon satırlarından türetiliyor.
- `test_erpnext_hooks.py`: `test_gercek_closes_and_reports_once`, `test_sim_closes_without_report`, `test_no_active_order_raises_and_reports_nothing`, `test_race_with_other_active_order_changes_nothing`, `test_gercek_reports_accepted_order`, `test_sim_never_calls_report`, `test_health_answers_within_one_second_while_report_is_slow`, `test_empty_hooks_do_nothing`.
- `test_erpnext_reporter.py` yeniden yazıldı; `test_partial_close_retries_only_close_after_server_failure` ve `test_rereport_of_corrupt_job_returns_a_controlled_error` çıktı.
- `test_kapi_denetimi.py`: `test_only_kapi_calls_hooks_report` ve `test_kapi_still_gates_sim` yerine yazma ve SİM kapısı denetimleri geldi.

## Kapı usulü
Tam test yeşil → Codex incelemesi (`gpt-6.2-sol`, medium, salt okunur) → commit. Birleştirme: hat kabulünden sonra `atolye-mes-v2`.
