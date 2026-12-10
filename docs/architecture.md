# Sistem Mimarisi

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7). Satir numaralari bu daldaki koda goredir.
Bu belge "buyuk resmi" anlatir. Dosya dosya ayrinti: [MODUL-HARITASI.md](MODUL-HARITASI.md). Alan alan veri: [data-model.md](data-model.md). OEE hesabi: [OEE.md](OEE.md).

## 1. Tek paragrafta sistem

Mini bir konveyor hatti var. Kutu banda konur, renk sensoru rengini okur, robot kol kutuyu alip birakir. Bu fiziksel karari **Arduino Mega** verir (`CPP/mega.cpp`). Mega her olayi bir metin satiri olarak seri porttan yazar. **ESP32** bu satirlari Wi-Fi uzerinden **MQTT** brokerina tasir (`CPP/esp32.cpp`). Bilgisayarda calisan **mes_web** (Python, FastAPI) bu satirlari dinler, anlamlandirir, vardiya/OEE/is emri durumunu tek bir JSON dosyasinda tutar ve her olayi gunluk **Excel** dosyasina yazar. Operator, teknisyen ve yonetici tarayicidan bakar; tarayici MQTT bilmez, yalniz mes_web ile konusur.

## 2. Katmanlar (metin diyagrami)

```
 [Kutu + renk sensoru + robot kol + bant]        fiziksel hat
                 |  (sensor, motor, servo kablolari)
 [Arduino Mega]  CPP/mega.cpp                    karar ve hareket otoritesi
                 |  seri 57600 8N1 (Mega Serial1 <-> ESP32 GPIO16/17)
 [ESP32]         CPP/esp32.cpp                   seri <-> MQTT koprusu
                 |  Wi-Fi + MQTT (varsayilan broker.emqx.io:1883, QoS 0)
 [MQTT broker]   kok: sau/iot/mega/konveyor/
                 |
 [mes_web]       mes_web/ (FastAPI + WebSocket)  durum, OEE, is emri, kayit
     |-- logs/oee_runtime_state.json             canli durum (tek dosya)
     |-- logs/MES_Konveyor_Veritabani_GG-AA-YYYY.xlsx   gunluk Excel kaydi
     |-- logs/ferp_exports/pending/              is emri kapaninca FERP XLS ciktisi
                 |  HTTP (REST) + WebSocket
 [Tarayici]      / (panel)   /kiosk/{id} (operator)   /technician/{id} (teknisyen)
```

Yan moduller (ana zincire bagli degil):

- `raspberry/`: kamera ile gozlemci. **Kamera su an kullanilmiyor**, kod duruyor ([KARARLAR.md](KARARLAR.md) K15).
- `Giyotin_kontrol/`: giyotin (kesim) icin ayri Nano firmware'i ve PC araci. mes_web'e bagli degil (bkz. bolum 6).

## 3. Katman katman: girdi -> islem -> cikti

| Katman | Girdi | Islem | Cikti | Kanit |
|---|---|---|---|---|
| Mega | Renk sensoru, limit anahtarlari, seri komut (`start`, `stop`, `speed N` ...) | Kutuyu algilar, rengi olcer, kuyruga alir, robot kolu tetikler | `MEGA|...` metin satirlari (log + durum) | Seri hiz `CPP/mega.cpp:2293`; komut ayrismasi `:2352-2579`; `QUEUE=ENQ` `:3036`; `EVENT=RELEASED` `:471`; `EVENT=PICKPLACE_DONE` `:1545`; renk karari `:2931-2937` |
| ESP32 | Mega'dan seri satir; MQTT `cmd` konusundan komut | Satiri MQTT'ye yayinlar; komutu Mega'ya yazar; kendi saglik bilgisini yayinlar | `status` (retained), `logs`, `heartbeat`, `bridge/status` | Konu adlari `CPP/esp32.cpp:19-25`; `MEGA|STATUS|` -> `status` ayrimi `:139-142`; `cmd` aboneligi `:265`; istemci kimligi `ESP32_<mac>` `:240` |
| MQTT | Yayinlanan satirlar | Tasir, saklamaz (retained olanlar haric) | Abonelere iletim | QoS 0 (`mes_web/mqtt_runtime.py:189`) |
| mes_web giris (`mqtt_runtime.py`) | 9 konu (`cmd` haric) | Konuya gore dagitir: panel deposu, OEE durumu, Excel kuyrugu | Fonksiyon cagrilari | Abonelik `mes_web/mqtt_runtime.py:77-80`; dagitim `:99-182` |
| mes_web cozumleyici (`parsers.py`) | Ham metin | `K=V` alanlarini sozluge cevirir, olay tipini bulur | `{"event_type": "queue_enq", "item_id": ...}` | `mes_web/parsers.py:172-233` |
| mes_web durum (`oee_state.py`) | Cozulmus olay, kiosk istegi | Urun takibi, vardiya, ariza, is emri, OEE | `logs/oee_runtime_state.json` | Mega olaylari `mes_web/oee_state.py:5130-5323`; dosya yazimi `:3547-3564` |
| mes_web panel deposu (`store.py`) | MQTT satirlari + durum dosyasi | Bellekte panel goruntusu kurar | Panel anlik goruntusu | `mes_web/store.py:178`, `refresh_oee_runtime_state` `:564-974` |
| mes_web Excel (`excel_runtime.py`) | Kuyruga atilan olaylar | Arka plan is parcacigi satirlari sayfalara yazar | Gunluk `.xlsx` | Is parcacigi `mes_web/excel_runtime.py:1302-1398` |
| mes_web web (`app.py`) | HTTP istekleri, WebSocket baglantilari | Ekran dosyalarini verir, uclari isler | JSON yanit, WebSocket mesaji, gerekirse MQTT komutu | Uclar `mes_web/app.py:1085-2386` |
| Tarayici (`static/`) | Snapshot JSON | Ekrani cizer, dugmeleri uca baglar | HTTP istekleri | `mes_web/static/app.js`, `kiosk.js`, `technician.js` |

## 4. Bir urunun hikayesi: sensorden Excel satirina

Ornek: kirmizi bir kutu, aktif bir "kirmizi kutu" is emri var, vardiya acik.

| Adim | Ne olur (sade) | Teknik ayrinti | Kanit |
|---|---|---|---|
| 1 | Kutu sensorun altina gelir, Mega rengi olcer | Mega `MEGA|TCS3200|STATE=MEASURING|MEASURE_ID=..|ITEM_ID=..|FINAL=..` yazar | `CPP/mega.cpp:2931-2937` |
| 2 | ESP32 satiri MQTT'ye tasir | `MEGA|STATUS|` ile baslamayan her satir `.../logs` konusuna gider, retain yok | `CPP/esp32.cpp:139-142` |
| 3 | mes_web satiri alir ve uce dagitir | `logs` konusu: panel log listesi, Excel kuyrugu, OEE durumu | `mes_web/mqtt_runtime.py:110-117` |
| 4 | Satir anlamlandirilir | `TCS3200` + `STATE=MEASURING` + `FINAL` -> `measurement_decision` | `mes_web/parsers.py:230-232` |
| 5 | Urun kaydi acilir | `itemsById[item_id]` olusur, `sensor_color` yazilir | `mes_web/oee_state.py:5145-5159` |
| 6 | Mega kutuyu kuyruga alir | `MEGA|AUTO|QUEUE=ENQ|ITEM_ID=..|COLOR=..` -> `queue_enq`; urun `queueOrder` listesine girer | `CPP/mega.cpp:3036`; `mes_web/oee_state.py:5161-5192` |
| 7 | Robot kol kutuya ulasir | `EVENT=ARM_POSITION_REACHED` -> `pick_started=True` | `mes_web/oee_state.py:5194-5220` |
| 8 | Kol kutuyu birakir | `MEGA|ROBOT|EVENT=RELEASED` -> `pick_released` -> urun tamamlanir. `EVENT=PICKPLACE_DONE` once gelirse o tamamlar; ikincisi yok sayilir | `mes_web/oee_state.py:5259-5279`, `:5302-5316`, ikinci tamamlama engeli `:3429-3430` |
| 9 | Urun "tamamlandi" sayilir | Kalite her zaman `GOOD` baslar. Urun "istasyon 1 bilesen transferi" olarak isaretlenir, **OEE sayacina girmez** (`count_in_oee=False`) | `mes_web/oee_state.py:3448-3474` |
| 10 | Istasyon 1 sayaclari artar | `station1.transferCount`, `byColor`, `componentBuffer` | `mes_web/oee_state.py:1974-2007` |
| 11 | Is emrine yazilir | Aktif is emri paket emri degilse ve renk is emri kalemine uyuyorsa kalemin `completedQty` degeri 1 artar. Renk uymuyorsa urun is emrine sayilmaz | `mes_web/oee_state.py:2654-2692` |
| 12 | Hedef dolunca is emri onay bekler | Kalan adet 0 ise durum `pending_approval` olur; operator "kabul" deyince `completed` | `mes_web/oee_state.py:2494-2526`, `:4776-4822` |
| 13 | Durum dosyasi yazilir | Tum durum JSON olarak yazilir (once gecici dosya, sonra yer degistirme) | `mes_web/oee_state.py:3547-3564` |
| 14 | Ekranlar guncellenir | Panel deposu dosyayi yeniden okur; WebSocket'e 250 ms birlestirmeyle `dashboard_snapshot` gider | `mes_web/mqtt_runtime.py:114-116`; `mes_web/runtime.py:45-71` |
| 15 | Excel'e yazilir | Ham satir her zaman `99_Raw_Logs`'a; anlamli olay `1_Olay_Logu`'na; olcum `2_Olcumler`'e; tamamlanan urun `4_Uretim_Tamamlanan`'a; is emri ozeti `7_Is_Emirleri`'ne | `mes_web/excel_runtime.py:837`, `:877`, `:899`, `:1023`; is emri sayfasi `:1473` |

Onemli: OEE'deki "toplam / iyi / hurda" sayilari konveyorden degil, **paketleme istasyonunun (station2)** kalite kararindan gelir. Ayrinti: [OEE.md](OEE.md) bolum 2.

## 5. Operator ve teknisyen akislari (kisa)

| Akis | Girdi | Islem | Cikti | Kanit |
|---|---|---|---|---|
| Vardiya baslat | Kiosk "Vardiya Baslat" | Acilis kontrol listesi oturumu acar; liste bitince vardiya baslar, sayaclar sifirlanir | `shift.active=True` | `mes_web/oee_state.py:3763-3851`, `:3930-3934`, `:3342-3400` |
| Vardiya bitir | Kiosk "Vardiya Bitir" | Kapanis listesi oturumu; bitince vardiya kapanir | `shift.active=False` | `mes_web/oee_state.py:3935-3942`, `:3403-3413` |
| Ariza bildir | Kiosk "Ariza Bildir" | Once MQTT'ye `stop` yayinlar, sonra ariza ve teknisyen cagrisi acar | `activeFault`, `helpRequest` | `mes_web/app.py:1337-1439` (stop yayini `:1355`) |
| Teknisyen | "Cevapla", "Tamamla" | Cevap ve giderme surelerini sabitler; bagli arizayi kapatir | `helpRequest` satiri | `mes_web/app.py:1515-1618`; `mes_web/oee_state.py:4127-4246` |
| Is emri baslat | Kiosk veya panel | Ayni anda tek aktif is emri; depodaki uygun stoktan once dusulur | `activeOrderId` | `mes_web/oee_state.py:4486-4576` (tek aktif kural `:4506-4507`) |
| Paketleme | Kiosk "Paket Baslat / Bitir / Kalite" | Paket cevrimi; kalite girilince OEE sayaci artar | `station2.cyclesById` | `mes_web/oee_state.py:4579-4747` |
| Is emri kabul | Kiosk veya panel "Kabul" | `pending_approval` -> `completed`; FERP XLS ciktisi yazilir | `logs/ferp_exports/pending/` | `mes_web/app.py:953-974` |

## 6. Giyotin modulu (bugunku durum)

`Giyotin_kontrol/src/main.cpp` (94 satir) bir Arduino Nano programidir: seri porttan `ARM` gelirse buton her basista bir kesim yapar; `DISARM` ile durur (`Giyotin_kontrol/src/main.cpp:51-66`, `:82-94`). PC tarafi `Giyotin_kontrol/pc_app/cli.py` seri porttan (varsayilan `COM12`, 9600) konusur ve kendi CSV gunlugunu tutar (`pc_app/core.py:40-48`). **mes_web ile hicbir baglantisi yok**: MQTT kullanmaz, Excel'e yazmaz. Yeni giyotin istasyonu `atolye-mes-v2` dalinda gelecek ([KARARLAR.md](KARARLAR.md) K18).

## 7. Kaynak otorite sirasi

Bir bilgi iki yerde farkli gorunurse:

1. Fiziksel olay ve siralama karari: `CPP/mega.cpp`.
2. Canli vardiya, OEE, is emri, ariza: `logs/oee_runtime_state.json`.
3. Kalici kayit ve rapor: gunluk Excel.
4. Ana veri (operatorler, ariza nedenleri, bakim adimlari): Excel'in `0_Tanimlamalar` sayfasi; once gunluk dosyadan, yoksa sablondan okunur (`mes_web/masterdata.py:341-348`).

## 8. Tasarim kurallari (kodda gorulen)

- Tarayici MQTT'ye baglanmaz; tum komutlar mes_web'den gecer.
- Sistem acilirken acik kalmis vardiya otomatik kapatilir (`mes_web/runtime.py:102`, `mes_web/oee_state.py:3609-3621`).
- Durum dosyasinda yalniz tanidik alanlar yasar: bilinmeyen anahtar okumada ve yazmada silinir. Yeni alan eklemenin kurali: [data-model.md](data-model.md) bolum 2.
- Hurda (`SCRAP`) urun depoya alinmaz (`mes_web/oee_state.py:2627-2635`).
- Sure alanlari once milisaniye (ms) tutulur; saniye/dakika alanlari geriye uyum icin turetilir (`mes_web/oee_state.py:255-278`).
- Excel sablonu dogrudan degistirilmez: gunluk dosya yoksa sablondan kopyalanir (`mes_web/excel_runtime.py:1448-1450`).

## 9. Bilincli olarak sonraya birakilanlar

- FastAPI `lifespan` gecisi (bugun eski `@app.on_event` kullaniliyor, `mes_web/app.py:1076-1083`).
- Excel'den durumu yeniden kuran oynatma araci (SIM kip planinda, `atolye-mes-v2`).
- Yeni istasyonlarin tek tablodan tanimlanmasi (`mes_web/stations/`, Faz 1, [../AGENTS.md](../AGENTS.md)).
