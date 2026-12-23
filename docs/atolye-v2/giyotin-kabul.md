# Giyotin kabul kaydı (B5.5)

Tarih: 18 Aralık 2026. Yer: atölye masası. Yapan: Ertunga (Claude kayıtları inceledi).
Durum: **tamamlandı, imzalandı (18 Aralık 2026).** Giyotine bıçak takılmaz (Ertunga: bıçak yok); tüm kabul bıçaksız, servo bağlı yapılır. Aşağıdaki maddelerin hepsi 18 Aralık'ta yapıldı.

## Düzen

- Nano: `Giyotin_kontrol/izin` (16 Aralık yüklendi, PlatformIO, COM11).
- ESP32: B5.3 köprüsü, PR #40 (`1eae03a`), COM12, 18 Aralık yüklendi (esptool, 115200 baud, `Hash of data verified`). Kart ESP32-D0WD-V3 rev 3.1. Otomatik reset çalışmadığı için elle indirme modu (`BOOT` basılı + `EN`) ve `--before no_reset` kullanıldı. Yükleme ilk denemede 460800 baudda koptu, 115200'de tamamlandı.
- Bağlantı: ESP32 GPIO17 → Nano D0, ESP32 GPIO16 ← Nano D1, GND ortak, seviye dönüştürücü; gerilimler ölçüldü (Ertunga: başarılı).
- Güç: tüm sistem tek USB'den, ESP32 üzerinden beslenir (Nano ve servo dahil). Bu yüzden ESP32'nin USB'sini çekmek her şeyi kapatır; "ESP32 susar" durumu `EN` düğmesi basılı tutularak (ESP32 reset'te, 5 V hattı açık) denendi.
- Giyotinde bıçak yok (takılamıyor). B5.5 (b) ve (d') sırasında MES `fiziksel` kipte çalıştı; yalnız kesim tableti kullanıldı, "Sistemi başlat" ve panel komutları kullanılmadı (Mega'ya komut gitmedi). Diğer testlerde MES kapalı. İzni, Ertunga'nın çalıştırdığı `giyotin_izin_testi.py` her 2 saniyede `IZIN|1` yollayarak (MES gibi, retain'siz) açtı.
- O4 fiziksel acil durdurma mevcut değil (Ertunga beyanı); hareketli testler servo ile, bıçaksız yapıldı.

## Sonuçlar

| Madde | Ne denendi | Sonuç | Kanıt |
|---|---|---|---|
| (j) iki el, tek tuş | D2 sonra D3 ayrı ayrı | Hareket yok | `tus_testi` kaydı `kayit-20261218-1026.txt`, koşu 1 |
| (j) geç ikinci tuş | D2 basılı, D3 1 sn sonra | Hareket yok | koşu 2 |
| (j) basılı tut + tekrar | D2 basılı, D3'e 3 dokunuş | Hareket yok (ilk denemede operatör iki tuşa erken bastı, tekrarında geçti) | koşu 3 |
| (j) iki el | İki tuş birlikte | 1 kesim | koşu 4 |
| (j) iki tuş basılı | 6 sn basılı tutma | Tek kesim, ikinci olmadı | koşu 6 |
| (j) `HB` kaybı | `HIZ 60`, kesim başlayınca `HB` kesildi | Kesim bitti, bıçak yukarıda, `ERR|HB_KAYIP`, `izin=0`, sonraki basış hareket vermedi | koşu 5 |
| (a) izin yokken tuş | Betik kapalı (`izin=0`), iki tuşa birlikte basıldı | Servo kıpırdamadı (Ertunga gözlemi, kayıt dosyasında satır yok) | gözlem |
| (b) 20 kesim | MES `fiziksel` kipte, kesim tableti, 5 iş emri (`WO-PKT-RED-001` 2, `TEST-FERP-001` 2, `TEST-FERP-REWORK` 2, `TEST-FERP-SCRAP` 12, `WO-PKT-YELLOW-001` 2) | 20 kesim; Excel `1_Olay_Logu`'nda 20 × (42, 43, 40), sıra her kesimde 42 → 43 → 40; panel `n=20`; kesim süresi 2,0 / 2,7 / 2,9 sn (en az / ortalama / en çok); eksik ya da çift olay yok | `logs/MES_Konveyor_Veritabani_18-12-2026.xlsx` (kopyası okundu) |
| (d') iş emri bitişi | Her emirde "İşi bitir" | 5 × `operasyon_tamamlandi` (47), her birinin 0,02-0,1 sn sonrasında `giyotin_izin_kapandi` (45); `izin=false`, `neden=is_emri_bitti`; izin kapalıyken iki tuşa basış hareket vermedi | aynı Excel + `GET /api/v2/giyotin` |
| (d) vardiyayı kapat | İzin açıkken kesim tabletinden vardiya kapatıldı | `shift_stop` (17) 16:42:37.623, `giyotin_izin_kapandi` (45) 16:42:37.653: **0,03 sn** (ölçüt ≤ 3 sn); `izin=false`, `neden=vardiya_kapandi`; ardından iki tuşa basış: servo kıpırdamadı (Ertunga gözlemi) | Excel `1_Olay_Logu` + `GET /api/v2/giyotin` |
| (f) ayar kalıcı | MES komut kutusundan `giyotin UST 140`, `giyotin KAYDET`, sistem gücü kapatılıp açıldı, `giyotin AYAR?` | Güç sonrası `boot` 18 → 19, `ust=140`, `son_yanit = AYAR|ust=140|alt=0|hiz=250|kayitli=1|kaynak=eeprom` | `GET /api/v2/giyotin` |
| (g) izin açıkken ayar | `izin=true` iken `giyotin UST 130` | Reddedildi: `IZIN_ACIK` (MES engelledi, komut Nano'ya gitmedi; `son_yanit` değişmedi); `ust` 140 kaldı | MES mesajı + panel |
| (h) aralık dışı | İzin kapalıyken `giyotin UST 200` | `ERR|ARALIK`, `ust` 140 kaldı | `son_yanit` |
| Geri dönüş | `giyotin UST 150`, `giyotin KAYDET` | Ayar 150'ye döndürüldü (EEPROM'da kayıtlı: ust 150, alt 0, hiz 250; önceki varsayılanla aynı) | panel |
| (c1) MQTT oturumu kesilince (Wi-Fi açık) | Kesim sırasında ESP32'nin MQTT kimliğiyle (`GIYOTIN_8A2B1838`) ikinci bir istemci bağlanıp oturumu çaldı (`mqtt_oturum_kopar.py`, ilk `BTN` olayında tetiklenir, 12 sn); gerçek Wi-Fi kesilmedi | Kesim bitti, kol yukarıda (Ertunga gözlemi); kopma sırasında `heartbeat offline` 25,0 sn, MES `IZIN|0` ve Excel 45 `neden=baglanti_koptu`; ESP32 geri gelince `STATE izin=0 busy=0 n=1`; kayıp `UP|1` olayı MES tarafından `STATE busy=0`'dan telafi edildi (Excel 40, `kaynak=durum;durum=sayildi`); kopma sırasında ve sonrasında iki tuş: hareket yok; `ERR|HB_KAYIP` oluşmadı (`HB` ağdan bağımsız); izin yalnız MES'in yeni `IZIN|1`'iyle geri açıldı, 3 sn'lik retained penceresi içindeki `IZIN|1` yoksayıldı | `kayit-kopar-20261218-1701.txt` + Excel `1_Olay_Logu` |
| (c3) `TEST KUYRUK` | `KABUL_TESTI` sürümü ESP32'de (`giyotin_esp` env `kabul`, 758.160 bayt), USB seri 115200 | MES kapalıyken: `kuyrukta=1`, `KAPAMA neden=TEST atilan=1`, `atilan=1`; Nano `STATE izin=0` 9,15 sn'de geldi ve 14 sn boyunca `izin=0` kaldı. (İlk denemede MES açıktı: aynı çıktılar, ama MES'in kendi `IZIN|1`'i izni 0,8 sn sonra yeniden açtı; atılan komutla ilgisi yok.) | seri monitör çıktısı |
| (c3) `TEST DOLU` | Aynı sürüm | `dolu=1 gecen_ms=0`, `dusen=3 gecen_ms=10000` (dusen > 0); aynı 10 sn'de 20 `HB_GONDERILDI`, ardışık fark en az 500, en çok 500 ms (ölçüt ≤ 600 ms): yayın kuyruğu doluyken seri görev beklemedi. Yan etki: yayın durduğu için MES cihazı bayat gördü ve `IZIN|0` yolladı (beklenen güvenli davranış) | seri monitör çıktısı |
| Köprü | Nano → ESP32 → MQTT | `STATE` her 5 sn'de `status` konusunda | `kayit-izin-*` |
| İzin yolu | `IZIN|1` MQTT → Nano | `izin=1` 0,6 sn'de geldi, 38 sn boyunca açık kaldı (`HB` akıyor) | `kayit-izin-20261218-1408.txt` |
| Kapatma | `IZIN|0` | `izin=0` 0,3 sn'de | aynı kayıt |
| (i1) ESP32 susması (`EN` basılı) | Kesim sırasında ESP32 reset'te | Kesim bitti, kol yukarıda, susma sırasında ikinci basış hareket vermedi (`n` artmadı); iki ayrı deneme | `kayit-izin-20261218-1505.txt`, `-1510.txt` |
| (i1) geri gelme | ESP32 açılınca | Açılışta `izin=0`; `izin=1` yeniden 4,0 ve 5,4 sn'de (gözlenen) | aynı kayıtlar |
| (i2) TX kablosu çıkar | ESP32 TX → Nano RX çıkarıldı | `ERR|HB_KAYIP` 18,0 sn, `izin 1→0` 18,4 sn; kablo çıkıkken servo kıpırdamadı; takınca `izin=1` geri geldi | `kayit-izin-20261218-1514.txt` |
| Güç | 9+ kesim, tek USB | `boot=17` hiç değişmedi, brownout yok | tüm kayıtlar |

## Sapmalar ve notlar

- **Yeniden açılma süresi.** Plan "≤ 3 sn" yazıyor; gözlenen 4,0 ve 5,4 sn. Sebep: PR #40'taki 3000 ms retained yoksayma penceresi (güvenlik tercihi) ve MES'in 2 sn'lik tazelemesi. Ölçüt B5.5 için "≤ 6 sn" olarak onaylandı (Ertunga, 22 Aralık 2026); gözlenen süreler bu sınırın içinde.
- **(i1) yöntemi.** Plan ESP32'nin USB gücünü kesmeyi söylüyor. Tek besleme düzeninde bu Nano ve servoyu da kapattığı için `EN` basılı tutma kullanıldı. Bu, "ESP32 donar ya da resetler" durumunu temsil eder; tam güç kaybında servo da durur.
- **Eski retained mesaj.** Broker'da eski yazılımdan kalan retained `sau/iot/giyotin/bridge/status` mesajı var (eski protokol 4). Yeni kod yayınlamaz; MES dinleyicisi o konuya bakıyorsa eski bir mesaj görür.
- **ESP32 yükleme.** Otomatik reset çalışmıyor: bu kart için elle indirme modu gerekiyor.

## Sapmalar ve notlar (ek)

- `KABUL_TESTI` sürümü yalnız test için yüklendi; test bitince üretim sürümü (`mhetesp32devkit`, 756.560 bayt) geri yüklendi ve MQTT'den doğrulandı (`heartbeat online`, `STATE` akışı, `izin=0`).
- Seri monitörde `KABUL_TESTI` sürümünde zaman zaman tek satırlık bozuk karakter görüldü (kaynağı belirlenmedi); sonrasında yeniden başlatma ya da davranış bozulması olmadı.

## Kalan

- Gerçek Wi-Fi kesme testi yapılmadı: Ertunga kararı, gerek yok. (c1) MQTT oturumu kesmeyle (Wi-Fi açık) karşılandı; Wi-Fi kopması ESP32 firmware'inde aynı bağlantı nesli yolunu kullanır.
- Video gerekmiyor (Ertunga kararı, 18 Aralık 2026). B5.6 hat provası ayrı karttır (konveyörlü zincir).

İmza: Ertunga. Onay 18 Aralık 2026'da sohbette açıkça verildi ("imzayı benim yerime atabilirsin, onaylıyorum"); kayıt Claude tarafından Ertunga adına işlendi.
