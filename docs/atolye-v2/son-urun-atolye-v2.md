# Atölye v2: son ürün tanımı

Tarih: 2026-12-10. Durum: **Ertunga onayladı (2026-12-10)**. Önerilen maddeler [Ö] de onaylandı. Bu belge [ray-plani-atolye-mes-v2.md](ray-plani-atolye-mes-v2.md) adımlarının dayanağıdır. Ürün kesinleşince ray planı buna göre güncellenir.

Etiketler:
- **[E]** Ertunga'nın kararı.
- **[Ö]** Claude'un önerisi, Ertunga onayladı.

## 1. Başlangıç noktası
- [E] Temiz `main` (Faz 0 sonrası `v1-temiz-taban`) + giyotin yazılımı.
  - Düzeltme (2026-12-11, Ertunga kararı): giyotinin tabanı `at-zeze`'deki büyük yazılım (protokol 4) değil, `main`'deki küçük Nano kodu (`Giyotin_kontrol/src/main.cpp`, 94 satır) + izin mandalı (`IZIN 1` / `IZIN 0`) ve konveyörün düz metin ESP32 köprüsünden (`CPP/esp32.cpp`) kopyalanan köprüdür. `at-zeze` dondurulmuştur (`arsiv/at-zeze-a3843f7`), yalnız okunur. Ayrıntı: [ray-plani-atolye-mes-v2.md](ray-plani-atolye-mes-v2.md) Durak 5.
- [E] Raspberry kamera kullanılmaz. Kodu ve yeri olduğu gibi durur, kimse dokunmaz.

## 2. Akış
1. [E] **ERPNext → MES:** ERPNext'te açılan iş emri otomatik olarak MES'e düşer. Lot bölme yok. Aynı iş emri, olduğu gibi istasyonlara iner.
   - [Ö] Kesim istasyonunun minimum kesim adedi BOM'dan hesaplanır: kutu adedi × 2 bant.
2. **Kesim (Giyotin):**
   - [E] Vardiya açıksa ve iş emri başlatıldıysa MES giyotine izin verir.
   - [E] İzin iş emri boyunca açık kalır. İş emri bitince kapanır. Yeni iş emrinde "Başla"ya basılınca yeniden açılır.
   - [E] Operatör fiziksel butonla keser. Giyotin kalkınca kioskta "1 kesim" görünür. Her kesim 1 kesilmiş bant üretir.
   - [E] İş emrindeki kesim adedi minimumdur. Fazla kesim serbesttir ve kaydedilir.
   - [E] "İşi bitir" ile iş emri bu istasyonda biter, sonraki istasyona geçer.
   - [Ö] "İşi bitir" düğmesi minimum adede ulaşınca açılır.
   - [Ö] Fazla bant ara stokta kalır, sonraki iş emrinde kullanılır.
   - [Ö] Bağlantı koparsa ya da vardiya kapanırsa izin hemen kapanır. Güvenli taraf: kesim yapılamaz.
3. **Bantlama / Kaplama:**
   - [E] Depodan 1 renksiz kutu ve 2 kesilmiş bant istenir. Operatör "sıradaki adım" düğmeleriyle ilerler (MES'teki adım akışı gibi) ve iş emrini bitirir.
   - [Ö] Adım listesi `at-zeze`'deki bantlama adımlarından (`station_workflow.py` `taping_steps`) alınır.
   - [Ö] Kutunun kimliği burada doğar.
4. **Konveyör:**
   - [E] Eskisi gibi çalışır, ama kimliği başlatan değil, onaylayan taraftır. Kalite kontrol saati gibi davranır.
   - [Ö] Renk sensörünün okuduğu renk iş emrindeki renkle uyuşuyorsa onay, uyuşmuyorsa red.
   - [Ö] Konveyörün kendi `item_id`'si sırayla kutu kimliğine bağlanır. Böylece çekirdek kod değişmez.
5. **Paketleme:** [E] Eskisi gibi, kolileme. [E] Son istasyondur. Kutu emri kapandıktan sonra ayrı bir paket emri açılır (`main`'in mevcut paket emri yapısı).
6. **ERPNext'e sonuç:**
   - [E] İş emri bitince sonuç ERPNext'e aktarılır.
   - [E] Sade model: BOM operasyonsuz kurulur, tek stok girişi (Manufacture) yazılır.
   - [E] Mimari tam modele (4 operasyon, Job Card) geçişe hazır kurulur.
7. **Babylon:** [E] Tüm akışı "GERÇEK" rozetiyle gösterir.

## 3. Kayıt
- [E] Excel MES'in geçici veritabanıdır. Mantığı olay artırımlıdır, ayrık olay benzetimine benzer. İleride SQLite'a geçilebilir.
- [E] Giyotinin her olayı Excel'de tek tek görünür: butona basıldı, indi, kalktı.
- [Ö] Yeni olay numaraları 40'tan başlar. `main`'in 2-34 numaraları kaymaz.

## 4. İki kip: GERÇEK ve SİM
- [E] AnyLogic fiziksel sistemin kopyasıdır. MQTT ile MES'e bağlanır ve sanki gerçek hat çalışıyormuş gibi davranır.
- [E] Simülasyon, geçmiş MES verilerini (Excel olay kayıtlarını) yeniden oynatabilir. `at-zeze`'de yarım hâli var.
- [E] Sıra: önce geçmiş kaydı oynatma (`99_Raw_Logs`), AnyLogic adaptörü rayın son durağı.
- [E] Kesim minimumu her zaman kutu adedi × 2'dir, ara stok düşülmez. Ara stoktaki fazla bant bantlamada önce kullanılır.
- [E] Kipler ayrı tutulur:

| | GERÇEK kip | SİM kip |
|---|---|---|
| Hat | fiziksel | AnyLogic veya geçmiş kayıt oynatma |
| MQTT kökü | `sau/iot/...` (bugünkü) | ayrı kök, ör. `sau/iot/sim/...` |
| Excel ve durum dosyası | gerçek | ayrı dosyalar |
| ERPNext'e yazar mı | evet | hayır |
| Babylon rozeti | GERÇEK | SİM |

## 5. Değişime hazır iki kapı [E: tam modele ve SQLite'a geçişe uygun mimari]
- [Ö] **ERP kapısı:** MES her istasyon iş emri bittiğinde "operasyon tamamlandı" olayını kendi kaydına şimdiden yazar. Sade modelde ERPNext'e yalnız son stok girişi gider. Tam model, bu kayıttan Job Card üreten yeni bir yazıcı eklemekten ibarettir. İstasyon tablosu ERPNext operasyon adlarını zaten taşır.
- [Ö] **Kayıt kapısı:** Yeni kod Excel'e doğrudan değil, tek bir "kaydet" katmanı üzerinden yazar. Bu katman otomatik çalışır, operatörün bastığı bir düğme değildir. SQLite'a geçiş o katmanın arkasında kalır.

## 6. Kalite reddi
- [E] Konveyörde renk uyuşmazsa kutu hurdaya ayrılır ve hurda sayılır. İş emri eksik üretimle biter. ERPNext'e yalnız iyi adet gider. Yeniden işleme yok.
- Düzeltme (2026-12-10): `main` renk uyuşmazlığını otomatik hurdaya ayırmıyor. Her ürün `GOOD` biter (`oee_state.py:3458`), uymayan renk yalnız iş emrine sayılmaz (`:2673-2675`). `main` eksik üretimle kapatamıyor (`:4786-4787`) ve tek aktif iş emri taşıyor (`:4505-4507`). Onay/hurda kararını `stations/` içinde yeni kart B2.8 verir. Eksikte kapatma Atölye prizine eklenir (B1.5, ~25 satır). Ayrıntı: [ray-plani-atolye-mes-v2.md](ray-plani-atolye-mes-v2.md) B2.8 ve B1.5.
