# Demo çalışma rehberi: Zeynep ve Zehra

Yarın sistemi baştan sona siz çalıştıracaksınız. Bu rehberle yapay zekâ aracınız size önce ekranları tanıtır, sonra akışı yaptırır, en sonunda hoca gibi soru sorar. Her şey `demo` kipinde, gerçek hatta dokunmadan yapılır. Ekran yazıları ve sonuçlar 24 Aralık'ta bu kipte denenerek yazıldı.

## 1. Nasıl kullanılır
1. `git switch atolye-mes-v2`, sonra `git pull`.
2. Yapay zekâ aracını (Claude Code, Codex vb.) depo klasöründe aç ve şu metni yapıştır:

> Sen benim eğitmenimsin. Yarın hocama bu MES sistemini baştan sona kendim çalıştırıp anlatacağım.
> Önce `docs/atolye-v2/demo-calisma-rehberi.md` dosyasını baştan sona oku ve 6 turu sırayla uygula. Bilgi kaynağın bu rehber, `docs/atolye-v2/goal.md` ve koddur. `demo-ve-tasarim-taslagi.md`, `test-is-emri-23-aralik.md` ve `duzeltme-plani-23-aralik.md` eski akışı anlatır, onları kullanma.
> Hiçbir dosyayı değiştirme, commit atma. Kiosk düğmelerine sen basma ve kiosk API'lerini sen çağırma; ne yapacağımı söyle, ben yapayım. MES'i yalnız `demo` kipinde açtır (Tur 6'da `demo erp`). `fiziksel`, `izle` ve parametresiz açılış yasak: gerçek hatta bağlanır.
> Her seferinde tek adım ver, sonra dur ve ekranda ne gördüğümü sor. Gördüğüm beklenenden farklıysa ilerleme, nedenini bul. Kısa ve sade Türkçe konuş, kod terimi kullanırsan açıkla. Bilmediğin şeyi uydurma, koda bak.
> Soru turlarında cevabı hemen verme; önce ben cevaplayayım, sonra düzelt. Sonunda zayıf kaldığım konuları listele.
> Şimdi işletim sistemimi sor ve hazırlıkla başla.

3. İkiniz de **bütün istasyonları** çalışın. Hoca ikinize de her yeri sorabilir.

## 2. Sistem bir bakışta
ERPNext'te üretim emri açılır → MES emri alır → emir dört istasyonu sırayla gezer → sonuçlar ERPNext'e döner.

| Sıra | İstasyon | İş | 3 kutuluk emirde |
|---|---|---|---|
| 1 | Giyotin | Bant kesilir | 6 kesim (kutu başına 2 bant) |
| 2 | Bantlama | Kutu, emrin renginde bantla kaplanır | 3 kutu |
| 3 | Konveyör | Sensör rengi okur, robot kutuyu kasaya koyar, operatör kaliteye karar verir | 3 kutu |
| 4 | Paketleme | Sağlam kutular paketlenir: önce 2'lik, kalan 1'lik | 1 ikili + 1 tekli paket |

- Emir bir istasyonda bitmeden sonraki istasyonda başlatılamaz.
- İstasyonlar aynı anda **farklı emirlerde** çalışabilir. Konveyörde kırmızı sürerken giyotin sarıyı kesebilir.

## 3. Ekranlar

| Ekran | Adres (`http://127.0.0.1:8080` sonrası) | Ne işe yarar |
|---|---|---|
| Giyotin | `/istasyon/kesim` | İzin durumu ve kesim sayacı. Kesimler kendiliğinden sayılır |
| Bantlama | `/istasyon/bantlama` | Her kutu için 5 adım, kalan bant sayısı |
| Konveyör | `/kiosk/konveyor` | Kutular ve kalite kararı, Başlat/Durdur, arıza, OEE, vardiya kapatma |
| Paketleme | `/istasyon/paketleme` | Paket paket adımlar |
| Teknisyen | `/technician/tech-1` | Arıza çağrıları: Cevapla, Tamamla |
| Panel | `/` | Genel izleme: Operasyon, Is Emirleri, OEE sekmeleri |
| İkiz | `/ikiz` | Hattın 3B canlı görünümü. Yalnız izler, komut göndermez |
| ERPNext | `http://127.0.0.1:8081/app/work-order` | Üretim emirleri, Job Card'lar, stok girişleri. `demo`'da gerekmez |

**Dört kioskun ortak düzeni:** **İşe başla** → kontrol listesini işaretle → **Kontrolleri tamamla** → günün emirleri → tek büyük yeşil düğme. Ne yapacağını bilmiyorsan o düğmeyi oku: sıradaki işi yazar.

**Basmayın:** Paneldeki "Is Emirlerini + Depoyu Sifirla", "Klasorden Yenile" ve bekleyen emirlerin yanındaki "Baslat". Emirler yalnız kiosklardan yürütülür.

**Demoda normal olanlar**
- Vardiya açıldıktan sonra konveyör kioskunda "Konveyör bağlı değil" yazar ve **Başlat** kapalıdır; panelde ESP32 "Offline" görünür. Gerçek hatta bağlı görünmelidir.
- İkizin rozeti demoda da "GERÇEK" yazar. Rozet yalnız SİM kipini ayırır.
- İkizde bantlama masası: #60 henüz birleşmediyse kutu hep mavi bantlı durur. Birleştiyse emrin rengini, bantlama ve paketleme sayılarını gösterir.
- Performans çok düşük ya da %100 görünebilir (nedeni bölüm 6'da).

## 4. Hazırlık (demo)
1. MES kapalıyken `logs/demo/oee_runtime_state.json` varsa adını `oee_runtime_state-onceki.json` yap (bu ad doluysa başka ad ver). Böylece üç örnek emir temiz gelir. **Yalnız `logs/demo/` klasörüne dokun**; `logs/` kökündeki aynı adlı dosya gerçek kayıttır.
2. Dört ayrı terminal aç, hepsi depo klasöründe:

| Terminal | Windows (PowerShell) | macOS |
|---|---|---|
| 1. Broker | `& "C:\Program Files\mosquitto\mosquitto.exe" -p 18883` | `mosquitto -p 18883` |
| 2. MES | `cmd /c "Baslaticilar\MES Web.cmd" demo` | `"Baslaticilar/MES Web.command" demo` |
| 3. Sahte giyotin | `.venv\Scripts\python.exe tools/fake_giyotin.py` | `.venv/bin/python tools/fake_giyotin.py` |
| 4. Sahte konveyör | Tur 2'deki komut için boş bırak | Aynı |

Örnek emirler, her biri 3 kutu: `ORNEK-KRM-001` (kırmızı), `ORNEK-SAR-001` (sarı), `ORNEK-MAV-001` (mavi).

Tur 2, 3 ve 5'i ayrı ayrı çalışırken bu hazırlığı tekrarlayıp temiz başla.

## 5. Altı tur

### Tur 1 · Tanıma
Bölüm 3'teki MES ekranlarını sırayla aç, henüz hiçbir şeye basma. ERPNext'i yalnız bilgisayarında kuruluysa ve çalışıyorsa aç. Her ekran için kendi cümlenle söyle: ne gösteriyor, kim kullanıyor, en önemli düğmesi hangisi?

### Tur 2 · Sorunsuz emir (kırmızı)

| # | Yap | Görmen gereken |
|---|---|---|
| 1 | Giyotin: **İşe başla**, iki kontrolü işaretle, **Kontrolleri tamamla** | Üç emir listelenir. İlk "İşe başla" vardiyayı da açar |
| 2 | **ORNEK-KRM-001 emrini başlat** | `İZİN AÇIK`, `0 / 6 bant` |
| 3 | Sahte giyotin penceresinde 6 kez Enter | Sayaç `6 / 6 bant` olur |
| 4 | **İşi bitir** | `İZİN KAPALI`, emirde "Giyotin: Bitti" |
| 5 | Bantlama: İşe başla, kontroller, emri başlat | "Tamamla: Kutuyu masaya koy" |
| 6 | Her kutu için 5 adım: kutuyu masaya koy, bandı al, üstünü kapla, etrafını kapla, konveyöre ver | 3 kutudan sonra **İşi bitir** |
| 7 | Konveyör: İşe başla, kontroller, emri başlat | K001, K002, K003 "Banda konmadı" |
| 8 | Terminal 4: `python tools/fake_mega.py --renkler KIRMIZI,KIRMIZI,KIRMIZI --ilk-id 101` (Python yolu tablodaki gibi) | Üç kutu "Sağlam · Okunan: Kırmızı" |
| 9 | **İşi bitir** | "Konveyör: Bitti" |
| 10 | Paketleme: İşe başla, kontroller, emri başlat | İlk paket 2 kutuluk |
| 11 | 2'lik paket: paketi getir, 1. ve 2. kutuyu koy, kılavuz koy, kapağı kapat, bantla. Sonra 1'lik paket aynı şekilde | Son paketten sonra **İşi bitir** |
| 12 | Paketleme kioskundaki listeye, sonra Panel → Is Emirleri'ne bak | Listede dört istasyon da "Bitti". Panelde emir tamamlananlarda, 3/3 (paneldeki sayı konveyör sonucudur) |

### Tur 3 · Sorun çözme (sarı ve mavi)
Eğitmen önce durumu söyler ve "ne yaparsın?" diye sorar. Sıra önemli:

1. Giyotinde sarı emri kes ve bitir. Bantlamada sarıyı başlat.
2. Sarı bantlamadayken giyotinde maviyi başlat.
3. Sarının bantlamasını bitir, **konveyörde sarı emri başlat**, ancak ondan sonra kutu gönder.

| Durum | Nasıl oluşturulur | Doğru davranış |
|---|---|---|
| **İki emir aynı anda** | Sarı bantlamadayken giyotinde maviyi başlat | Sayılar karışmaz, iki istasyon ayrı ilerler |
| **Yanlış renk** | Sarı emirde `--renkler SARI,SARI,MAVI --ilk-id 201` | Kutu "Renk uyuşmuyor" olur, iş bitirilemez. Operatör karar verir; bu provada **Hurda** seç |
| **Hurdayla bitirme** | Üstteki kutudan sonra İşi bitir | "1 kutu hurda sayılacak. İş bitirilsin mi?" sorulur. Paketlemeye 2 kutu gelir |
| **Arıza** | Vardiya açık ve broker çalışırken konveyör kioskunda hazır sebep seç, **Arıza bildir** | Teknisyen otomatik çağrılır. Teknisyen ekranında **Cevapla**, iş bitince **Tamamla**; arıza kioskta da kapanır. Kullanılabilirlik düşer |
| **MES kapandı** | Paketlemenin ortasında MES penceresini kapatıp yeniden aç | Yarım iş kaldığı adımdan sürer. Vardiya kapalı görünür; **İşe başla** ve **Kontrolleri tamamla** adımlarını yeniden yapıp devam et |
| **İzin açılmıyor** | Sahte giyotini `q` ile kapat | Giyotin ekranı bağlantı uyarısı verir, kesim sayılmaz. Yeniden açınca düzelir |

### Tur 4 · Hoca soruyor
Eğitmen bölüm 6'daki soruları karışık sırayla sorar, cevabı eksikse bir ek soru daha sorar.

### Tur 5 · Son prova
Temiz başlangıçla bir emri **yardım almadan** yürüt ve her adımda ne yaptığını sesli anlat. Eğitmen araya girmez, sonunda eksikleri söyler. İki kişiyseniz biri giyotin ve konveyörü, diğeri bantlama ve paketlemeyi yürütsün; sonra yer değiştirin.

### Tur 6 · ERPNext'te yeni emir açma
Hoca "yeni bir sipariş gelse ne yaparsınız?" diye sorabilir. Bu tur **kendi bilgisayarınızdaki** ERPNext'te yapılır. Kurulu değilse adımları okuyun, yarın Ertunga'nın yanında bir kez yaparsınız.

**Hazırlık:** Docker'ı ve ERPNext'i aç ([erpnext/README.md](../../erpnext/README.md)), "Atölye örnek verileri" adımı daha önce yapılmış olsun. MES'i kapatıp `erp` ile yeniden aç: Windows `cmd /c "Baslaticilar\MES Web.cmd" demo erp`, macOS `"Baslaticilar/MES Web.command" demo erp`.

| # | Yap | Dikkat |
|---|---|---|
| 1 | `http://127.0.0.1:8081/app/work-order` → **Add Work Order** | |
| 2 | **Item To Manufacture**: `ATL-KUTU-RED`, `ATL-KUTU-YELLOW` ya da `ATL-KUTU-BLUE` | **BOM No** ve dört operasyon kendiliğinden gelir |
| 3 | **Qty To Manufacture**: `3` | Tam sayı olmalı |
| 4 | **Skip Material Transfer to WIP Warehouse** kutusunu işaretle | Malzeme doğrudan depodan düşer |
| 5 | **Default source Warehouse**: `Stores - ATL`, **Work-in-Progress Warehouse**: `Work In Progress - ATL`, **Target Warehouse**: `Finished Goods - ATL` | Hedef depo boşsa emir onaylanmaz |
| 6 | **More Info** sekmesinde **MES Color**: `red`, `yellow` ya da `blue` | **En çok unutulan adım.** Ürünle aynı renk, İngilizce yazılır. Boşsa emir MES'e gelmez |
| 7 | **Save**, sonra **Submit** ve onayla | Taslak emir MES'e gelmez. Onaydan sonra dört Job Card oluşur |
| 8 | Yaklaşık 15 saniye bekle, giyotin kioskuna bak | Emir "Günün iş emirleri" listesinde |
| 9 | Emri dört istasyondan geçir, ERPNext sayfasını yenile | Dört Job Card onaylı, emir `Completed` |

**ERPNext'te yapmayın:** İş emrindeki **Start** ya da **Finish** düğmesine basmayın, Job Card'ları elle başlatmayın. Bunları MES yapar; elle yapılırsa kayıtlar çakışır.

**Emir MES'e gelmediyse sırayla bakın:** Emir onaylandı mı (Submit)? MES Color dolu mu? MES `erp` ile mi açıldı? Panelde ERPNext bağlantısı var mı? MES Color'ı onaydan sonra değiştiremiyorsanız emri iptal edip (Cancel) yenisini açın.

## 6. Hocanın sorabilecekleri

| Soru | Kısa cevap |
|---|---|
| MES ne işe yarıyor? | ERP "ne üretilecek" der, makineler üretir. MES arada durur: işi istasyonlara dağıtır, olanı kaydeder, sonucu ERP'ye bildirir |
| Emir nereden geliyor? | ERPNext'teki onaylı üretim emrinden. MES yaklaşık 15 saniyede bir okur. Demoda örnek dosyadan gelir |
| Yeni emir nasıl açılır? | ERPNext'te Work Order: ürün, adet, depolar, MES rengi, sonra Submit. MES kısa sürede kendisi alır (Tur 6) |
| ERPNext'e ne gidiyor? | Her istasyon bitince kendi Job Card'ı onaylanır. Paketleme bitince mamul stok girişi yapılır. Hurda, kayıp olarak yazılır. Bütün kutular hurdaysa mamul girişi yapılmaz, emir `Closed` olur |
| 3 kutunun 1'i hurdaysa? | ERPNext'te 2 üretilen, 1 kayıp; emir `Completed` olur |
| ERPNext kapanırsa üretim durur mu? | MES önceden aldığı emirlerle çalışır, yeni emir gelmez. Bildirimler sırada bekler, bağlantı gelince yeniden denenir; aynı kayıt ikinci kez açılmaz |
| Neden 6 kesim? | Kutu başına 2 bant gerekir, 3 kutu × 2 |
| Fazla kesersek? | İş bitince fazla bant, rengine göre ara stoğa yazılır. Sonraki emrin kesim hedefini azaltmaz |
| Giyotin neden izinsiz çalışmıyor? | İzin için vardiya açık, giyotin kontrol listesi tamam, kesim emri başlamış ve cihaz bağlı olmalı. İş bitince izin kapanır |
| Kutunun rengini kim belirliyor? | Emir beklenen rengi söyler, banttaki sensör gerçek rengi okur. Uyuşmazsa operatör karar verir |
| Belirsiz ve rework nedir? | Sensör rengi okuyamazsa kutu "Belirsiz" sayılır. Operatör yeniden denemek için **Rework** (kutu tekrar banda konur), ayırmak için **Hurda** seçer |
| Banda 3'ten fazla kutu koyarsak? | Fazlası "fazla" görünür, emre ve ERPNext'e yazılmaz |
| "Kalan kutuları kayıp say" ne yapar? | Banda hiç gelmeyecek kutuları hurda yazar, böylece emir bitirilebilir. Önce bandın boş olduğuna ve yeniden konacak kutu kalmadığına bakılır |
| OEE nedir? | Kullanılabilirlik × Performans × Kalite: çalıştığımız süre, hızımız, sağlam oranımız |
| Arıza neyi düşürür? Hurda neyi? | Arıza kullanılabilirliği, hurda kaliteyi |
| Performans neden düşük ya da %100? | Kullandığımız "Hedef Bazli" modda üretilen adet, o ana kadar beklenen adede bölünür; en fazla %100 görünür. Hedefin gerisindeyken düşük, önündeyken 100 görünür. Hedefi ERPNext'ten almayı planlıyoruz, yöntemi henüz kararlaştırılmadı |
| İkiz ne işe yarar? | Hattı uzaktan izletir. Kontrol etmez. AnyLogic benzetimi de SİM kipinde aynı ekranda izlenir ve gerçek kayda karışmaz |
| "Durdur" acil durdurma mı? | Hayır, yalnız bandı durduran bir yazılım komutudur; robot başladığı hareketi bitirebilir. Hatta ayrı bir acil durdurma düğmesi yok, tehlikede enerji kesilir |
| Kayıtlar nerede? | Günlük Excel dosyasında, MES'in durum dosyasında ve ERPNext'te. Demoda yalnız `logs/demo/` altında |

Cevabı bilmiyorsan "bunu bilmiyorum, kayıttan bakabiliriz" de. Uydurma.

## 7. Gerçek hatta farklı olanlar
Yarın MES'i ve ERPNext'i **Ertunga açar**. Siz kioskları kullanırsınız; kioskların o günkü adreslerini Ertunga verir.

| Demo | Gerçek hat |
|---|---|
| Enter ile kesim | Banda yer ver, elini çek, **iki düğmeye aynı anda** bas. `İZİN AÇIK` olmadan kesmez |
| `fake_mega.py` ile kutu | Önce kioskta emri başlat. Bant duruyorsa Ertunga'nın onayıyla **Başlat**'a bas. Kutuları **ondan sonra** banda koy; kuyrukta en çok **6** kutu olabilir, dolunca bekle |
| Kutu hemen sonuçlanır | Sensör okur, robot kasaya taşır. Kutu ekranda sonuçlanmadan İşi bitir açılmaz |
| Örnek emir | ERPNext emri: `MFG-WO-2026-00012` kırmızı, `00013` sarı, `00014` mavi, hepsi 3 kutu. Paketlemeden sonra ERPNext sayfasını yenile; bildirimler işlenince `Completed` görünür (bütün kutular hurdaysa `Closed`), yarım dakikayı bulabilir |

**Güvenlik:** Robot ve servo hareket ederken elini uzatma. Kutu sıkışırsa **elle müdahale etme**: uzak dur ve Ertunga'ya haber ver. **Durdur**'a yalnız güvenli yerdeysen bas. Enerji güvenli biçimde kesilmeden kimse uzanmaz. `İZİN AÇIK` yalnız üretim iznidir, "güvenli" demek değildir. Kabloya, karta ve kart yazılımına dokunma.

**Takılırsan:** Dur, ekrandaki yazıyı sesli oku, büyük yeşil düğmenin ne istediğine bak. Rastgele düğmeye basma, MES penceresini kapatma.

## 8. Yarın sabah
- [ ] Hoca gelmeden hatta 3 kutuluk bir emri Ertunga'nın yanında kendiniz yürütün
- [ ] Bant, kutu, 2'lik ve 1'lik paket, kılavuz hazır
- [ ] Dört kiosk, ikiz ve ERPNext açık
- [ ] Kim hangi istasyonda başlayacak, belli
