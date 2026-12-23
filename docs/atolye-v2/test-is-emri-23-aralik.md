# Test iş emri · 23 Aralık 2026

**Yapan:** Zeynep ve Zehra. **İzleyen ve onaylayan:** Ertunga. **Yer:** hat bilgisayarı (`C:\dev\atolye-mes-v2`).
**Kartlar:** B1.7, B6.2 (Ek A), B6.1 provası, B6.3 (uçtan uca demo), B2.4.

## Nasıl çalışılır

- Adımlar sırayla yapılır. Her adımın sonunda **Beklenen** sağlanmalı. Sağlanmazsa durun ve sohbete yazın: `ADIM 2.4 KALDI: <ne gördüm>`.
- Adım tamamsa sohbete `ADIM 2.4 tamam` yazın. Claude kayıtlardan (salt okunur) doğrular ve işaretler.
- **Z** = Zeynep (bilgisayar, ERPNext, kiosk). **H** = Zehra (giyotin, konveyör, kutular). **E** = Ertunga. **C** = Claude. Bölüm 4'te rolleri değiştirin: iki öğrenci de ekranı ve hattı kullanmış olsun.
- Sorun çıkarsa o an kod değiştirilmez: **4. bölüm başladıktan sonra hiç kod değişmez.**

## Güvenlik (herkes okur)

- [ ] Fiziksel acil durdurma **yok**. Kesme yolu **fiş**. Hareketli adımlarda fiş bir kişinin elinin altında.
- [ ] Kolun menzilinde kimse ve hiçbir şey yok. Mega açılışta kolu kendiliğinden oynatır.
- [ ] Giyotinde bıçak yok; iki elle basma korunur. Servo bölgesine el sokulmaz.
- [ ] **Parola ve API anahtarı sohbete yazılmaz**, ekran görüntüsüne girmez.
- [ ] `logs\` klasöründe hiçbir şey silinmez, taşınmaz. Excel açılacaksa **kopyası** açılır.

Ekran görüntüleri ve video: Masaüstünde `test-23-aralik` klasörü (ekran görüntüsü `Win+Shift+S`).

---

## 0. Hazırlık (~20 dk)

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 0.1 | H | #50 belge düzeltmesini gönder (metin PR yorumunda). | C inceler, birleştirir. |
| 0.2 | C | `git pull`, tam test, kilit ve başlatıcı denetimi. | `OK`, `KILITLI_DEGISIKLIK = 0`, `MISSING = 0` |
| 0.3 | C | `logs\oee_runtime_state.json` yedeğini yeni adla al. | Yedek dosyası görünür. |
| 0.4 | E | `C:\dev\nexterp\baslaticilar\ERPNext-Durdur.cmd` çalıştır. Docker Desktop kapalıysa önce aç, sonra bu dosyayı çalıştır. | Super MES durur, veri kalır. 8080 boş. |
| 0.5 | H | Giyotin ESP32 USB'sini tak, konveyör gücünü aç. | Nano ve ESP32 açık. |

## 1. Atölye ERPNext kurulumu (~45-60 dk, B6.1)

Komutlar `C:\dev\atolye-mes-v2` içinde açılan PowerShell'de çalışır. Ayrıntı: [erpnext/README.md](../../erpnext/README.md). İndirme sürerken Z bekler, H 2. bölümün hazırlığını yapar.

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 1.1 | Z | `Copy-Item erpnext/.env.example erpnext/.env` (dosya yoksa). `notepad erpnext/.env` ile iki **farklı** güçlü parolayı tek tırnak içinde yaz. | Dosya kaydedildi. |
| 1.2 | Z | `docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env pull --policy missing` | İmajlar iner, hata yok. |
| 1.3 | Z | Aynı komutta `pull --policy missing` yerine `up -d --pull never`. Yaklaşık 5 dk bekle, sonra `ps -a`. | `create-site` → `Exited (0)` |
| 1.4 | Z | `Invoke-RestMethod http://127.0.0.1:8081/api/method/ping` | `pong` |
| 1.5 | Z | README "Atölye örnek verileri" PowerShell bloğunu çalıştır (parola penceresine yönetici parolası). | İki betik hatasız biter. |
| 1.6 | Z | `http://127.0.0.1:8081` → `Administrator`. Sağ üst profil → kendi kullanıcı kaydı → Settings → API Access → **Generate Keys**. `erpnext/.env`'e `ATL_API_KEY` ve `ATL_API_SECRET` satırlarını ekle. | Dosyada dört satır. |
| 1.7 | Z | ERPNext'te Work Order listesini aç. | `MES-ATL red` açıklamalı, 3 adetlik, kapanmamış emir var. Numarasını (`MFG-WO-…`) not et. |

## 2. Konveyör kontrolü, Ek A (~30 dk, B1.7 ve B6.2)

MES'i açan pencere kapatılmaz; kapanırsa MES kapanır.

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 2.1 | Z | PowerShell: `cmd /c "Baslaticilar\MES Web.cmd" fiziksel` · tarayıcı: `http://127.0.0.1:8080` | Panel açılır. |
| 2.2 | Z | Kiosk: `http://127.0.0.1:8080/kiosk/kiosk-test-1`. Büyük düğme **Onayla ve Kapat** ise bas (18 Aralık'tan kalan emir). Vardiya açık kalmışsa **Vardiya Bitir** → listeyi işaretle → kapat. Sonra **Vardiya Baslat** → açılış listesini işaretle → **Acilis Bakimini Tamamla**. | Vardiya bugünün saatiyle açık, bekleyen onay yok. |
| 2.3 | H | (Dk 0-1) Mega'yı resetle. | Kol limite gidip durur; panelde `HOME_DONE`, `STATUS=READY`. |
| 2.4 | Z | (Dk 1-2) Panele bak. | Broker Online, `WIFI=1\|MQTT=1`, heartbeat yeşil. |
| 2.5 | Z | (Dk 2-3) Panelde `status` hazır komutuna bas. | 2 sn içinde `MEGA\|STATUS` güncellenir. |
| 2.6 | Z | (Dk 3-4) Kiosk **Sistem Start**, bant dönünce panelden `stop`. | Bant döner ve durur; tepki 2 sn içinde. |
| 2.7 | H | (Dk 4-7) Yeniden **Sistem Start**. Kırmızı, sarı, mavi kutuyu tek tek ver; biri bitmeden sonrakini verme. | Her biri ölçülür, kol alır, doğru yere bırakır; sayaç +1, renk doğru. |
| 2.8 | Z | (Dk 7-8) Kiosk'ta hazır sebep seç → **Ariza Bildir** → sonra **Ariza Bitir**. | Bant durur; arıza açılır ve kapanır. |
| 2.9 | H | (Dk 8-9) Fiş bir kişide. Konveyör ESP32'sinin reset tuşuna bas. | Panel "kopuk" gösterir, kendiliğinden toparlar. |
| 2.10 | Z | (Dk 9-10) Sayaçları not et. `/istasyon/kesim` ve `/istasyon/bantlama` sekmelerini aç, tekrar bak. | Sayaçlar ve panel aynı. |
| 2.11 | Z | Panelin ekran görüntüsü, ilk 5 `MEGA\|STATUS` satırı. | `test-23-aralik` içinde. |
| 2.12 | E | 10 maddeyi onayla. | **10/10.** Biri kaldıysa dur. |
| 2.13 | Z | MES penceresini kapat. | 8080 boşalır. |

## 3. Demo öncesi son hazırlık (~10 dk)

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 3.1 | Z | `cmd /c "Baslaticilar\MES Web.cmd" fiziksel erp` | "ERPNext kapalı" uyarısı **yok**, MES 8080'de açılır (B6.1 provası). |
| 3.2 | Z | İkinci PowerShell: `.venv\Scripts\python.exe tools\paket_emri_yukle.py` | "paket emri yüklendi". |
| 3.3 | Z | `http://127.0.0.1:8080/api/v2/erpnext` | Bağlantı `connected`. |
| 3.4 | C | Kodu dondur: çalışan commit'i kaydet. | Bundan sonra kod değişmez. |

## 4. Uçtan uca demo (~45 dk, B6.3)

**Gösterim:** hocaya canlı yapılır (Ertunga kararı, 23 Aralık); kesintisiz video şart değil.
Ekranda **İş emirlerini yeniden yükle** düğmesine **basılmaz**.

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 4.1 | Z | `http://127.0.0.1:8080/ikiz` sekmesini aç. | **GERÇEK** rozeti. |
| 4.2 | Z | `http://127.0.0.1:8080/istasyon/kesim`. "Sıradaki iş emirleri"nden 1.7'deki kırmızı emri seç → **Başla**. | **İZİN AÇIK**, gereken 6. |
| 4.3 | H | Giyotinde tek tuşa bas. | Hareket **yok**. |
| 4.4 | H | İki elle **7 kesim** (1 fazla). | Tablette 7, Fazla 1. |
| 4.5 | H | Tablette **İşi bitir**. Sonra iki elle tekrar bas. | İzin kapanır, hareket **yok**. |
| 4.6 | Z | `/istasyon/bantlama` → **Başla** → her kutu için 5 adımı sırayla bas. 3 kutu. Sonra **İşi bitir**. | `…K001`, `K002`, `K003` kimlikleri; kalan bant azalır. |
| 4.7 | Z | Kiosk'ta **Sistem Start**. | Bant döner. |
| 4.8 | H | Sırayla **kırmızı, kırmızı, mavi** kutuyu ver. Her biri kol tarafından bırakılmadan sonrakini verme. | 2 onay; mavi kutu **hurda** uyarısı. |
| 4.9 | H | Mavi kutuyu fiziksel olarak hurda kabına koy. | Paketlemeye gitmez. |
| 4.10 | Z | Bantlama tabletinde **İş emrini eksik kapat**. | Emir kapanır. |
| 4.11 | Z | ERPNext'te emri ve Stock Entry listesini aç. | **Tek** Manufacture, miktar **2**, emir `Closed`. |
| 4.12 | Z | Kiosk'ta iş listesinden `WO-PKT-RED-001` → **Bu Isi Baslat** → **Paketleme Baslat** → kutuyu paketle → **Paketleme Bitir** → **GOOD** → **Onayla ve Kapat**. | Paket emri 1/1 kapanır; ERPNext'e yeni kayıt gitmez. |
| 4.13 | Z | `http://127.0.0.1:8080/api/v2/izleme/<K001 kimliği>` (B2.4). | Emir → bantlama → `item_id` → onay zinciri. |
| 4.14 | H | Aynı adresle mavi kutunun kimliğini aç. | Sonuç **hurda**. |
| 4.15 | E | Gösterimi bitir. | Akış baştan sona canlı görüldü. |

## 5. SİM aynı anda (~15 dk)

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 5.1 | Z | Üçüncü PowerShell: `cmd /c "Baslaticilar\MES Web.cmd" sim` | 8090 açılır, fiziksel MES açık kalır. |
| 5.2 | C | 18 Aralık Excel'inin kopyasını `logs\` **dışına** koy ve SİM'de hazır bir emir numarası seç. | Kopya yolu ve emir numarası sohbette. |
| 5.3 | Z | `.venv\Scripts\python.exe tools\sim_oynat.py <kopya> --hiz 10 --hazirla <EMIR-ID>` | Satırlar oynar. |
| 5.4 | H | `http://127.0.0.1:8090/ikiz` | **SİM** rozeti, akış görünür; hat **hareket etmez**. |
| 5.5 | Z | ERPNext Stock Entry listesine bak. | SİM'den yeni kayıt **yok**. |

## 6. Kapanış (~15 dk)

| Adım | Kim | Yap | Beklenen |
|---|---|---|---|
| 6.1 | Z | SİM ve MES pencerelerini kapat. `docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env stop` | Veri kalır. `down -v` **kullanılmaz**. |
| 6.2 | E | Super MES ERPNext'i `ERPNext-Baslat.cmd` ile aç, girişini kontrol et. | Super MES ayakta. |
| 6.3 | H | Fişi ve USB'yi çek. | Hat kapalı. |
| 6.4 | C | Excel kopyasında olay satırlarını denetle, sonucu yaz, kartları damgala, commit'i `teslim-adayi` olarak etiketle. | Şema ve issue güncel. |

## Sonuç özeti (C doldurur, E onaylar)

| Kart | Sonuç | Not |
|---|---|---|
| B1.7 / B6.2 (Ek A) |  |  |
| B6.1 (`fiziksel erp`) |  |  |
| B6.3 (uçtan uca) |  |  |
| B2.4 (izleme) |  |  |
| B5.6 açık kalanlar (7. kesim, eksik kapama) |  | 4.4 ve 4.10 ile kapanır |
