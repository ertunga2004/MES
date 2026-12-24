# İkizde bantlama ve paketleme: iş belgesi

**Yapan:** Zehra · **İnceleyen ve birleştiren:** Ertunga · **Dal:** `v2/zehra/ikiz-bantlama` · **Taban ve PR hedefi:** `atolye-mes-v2`

**Sıra:** Önce issue #58'deki tam deneme, sonra bu iş. 24 Aralık akşamı hazır değilse teslime girmez, ikiz bugünkü hâliyle kalır.

## 1. Sorun
Bantlama masasındaki kutu sabittir: üstünde her zaman **mavi** bant durur. Sarı emirde de, masa boşken de aynı görünür. Paketlemenin durumu ikizde hiç yoktur.

## 2. Hedef
`/ikiz` ekranında:
1. Masadaki kutu, bantlama kioskundaki adımı ve emrin rengini gösterir.
2. "Giyotin" kutucuğunun altında "Bantlama" ve "Paketleme" kutucukları emri, rengi ve adedi yazar.

Aşağıdaki görüntü çalışan bir denemeden alındı; hedef budur. Üst sıra: adım 0, 2, 3. Alt sıra: sarı adım 4, kırmızı adım 4, bilinmeyen renk adım 4.

![Hedef görünüm](ikiz-bantlama-hedef.png)

## 3. Kapsam
**Değişecek dosyalar yalnız bunlardır** (hepsi `mes_web/static/` altında):

| Dosya | Değişiklik |
|---|---|
| `ikiz.html` | `data-twin-giyotin` listesine iki satır |
| `digital-twin.css` | İki yeni kutucuğun yazı boyutu |
| `ikiz-olaylar.js` | Veriyi okuyan yeni bir işlev ve onun çağrısı |
| `digital-twin.js` | Yeni `acceptStationView` ve masanın görünümü |

**Dokunulmayacaklar:**
- Bütün Python dosyaları, `digital-twin/` klasörü (`engine/model.js` dahil), kiosk ve panel dosyaları, testler, başlatıcılar, `CPP/*`.
- `ikiz-olaylar.js` içindeki `readMode`, `readCuttingColor`, `connectDashboard`, `pollStationEvents`.
- `digital-twin.js` içindeki giyotin, konveyör, robot ve AnyLogic kodu. İstisna yalnız bölüm 6'da adı geçen yerlerdir.

**Yapılmayacaklar:** Yeni API ucu, yeni paket, 3B paketleme sahnesi, yeni kamera düğmesi, animasyon, kod temizliği, dosya biçimini toptan düzeltme. Aklına gelen ek fikri koda değil PR'a yaz.

İkiz yalnız izler: eklenen kod **yalnız `GET`** isteği atar. (Kabul denemesinde kioskları normal kullanmak serbesttir.)

## 4. Veri
Uçlar hazırdır, değiştirilmez.

| Uç | Kullanılacak alan |
|---|---|
| `/api/v2/bantlama` | `order_id`, `renk`, `aktif_kutu`, `adim`, `teslim_sayisi` |
| `/api/v2/paketleme` | `order_id`, `renk`, `paketler[].durum` |
| `/api/v2/istasyonlar` | `progress.emirler[]` içinde `order_id` ve `istasyonlar.bantlama.minimum` |

- `order_id` boş metinse (`""`) o istasyonda emir yoktur.
- `adim`, masadaki kutunun **tamamlanan** son adımıdır; sıradaki adım değildir. Kutu varken 1-4 arasındadır.
- Masada kutu yoksa `aktif_kutu` `null`, `adim` 0 olur: emir yokken, kutular arasında ve "Konveyöre ver"den sonra. `adim` 5 bu uçta hiç görünmez.
- `teslim_sayisi`, emirde konveyöre verilen toplam kutudur; `minimum`, emrin kutu hedefidir.
- Yalnız `red`, `yellow`, `blue` tanınır. `unknown` dahil diğer her değer tanınmayan renktir.
- Bantlamanın emri giyotinin ve konveyörün emrinden **farklı olabilir**. Renk `cuttingTapeColor`'dan ya da `activeOrderId`'den alınmaz.
- `minimum`, `bantlama.order_id` ile eşleşen emir satırından okunur; listenin ilk satırından değil.

## 5. Görünüm kuralları
### Masa

| Durum | Kutu | Üst bant |
|---|---|---|
| Emir yok, `aktif_kutu` `null` ya da veri alınamadı | gizli | gizli |
| `adim` 1 veya 2 | karton rengi | gizli |
| `adim` 3 (üstü kaplandı) | karton rengi | emrin rengi |
| `adim` 4 (etrafı kaplandı) | emrin rengi | emrin rengi |

Renk tanınmıyorsa mevcut `tapeColors.unknown` (gri) kullanılır. `tapeColors` içinde `green` de vardır; bu iş için o da tanınmayan renktir.

Kutu 4. adımdan yeni kutunun 1. adımına geçince yeniden karton rengine döner.

### Yazılar

| Durum | Bantlama | Paketleme |
|---|---|---|
| İlk yanıt gelmedi | `Veri bekleniyor` | `Veri bekleniyor` |
| Emir yok | `Emir yok` | `Emir yok` |
| Emir var | `MFG-WO-2026-00009 · Sarı · 1 / 3 kutu` | `MFG-WO-2026-00008 · Kırmızı · 1 / 2 paket` |
| İsteklerden en az biri başarısız | `Veri alınamadı` | `Veri alınamadı` |

- Öncelik sırası: (1) isteklerden biri başarısızsa iki alana da `Veri alınamadı`; (2) üçü de başarılıysa her istasyon için `order_id` boşsa `Emir yok`; (3) değilse emir bilgisi.
- Bantlama: `teslim_sayisi / minimum`. Emir satırı bulunamazsa yalnız `1 kutu` yazılır, hedef uydurulmaz.
- Paketleme: `durum === "bitti"` olan paket sayısı / `paketler.length`. Emir var ama paket listesi boşsa `Paket yok` yazılır. Sayılan şey kutu değil pakettir.
- Renk adları: Kırmızı, Sarı, Mavi; tanınmıyorsa `Renk yok`.
- Yazılar `textContent` ile yazılır, `innerHTML` kullanılmaz.

## 6. Uygulama adımları
1. **`ikiz.html`**: `data-twin-giyotin` listesindeki giyotin satırının altına, aynı `<div><dt>…</dt><dd>…</dd></div>` yapısında iki satır ekle. `dd` öznitelikleri: `data-twin-bantlama` ve `data-twin-paketleme`. Başlangıç yazısı `Veri bekleniyor`.
2. **`digital-twin.css`**: yalnız bu iki alana daha küçük yazı ve `overflow-wrap: anywhere`.
3. **`ikiz-olaylar.js`**: `pollStationView(acceptStationView, signal)` ekle.
   - Üç ucu aynı anda, `cache: "no-store"` ile oku. Her isteğin sinyali `AbortSignal.any([signal, AbortSignal.timeout(4000)])` olsun; yanıt `ok` değilse hata say.
   - Üçünü de, JSON okuması dahil, `Promise.allSettled` ile bekle. `Promise.all` kullanma: biri hata verince diğerleri sürerken yeni tur başlar ve istekler üst üste biner.
   - Biri bile başarısızsa yazıları `Veri alınamadı` yap ve `acceptStationView(null)` çağır. Hata bu işlevin dışına çıkmasın.
   - Üç istek de sonuçlandıktan 1 saniye sonra yeni turu `setTimeout` ile kur. `setInterval` kullanma.
   - `signal` iptal edilince zamanlayıcıyı temizle; ekrana yazma, sahneyi güncelleme, yeni tur kurma.
   - Dosyanın sonunda `digital-twin.js`'ten `acceptStationView`'ı da al, `pollStationEvents`'ten sonra bu işlevi çağır.
4. **`digital-twin.js`**:
   - `acceptStationView(view)` dışa aktar. `view`: `{ renk, adim }` ya da `null`; `aktif_kutu` yoksa `adim` 0 verilir. Son değeri modül değişkeninde sakla; `source.value === "live"` ise sahneye uygula.
   - Parçaları `getMeshByName("Bantlanacak kutu")` ve `getMeshByName("Mavi paketleme bandı")` ile bul. Biri yoksa hiçbir şey yapma, hata verme.
   - `model` nesnesine masayı bölüm 5'e göre çizen bir işlev ve masayı ilk hâline döndüren bir işlev ekle.
   - `live()` içinde saklanan son değeri uygula. İlk açılışta bu değer `null` olur ve masa boş başlar; yapılmazsa veri gelene kadar eski mavi bantlı kutu görünür.
   - `demo()` ve `anylogic()` içinde masayı ilk hâline döndür: kutu ve bant görünür, malzemeler özgün. `/ikiz` sayfası her zaman `live` açılır; yeni iki kutucuğu kaynağa göre gizleyen kod yazma.

**Üç tuzak:**
- Özgün malzemenin rengini **değiştirme**. Aynı malzemeyi başka parçalar da kullanabilir ve onlar da boyanır. Kopyala (`clone`), kopyanın `albedoColor`'ını değiştir. Örnek: dosyadaki `liveTapeMaterial`.
- Kopyayı bir kez oluştur, her saniye yeniden oluşturma; bellek dolar.
- Gizlemek için `setEnabled(false)` kullan, parçayı `dispose` etme.

## 7. Yapay zekâ aracına verilecek metin
> Yalnız şu dosyalara dokun: `mes_web/static/ikiz.html`, `mes_web/static/digital-twin.css`, `mes_web/static/ikiz-olaylar.js`, `mes_web/static/digital-twin.js`. Başka dosyayı değiştirme, yeniden adlandırma, biçimlendirme.
> `docs/atolye-v2/ikiz-bantlama-plani.md` belgesini baştan sona oku ve aynen uygula. Belgede olmayan özellik ekleme. Belge ile kod çelişirse dur ve sor.
> Mevcut testleri silme, atlama, `skip` ekleme, beklenen değerini değiştirme. Yeni paket ekleme. Yalnız `GET` isteği kullan.
> Değiştirdiğin her dosya için ne yaptığını iki cümleyle açıkla. İşin sonunda `python -m unittest discover -s tests` çıktısını göster.

## 8. Kabul denemesi
`demo` kipinde, `erp` olmadan. `fiziksel`, `izle` ve parametresiz açılış kullanılmaz.

**Hazırlık**
1. Temiz başla: MES kapalıyken `logs/demo/oee_runtime_state.json` dosyasının adını `oee_runtime_state-onceki.json` yap. Yalnız `logs/demo/` içindekine dokun; `logs/` kökündeki aynı adlı dosya gerçek kayıttır. MES açılınca üç örnek emir kendiliğinden yüklenir.
2. [KURULUM.md](../KURULUM.md) "Demo + sahte cihaz" bölümündeki yerel broker'ı aç, sonra MES'i `demo` ile aç, sonra `python tools/fake_giyotin.py` çalıştır.
3. Emirler, her biri 3 kutu: **A** `ORNEK-KRM-001` (kırmızı), **B** `ORNEK-SAR-001` (sarı), **C** `ORNEK-MAV-001` (mavi).
4. Giyotin kioskunda (`/istasyon/kesim`) işe başla ve kontrol listesini tamamla. A'yı başlat, kioskta `İZİN AÇIK` yazısını bekle, sahte giyotinde Enter ile 6 kesim yap, işi bitir. Aynısını B için yap. **C'yi başlatma**, 8. satırda gerekecek.
5. Bantlama, konveyör ve paketleme kiosklarında da ayrı ayrı **İşe başla** ve **Kontrolleri tamamla** adımlarını yap. Her istasyon kendi kontrolü bitmeden emir başlatmaz.
6. İkizi (`/ikiz`) ve bantlama kioskunu (`/istasyon/bantlama`) yan yana aç.

| # | Yap | İkizde beklenen |
|---|---|---|
| 1 | Bantlamada henüz emir başlatma | Masa boş, ikisinde de `Emir yok` |
| 2 | A'yı başlat, "Kutuyu masaya koy" | Karton kutu, `0 / 3 kutu` |
| 3 | "Gerekli bandı al" | Görüntü değişmez |
| 4 | "Üstünü kapla" | Yalnız üstü kırmızı |
| 5 | "Etrafını kapla", sonra ikizi yenile | Bütün kutu kırmızı; yenilemeden sonra da aynı |
| 6 | "Konveyöre ver" | Masa boşalır, `1 / 3 kutu` |
| 7 | A'nın kalan 2 kutusunu bitir, işi bitir. B'yi başlat, ilk kutuyu "Etrafını kapla"ya kadar getir ve **orada bırak** | Önce karton, sonra bütün kutu sarı; B'nin numarası, `0 / 3 kutu` |
| 8 | Giyotinde C'yi başlat, `İZİN AÇIK` yazısını bekle, ikize bakarken bir kesim yap | Giyotindeki bant mavi, masadaki kutu sarı; giyotin lambası ve yazısı kısa süre (yarım saniye kadar) tepki verir, sonra `Kesim yok` döner |
| 9 | Konveyör kioskunda (`/kiosk/konveyor`) A'yı başlat, sonra `python tools/fake_mega.py --renkler KIRMIZI,KIRMIZI,KIRMIZI --ilk-id 101 --aralik 5` | Kırmızı kutular bantta ilerler ve kırmızı kasaya eklenir; masa sarı kalır |
| 10 | Üç kutu sağlam görününce konveyörde işi bitir. Paketlemede (`/istasyon/paketleme`) A'yı başlat | `0 / 2 paket` |
| 11 | İlk (2'lik) paketin bütün adımlarını tamamla | `1 / 2 paket` |
| 12 | Kamera düğmelerine sırayla bas | Eskisi gibi çalışır |
| 13 | Pencereyi 390 px genişliğe daralt | Yazılar kutucuktan taşmaz |
| 14 | İkiz sekmesi **açık kalsın, yenileme**. MES'i kapat | İkisinde de `Veri alınamadı`, masa boş |
| 15 | MES'i yine `demo` ile aç, ikizi yenileme | Kendiliğinden düzelir: B'nin sarı kutusu ve A'nın `1 / 2 paket` bilgisi geri gelir |

İkiz yaklaşık saniyede bir yenilenir. Sonraki adıma geçmeden beklenen görüntüyü gör; hızlı geçilen adımın görünmemesi hata değildir. MES yeniden açılınca vardiya kapalı görünür, bu bilinen davranıştır.

Tarayıcı konsolunda (F12) yeni hata olmamalı. 14. satırda MES kapalıyken görünen bağlantı hataları beklenir.

## 9. PR'da istenenler
- [ ] `git diff --stat origin/atolye-mes-v2...HEAD` çıktısında yalnız bölüm 3'teki dört dosya var
- [ ] Tam test çıktısı: 460 test, `OK` (macOS: `.venv/bin/python -m unittest discover -s tests`)
- [ ] `python tools/kilit_denetimi.py` → `KILITLI_DEGISIKLIK = 0`
- [ ] Bölüm 8 tablosu, her satırda geçti/kaldı
- [ ] Ekran görüntüleri: 2, 4, 5, 7, 8, 11, 14 ve 15. satırlar

Bir adım kalırsa PR'ı taslak aç ve sorunu yaz; belge dışı bir çözüm ekleme.

## 10. Geri alma
Değişiklik kayıtlı veriye dokunmaz. Sorun çıkarsa PR geri alınır, MES'in çalıştığı bilgisayarda `git pull` yapılır ve ikiz sayfası yenilenir; MES yeniden başlatılmaz.
