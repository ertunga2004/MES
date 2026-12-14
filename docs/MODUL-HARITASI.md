# Modul Haritasi: nerede ne var

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7); `atolye-mes-v2` Faz 1 eklemeleri 2026-12-11 (B1.4, B1.5, B1.8). Satir numaralari B0.7 koduna goredir; Faz 1 cekirdek ekleri (`oee_state.py`, `app.py`, `runtime.py`, `config.py`, `excel_runtime.py`) sonraki satirlari kaydirdi.
Buyuk resim icin once [architecture.md](architecture.md) okuyun.

## 1. Repo kok dizini

| Klasor / dosya | Ne | Kim calistirir / okur |
|---|---|---|
| `mes_web/` | Ana uygulama (Python, FastAPI) | `python -m mes_web`, yalniz baslatici uzerinden |
| `CPP/mega.cpp` | Arduino Mega firmware'i (3098 satir). Fiziksel karar | Karta Arduino IDE / PlatformIO ile yuklenir |
| `CPP/esp32.cpp` | ESP32 seri <-> MQTT koprusu (365 satir) | Karta yuklenir |
| `Giyotin_kontrol/` | Giyotin Nano firmware'i (`src/main.cpp`) + PC araci (`pc_app/`) | `Baslaticilar/Giyotin Kontrol.cmd` |
| `raspberry/` | Kamera gozlemcisi. Kullanilmiyor, dokunulmaz | `Baslaticilar/Raspberry *.cmd` |
| `Baslaticilar/` | Tikla-calistir dosyalari | Kullanici |
| `tests/` | `unittest` testleri (B0.7: 15 dosya, 200 test; atolye-v2 2026-12-11: 28 dosya, 305 test; guncel sayi icin testi calistirin, N hic azalmaz) | `python -m unittest discover -s tests` |
| `tools/check_launchers.py` | Baslatici zincirini calistirmadan kontrol eder | `python tools/check_launchers.py` -> `MISSING = 0` |
| `docs/` | Belgeler; `docs/FERP_XLS/` kodun okudugu sablonlar | Insan + kod |
| `MES_Konveyor_Veritabani_Sablonu.xlsx` | Gunluk Excel'in sablonu; `0_Tanimlamalar` ana veri sayfasini tasir | `mes_web/config.py:101-106`, `mes_web/masterdata.py:341-348` |
| `logs/` | Git disi. Gercek uretim verisi: gunluk Excel'ler, `oee_runtime_state.json`, `ferp_exports/` | mes_web yazar. Silmeyin, tasimayin |

## 2. `mes_web/` dosya dosya

Cagri zinciri: `__main__` -> `app` -> (`config`, `store`, `runtime`, `oee_state`, `masterdata`, `ferp_xls_export`, `command_policy`, `windows_asyncio`); `runtime` -> (`excel_runtime`, `mqtt_runtime`, `oee_state`, `store`); `excel_runtime` -> `workbook_schema_validator` (bayrakla); `masterdata` -> `masterdata_validator` (bayrakla); `oee_state` -> (`parsers`, `ferp_labels`); `ferp_xls_export` -> `ferp_export`.

| Dosya | Satir | Ne yapar | Ana ogeler (dosya:satir) | Kim cagirir | Neye dokunur |
|---|---|---|---|---|---|
| `__main__.py` | 30 | Uvicorn'u baslatir | `main` `:18-26`; Windows olay dongusu ayari `:7-15` | Baslatici (`python -m mes_web`) | - |
| `__init__.py` | 5 | Surum `0.1.0` | - | - | - |
| `config.py` | 230 | Tum ayarlar; ortam degiskenleri | `ALLOWED_PRESET_COMMANDS` `:11-23`; `AppConfig` `:45-82`; dosya yollari `:84-173`; MQTT konulari `topics` `:175-189`; `from_env` `:191-230` | Her modul | Ortam degiskenleri (okur) |
| `app.py` | 2388 | Web sunucusu: sayfalar, REST uclari, WebSocket; kiosk/teknisyen ekran verisini kurar | Modul duzeyi tekiller `:22-26`; `_build_kiosk_snapshot` `:566-730`; `_build_technician_snapshot` `:863-943`; `create_app` `:944-2386`; `app` `:2388` | `__main__` | `oee_state`, `store`, MQTT yayini, Excel kuyrugu, FERP ciktisi |
| `runtime.py` | 145 | Baslangic/bitis ve 1 sn'lik bekci dongusu; WebSocket yayin merkezi | `SnapshotHub` `:17-71` (250 ms birlestirme); `RuntimeService.start` `:100-121`; `_watchdog_loop` `:131-145` | `app.py` (`on_startup`) | Durum dosyasi, Excel, MQTT |
| `mqtt_runtime.py` | 191 | MQTT istemcisi: abone olur, gelen mesaji dagitir, komut yayinlar | `start` `:35-58`; `_on_connect` (abonelik) `:70-80`; `_on_message` `:99-182`; `publish_command` `:184-191` | `runtime.py` | `store`, `oee_state`, Excel kuyrugu |
| `parsers.py` | 371 | Ham metni sozluge cevirir | `normalize_identifier` (`0`/`-` bos) `:41-45`; `parse_status_line` `:124`; `parse_bridge_status_line` `:149`; `parse_mega_event_from_log` `:172-233`; vision `:236-301`; tablet `:311-371` | `store`, `oee_state`, `excel_runtime` | - |
| `oee_state.py` | 5759 | Canli durumun beyni: urun, vardiya, ariza, bakim, yardim cagrisi, is emri, depo, paketleme, OEE | Bolum haritasi asagida (bolum 3) | `runtime`, `app`, `mqtt_runtime` | `logs/oee_runtime_state.json` |
| `store.py` | 1388 | Panel icin bellekteki goruntu; baglanti sagligi; komut izinleri | `DashboardStore` `:178`; `refresh_oee_runtime_state` `:564-974`; `apply_status_line` `:1007`; `apply_log_line` `:1092`; `apply_heartbeat` `:1123-1128`; `command_permissions` `:1249-1268`; `get_dashboard_snapshot` `:1284` | `app`, `runtime`, `mqtt_runtime` | Yalniz bellek (durum dosyasini okur) |
| `excel_runtime.py` | 1857 | Gunluk Excel'e yazan arka plan is parcacigi | Sutun listeleri `:28-90`; `SHEET_COLUMNS` `:100-111`; `EVENT_TYPE_IDS` `:115-149`; `WorkbookProjector` `:335-1188`; `ExcelRuntimeSink` `:1190-1857`; `_worker` `:1302-1398` | `runtime`, `mqtt_runtime`, `app` | `logs/MES_Konveyor_Veritabani_GG-AA-YYYY.xlsx` |
| `masterdata.py` | 405 | Operator, istasyon, ariza nedeni, bakim adimi listelerini `0_Tanimlamalar` sayfasindan okur | Varsayilanlar `:20-52`; kaynak dosya secimi `:341-348`; `load_kiosk_masterdata` `:387-405` | `app` | Excel (okur) |
| `masterdata_validator.py` | 295 | `0_Tanimlamalar` icin salt okunur kontrol raporu | `validate_masterdata_source` `:62` | `masterdata` (bayrak `MES_MASTERDATA_VALIDATION_ENABLED`, varsayilan kapali) | - |
| `workbook_schema_validator.py` | 197 | Gunluk Excel sayfa/sutun kontrolu, salt okunur | `EXPECTED_SHEETS` `:17`; `validate_workbook_schema` `:32` | `excel_runtime` (bayrak `MES_WORKBOOK_SCHEMA_VALIDATION_ENABLED`, varsayilan kapali) | - |
| `ferp_labels.py` | 256 | FERP etiket sozlugunu `docs/FERP_XLS/ferp_labels.xlsx`'ten okur | `validate_label_payload` `:193` | `oee_state` (is emri iceri aktarma), `ferp_export` | Excel (okur) |
| `ferp_export.py` | 495 | FERP JSON paketi kurar | `build_ferp_export_package` `:429`; `write_ferp_export_package` `:481` | Yalniz testler ve `ferp_xls_export` (yardimci fonksiyonlar). Calisan uygulama JSON paketini cagirmaz | - |
| `ferp_xls_export.py` | 367 | Is emri kapaninca FERP XLS dosyalari yazar | `write_work_order_xls_export` `:335`; `write_seeded_ferp_examples` `:314` | `app.py:953-974` | `logs/ferp_exports/` |
| `command_policy.py` | 5 | `__reset_counts__` yerel komut mu? | `is_local_only_command` `:4-5` | `app.py` | - |
| `windows_asyncio.py` | 63 | Windows'ta kopan WebSocket gurultusunu susturur | `install_windows_connection_reset_filter` `:9` | `app.py:1078` | - |
| `requirements.txt` | 6 | fastapi, httpx, uvicorn, websockets, paho-mqtt, openpyxl (ust sinir `<1.0` vb.) | - | Kurulum | - |
| `ferp_import/ferp_work_orders.json` | - | Saha testi is emirleri (FERP etiketli). Varsayilan is emri klasoru budur | - | `config.py:115-123`, `runtime.py:107` | - |
| `work_orders/sample_work_orders.json` | - | Ornek is emri havuzu; `ferp_import/` yoksa kullanilir | - | Test `tests/test_mes_web_oee_state.py` | - |
| `stations/table.py` | 104 | atolye-v2: istasyon tablosu (`kesim`, `bantlama` + builtin `konveyor`, `paketleme`) ve olay tablosu 40-51 (`OLAYLAR`) | `STATIONS`, `OLAYLAR`, `station_event_type_ids`, `validate_table` | `excel_runtime` (`EVENT_TYPE_IDS`'e ekler), `stations/*` | - |
| `stations/kayit.py` | 103 | atolye-v2 kayit kapisi (kilitli): Excel'e yazan TEK yer | `Kayit.kaydet(olay, uygula=None)`: kilit altinda `stations.events` (son 200) + Excel `1_Olay_Logu` tek satir; `request_id` tekligi | `stations/bridge.py` | `state["stations"]`, Excel kuyrugu |
| `stations/bridge.py` | 255 | atolye-v2 istasyon is emri yasam dongusu | `basla`, `kesim_say`, `kutu_say`, `bitir`, `progress`; eylemler `basla_kaydi`, `bitir_kaydi`, `kesim_kaydi` (izinsiz UP kaydedilir, sayilmaz), `kutu_bitti_kaydi`; `MAX_ORDERS=50` | `stations/routes.py`; B5.4 `stations/giyotin.py` (`kesim_kaydi`) | Kesim "Basla" main `start_work_order` cagirir |
| `stations/routes.py` | 83 | atolye-v2 tablet sayfasi ve uclari | `build_station_router` | `app.py` (`include_router`, tek satir) | - |
| `erpnext/kapi.py` | 44 | atolye-v2 Atolye prizi (kilitli): SIM kapisi + eksik uretimle kapama | `rapor_ver(result, config)`, `kapat_kisa(manager, reason, expected_order_id=, config=, sink=)` (yaris korumali, idempotent) | `app._erpnext_report`; B2.8 ve ogrenci kodu (`kapat_kisa`) | `close_active_work_order_short`, `hooks.report` |
| `erpnext/hooks.py` | 35 | atolye-v2 ERPNext kancalari; bos uygulama (ogrenci B3.x doldurur) | `poll(manager, config)`, `report(result, config)` | `runtime._erpnext_loop` (`asyncio.to_thread`; kip `sim` iken baslamaz), yalniz `kapi.rapor_ver` (`asyncio.to_thread` icinde; kip `sim` iken cagrilmaz) | - |

Not: `mes_web/db/` ve `mes_web/integration/` klasorleri Ertunga'nin diskinde yalniz `.pyc` dosyalari olarak durabilir (SQL denemesinden kalan). Git'te yoktur, kod bunlari kullanmaz.

### 2.1 Statik ekranlar (`mes_web/static/`)

| Dosya | Satir | Adres | Ne |
|---|---|---|---|
| `index.html`, `app.js`, `styles.css` | 327 / 2158 / 1359 | `/` | Yonetim paneli: Operasyon, Is Emirleri, OEE sekmeleri; komut paneli |
| `kiosk.html`, `kiosk.js`, `kiosk.css` | 158 / 1052 / 679 | `/kiosk/{device_id}` | Operator ekrani (tablet/telefon) |
| `technician.html`, `technician.js`, `technician.css` | 83 / 437 / 367 | `/technician/{device_id}` | Teknisyen cagri ekrani |
| `istasyon.html`, `istasyon.js` | 26 / 61 | `/istasyon/{kesim,bantlama}` | atolye-v2 istasyon tableti iskeleti (Basla / Isi bitir); tasarim B2.1-B2.2 |

### 2.2 REST ve WebSocket uclari

Hepsi `mes_web/app.py` icinde. `{module_id}` her zaman `konveyor_main` (`mes_web/config.py:48`); baska deger 404 doner (`app.py:976-978`).

| Yontem | Yol | Satir | Ne yapar | Ekran |
|---|---|---|---|---|
| GET | `/health` | `:1085` | Saglik | - |
| GET | `/`, `/kiosk/{device_id}`, `/technician/{device_id}` | `:1089`, `:1100`, `:1113` | HTML sayfalari | - |
| GET | `/api/modules` | `:1126` | Modul listesi | panel |
| GET | `/api/modules/{id}/dashboard` | `:1130` | Panel goruntusu | panel |
| GET | `/api/modules/{id}/kiosk/bootstrap?device_id=` | `:1137` | Kiosk ilk veri | kiosk |
| GET | `/api/modules/{id}/technician/bootstrap?device_id=` | `:1145` | Teknisyen ilk veri | teknisyen |
| POST | `.../kiosk/register` | `:1153` | Cihaz/operator kaydi | kiosk |
| POST | `.../kiosk/shift/start`, `.../kiosk/shift/stop` | `:1181`, `:1227` | Acilis / kapanis kontrol listesini acar | kiosk |
| POST | `.../kiosk/maintenance/complete` | `:1273` | Listeyi bitirir; vardiyayi baslatir veya kapatir | kiosk |
| POST | `.../kiosk/fault/start` | `:1337` | `stop` yayinlar, ariza + teknisyen cagrisi acar | kiosk |
| POST | `.../kiosk/fault/clear` | `:1440` | Arizayi kapatir | kiosk |
| POST | `.../kiosk/help/request` | `:1471` | Yardim cagrisi | kiosk |
| POST | `.../technician/requests/{id}/acknowledge`, `.../resolve` | `:1515`, `:1559` | Cevapla / Tamamla | teknisyen |
| POST | `.../kiosk/system/start` | `:1620` | `start` yayinlar | kiosk |
| POST | `.../kiosk/work-orders/start` | `:1647` | Is emri baslat (vardiya acik olmali `:1652-1653`) | kiosk |
| POST | `.../kiosk/work-orders/accept-active` | `:1724` | Aktif emri kabul; FERP XLS yazar | kiosk |
| POST | `.../kiosk/packages/start`, `/finish`, `/quality` | `:1756`, `:1790`, `:1821` | Paketleme cevrimi (station2) | kiosk |
| POST | `.../kiosk/quality/override` | `:1864` | Son 5 urunde kalite duzeltme | kiosk |
| POST | `.../commands` | `:1904` | Preset veya elle komut yayinlar; `__reset_counts__` yerel | panel |
| POST | `.../oee/control` | `:1945` | Vardiya secimi, hedef, cevrim, planli durus, vardiya baslat/bitir | panel |
| POST | `.../oee/quality-override` | `:1972` | Kalite duzeltme | panel |
| POST | `.../work-orders/import` | `:2002` | JSON govdeden is emri yukler (arayuzde dugmesi yok) | - |
| POST | `.../work-orders/reload` | `:2028` | Klasordeki en yeni JSON'u yukler | panel |
| POST | `.../work-orders/tolerance`, `/reorder`, `/start`, `/accept-active`, `/rollback-active`, `/reset`, `/inventory/remove` | `:2058`-`:2273` | Is emri yonetimi | panel |
| WS | `/ws/modules/{id}` | `:2358` | Mesaj tipi `dashboard_snapshot` | panel |
| WS | `/ws/modules/{id}/kiosk/{device_id}` | `:2275` | Mesaj tipi `kiosk_snapshot` | kiosk |
| WS | `/ws/modules/{id}/technician/{device_id}` | `:2314` | Mesaj tipi `technician_snapshot` | teknisyen |

Bu yollar ve mesaj tipleri dokunulmaz sozlesmenin parcasidir (D7, [mqtt-topics.md](mqtt-topics.md) bolum 6).

atolye-v2 uclari (`mes_web/stations/routes.py`, `app.py`'ye `include_router` ile baglanir):

| Yontem | Yol | Ne yapar |
|---|---|---|
| GET | `/istasyon/{station_id}` | Tablet sayfasi; yalniz `kesim`, `bantlama` (digerleri 404) |
| GET | `/api/v2/istasyonlar` | Istasyon listesi, `vardiya_acik`, aktif emir ozeti (`durum`, `adet`, `minimum`, `fazla`, `bitir_acik`), `ara_stok`, `sirada` |
| POST | `/api/v2/istasyonlar/{id}/basla` | `request_id` zorunlu. Vardiya kapali: 409 `VARDIYA_KAPALI`; bantlama kesim bitmeden: 409 `KESIM_BITMEDI`. Kesimde aktif emir yoksa `order_id`'yi baslatir. Olay 46 |
| POST | `/api/v2/istasyonlar/{id}/bitir` | Minimum altinda 409 `MINIMUM_ALTINDA`. Olay 47 (ERP kapisi) |
| GET | `/api/v2/olaylar?after=` | `stations.events` (yalniz gercek; SIM ayri surectir) |

Kesim sayisi icin HTTP ucu yoktur: kesimi giyotin sayar (B5.4 -> `bridge.kesim_kaydi`). Is emri onay uclarinin (`.../accept-active`, iki yer) cevabina `erpnext_report` anahtari eklendi (B1.5).

## 3. `oee_state.py` bolum haritasi (5759 satir)

| Satir | Bolum | Icinde ne var |
|---|---|---|
| 1-44 | Sabitler | `SHIFT_PRESETS` (A 08-16, B 16-00, C 00-08) `:26-30`; is emri durumlari `:32-33`; trend araligi 30 sn `:34`; `OPERATIONAL_STATES` `:36-42` |
| 45-235 | Varsayilan durum | `default_work_order_state` `:60`; `default_station1_state` `:99`; `default_station2_state` `:122`; `default_runtime_state` (surum 6) `:154-235` |
| 238-384 | Yardimcilar | Sayi, sure (ms), saat, vardiya penceresi |
| 385-737 | Bakim, yardim, cihaz, ariza | Kontrol listesi ve oturum normallestirme; `_active_fault_duration_ms` `:673`; `_refresh_operational_state` `:687-698` |
| 738-1152 | Is emri kalemleri ve depo | Renk eslestirme, kalem (requirement), malzeme, operasyon normallestirme |
| 1153-1282 | Paket emri ve FERP iceri aktarma | `_validate_package_work_order` `:1169`; `_is_package_work_order` `:1200-1209`; `_prepare_work_order_import_row` `:1236` |
| 1283-1463 | Is emri satiri | `_normalize_work_order_row`: kabul edilen tum alan adlari (FERP `lbl...` dahil) |
| 1466-1599 | Depo geri doldurma | Hurda haric tamamlanan urunu depoya alma `:1490`; yeniden kullanilan kimlik temizligi `:1569` |
| 1600-1793 | **Durum sekli** | `ensure_runtime_state_shape`: dosya her okunup yazildiginda calisir, tanimadigi anahtari siler ([data-model.md](data-model.md) bolum 2) |
| 1796-2054 | Ariza kapatma, istasyonlar | `_close_active_fault` `:1801-1842`; `_record_station1_transfer` `:1974-2007`; v5 goc `:2010` |
| 2055-2365 | Is emri ve depo islemleri | Satir esitleme `:2110`; `_persist_work_order_metrics` `:2135`; depoya alma/cikarma |
| 2366-2528 | Paketleme sayimi | `_recompute_station2_package_counts` (OEE sayaclari) `:2407-2432`; `_mark_work_order_pending_approval_if_ready` `:2494-2526` |
| 2529-2722 | Urunu is emrine yonlendirme | `_consume_inventory_for_order` `:2543`; `_route_station1_transfer_to_active_component_work_order` `:2654-2692`; `_recompute_item_counts` `:2695` |
| 2723-2968 | Kuyruk ve vision yardimcilari | Kuyruk basi, vision sagligi |
| 2969-3107 | **OEE hesabi** | `build_live_snapshot` ([OEE.md](OEE.md)) |
| 3109-3199 | Trend | `_append_oee_trend_snapshot` `:3123-3170` (en fazla 120 satir) |
| 3200-3314 | Is emri metrikleri | `build_work_order_snapshot` |
| 3315-3499 | Vardiya ve urun tamamlama | `_start_shift_runtime` `:3342-3400`; `_stop_shift_runtime` `:3403-3413`; `_complete_runtime_item` `:3416-3497` |
| 3500-3575 | Dosya okuma/yazma | Kilit, 6 deneme; `read_runtime_state_file` `:3527`; `write_runtime_state_file` `:3547` |
| 3576-5759 | `OeeRuntimeStateManager` sinifi | Asagidaki tablo |

`OeeRuntimeStateManager` metotlari (hepsi kilitli calisir, `_state_locked` `:3567-3573`):

| Metot | Satir | Ne |
|---|---|---|
| `deactivate_active_shift_on_startup` | 3609 | Acilista acik vardiyayi kapatir |
| `apply_control` | 3623 | Panel OEE ayarlari, vardiya baslat/bitir |
| `register_kiosk_device` | 3728 | Cihaz kaydi |
| `begin_maintenance_session`, `complete_maintenance_session` | 3763, 3854 | Acilis/kapanis kontrol listesi |
| `start_manual_fault`, `clear_manual_fault` | 3953, 4014 | Kiosk arizasi |
| `request_help`, `acknowledge_help_request`, `resolve_help_request` | 4029, 4127, 4173 | Teknisyen cagrisi |
| `apply_kiosk_quality_override` | 4247 | Kiosk kalite duzeltme (son 5 urun) |
| `import_work_orders`, `import_work_orders_from_file` | 4305, 4415 | Is emri yukleme |
| `reorder_work_orders`, `set_work_order_tolerance` | 4442, 4470 | Sira, tolerans |
| `start_work_order` | 4486 | Is emri baslat (tek aktif kural `:4506-4507`) |
| `start_package_cycle`, `finish_package_cycle`, `finalize_package_cycle_quality`, `cancel_package_cycle` | 4579, 4657, 4683, 4750 | Paketleme |
| `accept_active_work_order`, `rollback_active_work_order`, `reset_work_orders` | 4776, 4825, 4969 | Is emri kapatma / geri alma / sifirlama |
| `reset_runtime_counts`, `remove_inventory_stock` | 5018, 5060 | Sayac sifirlama, depodan dusme |
| `apply_mega_log` | 5130 | Mega olaylari (bkz. [architecture.md](architecture.md) bolum 4) |
| `apply_quality_override` | 5326 | Panel kalite duzeltme |
| `apply_early_pick_request`, `apply_vision_*` | 5458-5688 | Kamera olaylari (kamera kullanilmiyor) |
| `apply_tablet_fault_log` | 5689 | Eski tablet ariza satiri |
| `tick` | 5735 | Bekci dongusu: vision sagligi, 30 sn'lik trend |

## 4. `app.py` bolum haritasi (2388 satir)

| Satir | Bolum |
|---|---|
| 1-27 | Iceri aktarma ve **modul duzeyi tekiller**: `config`, `store`, `hub`, `runtime_service`, `oee_state_manager` (`:22-26`). Modul iceri aktarilinca olusur |
| 29-472 | Kiosk icin yardimcilar: katalog, renk etiketi, is emri / malzeme / paket paneli projeksiyonu |
| 473-730 | Kiosk buyuk dugmesi (`_kiosk_big_action` `:501`) ve `_build_kiosk_snapshot` `:566-730` |
| 731-943 | Teknisyen ekrani projeksiyonu, `_build_technician_snapshot` `:863-943` |
| 944-1075 | `create_app` ic yardimcilari: FERP cikti `:953-974`, kiosk aktoru `:991-1022`, paket hata kodlari `:1049-1074` |
| 1076-1084 | `@app.on_event("startup")`, `("shutdown")` (eski API) |
| 1085-1151 | Sayfalar ve okuma uclari |
| 1153-1903 | Kiosk ve teknisyen yazma uclari |
| 1904-2001 | Komut, OEE kontrol, kalite duzeltme |
| 2002-2273 | Is emri yonetimi |
| 2275-2386 | Uc WebSocket |
| 2388 | `app = create_app()` |

## 5. `excel_runtime.py` bolum haritasi (1857 satir)

| Satir | Bolum |
|---|---|
| 28-111 | Sayfa sutun listeleri ve `SHEET_COLUMNS` |
| 113-151 | Kimlik tablolari: kaynak, renk, olay tipi (`EVENT_TYPE_IDS` 2-34), karar kaynagi, Mega durumu |
| 155-328 | Olay -> istasyon numarasi `:155-182`, OEE kapsami `:185-198`, Turkce etiketler |
| 335-1188 | `WorkbookProjector`: her girdi tipini satirlara cevirir. `consume_tablet_log` `:594`, `consume_system_oee_log` `:654`, `consume_kiosk_event` `:741`, `consume_mega_log` `:835`, `consume_vision_event` `:1089` |
| 1190-1301 | `ExcelRuntimeSink`: `record_*` metotlari yalniz kuyruga atar |
| 1302-1398 | `_worker`: dosyayi bir kez acar, kuyrugu toplu (25 kayit / 1 sn) isler, her toplu iste tum dosyayi kaydeder |
| 1400-1471 | Eski sayfa adlarini tasima, bozuk dosyayi arsivleme |
| 1473-1699 | Durumdan sayfa esitleme: `7_Is_Emirleri`+`8_Depo_Stok` `:1473`, `5_OEE_Anliklari` `:1559`, `3_Arizalar` `:1600`, `9_Bakim_Kayitlari` `:1644` |
| 1700-1857 | Satir yazma, stil kopyalama, filtre |

## 6. `tests/` neyi kapsar

B0.7 tabaninda 200 test (`def test_` sayimi); asagidaki tablo o tabandir, atolye-v2 eklemeleri tablonun altinda. Komut: `python -m unittest discover -s tests` (desen vermeyin).

| Dosya | Test | Kapsar |
|---|---|---|
| `test_mes_web_oee_state.py` | 57 | Varsayilan durum, v5 gocu, vardiya, OEE formulu (planli durus, hedef kipi, %100 tavan), istasyon 1 transferi OEE disi, paketleme cevrimi, kalite duzeltme, is emri (iceri aktarma, tolerans, karisik renk, geri alma, depo), kontrol listesi sureleri, ariza, yardim cagrisi |
| `test_mes_web_excel_runtime.py` | 30 | Olay -> sayfa satirlari, kalite duzeltmenin satira yansimasi, is emri/OEE/ariza/bakim sayfalari, bozuk dosyadan kurtulma, sema dogrulayici bayragi |
| `test_mes_web_store.py` | 25 | Panel sayaclari, kalp atisi zaman asimi, komut izinleri (`full_live`, `preset_live`, `read_only`), durum dosyasindan OEE, kalite duzeltme listesi, is emri projeksiyonu |
| `test_mes_web_kiosk_app.py` | 15 | Kiosk uclari: kayit, vardiya, ariza (`stop` yayini), teknisyen, sistem baslat, paket uclari, sira disi baslatmada sebep |
| `test_mes_web_ferp_labels.py` | 15 | FERP etiket sozlugu, etiketli is emri iceri aktarma, FERP JSON/XLS ciktisi, kabulde FERP ciktisi |
| `test_mes_web_parsers.py` | 12 | Durum, kopru, Mega olaylari, vision, tablet satirlari, renk |
| `test_masterdata_validator.py` | 11 | `0_Tanimlamalar` dogrulayici |
| `test_workbook_schema_validator.py` | 8 | Excel sema dogrulayici |
| `test_mes_web_config.py` | 7 | Varsayilanlar (`full_live` dahil), istemci kimligi, yollar |
| `test_raspberry_tracker.py`, `test_raspberry_config.py` | 7, 3 | Kamera gozlemcisi (kod duruyor) |
| `test_mes_web_app.py` | 3 | Windows soket gurultu filtresi |
| `test_mes_web_command_policy.py` | 3 | `__reset_counts__` yerel |
| `test_mes_web_main.py` | 3 | Windows olay dongusu ayari |
| `test_mes_web_runtime.py` | 1 | Baslangicta is emri durumunun Excel'e gitmesi |

atolye-v2 Faz 1 test dosyalari: `test_contract_topics.py`, `test_mqtt_ingest_routing.py`, `test_mega_seal.py` (B1.2), `test_golden_replay.py` (B1.3), `test_ortam_izolasyonu.py` (T0), `test_stations.py` (18) ve `test_stations_kayit.py` (4) (B1.4, F1.4, F1.5), `test_erpnext_hooks.py` (B1.5, F1.1, F1.2, F1.9; 16), `test_fake_cihazlar.py` (B1.8 ve eki, 11), kilitli `test_hurda_prizi.py` (P-hurda, 5) ve `test_stations_raylar.py` (ray iskeleti, 4), kilitli denetimler `test_kapi_denetimi.py` (4) ve `test_stations_table.py` (4) (F1.2, F1.3). `test_mes_web_kiosk_app.py` 16 (S21 regresyonu). Toplam: `v2-taban` 292, B1.8 eki sonrasi 296, P-hurda sonrasi 300, ray iskeleti ve denetim ikinci turu sonrasi 305 test.

Testlerin kapsamadigi: `CPP/*`, `static/*.js`, baslaticilar, `Giyotin_kontrol/`, Excel worker'in gercek dosya kilidi davranisi. `atolye-mes-v2`'de testler gercek `logs/`'a yazmaz ve aga cikmaz (`tests/ortam_izolasyonu.py`, [BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) S1); `main`'de S1 suruyor.

## 7. `Baslaticilar/` ve `tools/`

| Dosya | Ne yapar | Kanit |
|---|---|---|
| `MES Web.cmd` | Tek MES baslaticisi. Kipsiz: `ps1/Start-MesApp.ps1 -App mes_web -OpenBrowser`; kipli: `ps1/Start-MesKip.ps1 -Kip <kip>` | `Baslaticilar/MES Web.cmd:15-19` |
| `MES Web.command` | macOS karsiligi, ayni kipler | `Baslaticilar/MES Web.command` |
| `ps1/Start-MesApp.ps1` | Uygulama katalogu (mes_web, giyotin, raspberry). mes_web icin `MES_WEB_HOST=0.0.0.0`, port 8080 | `Baslaticilar/ps1/Start-MesApp.ps1:140-165` |
| `ps1/Start-MesKip.ps1` | `demo` / `izle` / `fiziksel` ortam degiskenlerini kurar; `.venv` ister | `Baslaticilar/ps1/Start-MesKip.ps1:15-58` |
| `ps1/Install-Desktop-Shortcuts.ps1` | Masaustu kisayollari | - |
| `Giyotin Kontrol.cmd` | `Giyotin_kontrol/pc_app/cli.py` | Katalog `Start-MesApp.ps1:166-173` |
| `Raspberry *.cmd` | Kamera gozlemcisi araclari (kullanilmiyor) | - |
| `Ethernet mod/MES_Modu.cmd`, `Ev_Modu.cmd` | Atolye agi / ev agi ayari (yonetici izni) | - |
| `tools/check_launchers.py` | Her baslaticinin gosterdigi dosya var mi; `.command` calistirilabilir mi | `tools/check_launchers.py:1-10` |
| `tools/fake_mega.py` | atolye-v2 B1.8: sahte Mega. B1.3 altin fixture sablonundan ENQ / RELEASED / PICKPLACE_DONE; `--renkler`, `--ilk-id`, `--kok`, `--kuru`; 127.0.0.1 (SIM kabulunde `broker.emqx.io` yalniz `sau/iot/sim/` koku ile) | `tests/test_fake_cihazlar.py` |
| `tools/fake_giyotin.py` | atolye-v2 B1.8: sahte giyotin. `<kok>/cmd` `IZIN\|1` / `IZIN\|0`, 5 sn bekci; Enter = `BTN\|n`, `DOWN\|n`, `UP\|n`; `--kok sau/iot/sim/giyotin`; 127.0.0.1 (SIM kabulunde `broker.emqx.io` yalniz `sau/iot/sim/` koku ile) | `tests/test_fake_cihazlar.py` |

Kip farklari (`Start-MesKip.ps1`):

| Kip | Adres | Broker | Komut | Excel | Durum dosyasi |
|---|---|---|---|---|---|
| (bos) | `0.0.0.0:8080` | `broker.emqx.io:1883` (kod varsayilani) | `full_live` (kod varsayilani) | gercek | gercek |
| `demo` | `127.0.0.1:8080` | `127.0.0.1:18883` | `read_only`, yayin kapali | **gercek** `logs/` | **gercek** `logs/oee_runtime_state.json` (`:41`) |
| `izle` | `127.0.0.1:8080` | `broker.emqx.io:1883` | `read_only` | gercek | gercek |
| `fiziksel` | `127.0.0.1:8080` | `broker.emqx.io:1883` | `full_live` | gercek | gercek |

Dikkat: `demo` kipi de gercek `logs/` klasorune yazar ([BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) S3).

## 8. Firmware ve yan moduller

| Dosya | Ne | Onemli yerler |
|---|---|---|
| `CPP/mega.cpp` | Olcum, kuyruk, robot kol, komut ayrismasi | Seri `:2293`; komutlar `:2352-2579`; durum paketi `:2186-2240`; `logEvent` `:1438-1445` |
| `CPP/esp32.cpp` | Seri <-> MQTT | Konular `:19-25`; satir yonlendirme `:139-142`; kopru durumu `:155-185`; LWT ve abonelik `:240-267`; 10 sn kalp atisi `:361` |
| `Giyotin_kontrol/src/main.cpp` | Nano: `ARM`/`DISARM`, buton basinca bir kesim; `CUT_START/CUT_DOWN/CUT_UP/CUT_DONE` yazar | `:33-49`, `:51-66`, `:82-94` |
| `Giyotin_kontrol/pc_app/` | Seri port araci, CSV gunluk | `cli.py`, `core.py:27-48` |
