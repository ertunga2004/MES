# Atölye MES v2 ray planı (Zeynep ve Zehra için)

Tarih: 2026-12-11. Durum: **öğrenci planı; iş bölümü: Öneri B (dikey dilim), Ertunga kararı 2026-12-11. Zehra giyotin rayı, Zeynep kutu + ERPNext rayı** (karar ve gerekçe bölüm 11'de). Önceki plan taslakları bunun yerine geçmez.
Dayanaklar: [son-urun-atolye-v2.md](son-urun-atolye-v2.md) (onaylı ürün, tek doğruluk kaynağı), Ertunga'nın proje kararları (2026-12-11 dahil; bu belgeye işlendi), [giyotin-erpnext-tasarim.md](giyotin-erpnext-tasarim.md). Ray revizyonu ve Faz 1 raporları Atölye'nin iç belgeleridir, repoda yoktur; sonuçları bu plana ve [README.md](README.md) tablosuna işlendi.
Kod: GitHub `ertunga2004/MES`, dal `atolye-mes-v2`. Başlangıç: **dalın güncel ucu** (305 test; GitHub'da). Tarihsel taban etiketi `v2-taban` (`6942456`, 292 test; Faz 0-1 sonu). Ondan sonra Atölye B1.8 ekini (`3ee6aac`), belgeleri ve P-hurda prizini ekledi. Bu belgedeki dosya ve fonksiyon adları dalın güncel ucundan alındı.

**Tren rayı ne demek:** her adım küçüktür, sonu ölçülür (Bitti), tek PR'dır, `git revert` ile geri alınır ve sırası bellidir. Önceki adım bitmeden sonraki başlamaz.

---

## 1. Ne yapıyoruz

Son ürünün akışı 7 adımdır:

1. **ERPNext → MES.** ERPNext'te açılan iş emri kendiliğinden MES'e düşer. Lot bölme yok.
2. **Kesim (giyotin).** Giyotin tuşla inip kalkan basit bir makinedir. Vardiya açık ve iş emri başlatılmışsa MES `IZIN 1` gönderir; giyotin `IZIN 0` gelene kadar çalışır. İzin 0 iken tuşa basılsa da hareket olmaz. Kesim başına izin döngüsü yok. Her kesim 1 bant üretir ve tablette "1 kesim" görünür. Minimum kesim = kutu adedi × 2. Fazla kesim serbesttir, ara stoka gider. "İşi bitir" minimuma ulaşınca açılır. Giyotinin üst açısı, alt açısı ve hızı MES'in elle komut kutusundan ayarlanır ve giyotinin EEPROM'una kaydedilir.
3. **Bantlama.** Kutunun kimliği burada doğar. Operatör 5 adımlı akışla ilerler: kutuyu koy, bandı al, üstünü kapla, etrafını kapla, konveyöre ver.
4. **Konveyör.** Eskisi gibi çalışır, ama kalite kontrol saatidir. Okunan renk iş emri rengiyse onay, değilse hurda.
5. **Paketleme.** Eskisi gibi. Kutu emri kapandıktan sonra ayrı paket emri açılır.
6. **ERPNext'e sonuç.** İş emri bitince tek stok girişi (Manufacture) yazılır. Yalnız iyi adet gider. Eksikse emir kapatılır.
7. **Babylon ikizi.** Akışı "GERÇEK" rozetiyle gösterir. Ayrı bir süreçte (port 8090) "SİM" kipi geçmiş kaydı oynatır. SİM hiçbir zaman gerçeğe karışmaz.

MES'in kalbi olan büyük dosyalara siz dokunmazsınız. Gereken "prizleri" Atölye taktı (bölüm 4). Sizin kodunuz `mes_web/stations/`, `mes_web/erpnext/`, `mes_web/static/istasyon.*`, `tools/`, `erpnext/`, giyotin yazılımı, başlatıcılar ve yeni testlerdedir.

---

## 2. İlk gün: klon, kurulum, ilk kontrol

Ayrıntılı kurulum `docs/KURULUM.md`'de. Komutlar burada da var. Hepsi **repo kökünden** çalışır.

**GitHub düzeni (hazır):**
- `atolye-mes-v2` dalı ve tarihsel `v2-taban` etiketi GitHub'da. Siz her zaman dalın güncel ucundan başlarsınız.
- `main` ve `atolye-mes-v2` korumalı: PR zorunlu, kod sahibi Ertunga'nın onayı gerekir (`.github/CODEOWNERS`), zorla push ve dal silme kapalı. Bu dallara doğrudan push edemezsiniz.
- Siz kendi adım dalınızı (`v2/<ad>/<adım>`) GitHub'a gönderir, `atolye-mes-v2`'ye PR açarsınız. Dal açabilmek için repoya yazma izniniz olmalı; yoksa ilk gün Ertunga'ya söyleyin.

**Eski `at-zeze` dalı donduruldu.** Arşiv etiketi: `arsiv/at-zeze-a3843f7`. Oraya commit atılmaz. Yalnız okumak ve dosya almak için kullanılır. Eski bir klonunuz varsa ona dokunmayın, yeni klasöre temiz klon alın.

### Windows (Zeynep)

```powershell
git clone https://github.com/ertunga2004/MES.git
cd MES
git switch atolye-mes-v2
git config user.name "Zeynep <Soyad>"
git config user.email "<kendi e-postan>"
git describe --tags            # beklenen: v2-taban-<sayı>-g<hash> (v2-taban ile başlamalı)
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r mes_web\requirements.txt
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe tools\check_launchers.py
.venv\Scripts\python.exe tools\kilit_denetimi.py
cmd /c "Baslaticilar\MES Web.cmd" demo
```

### macOS (Zehra)

```bash
git clone https://github.com/ertunga2004/MES.git
cd MES
git switch atolye-mes-v2
git config user.name "Zehra <Soyad>"
git config user.email "<kendi e-postan>"
git describe --tags            # beklenen: v2-taban-<sayı>-g<hash> (v2-taban ile başlamalı)
python3.11 --version           # 3.11 olmalı (KURULUM.md; 3.11.15 doğrulandı); yoksa brew install python@3.11 ya da python.org 3.11
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r mes_web/requirements.txt
.venv/bin/python -m unittest discover -s tests
.venv/bin/python tools/check_launchers.py
.venv/bin/python tools/kilit_denetimi.py
"Baslaticilar/MES Web.command" demo
```

macOS "tanımlanamayan geliştirici" derse: dosyaya sağ tık > Aç. "Çalıştırılamıyor" derse bir kez `chmod +x "Baslaticilar/MES Web.command"`.

### Beklenen çıktılar

| Komut | Beklenen |
|---|---|
| test | `Ran 305 tests ... OK` (Atölye test eklediyse daha fazla; az olamaz) |
| `check_launchers` | `MISSING = 0` |
| `kilit_denetimi` (taban varsayılanı `atolye-mes-v2` dalı) | `KILITLI_DEGISIKLIK = 0`. `--taban v2-taban` kullanmayın: Atölye `v2-taban`'dan sonra kilitli dosyalara ekleme yaptı, yanlış ihlal gösterir |
| Demo | `http://127.0.0.1:8080/istasyon/kesim` ve `/istasyon/bantlama` açılıyor |

Tek test dosyası çalıştırmak için: `-m unittest discover -s tests -p test_stations.py`. `python -m unittest tests.test_x` biçimi bu repoda çalışmaz.

### Yerel broker ve sahte cihazlar

Demo kipi MQTT brokerını `127.0.0.1:18883`'te bekler ama kendisi açmaz. Broker yoksa ekranda `Broker Offline` görünür; bu normaldir. Bu yerel broker yalnız masa denemesi içindir; son ürünün parçası değildir, hat her zaman `broker.emqx.io` ile çalışır.

- Windows: Mosquitto'yu mosquitto.org'dan kur. PowerShell'de tırnaklı exe yolu `&` ile çağrılır. Ayrı pencerede `& "C:\Program Files\mosquitto\mosquitto.exe" -p 18883`.
- macOS: `brew install mosquitto`, ayrı pencerede `$(brew --prefix)/sbin/mosquitto -p 18883`. `mosquitto_sub` ve `mosquitto_pub` Homebrew ile PATH'e girer.

Sahte giyotini bir kez deneyin (her satır ayrı pencerede, repo kökünde).

Windows (PowerShell):

```powershell
& "C:\Program Files\mosquitto\mosquitto_sub.exe" -p 18883 -t "sau/iot/giyotin/#" -v
.venv\Scripts\python.exe tools\fake_giyotin.py --bekci 0
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -p 18883 -t sau/iot/giyotin/cmd -m "IZIN|1"
```

macOS (zsh/bash):

```bash
mosquitto_sub -p 18883 -t "sau/iot/giyotin/#" -v
.venv/bin/python tools/fake_giyotin.py --bekci 0
mosquitto_pub -p 18883 -t sau/iot/giyotin/cmd -m "IZIN|1"
```

`fake_giyotin` penceresinde 3 kez Enter. `mosquitto_sub` 3 kez `BTN|n`, `DOWN|n`, `UP|n` göstermeli. `<python>` Windows'ta `.venv\Scripts\python.exe`, macOS'ta `.venv/bin/python`. Bu belgede `mosquitto_sub` / `mosquitto_pub` geçen her yerde Windows'ta yukarıdaki `& "C:\Program Files\mosquitto\..."` biçimi kullanılır (ya da klasör PATH'e eklenir). Öğrenci elle `IZIN|1`'i yalnız Demo brokerına (18883) gönderir, hat brokerına asla. Tek istisna H2 erken giyotin denemesidir: orada hat brokerına elle izni yalnız Ertunga gönderir.

HTTP denemeleri: Windows PowerShell 5.1'de `curl` aslında `Invoke-WebRequest`'tir. Windows'ta `Invoke-RestMethod` (ya da `curl.exe`) kullanın; macOS'ta `curl`. Örnekler B5.4c ve B3.1'de iki biçimde de var.

**Sahte giyotin ne yapar, ne yapmaz** (`tools/fake_giyotin.py`, B1.8 eki `3ee6aac`):
- İzin ve ayar komutlarını Ek B'deki gibi anlar; `STATE` satırında `ust/alt/hiz` var.
- `STATE`'i yalnız şu anlarda basar: bağlanınca, her `IZIN` komutunda, her kesimde ve `STATUS`'ta. **5 sn'de bir basmaz.**
- Bekçi varsayılanı **5 sn** (gerçek ESP32'de 10 sn). Bekçi yalnız Enter'a basılınca denetlenir: süre dolsa da Enter'a kadar `STATE` `izin=1` kalır.
- Bir kesim anlıktır: `n` kesimin başında artar, `BTN`, `DOWN`, `UP` arka arkaya gider; `busy` her zaman 0, `ERR|MESGUL` hiç oluşmaz.
- `boot` her açılışta rastgele 4 hane. Açılışta `BOOT|` ve `AYAR|` satırı basmaz. "EEPROM" bellektedir: araç kapanınca `KAYDET` kaybolur.
- Bu yüzden zamanlamaya bağlı kabuller (bekçi, 10 sn tazelik, güç kesip açma) yalnız gerçek kartta (B5.5) ölçülür.

### Demo'ya kendi iş emrini koymak

Demo kipi açılışta, durum dosyasında hiç emir yoksa `mes_web/ferp_import/ferp_work_orders.json`'u kendiliğinden yükler (`runtime.py` `start`). O dosyada 1 kırmızı, 1 sarı ve 6 mavi kutuluk emir ile 3 paket emri var; **2 ve 3 kutuluk emir yok.** Kabullerdeki emirleri çalışan Demo'ya şu uçla ekleyin: `POST /api/modules/konveyor_main/work-orders/import`, gövde `{"orders": [...], "replace_existing": false}`. `replace_existing` mutlaka `false`: varsayılanı `true`'dur ve bekleyen bütün emirleri siler.

Windows (PowerShell):

```powershell
$govde = '{"replace_existing": false, "orders": [{"orderId": "WO-DEMO-MAVI2-01", "productCode": "BOX-BLUE", "stockCode": "BOX-BLUE", "stockName": "Mavi Kutu", "productColor": "blue", "quantity": 2}, {"orderId": "WO-DEMO-KIRMIZI3-01", "productCode": "BOX-RED", "stockCode": "BOX-RED", "stockName": "Kirmizi Kutu", "productColor": "red", "quantity": 3}]}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/api/modules/konveyor_main/work-orders/import -ContentType 'application/json' -Body $govde
```

macOS:

```bash
curl -X POST http://127.0.0.1:8080/api/modules/konveyor_main/work-orders/import -H "Content-Type: application/json" -d '{"replace_existing": false, "orders": [{"orderId": "WO-DEMO-MAVI2-01", "productCode": "BOX-BLUE", "stockCode": "BOX-BLUE", "stockName": "Mavi Kutu", "productColor": "blue", "quantity": 2}, {"orderId": "WO-DEMO-KIRMIZI3-01", "productCode": "BOX-RED", "stockCode": "BOX-RED", "stockName": "Kirmizi Kutu", "productColor": "red", "quantity": 3}]}'
```

Her denemede yeni `orderId` kullanın (`-02`, `-03`...): bitmiş emir aynı kimlikle yeniden yüklenince `completed` kalır. `logs/demo/` silinmez; eski denemeler orada durur. Ara stok da denemeler arasında birikir: kabullerde ara stoku "açılışa göre fark" olarak okuyun.

**Telefon kabulü (Demo):** `demo`, `izle`, `fiziksel` (ve B4.4'teki `sim`) kipleri yalnız `127.0.0.1`'i dinler; telefon ya da başka cihaz bağlanamaz. (Argümansız günlük kip `0.0.0.0`'ı dinler ama gerçek hatta yayın açıktır; kabul için açılmaz.) Bu yüzden Demo'daki dokunmatik kabul tarayıcının mobil görünümüyle yapılır (Chrome/Edge: F12 → cihaz araç çubuğu, ör. iPhone 12, dokunma açık; Safari: Geliştir → Duyarlı Tasarım Kipi).

---

## 3. Rayın kuralları

1. **Sıra bozulmaz.** Bir adımın "Bitti" ölçütü sağlanmadan sonraki başlamaz. Raylar yalnız "Ön koşul" satırında birleşir. Hangi kartın kimde olduğu bölüm 11'deki karardan sonra yazılır.
2. **Bir adım = bir dal + bir PR.**
   - Dal adı `v2/<ad>/<adım>`, örnek `v2/zehra/B2.3`. Dal `atolye-mes-v2`'den açılır, GitHub'a kendi dalınız olarak gönderilir, PR `atolye-mes-v2`'ye açılır.
   - PR en çok ~300 satır (arşivden ya da şablondan kopyalanan dosyalar hariç).
   - PR açıklamasında: adım numarası, "Bitti" kanıtı, "nasıl geri alınır".
   - PR'ı Ertunga onaylar ve birleştirir (dal koruması bunu zorunlu kılar). Push'u siz yaparsınız; yapay zekaya push, `reset --hard`, `push --force` yaptırmayın.
   - PR açmadan önce: `git fetch` ve `git merge origin/atolye-mes-v2`, sonra testleri yeniden koşun.
3. **Herkes kendi adıyla commit atar.** Ortak "AT-ZEZE Developer" kimliği yasak.
4. **Yeşil kapı.** Her PR'dan önce ve her akşam:
   - Windows `.venv\Scripts\python.exe -m unittest discover -s tests`
   - macOS `.venv/bin/python -m unittest discover -s tests`
   - Sonuç `OK` olmalı. Test sayısı bir önceki birleşmeden az olamaz (başlangıç 305).
   - Kırmızı bırakılmaz: düzeltilir ya da `git revert` ile geri alınır.
   - `mes_web` kullanan her yeni test dosyası ilk satırlarda `import ortam_izolasyonu` taşır. Unutursanız `test_ortam_izolasyonu` kırmızı olur. Bu satır testlerin gerçek `logs/`'a, gerçek brokera ve ERPNext'e gitmesini engeller.
5. **Kilitli dosyalar** (yalnız Atölye değiştirir; okumak ve kopyalamak serbest). **Güncel liste `AGENTS.md`'de ("kilitli dosyalar") ve `tools/kilit_denetimi.py`'dedir**; burada kopyası tutulmaz, çünkü Atölye listeyi büyütüyor. Örnekler: çekirdek (`mes_web/oee_state.py`, `mes_web/app.py`, `mes_web/config.py`, `CPP/*`, `Giyotin_kontrol/src/main.cpp`), kapılar (`mes_web/stations/kayit.py`, `mes_web/erpnext/kapi.py`), ray iskeleti (`mes_web/stations/routes.py`, `mes_web/stations/ortam.py`), denetim testleri (`tests/test_hurda_prizi.py`, `tests/test_stations_raylar.py` gibi). Şüphede `kilit_denetimi` karar verir.
   - B3.1 birleşince Atölye `erpnext/pwd.yml`'i de kilitler (proje adı ve port korunur).
   - `CPP/esp32.cpp` ve `Giyotin_kontrol/src/main.cpp` giyotin yazılımına şablondur: **kopyalanır, kendisi değişmez.**
   - Her PR'dan önce: `git fetch`, sonra `<python> tools/kilit_denetimi.py --taban origin/atolye-mes-v2` → `KILITLI_DEGISIKLIK = 0`. (İlk gün `--taban` vermeden: varsayılan `atolye-mes-v2` dalı. `--taban v2-taban` hiç kullanılmaz: Atölye ondan sonra kilitli dosyalara ekleme yaptı, yanlış alarm verir.)
   - Denetim testi kırmızıysa testi değil kodu düzeltin.
6. **Yapay zeka çerçevesi.** Her adımda yapay zekaya önce şu metin (`AGENTS.md`'den aynen), sonra adımın "AI'ye ekle" satırı yapıştırılır:
   > Yalniz su dosyalara dokun: <liste>. Kilitli dosyalari acma, degistirme, yeniden adlandirma.
   > Mevcut testleri silme, atlama, `skip` ekleme, beklenen degerini degistirme. Yeni Python paketi ekleme.
   > Degistirdigin her dosya icin ne yaptigini iki cumleyle acikla.
   > Isin sonunda `python -m unittest discover -s tests` ciktisini goster.

   `<liste>` yerine kartın "Dokun" satırı yazılır.
7. **GERÇEK ve SİM ayrı süreçtir, birbirine hiç karışmaz.**
   - Gerçek kipler (boş, `demo`, `izle`, `fiziksel`) 8080'de, SİM kipi 8090'da açılır. İkisi aynı anda çalışabilir (`AGENTS.md` bunu yazıyor).
   - SİM yalnız başlatıcının `sim` kipiyle (B4.4) açılır. MQTT kökü `sau/iot/sim/...` (broker `broker.emqx.io`, hat konularından ayrı); Excel'i ve durum dosyası `logs/sim/` altındadır.
   - SİM ERPNext'e yazmaz ve ERPNext'i yoklamaz (`MES_WEB_KIP=sim`; `erpnext/kapi.py` ve `runtime` bunu zaten yapıyor).
   - GERÇEK süreç `sau/iot/sim/...`'e abone olmaz. SİM araçları (`sim_oynat`, `sim_hat`) yalnız `sau/iot/sim/...`'e yayın yapabilir; gerçek köklere (`sau/iot/mega/...`, `sau/iot/giyotin/...`) yapamaz: kod reddeder, test eder.
   - Bir dosyayı iki kip birden yazmaz. Geçmiş kayıt yalnız **kopyadan** okunur.
   - Dikkat: `MES_WEB_KIP=sim` tek başına yalnız ERPNext'i ayırır. Yolları ve kökleri ayırmaz. SİM'i başlatıcısız açmayın.
   - `tools/fake_mega.py` ve `tools/fake_giyotin.py` SİM aracı değil, Demo geliştirme aracıdır (varsayılan kök `sau/iot/...`, yalnız 127.0.0.1:18883). Yalnız SİM kabulünde `--host broker.emqx.io --port 1883 --kok sau/iot/sim/...` ile de çalışırlar; gerçek köklerde `broker.emqx.io` reddedilir (araç, test eder).
8. **Hatların dili dokunulmazdır.** Konveyör: MQTT konuları, Mega komutları, `CPP/` değişmez (B1.2-B1.3 testleri dondurur). Giyotin yalnız `sau/iot/giyotin/` altında konuşur; konveyör kökünü okumaz, yazmaz.
9. **Tek başlatıcı.** MES her zaman `Baslaticilar/MES Web.cmd` (Windows) ya da `Baslaticilar/MES Web.command` (macOS) ile açılır. `python -m mes_web`'i elle, arka planda ya da başka portta açmayın. Yeni kip gerekiyorsa bu iki dosyaya (ve `Baslaticilar/ps1/Start-MesKip.ps1`'e) eklenir; yeni başlatıcı dosyası açılmaz.
   - Kiplerin bugünkü davranışı (`Start-MesKip.ps1`):
     - `demo`: broker `127.0.0.1:18883`, `COMMAND_MODE=read_only`, `PUBLISH_ENABLED=false`; veri `logs/demo/`.
     - `izle`: hat brokerı `broker.emqx.io`, `read_only`, `PUBLISH_ENABLED=false`. Veri **gerçek `logs/`**'tadır (durum dosyası ve Excel).
     - `fiziksel`: hat brokerı, `full_live`, yayın ve elle komut açık; veri gerçek `logs/`.
   - `izle` yalnız **pasif gözlem** içindir. Kiosk "Sistemi başlat" ve panel komutları `izle`de 409 `COMMAND_PUBLISH_DISABLED` döner (`app.py` kiosk başlat ve `commands` ucu).
   - **Uyarı:** kiosk **"Arıza Bildir" `izle`de de hattı durdurur.** Bu uç yayın iznine bakmadan gerçek brokera `stop` yayımlar (`app.py` `kiosk_start_fault`). Ertunga kararı (2026-12-11): kod değişmez, davranış belgelenir (`docs/BILINEN-SORUNLAR.md` S22). `izle`de arıza düğmesine yalnız hattı gerçekten durdurmak için basın.
   - Hareket ya da komut gerektiren her kabul (Ek A, B1.7, B6.2, B5.5) `fiziksel` kipte ve Ertunga gözetiminde yapılır.
10. **İki işletim sistemi.** Başlatıcıya, komuta ya da belgeye dokunan her PR Windows ve macOS'ta birlikte çalışır. Zeynep Windows'ta, Zehra macOS'ta dener; PR'da iki ekran görüntüsü.
11. **Kayıt kapısı.** Yeni kod Excel'e yalnız `mes_web/stations/kayit.py` `Kayit.kaydet` üzerinden yazar (ya da onu çağıran `bridge.*_kaydi` fonksiyonları). `record_*` çağrısı ve `openpyxl` ile yazım yok; okumak için `load_workbook(..., read_only=True)` serbest. Tek izinli istisna kilitli `erpnext/kapi.py`. Kapı otomatik çalışır, düğmesi yoktur.
12. **Kamera.** Raspberry kamera kullanılmaz. `raspberry/` klasörü ve `.../vision/*` konuları olduğu gibi durur.
13. **Giyotin izni güvenli taraftadır.** Varsayılan KAPALI. Belirsizlikte (kopma, MES yeniden başlama, vardiya kapanması, iş emri bitişi) kapanır. Yazılım izni güvenlik işlevi sayılmaz: fiziksel koruma iki elle basmadır (B5.1 tek buton bulursa Ertunga ile yeniden konuşulur). Giyotine yeni donanım eklenmez (O5 yok; Ertunga, 2026-12-13). ESP32 susarsa Nano izni 4,0-4,1 sn içinde kendisi düşürür (seri yaşam sinyali `HB`, B5.2/B5.3).
14. **Gömülü kod en az düzeyde değişir** (Ertunga kararı). Giyotin yazılımı sahada çalışan küçük koddan büyütülür; eski büyük protokoller (protokol 4, `a0f7065`) taşınmaz. İki elle basma kalır.
15. **Super MES'in ERPNext'ine dokunulmaz.** Ertunga'nın `C:\dev\nexterp` kurulumu (Docker projesi `frappe_docker`, port 8080) ayrı kalır. "Dokunulmaz" demek: dosyaları ve verisi değişmez. Onu durdurmak ve yeniden başlatmak veriyi bozmaz, ama bu işi **yalnız Ertunga** yapar (B6.1 provası, B6.3 demo günü). Sizin ERPNext'iniz ayrı Docker projesi `atolye-erpnext`, port 8081 (B3.1). `docker compose down -v`, `volume prune`, `system prune` kimse tarafından çalıştırılmaz.
16. **Hat başında her gün** önce `logs\oee_runtime_state.json` dosyası `logs\yedek\<tarih>.json` olarak kopyalanır. `logs/` gerçek üretim verisidir: silinmez, taşınmaz, üzerine yazılmaz.
17. **Takıldığında** adımı durdurun ve Atölye'ye sorun. Yapay zekanın "şu kilitli dosyayı da değiştireyim" önerisini uygulamayın.
18. **Ekranlar ayrı olacak (Ertunga kararı, 2026-12-18).** Paketleme ekranı ile konveyör kiosk ayrı ekranlardır; paketleme tek kiosk içinde konveyör kontrolüyle birleştirilmez. Şu an `kiosk-test-1` konveyör kiosk'tur ("Sistemi başlat", arıza, vardiya); paketleme için ayrı bir ekran tasarlanır.

---

## 4. Atölye'nin hazırladıkları (size sonucu)

Faz 0, Faz 1, B1.8 eki ve P-hurda prizi bitti. Siz bunların üstüne kuruyorsunuz. Faz 0-1 `v2-taban` etiketinde; B1.8 eki (`3ee6aac`) ve P-hurda ondan sonra. Hepsi `atolye-mes-v2` dalının güncel ucunda.

### Faz 0 ve Faz 1 özeti

| Adım | Ne | Size sonucu |
|---|---|---|
| B0.1-B0.6 | `main` temizliği, `docs/KURULUM.md`, `AGENTS.md`, `v1-temiz-taban` etiketi | Belgeli, temiz başlangıç |
| B1.1 | `atolye-mes-v2` dalı | Çalışacağınız dal |
| T0, T1 | Test yalıtımı (`tests/ortam_izolasyonu.py`); aralıklı Windows kırmızıları giderildi | Testler gerçek `logs/`'a, gerçek brokera ve ERPNext'e gitmez |
| B1.2, B1.3 | Konveyör sözleşmesi ve altın tekrar oynatma testleri | Konveyörü yanlışlıkla bozarsanız test kırmızı olur |
| B1.4 | İstasyon çekirdeği: `mes_web/stations/` | Aşağıda |
| B1.5 | ERPNext kancaları, `MES_WEB_KIP`, eksik üretimle kapama | Aşağıda |
| B1.8 | `tools/fake_mega.py`, `tools/fake_giyotin.py` | Hat olmadan deneme |
| F1.1-F1.11 | Bağımsız inceleme düzeltmeleri; CODEOWNERS; SİM 8090 kuralı | 292 test (`v2-taban`), 8/8 art arda yeşil |
| B1.8 eki (`3ee6aac`, TAMAM) | `fake_giyotin.py` Ek B'nin ayar komutlarını konuşur: ayırıcı boşluk ya da `|`; `UST/ALT/HIZ/KAYDET/AYAR?/VARSAYILAN/STATUS` ve sınırları; izin açıkken `ERR|IZIN_ACIK`; yanıtlar `<kök>/log`'a; `STATE`'te `ust/alt/hiz`; bellekte "EEPROM", `KAYDET` → `kayitli=1`; `ARM`/`DISARM` takma ad | 296 test. Mevcut bir testin beklenen `STATE` dizisini Atölye `STATE|...|ust=150|alt=0|hiz=250` olarak güncelledi (öğrenci kuralı "beklenen değeri değiştirme" sizin için geçerli) |

**Atölye'nin bundan sonra yapacağı (öğrenci kartı değil):** tam liste bölüm 11 "Atölye işleri"nde. Öne çıkanlar:
- P-hurda prizi ve ortak yönlendirici iskeleti **tamam** (2026-12-11): `hurda_tampondan_dus`, `routes.py` + dört ray dosyası + `ortam.py` (Ek B "Ortak dosyalar").
- B3.1 birleşince `erpnext/pwd.yml`'i kilit listesine ekler.

### `mes_web/stations/`

- **`table.py`** (açık; yeni satır eklenebilir, değişmezlerini kilitli `tests/test_stations_table.py` denetler)
  - `STATIONS`: `kesim` (manual, birim `bant`, `per_box=2`), `bantlama` (manual, birim `kutu`, `per_box=1`, `needs="kesim"`), `konveyor` (builtin, main'deki `station1`), `paketleme` (builtin, `station2`). `erpnext_operation` adları: `Kesim`, `Bantlama`, `Renk Ayirma`, `Paketleme`.
  - `OLAYLAR`: olay numaraları 40-51 (tablo aşağıda). Verilen numara geri alınmaz.
- **`kayit.py`** (KİLİTLİ): `Kayit(get_manager, get_sink, now_text).kaydet(olay, uygula=None)` → `{"olay": satır, "yinelenen": bool}`.
  - Kilit altında (`OeeRuntimeStateManager.edit_stations`) olayı `state["stations"]["events"]`'e yazar (son 200).
  - Aynı `request_id` ikinci kez yazılmaz, Excel'e ikinci satır gitmez (`receipts`, son 500).
  - `uygula(state, olay)` aynı kilitte durumu değiştirir. `ValueError` atarsa hiçbir şey yazılmaz.
  - Kilit bırakılınca Excel `1_Olay_Logu`'na tek satır gider; `notes` = `order=...;<alanlar>;seq=...`.
  - `section(state)`: `orders`, `ara_stok`, `receipts`, `events`, `seq` anahtarlarını tamamlar.
- **`bridge.py`** (açık, ama değiştirmeden önce Atölye'ye sorun): istasyon iş emri yaşam döngüsü.
  - Durum: `state["stations"]["orders"][oid][istasyon] = {durum: bekliyor|basladi|bitti, adet, basladi_at, bitti_at}`; `state["stations"]["ara_stok"][renk]`.
  - Saf fonksiyonlar: `basla`, `kesim_say`, `kutu_say`, `bitir`, `progress`, `minimum`, `renk`, `active_order_id`, `order_by_id`, `station_row`.
  - Kayıt kapısından geçen eylemler:
    - `basla_kaydi(kayit, manager, station_id, istek)`: olay 46. Kesimde main iş emri aktif değilse `start_work_order` çağırır. Vardiya kapalıysa `VARDIYA_KAPALI`.
    - `bitir_kaydi(kayit, station_id, istek)`: olay 47 (ERP kapısı: `erp_op`, `adet`, `fazla`). `adet < minimum` ise `MINIMUM_ALTINDA`. Kesimde fazla bant `ara_stok[renk]`'e eklenir.
    - `kesim_kaydi(kayit, *, request_id, n=None, boot="", kaynak="")`: olay 40 = 1 kesim. Kesim `basladi` değilse olay yine kaydedilir ama sayılmaz (`durum=izinsiz`, `sayildi=False`, `neden`).
    - `kutu_bitti_kaydi(kayit, *, request_id, box_id)`: olay 41, bantlama adedi +1; aynı kutu iki kez sayılmaz.
  - Hata kodları (HTTP 409 olur): `VARDIYA_KAPALI`, `BASKA_IS_EMRI_AKTIF`, `IS_EMRI_SECILMEDI`, `WORK_ORDER_NOT_FOUND`, `ZATEN_BASLADI`, `ISTASYON_BITTI`, `KESIM_BITMEDI`, `IS_EMRI_AKTIF_DEGIL`, `ISTASYON_BASLAMADI`, `MINIMUM_ALTINDA`, `KESIM_BASLAMADI`, `BANTLAMA_BASLAMADI`, `BOX_ID_GEREKLI`, `KUTU_ZATEN_SAYILDI`.
- **`routes.py`**: `build_station_router(get_manager, get_sink, now_text, static_dir)`; `app.py`'ye tek satırla bağlı. Öğrenci uçları buraya değil, Atölye'nin bağladığı ray dosyalarına (`routes_giyotin.py`, `routes_ikiz.py`, `routes_kutu.py`, `routes_erpnext.py`) yazılır (Ek B "Ortak dosyalar"). Uçlar: `GET /istasyon/{id}`, `GET /api/v2/istasyonlar`, `POST /api/v2/istasyonlar/{id}/basla`, `POST /api/v2/istasyonlar/{id}/bitir`, `GET /api/v2/olaylar?after=`. **Kesim için HTTP ucu yoktur:** kesimi giyotin sayar.
- **`mes_web/static/istasyon.html`, `istasyon.js`**: iskelet tablet. 2 sn yoklama, `istekKimligi()` (LAN'da da çalışır), 409 `WORK_ORDER_REASON_REQUIRED` gelince geçiş nedeni sorar.

### `mes_web/erpnext/`

- **`hooks.py`** (boş; doldurulacak): `poll(manager, config) -> bool` ve `report(result, config) -> dict`. **İmzalar değişmez.**
  - `poll`: `MES_WEB_WORK_ORDER_SOURCE=erpnext` iken `runtime._erpnext_loop` her `MES_WEB_ERPNEXT_POLL_SEC` (15) saniyede `asyncio.to_thread` ile çağırır. Ağ çağrısı burada. MES'e yalnız `manager.import_work_orders(...)` ve `manager.drop_queued_orders(ids)` ile verir. İstisna atarsa tur atlanır.
  - `report`: iş emri onaylanınca ya da eksik kapanınca çağrılır. Hızlı ve ağsız: yalnız yerel kuyruğa (outbox) yazar; gönderimi `poll` yapar. `hooks.report`'u yalnız `kapi.py` çağırır (`tests/test_kapi_denetimi.py`).
- **`kapi.py`** (KİLİTLİ):
  - `rapor_ver(result, config)`: SİM kapısı. `config.kip == "sim"` ise `report` hiç çağrılmaz.
  - `kapat_kisa(manager, reason, *, expected_order_id, config, sink=None)`: aktif emir `expected_order_id` ise eksik üretimle kapatır (`completed`, `completionLog` `completed_short`) ve bir kez bildirir. İkinci çağrı `already_closed`. Aktif emir başkaysa `ValueError("ACTIVE_ORDER_MISMATCH")`. **Eksik kapama yalnız bununla yapılır**; `close_active_work_order_short`'u doğrudan çağırmayın.
- Ayarlar (`mes_web/config.py`, kilitli): `MES_WEB_WORK_ORDER_SOURCE` (`file` varsayılan | `erpnext`), `MES_WEB_ERPNEXT_URL` (`http://127.0.0.1:8081`), `MES_WEB_ERPNEXT_POLL_SEC` (15), `MES_WEB_KIP` (`gercek` varsayılan | `sim`). Bilinmeyen değer hata verir.
- İş emri satırında `erpnext` adlı serbest alan var: ERPNext bilgisini çekirdeğe dokunmadan saklamak için (B3.4).

### `tools/`

- `fake_giyotin.py`: `<kök>/cmd`'deki `IZIN|1` (`IZIN|1|wo=<id>`, `IZIN 1`, `ARM`) ve `IZIN|0`'a ve Ek B'nin ayar komutlarına uyar (B1.8 eki). İzin açıkken her Enter: `<kök>/evt` `BTN|n`, `DOWN|n`, `UP|n`. `status` (retained) `STATE|izin=|busy=|n=|boot=|ust=|alt=|hiz=`, `heartbeat` `online` (LWT `offline`). Seçenekler `--kok`, `--port` (18883), `--bekci` (sn; varsayılan 5; 0 = kapalı). **Komut dili (yükler) için sözleşmedir (Ek B); zamanlama için değil.** Periyodik `STATE` yok, bekçi yalnız Enter'da denetlenir, `busy` hep 0, açılışta `BOOT|`/`AYAR|` yok (bölüm 2 "Sahte giyotin ne yapar, ne yapmaz"). B5.2-B5.4c yükleri ona uyar; zamanlamayı Ek B ve B5.5 belirler.
- `fake_mega.py`: altın kayıttan alınmış ENQ → RELEASED → PICKPLACE_DONE üçlüsü. `--renkler KIRMIZI,MAVI`, `--ilk-id`, `--kok`, `--port` (18883), `--aralik`, `--kuru`.
- `kilit_denetimi.py`, `check_launchers.py`, `golden_fixture_olustur.py`.

### Olay numarası tablosu (`table.OLAYLAR`, donmuş; main'in 2-34'ü kaymaz)

| No | Kod | Kim yazar | Not |
|---|---|---|---|
| 40 | `giyotin_kalkti` | giyotin `UP` (B5.4a) | **= 1 kesim** |
| 41 | `bantlama_kutu_bitti` | bantlama 5. adım (B2.7) | `box_id` |
| 42 | `giyotin_buton` | giyotin `BTN` (B5.4a) | |
| 43 | `giyotin_indi` | giyotin `DOWN` (B5.4a) | |
| 44 | `giyotin_izin_acildi` | MES (B5.4b) | |
| 45 | `giyotin_izin_kapandi` | MES (B5.4b) | `neden=is_emri_bitti|vardiya_kapandi|baglanti_koptu|mes_yeniden_basladi` |
| 46 | `istasyon_basladi` | tablet "Başla" | |
| 47 | `operasyon_tamamlandi` | tablet "İşi bitir"; konveyör (B2.8) | ERP kapısı: `erp_op`, `adet`, `fazla` |
| 48 | `konveyor_onay` | B2.8 | `box_id`, `item_id`, `renk` |
| 49 | `konveyor_hurda` | B2.8 | `box_id`, `item_id`, `okunan`, `beklenen` |
| 50 | `bantlama_kutu_basladi` | bantlama 1. adım (B2.7) | kutu kimliği doğar |
| 51 | `bantlama_adim` | bantlama 2-4. adım (B2.7) | `box_id`, `adim` |

Raylar arası ortak sözleşmeler (uçlar, durum anahtarları, ortam değişkenleri, giyotin protokolü): **Ek B**.

---

## 5. Raylar ve duraklar

Kartlar durak durak yazıldı. **Kim alanı:** Öneri B (dikey dilim) uygulandı. Zehra: giyotin rayı (B1). Zeynep: kutu + ERPNext rayı (B2). Ayrıntı bölüm 11. Karar için gereken bilgi (ön koşul, saat, beceri, paralellik) ve iki bölüşme önerisi bölüm 11'de.

**Kritik yol** (sıra bunu korur):
- B5.4a erken biter: kesim sayısı MES'e ancak onunla girer; Demo'da kesim → bantlama akışı (B2.2, B2.5) ona bağlıdır.
- Giyotin zinciri B5.1 (H1) → B5.2 → B5.3, ayrıca B5.4a → B5.4b → B5.4c, H3'ten önce biter.
- ERPNext zinciri B3.1 → B3.2 → B3.4 → B3.5 → B3.6 → B3.8, H4'ten önce biter.

Hat günleri (B1.7, B5.1, B5.5, B5.6, B6.2, B6.3) bölüm 6'daki günlerde yapılır. Masa adımları bekleyip hat gününe girmez.

Kart alanları: **Kim · Tür (MASA = masa başı, HAT = fiziksel hat başı) · Ön koşul · Süre (tahmin)**; altında **Yap, Dokun, Dokunma, Bitti, AI'ye ekle, Zorluk (1-5)**. `<python>` = Windows'ta `.venv\Scripts\python.exe`, macOS'ta `.venv/bin/python`.

---

### Durak 1: Ortam ve sahanın fotoğrafı

**B1.6 Ortam provası**
Kim: ikisi ayrı ayrı · MASA · Ön koşul: bölüm 2 · ~1,5 sa/kişi
- Yap: bölüm 2'yi harfiyen izle (klon, kimlik, venv, test, `check_launchers`, `kilit_denetimi`, Demo, broker, sahte giyotin). İlk PR'ınızı bu adımda açarsınız: rayın kendisini (dal → push → PR → Ertunga onayı) öğrenmek için.
- Ölç: K4 (ERPNext için RAM ve disk), K5, K17 (bölüm 7).
- Dokun: yeni `docs/atolye-v2/ortam-<ad>.md` (işletim sistemi, Python sürümü, test çıktısının son 3 satırı, iki sayfanın ekran görüntüsü, `mosquitto_sub` çıktısı).
- Dokunma: `requirements.txt`, başlatıcılar, `logs/`.
- Bitti: iki makinede `Ran 305 tests ... OK` (ya da o günkü sayı; az olamaz), `MISSING = 0`, `KILITLI_DEGISIKLIK = 0`; `/istasyon/kesim` ve `/istasyon/bantlama` açık; sahte giyotin 3 kesim. Dal `v2/<ad>/B1.6`, PR birleşti.
- AI'ye ekle: "`requirements.txt`'yi değiştirme önerme. Kurulum hatasını açıkla, düzeltmeyi Atölye'ye bırak."
- Zorluk 1.

**B1.7 Konveyör tek koşu: `atolye-mes-v2` ile Ek A** (HAT, H1)
Kim: Ertunga (öğrenci katılımı şart değil) · HAT · Ön koşul: B1.6 · ~1 sa
- **Sapma (Ertunga kararı, 2026-12-17):** Ayrı "saha tabanı" kaydı kalktı. Ek A'nın ölçütleri mutlaktır (2 sn, doğru renk, sayaç +1, toparlanma), karşılaştıracak ikinci bir taban gerekmez; konveyör çekirdeği her birleşmede `KILITLI_DEGISIKLIK = 0` ve tam test paketiyle korunuyor. Eski metin: değişmemiş `main` ile koşup `saha-taban.md` yazmak.
- Yap: hat bilgisayarında `atolye-mes-v2` dalının güncel ucuyla `MES Web.cmd fiziksel`. (`izle` olmaz: Ek A'nın 3-4. maddesi komut gönderir ve `izle`de 409 `COMMAND_PUBLISH_DISABLED` döner.) Önce kural 16'daki yedeği al: `fiziksel` kip gerçek `logs/`'a yazar. Ek A'daki 10 dakikalık listeyi bir kez koş.
- Dokun: yok (kayıt yalnız geçti/kaldı ve panel ekran görüntüsü; B6.2 ara koşusu bununla birleşti).
- Dokunma: hattaki bütün yazılımlar.
- Bitti: Ek A 10/10 geçti sayılır, ekran görüntüsü ve Ertunga'nın notu. Başarısız madde birleşmeyi durdurur.
- Dikkat: açılışta robot kol kendiliğinden hareket eder. Kolun menzilini boşalt, acil durdurma elinin altında olsun.
- Zorluk 1.

**B5.1 Giyotin kartında ne var (yalnız okuma)** (HAT, H1)
Kim: Zehra · HAT · Ön koşul: yok · ~1 sa
- Yap: Nano'yu USB'ye bağla, Seri Monitör 9600. Açılış satırı `NANO_READY DISARMED` mı (main'deki 94 satırlık kod), başka bir şey mi? Kaç buton bağlı: D2 tek mi, D2+D3 mi (B5.2'deki `IKI_EL` sabitini bu belirler)? ESP32 bağlı mı, Nano'nun D0/D1'ine mi? `mosquitto_sub -h broker.emqx.io -t "sau/iot/giyotin/#" -v` ile 2 dk dinle. Servonun mekanik olarak güvenli üst ve alt açısını Ertunga'yla not et.
- Dokun: yeni `docs/atolye-v2/giyotin-mevcut.md`.
- Dokunma: kartlara yükleme yok, `cmd` konusuna yayın yok, EEPROM okuma/yazma yok.
- Bitti: açılış satırının fotoğrafı, buton sayısı, ESP32 bağlantısı, 2 dk MQTT dökümü, güvenli açı aralığı belgede. K3 kapandı.
- AI'ye ekle: "`pio run -t upload` ve `mosquitto_pub` verme."
- Zorluk 1.

---

### Durak 2: İstasyon dilimi

**B1.9 PlatformIO ayarları repoya** (Ertunga kararı, 2026-12-11)
Kim: Zehra · MASA · Ön koşul: B1.6 · ~0,5 sa (B1.6 süresi içinde)
- Yap: hattın kartlarını derlediğin bilgisayardaki **bütün** `platformio.ini` dosyalarını (konveyör Mega, konveyör ESP32, giyotin Nano, varsa giyotin ESP32) olduğu gibi repoya ekle. `CPP/` kilitli olduğu için konveyör ayarları yeni `donanim/konveyor-mega/platformio.ini` ve `donanim/konveyor-esp32/platformio.ini` olarak girer; kaynak yine `CPP/` altında kalır (`src_dir = ../../CPP` ve `build_src_filter = +<mega.cpp>` ya da `+<esp32.cpp>`). Eski giyotin ESP32 ayarı varsa `donanim/giyotin-esp32-eski/platformio.ini` olarak girer (yalnız arşiv, derlenmesi şart değil; Ertunga kararı 2026-12-13). Giyotin Nano'nun ayarı zaten `Giyotin_kontrol/platformio.ini`'de; seninki farklıysa farkı `donanim/README.md`'ye yaz, dosyayı değiştirme (B5.2 kendi kopyasını açar).
- Dokun: yeni `donanim/` (yalnız `platformio.ini` dosyaları ve kısa `donanim/README.md`: hangi kart, hangi port, hangi kütüphane sürümü).
- Dokunma: `CPP/*`, `Giyotin_kontrol/src/main.cpp`, `Giyotin_kontrol/platformio.ini`; Wi-Fi ya da broker parolası (varsa `secrets.h`'ta kalır, repoya girmez).
- Bitti: `donanim/konveyor-mega` ve `donanim/konveyor-esp32` için `pio run` (yalnız derleme, yükleme yok) başarılı; `KILITLI_DEGISIKLIK = 0`. B5.3 ESP32 ayarını buradan alır.
- AI'ye ekle: "Yalnız `donanim/` altına dosya ekle. `CPP/` altına dosya koyma. Kart, kütüphane ve sürüm değerlerini değiştirme; Zehra'nın dosyasındaki gibi kalsın. Yükleme (upload) komutu çalıştırma."
- Zorluk 1.

**B2.1 Kesim tableti**
Kim: Zehra · MASA · Ön koşul: B1.6 · ~4 sa
- Yap: `/istasyon/kesim` görünümü.
  - İş emri ve rengi.
  - Büyük **İZİN AÇIK / KAPALI** rozeti ve nedeni. Kaynak yalnız `GET /api/v2/giyotin` (Ek B; B5.4a ve B5.4b yazar). Uç yoksa (404) ya da `bagli=false` ise gri "GİYOTİN BAĞLI DEĞİL".
  - Kesim sayısı `adet / minimum`, fazla ayrıca (`/api/v2/istasyonlar` `progress`).
  - Son 10 giyotin olayı (olay 42, 43, 40; `/api/v2/olaylar`).
  - **Başla** ve **İşi bitir** (`bitir_acik` false iken gri).
  - `progress` çıktısında `order.uyari` varsa ekranın üstünde kırmızı şerit (B3.5 ERPNext iptali; alan yoksa hiçbir şey gösterme).
  - Hata kodlarını Türkçe metne çeviren tablo (bölüm 4'teki kodlar).
  - Renk ve yazı tipi `kiosk.css`'ten okunarak alınır. Sayfa iki istasyon için ortaktır; fark JS'de istasyon kimliğinden.
  - Kesim kaydı düğmesi YOK: kesimi giyotin sayar.
- Dokun: `mes_web/static/istasyon.html`, `mes_web/static/istasyon.js`, yeni `mes_web/static/istasyon.css`, yeni `tests/test_istasyon_ekrani.py`.
- Dokunma: `kiosk.*`, `app.js`, `mes_web/stations/*.py`, kilitli dosyalar.
- Bitti:
  - (1) Test `tests/test_istasyon_ekrani.py` (desen: `tests/test_stations.py`). Vardiya açık, 3 kutuluk iş emri; kesim Başla; **test içinden** `bridge.kesim_kaydi(kayit, request_id=..., n=..., boot="T1")` 5 kez → `GET /api/v2/istasyonlar`'da kesim `adet 5`, `minimum 6`, `bitir_acik False`. 7. kesimden sonra `bitir_acik True`, `fazla 1`. Ekranın gösterdiği sayılar bunlardır.
  - (2) Demo: bölüm 2'deki uçla 3 kutuluk emir ekle (`WO-DEMO-KIRMIZI3-..`; dosyadaki emirlerde 3 kutuluk yok), kiosk'tan vardiya aç, emri seç. Başla → rozet "GİYOTİN BAĞLI DEĞİL", sayaç `0 / 6`, İşi bitir gri. Tarayıcının mobil görünümünde (bölüm 2, "Telefon kabulü") düğmeler dokunmayla basılabiliyor. Ekran görüntüsü PR'da.
  - (3) Neden test? Giyotin olayları MES'e B5.4a ile girer. O birleşene kadar sayacı HTTP'den artırmanın yolu yoktur (bilerek: kesimi tablet değil giyotin sayar). Canlı sayacın ekran kaydı B2.2'nin Bitti'sinde, izin rozetinin canlı kaydı B5.4b'nin Bitti'sinde alınır.
- AI'ye ekle: "Kesim sayısını tarayıcıda artırma. Uç uydurma: yalnız `/api/v2/istasyonlar`, `/api/v2/olaylar`, `/api/v2/istasyonlar/{id}/basla`, `/api/v2/istasyonlar/{id}/bitir`, `/api/v2/giyotin` var; sonuncusu henüz yoksa 404'ü 'bağlı değil' göster. Python'da yalnız yeni test dosyasını yaz."
- Zorluk 2.

**B5.4a Giyotin olaylarını MES'e al (yalnız dinleme)**
Kim: Zehra (ilk oturum Atölye yanında) · MASA · Ön koşul: B1.6 · ~4 sa
- Yap: yeni `mes_web/stations/giyotin.py`.
  - Kendi paho istemcisi; konveyörünkünden ayrı. İstemci kimliği `mes-web-giyotin-<host>-<pid>`.
  - Broker: `AppConfig.from_env().mqtt_host` ve `.mqtt_port`. (Yönlendirici `config` almıyor; kip ayarını başlatıcı ortamdan verir.)
  - Kök: `os.getenv("MES_WEB_GIYOTIN_KOK", "sau/iot/giyotin")`.
  - Abone: `<kök>/evt`, `<kök>/status`, `<kök>/heartbeat`, `<kök>/log`. `cmd`'ye bu adımda hiçbir şey yayınlanmaz.
  - `status` satırı `STATE|izin=|busy=|n=|boot=|ust=|alt=|hiz=`: `key=value` olarak ayrıştır; bilinmeyen alanı ve bilinmeyen satırı yok say. `boot` buradan okunur (`evt` satırında yok).
  - `BTN|n` → `kayit.kaydet({"kod": "giyotin_buton", "istasyon": "kesim", "request_id": f"giyotin-{boot}-{n}-BTN", "n": n, "boot": boot})`. `DOWN|n` → aynı biçimde `giyotin_indi`.
  - `UP|n` → `bridge.kesim_kaydi(kayit, request_id=f"giyotin-{boot}-{n}-UP", n=n, boot=boot, kaynak="giyotin")`. Aynı `(boot, n)` iki kez sayılmaz (`request_id`).
  - Kayıp `UP` (QoS 0, K11): telafi **yalnız tamamlanmış çevrim** için yapılır. `n` kesimin başında artar (sahte giyotinde ve B5.2 Nano'sunda), yani `busy=1` olan `STATE`'teki `n` henüz bitmemiş kesimdir. Kural: `busy=0` olan bir `status` gelince, `n` son sayılan `UP`'tan büyükse aradaki her `n` için `kesim_kaydi(..., kaynak="durum")`. `busy=1` iken telafi yapılmaz; sonraki `busy=0` durumunu bekler. MES açıldıktan sonraki ilk `status` (retained olsa da) ve her yeni `boot` **taban** kabul edilir: o `n` "son sayılan" olur, eksik sayılmaz. (Sahte giyotin `STATE`'i `UP`'tan hemen sonra `busy=0` ile bastığı için kayıp `UP` onunla oluşmaz; bu yol yalnız birim testte sınanır.)
  - `<kök>/log` satırlarından (`OK|`, `ERR|`, `AYAR|`, `BOOT|`) sonuncusunu bellekte tut (B5.4c gösterir).
  - **Raylar arası sözleşme (B3.5 okur):** her `status` satırında ve her sayılan kesimde `manager.edit_stations` ile `state["stations"]["giyotin_durum"] = {"son": {...}, "canli": {"izin", "busy", "n", "boot", "at"}, "sayilan_boot", "sayilan_n"}` güncellenir. `son` her `status` satırından (retained dahil) gösterim içindir. `canli` **yalnız** `msg.retain == False` olan canlı satırdan ve tek parça yazılır: alanlar ve `at` aynı mesajdan gelir, retained satır `canli`'ya hiç dokunmaz. `sayilan_*` son kaydı tamamlanan kesimdir; yeni bir `boot` ilk görüldüğünde (taban alındığında) `sayilan_boot = boot`, `sayilan_n = o STATE'teki n` olarak başlatılır, böylece hiç kesim yapılmamış emirde de eşleşme sağlanır. Değer değişmediyse yazılmaz.
  - Başlatma: kendi yönlendirici dosyan `mes_web/stations/routes_giyotin.py` (Ek B "Ortak dosyalar"; iskeleti Atölye açar). Dinleyiciyi dosyadaki `baslat(ortam)` işlevinde başlat, `durdur()` işlevinde kapat. `router.on_startup` / `on_shutdown` **kullanma**: FastAPI 0.167'de alt yönlendirici olayları birden çok kez çalışır; bir kez çalışmayı kilitli `routes.py` garanti eder (`tests/test_stations_raylar.py`). `routes.py` ve `app.py` değişmez. `giyotin.py`'ye `ortam.kayit` (Excel'e yazan tek kapı) geçer.
  - Broker'a bağlanamazsa MES açılmaya devam eder (testlerde broker kapalı `127.0.0.1:1`).
  - Uç: `GET /api/v2/giyotin` → `{"bagli", "izin": false, "kural": false, "neden": "", "n", "boot", "ust", "alt", "hiz", "son_yanit", "son_gorulme"}`. `bagli` = heartbeat `online` ve son `status` ≤ 10 sn (gerçek Nano `STATE`'i 5 sn'de bir basar; sahte giyotin basmaz).
- Dokun: yeni `mes_web/stations/giyotin.py`, `mes_web/stations/routes_giyotin.py`, yeni `tests/test_stations_giyotin.py` (sahte paho istemcisi; desen `tests/test_mqtt_ingest_routing.py`).
- Dokunma: `mqtt_runtime.py`, `config.py`, `app.py`, `routes.py` (Atölye bağladı), konveyör kökü, kilitli dosyalar.
- Bitti:
  - Testler: `BTN`/`DOWN`/`UP` → Excel'de 42/43/40; aynı `UP` iki kez → 1 kesim; kayıp `UP` + `busy=0` `STATE` → eksik sayıldı (`kaynak=durum`); `busy=1` `STATE`'te `n` artmış → sayım yok, ardından gelen `UP` ya da `busy=0` `STATE` ile tam 1 kesim; ilk retained `status` taban, sayım yok; yeni `boot` değeri taban, sayım yok (eski `boot`'un `n`'i ile karşılaştırılmaz); kesim başlamamışken `UP` → kaydedildi, sayılmadı (`durum=izinsiz`); `STATE` ek alanları uçta; bilinmeyen satır hata vermiyor; broker yokken uygulama açılıyor.
  - Demo: broker 18883, `MES Web demo`, bölüm 2'deki uçla 3 kutuluk emir, `fake_giyotin.py --bekci 0`, elle `mosquitto_pub -p 18883 -t sau/iot/giyotin/cmd -m "IZIN|1"`. Kiosk'tan vardiya aç, tablette kesim Başla, 7 Enter → `/api/v2/istasyonlar` kesim `adet 7`, `fazla 1`. `/api/v2/giyotin` `bagli true`'yu son Enter'dan sonraki 10 sn içinde oku (sahte giyotin `STATE`'i periyodik basmaz); geç kaldıysan önce `mosquitto_pub ... -m "STATUS"`.
- AI'ye ekle: "Konveyörün MQTT istemcisini kullanma ve değiştirme; ayrı istemci. Bu adımda `cmd` konusuna yayın yok. Excel'e yalnız `Kayit.kaydet` ve `bridge.kesim_kaydi` ile yaz. Broker hatası MES'i durdurmasın."
- Zorluk 3. Gerekçe: ağ ve iş parçacığı, ama yalnız dinleme; sayım kuralı hazır (`kesim_kaydi`).

**B2.7 Bantlama mantığı: kutu kimliği burada doğar**
Kim: Zeynep · MASA · Ön koşul: B1.6 ve K6'nın Zeynep'in Windows'unda doğrulanması (B3.2'nin K6 maddesi, ilk 48 saat; Zehra'nın Mac kurulumu beklenmez, o B3.1-k ile B3.8'den önce yapılır) · ~5 sa
- Yap: yeni `mes_web/stations/bantlama.py`.
  - Adımlar arşivdeki bantlama akışından: `git show arsiv/at-zeze-a3843f7:mes_web/station_workflow.py` (`TAPING_STEP_COUNT=5`, sıra kuralı) ve `git show arsiv/at-zeze-a3843f7:mes_web/static/atolye-tablet-state.mjs` (etiketler). Etiketler: 1 "Kutuyu masaya koy", 2 "Gerekli bandı al", 3 "Üstünü kapla", 4 "Etrafını kapla", 5 "Konveyöre ver".
  - Veri (Ek B sözleşmesi; B2.3 ve B2.8 bunu okur): `state["stations"]["kutular"][box_id] = {"order_id", "adim", "durum": "bantlaniyor"|"teslim", "basladi_at", "teslim_at"}`.
  - **1. adım:** bantlama `basladi` olmalı, açık kutu olmamalı, emrin kalan bandı ≥ 2 olmalı, emir `erp_iptal` olmamalı (değilse 409 `ERP_IPTAL`; B3.5). Kutu doğar: kimlik `<order_id>-K001` (3 hane, emir içinde sıralı). Olay 50.
  - **Bant hesabı (sayım):** emrin bandı = kesim `adet − fazla` (yani minimum, kutu × 2). Kalan = emrin bandı − 2 × doğan kutu sayısı. Kesim "İşi bitir"de fazla bant `ara_stok[renk]`'e eklenir (`bridge.bitir`); bantlama ara stoku sayıca değiştirmez.
  - **"Ara stok önce kullanılır" (son ürün 2.2 ve 4) nasıl karşılanır:** kesim minimumu ara stoktan düşülmez (son ürün 4). Bu yüzden emrin kendi bandı her zaman kutu × 2'dir ve her rengin bakiyesi şu eşitliği sağlar: **kapanış ara stok = açılış ara stok + kesilen − 2 × teslim edilen kutu.** Hangi fiziksel bant önce kullanılırsa kullanılsın bu sayı aynıdır. "Önce" kuralı fizikseldir: B2.2 tableti, ara stokta o renkten bant varsa operatöre "önce ara stoktaki <renk> bandı al" der. Durum sayısı değişmez.
  - **2-4. adım:** olay 51 (`adim`). Yalnız sıradaki adım kabul edilir; değilse 409 `ADIM_SIRASI`.
  - **5. adım:** kutu `teslim`, `teslim_at`. Aynı kilitte `bridge.kutu_say(...)` çağrılır → olay 41. Sıra denetimi ve sayım tek `uygula` içinde olsun.
  - Bantlama "İşi bitir" mevcut `bitir` ucuyla açılır: teslim sayısı = kutu adedi (bridge zaten böyle).
  - Uçlar: `GET /api/v2/bantlama` (etkin kutu, adım, kalan bant, teslim sayısı, o rengin ara stoku), `POST /api/v2/bantlama/adim` `{request_id, adim}`.
  - Hepsi `Kayit.kaydet` ile.
- Dokun: yeni `mes_web/stations/bantlama.py`, `mes_web/stations/routes_kutu.py` (2 uç; iskeleti Atölye açar, Ek B "Ortak dosyalar"), yeni `tests/test_stations_bantlama.py`.
- Dokunma: `bridge.py` (yalnız çağır), `routes.py`, arşiv dosyalarını kopyalama (eski kod bu dalda `KeyError` verir), kilitli dosyalar.
- Bitti (testler): kesim bitmeden 1. adım 409; 2. adım atlanınca 409 `ADIM_SIRASI`; 3 kutu → `K001`-`K003`; bant bitince 4. kutu 409 `BANT_YOK`; aynı `request_id` iki kez sayılmıyor; 3 teslim → bantlama `bitir_acik`; Excel'de 50, 51 ×3, 41 sırası; bantlama ara stoku değiştirmedi.
  - **Ara stok bakiyesi testi:** art arda iki kırmızı emir, 3'er kutu, ara stok açılışta 0. Emir 1: kesim minimumu 6, 7 kesim → ara stok 1; 3 kutu teslim → ara stok 1. Emir 2: kesim minimumu yine 6 (ara stok düşülmedi), 6. kesimde `bitir_acik True`; 6 kesim → ara stok 1; 3 kutu teslim → ara stok 1. Her emirde kapanış = açılış + kesilen − 2 × teslim (1 = 0 + 7 − 6; 1 = 1 + 6 − 6).
- AI'ye ekle: "Kutu kimliğini yalnız 1. adımda üret. Arşiv dosyalarını oku, kopyalama. Ara stoku bantlamada değiştirme. `bridge.py`'yi değiştirme."
- Zorluk 3. Gerekçe: küçük durum makinesi, ama kimlik ve bant kuralı burada.

**B2.2 Bantlama tableti**
Kim: Zeynep · MASA · Ön koşul: B2.1, B2.7 ve B5.4a · ~4 sa
- Yap: `/istasyon/bantlama`. `progress` çıktısında `order.uyari` varsa üstte kırmızı şerit (B3.5). Görünenler: emrin kalan bandı, ara stok (renk başına), etkin kutunun kimliği büyük yazıyla, 5 adım düğmesi (yalnız sıradaki aktif), Başla / İşi bitir. Ara stokta emrin renginden bant varsa 2. adımda "Önce ara stoktaki <renk> bandı al" notu (B2.7 bant kuralı).
  - Bantlama kodu yeni `mes_web/static/istasyon.bantlama.js`'te. `istasyon.html`'e yalnız bu dosyanın `<script>` satırı ve bantlama kabı eklenir. `istasyon.js` ve `istasyon.css`'in sahibi Zehra'dır (Ek B "Ortak dosyalar").
- Dokun: yeni `istasyon.bantlama.js`, `istasyon.html` (script satırı + kap), gerekirse `istasyon.css`'e yalnız `.bantlama-` önekli yeni kurallar.
- Dokunma: B2.1 ile aynı; `istasyon.js`'in kesim bölümü.
- Bitti: Demo + bölüm 2'deki uçla 3 kutuluk emir + `fake_giyotin --bekci 0` + elle `IZIN|1` (B5.4a yöntemi): kesim Başla → 7 kesim → İşi bitir → bantlama Başla → 3 kutu baştan sona → İşi bitir. Bant yetmeyince 1. adım gri. İki tablet yan yana ekran kaydı (kesim sayacının canlı arttığı görülür).
- AI'ye ekle: "Kimliği sunucudan oku. Her basışta yeni `request_id` (`istekKimligi()`)."
- Zorluk 2.

**B2.3 Konveyöre devir: kutu → `item_id`**
Kim: Zeynep · MASA · Ön koşul: B5.4a (`baslat`/`durdur` deseni); B2.7'nin veri sözleşmesi (Ek B; B2.7'nin birleşmesi beklenmez, test kendi durumunu kurar) · ~6 sa
- Yap: yeni `mes_web/stations/izleyici.py`. 1 sn'lik döngü, B5.4a'daki gibi `routes_kutu.baslat(ortam)` içinde başlar, `durdur()` ile kapanır.
  - Döngü `manager.read_state()`'i okur.
  - Teslim edilmiş ama bağlanmamış en eski kutuyu, `queued_at` değeri kutunun `teslim_at`'inden sonra olan, bağlanmamış en eski `itemsById` öğesine bağlar (ilk giren ilk çıkar).
  - `queued_at` ENQ anında yazılır (`oee_state.py` `apply_mega_log`; yalnız oku). Kaynak `itemsById`'dir, `queueOrder` değil: `queueOrder` en çok 2 öğe tutar ve hızla boşalır.
  - Zaman metinleri `store.parse_iso_text` ile çözülür.
  - **`item_id` tek başına kimlik değildir.** Mega'nın sayacı (`CPP/mega.cpp` `nextItemId = 1`) her yeniden başlamada 1'den başlar. Aynı kimlikle yeni ENQ gelince çekirdek tamamlanmış eski kaydı `archived:<id>:<zaman>` anahtarına taşır ve düz anahtarı yeni çevrime verir (`oee_state.py` `_prepare_item_for_new_cycle`, `_archive_completed_item`). Çevrimi ayırt eden alan kayıttaki `queued_at`'tir (ENQ anında MES saatiyle yazılır). `measure_id` varsa yardımcı olarak saklanır.
  - Bağ `state["stations"]["links"][box_id] = {"item_id", "queued_at", "measure_id"}`, `manager.edit_stations(...)` ile yazılır. Bir `itemsById` kaydı (düz ya da `archived:` anahtarlı) bu bağa ancak `item_id` **ve** `queued_at` ikisi de tutarsa aittir. Bağ için Excel satırı yok (kimlik 48/49'da görünür).
  - Kenar durumlar:
    - **Mega yeniden başladı:** aynı `item_id` yeni `queued_at` ile gelir. Eski bağ eski çevrimi gösterir (artık `archived:` anahtarında); yeni çevrim bağlanmamış sayılır ve sıradaki teslim kutusuna bağlanır.
    - **Fazladan ENQ** (bekleyen teslim kutusu yok): bağlanmaz, sayılmaz; `GET /api/v2/kalite`'de "bağsız öğe" listesinde görünür.
    - **Gecikmiş olay:** `queued_at`'i kutunun `teslim_at`'inden önce olan öğe o kutuya bağlanmaz. Bağlı öğenin kaydı sonradan kaybolursa (aynı kimlik, farklı `queued_at`, arşivde de yok) bağ "kopuk" işaretlenir; B2.8 kopuk bağlı kutuyu hurda sayar (`neden=bag_koptu`), ERPNext'e yalnız iyi adet gider.
- Dokun: yeni `mes_web/stations/izleyici.py`, `mes_web/stations/routes_kutu.py` (`baslat`/`durdur`), yeni `tests/test_stations_link.py`.
- Dokunma: `oee_state.py`, `itemsById` (yalnız okunur), `routes.py`, kilitli dosyalar.
- Bitti: test: 3 kutu teslim + `fake_mega` şablonuyla 3 ENQ → 3 doğru bağ (`item_id` + `queued_at`); teslimden önce gelen ENQ bağlanmıyor; bir öğe iki kutuya bağlanmıyor; **yeniden başlatma:** `--ilk-id 1` ile iki tur (aynı kimlikler, farklı zaman) → ikinci turun kutuları yeni çevrimlere bağlı, birinci turun bağları değişmedi; fazladan ENQ bağsız kaldı; sözleşme ve altın testleri aynen yeşil. Demo kanıtı: `logs/demo/oee_runtime_state.json`'un **kopyasında** `stations.links` 3 bağ.
- AI'ye ekle: "`itemsById`'yi yalnız oku. Konveyörün `classification`'ını değiştirme. Çekirdeğe alan ekleme."
- Zorluk 4. Gerekçe: zamanlama, sıra, yarış durumu.

**B2.8 Konveyör onay / hurda kararı**
Kim: Zeynep · MASA · Ön koşul: B2.3; Atölye prizi P-hurda (Ertunga onayıyla, 2026-12-11; **hazır**) · ~5 sa
- Yap: `izleyici.py`'ye ekle.
  - Bağlı öğenin (B2.3: `item_id` + `queued_at`) `completed_at` değeri dolunca `final_color`, iş emrinin `productColor`'ıyla karşılaştırılır. İki tarafı `parsers.normalize_color` ile normalleştir (Mega `KIRMIZI` der, iş emri `red`).
  - Eşitse olay 48 (`box_id`, `item_id`, `renk`), kutuya `karar: "onay"`. Değilse olay 49 (`okunan`, `beklenen`), `karar: "hurda"`. Karar bir kez yazılır (`request_id` = `kalite-<box_id>`).
  - **Hurda kutu ve paketleme tamponu.** Çekirdek, renk uyuşmasa da kutuyu okunan rengin tampon sayacına (`station1.componentBuffer.byColor`) ekler (`oee_state.py` `_record_station1_transfer`); uyuşmazlık yalnız emre sayılmayı engeller. **Paketleme bu tampona bakmaz** (`start_package_cycle`): tampon yalnız göstergedir. Bu yüzden "hurda kutu pakete girmez" kuralı yazılımla değil **fiziksel ayrımla** sağlanır: hurda kararında tablet ve `GET /api/v2/kalite` operatöre "HURDA: <box_id> kutusunu hurda kabına koy, pakete koyma" der. P-hurda göstergeyi doğru tutar.
  - Hurda sırası (ikisi de tekrar güvenli; yarıda kesilirse aynı istek baştan tekrarlanır):
    1. Önce priz: `manager.hurda_tampondan_dus(okunan_renk, anahtar=box_id, adet=1)` → `{"renk", "onceki", "sonraki", "dusen", "yinelenen"}`. Aynı `anahtar` ile ikinci çağrı düşürmez (`yinelenen=True`); işlenen anahtarlar `state["stations"]["hurda_tampon"]`'da (son 500). Sayaç 0'ın altına inmez.
    2. Sonra `ortam.kayit.kaydet(...)` ile olay 49 (`request_id` = `kalite-<box_id>`); aynı `request_id` ikinci kez yazılmaz.
  - `onay + hurda` = kutu adedi olunca konveyör istasyonu `bitti` olur ve olay 47 yazılır (`erp_op="Renk Ayirma"`, `adet=onay`). `bridge.bitir` builtin istasyonu kabul etmez; olayı `Kayit.kaydet` ile kendin yaz, satırı `bridge.station_row(state, oid, "konveyor")` ile güncelle.
  - **Kapanış:**
    - `hurda == 0`: main iş emri kendiliğinden `pending_approval`'a geçer. Operatör mevcut kiosk "onayla" ile kapatır; ERPNext bildirimi oradan gider (`app.py` → `kapi.rapor_ver`). Öğrenci kodu `accept_active_work_order`'ı çağırmaz.
    - `hurda > 0`: yeni uç `POST /api/v2/is-emri/kapat-eksik` `{request_id, order_id}` → `erpnext.kapi.kapat_kisa(manager, "konveyor_hurda", expected_order_id=order_id, config=AppConfig.from_env(), sink=ortam.get_sink())`. `get_sink()` yalnız kilitli `kapat_kisa`'ya geçirilir; öğrenci kodu onunla Excel'e yazmaz. Uç yalnız konveyör `bitti` ve hurda > 0 iken çalışır.
  - **İptal kapanışı (B3.5 sıra 5):** izleyici emir `erp_iptal` iken, başlamış istasyonlar `bitti` ve teslim edilen her kutu karar almışsa `kapat_kisa(..., "erp_iptal", ...)` çağırır. Kararı gelmeyen kutu için otomatik karar yazılmaz: operatör aşağıdaki kayıp kutu düğmesini kullanır (iptalde "bütün kutular teslim" şartı yerine "bantlama bitti ve açık kutu yok" aranır, çünkü yeni kutu açılamaz). Normal kapanıştaki "onay + hurda = kutu adedi" şartı iptalde aranmaz.
  - **Kayıp kutu (Ertunga kararı, 2026-12-13):** emrin bütün kutuları teslim edilmiş ve konveyör boşken karar almamış kutu kalırsa, operatör bantlama tabletindeki tek düğmeyle (yeni uç `POST /api/v2/kalite/kayip` `{request_id, order_id}`) karar bekleyen kutuların hepsini kayıp hurdası yapar (her biri için olay 49 `okunan="yok"`, P-hurda çağrılmaz), sonra emri mevcut eksik kapama düğmesiyle kapatır (iptal edilmiş emirde kapanışı izleyici yapar). Uç yazmadan önce izleyicinin karar turunu bir kez çalıştırır: çekirdekte tamamlanmış (`completed_at` dolu) bağlı kutu normal onay/hurda kararını alır, kayıp yalnız gerçekten sonucu olmayan kutulara yazılır.
  - Uç `GET /api/v2/kalite` → kutu kararları ve konveyör durumu.
- Dokun: `mes_web/stations/izleyici.py`, `mes_web/stations/routes_kutu.py`, yeni `tests/test_stations_kalite.py`.
- Dokunma: `apply_quality_override`, `close_active_work_order_short` (doğrudan), `accept_active_work_order`, `hooks.report`, `componentBuffer`'a doğrudan yazım (yalnız P-hurda prizi), kilitli dosyalar.
- Bitti: test: mavi emir, 3 kutu, 2 MAVI + 1 KIRMIZI → 48, 48, 49; konveyör `bitti` + 47 `Renk Ayirma` `adet=2`; kapat-eksik → `completed`, sonuçta `order.goodQty == 2`; ikinci çağrı `already_closed`; başka emir aktifken 409 `ACTIVE_ORDER_MISMATCH`.
  - İptal kapanışı testleri: (1) teslim edilmiş ama ENQ almamış kutu, (2) ENQ almış ama `completed_at` almamış kutu; ikisinde de otomatik karar yok; operatör kayıp düğmesine basınca `kayip` hurdası bir kez, izleyici `kapat_kisa`'yı bir kez çağırıyor, `activeOrderId` boş ve sonraki emir başlıyor.
  - Kayıp kutu testi: çekirdekte tamamlanmış ama izleyicinin henüz karar yazmadığı kutu kayıp ucunda normal kararını alır, kayıp yazılmaz; iptal edilmiş emirde bantlama bitince düğme çalışır ve izleyici emri kapatır; 3 kutuluk emirde 1 onay + 2 kararsız → kutular teslim edilmeden 409 `KUTULAR_BITMEDI`; edildikten sonra tek istek iki kutuya olay 49 yazar (aynı `request_id` tekrarında ikinci kez yazmaz) → eksik kapama → emir `completed`, `order.goodQty == 1`.
  - **Hurda-tampon testi (K10):** hurda kararından sonra `componentBuffer.byColor` kırmızı sayacı aktarımdan önceki değerine döndü (+1 sonra −1; mavi +2). Aynı kutu için karar turu tekrarlanınca (ör. priz çağrıldı, olay yazılmadan süreç kesildi) priz `yinelenen=True` döner, sayaç ikinci kez düşmez, olay 49 tek. `GET /api/v2/kalite` hurda kutu için fiziksel ayrım talimatını taşıyor. Paketleme ucundan "giremez" ölçülmez: paketleme tampona bakmaz (bölüm 9, bilinen sınır).
- AI'ye ekle: "Karar yalnız `stations` bölümünde. Hurdada önce `hurda_tampondan_dus(renk, anahtar=box_id)`, sonra `kayit.kaydet`. Tamponu başka yoldan değiştirme. Kapamayı yalnız `kapi.kapat_kisa` ile yap. `hooks.report`'u çağırma. `get_sink()` ile Excel'e yazma."
- Zorluk 4. Gerekçe: iki çekirdek yolu doğru sırada kullanmak, yarış.

**B2.5 Eksik kapama düğmesi ve Excel kanıtı**
Kim: Zeynep · MASA · Ön koşul: B2.2 ve B2.8 · ~2 sa
- Yap:
  - Bantlama tabletinde (`istasyon.bantlama.js`) hurda kutu için kırmızı "HURDA: <box_id> kutusunu hurda kabına koy, pakete koyma" uyarısı (`GET /api/v2/kalite`).
  - Bantlama tabletinde (`istasyon.bantlama.js`) bütün kutular teslim edilmiş (iptal edilmiş emirde: bantlama bitmiş ve açık kutu yokken) ve karar almamış kutu varken "Kalan kutuları kayıp say" düğmesi (onay sorar: "Konveyör boş mu?"; `POST /api/v2/kalite/kayip`; B2.8).
  - Bantlama tabletine (`istasyon.bantlama.js`) "İş emrini eksik kapat" düğmesi: yalnız `GET /api/v2/kalite` hurda > 0 ve konveyör `bitti` iken görünür; basınca onay sorar, `POST /api/v2/is-emri/kapat-eksik` gönderir.
  - Sonra Demo + `fake_giyotin` + `fake_mega`: 1 mavi iş emri (2 kutu; bölüm 2'deki uçla `WO-DEMO-MAVI2-..`), 5 kesim, 2 kutu bantlama, `fake_mega --renkler MAVI,KIRMIZI`, eksik kapat.
  - Demo Excel'inin (`logs/demo/MES_Konveyor_Veritabani_demo.xlsx`) **kopyasını** açıp `1_Olay_Logu`'na bak. Asıl dosyayı açma: açık Excel kaydı bozar (S14).
- Dokun: `mes_web/static/istasyon.bantlama.js` (düğme bantlama ekranında; Ek B "Ortak dosyalar"), yeni `docs/atolye-v2/excel-kaniti.md`.
- Bitti: kopyada sırasıyla: 46; 5 × (42, 43, 40); 47 (`Kesim`, `adet=5`, `fazla=1`); 46; 2 × (50, 51, 51, 51, 41); 47 (`Bantlama`); 48, 49; 47 (`Renk Ayirma`, `adet=1`). `notes` içinde `box_id`. Ara stok `blue` açılışa göre +1. B5.4b birleştiyse kesimden önce 44, İşi bitir'den sonra 45 de görünür. Ekran görüntüsü PR'da. Kayıp düğmesi: teslim tamamlanmadan görünmüyor (iptal edilmiş emirde 1 teslimden sonra bantlama bitince görünüyor); "Konveyör boş mu?" sorusu iptal edilince istek gitmiyor; onaylanınca kalan kutular kayıp hurdası oluyor ve "İş emrini eksik kapat" düğmesi açılıyor (ekran kaydı).
- AI'ye ekle: "Excel'in kendisini açma, kopyasını aç. Excel'e yazan kod yazma."
- Zorluk 2.

---

### Durak 3: ERPNext

Sıra: B3.1 → B3.2 → B3.3 (sahte sunucuyla B3.2'den önce başlayabilir) → B3.4 → B3.5 → B3.6 → B3.7 → B3.8.
Model sadedir: BOM operasyonsuz, ERPNext'e yalnız tek Manufacture gider. Job Card yazılmaz. Olay 47 kayıtları ileride Job Card yazıcısının kaynağıdır (ERP kapısı); şimdi ERPNext'e gönderilmez.

**ERPNext düzeni (Ertunga kararı):**
- Herkes ERPNext'i **kendi bilgisayarında**, aynı dosyalarla kurar: `erpnext/pwd.yml` + `erpnext/seed/*.py` repoda. Böylece herkes aynı ana veriyle çalışır ve GitHub ile paylaşır.
- Ayrı Docker projesi `atolye-erpnext`, port **8081**, Super MES'inkiyle **aynı imaj etiketi** `frappe/erpnext:v16.62.0` (`latest` değil).
- Super MES'in ERPNext'ine (Ertunga'nın `C:\dev\nexterp`, proje `frappe_docker`, 8080) dokunulmaz. Aynı ERPNext'te yeni şirket açılmaz: Super MES bütün Work Order'ları çeker.
- Apple Silicon (arm64) imajları doğrulandı: `frappe/erpnext:v16.62.0`, `mariadb:11.8`, `redis:6.2-alpine`. Mac'te çalışma süresi ve RAM henüz denenmedi (K4).
- Demo Ertunga'nın bilgisayarında yapılır. Orada Super MES'in ERPNext'i 8080'i kullandığı için **demo günü önce Ertunga onu durdurur** (atölye MES de 8080'de açılır). Durdurmak ve yeniden başlatmak veriyi bozmaz; bu işi yalnız Ertunga yapar. Sıra B6.3'te.
- **ERPNext'in sınırı:** ERPNext'ten yalnız kutu emirleri gelir. Paket emri ERPNext'ten gelmez ve ERPNext'e bildirilmez (B3.5, B3.6).

**B3.1 Atölye'ye ait ERPNext kopyası (port 8081)**
Kim: Zeynep (yazan); Zehra kendi Mac'inde README ile kurar (B3.1-k, ayrı kabul) · MASA · Ön koşul: B1.6 · ~4 sa (ikinci makinede ~2 sa)
- Yap:
  - Önce ölç (K4): RAM ve boş disk (≥ 10 GB önerilir). Windows'ta Docker Desktop (WSL2), macOS'ta Docker Desktop (Apple Silicon ya da Intel sürümü).
  - `erpnext/pwd.yml`: Frappe'nin herkese açık deposundaki aynı sürümün kopyası: https://raw.githubusercontent.com/frappe/frappe_docker/d2593e8/pwd.yml (Ertunga'nın kurulumu bu dosyadır; tek farkı ön yüz portunu `127.0.0.1`'e bağlamak). İndir, sonra değiştir. Değişiklikler: dosyanın en üstüne `name: atolye-erpnext` (unutulan `-p` yüzünden Super MES'in volume'larına bağlanmayı engeller); ön yüz portu `127.0.0.1:8081:8080`; imaj etiketi `v16.62.0` aynen.
  - Parolalar dosyada açık yazılmaz: Administrator için `--admin-password=${ATL_ADMIN_PASSWORD:?}`, DB root için de ortam değişkeni. Repoya `erpnext/.env.example`; gerçek `erpnext/.env` git dışında.
  - `.gitignore`: `.gitignore:36`'daki `.env.*` satırı `erpnext/.env.example`'ı da yoksayıyor. Bu yüzden `.gitignore`'a tek satır istisna: `!erpnext/.env.example`. `erpnext/.env` zaten `.env` satırıyla (`:35`) dışarıda. Kontrol: `git check-ignore -v erpnext/.env.example` boş döner; `git check-ignore -v erpnext/.env` `.gitignore:35` gösterir.
  - Başlat: `docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env up -d`. İlk `create-site` ~5 dk sürer.
- Dokun: yeni `erpnext/pwd.yml`, `erpnext/.env.example`, `.gitignore` (1 satır: `!erpnext/.env.example`), yeni `erpnext/README.md` (aç / kapat / durum komutları, Windows ve macOS; "Ertunga'nın bilgisayarında Super MES ERPNext'ini yalnız Ertunga durdurur ve başlatır" notu).
- Dokunma: `mes_web/`, `C:\dev\nexterp`, `frappe_docker` projesi.
- Bitti: ping → `{"message":"pong"}`. Windows: `Invoke-RestMethod http://127.0.0.1:8081/api/method/ping` (çıktı `message : pong`). macOS: `curl http://127.0.0.1:8081/api/method/ping`. Administrator girişi çalışıyor. `docker compose ls` → `atolye-erpnext` ayrı proje. B3.1 tek makinede (Zeynep) biter ve birleşir.
- AI'ye ekle: "`docker compose down -v`, `volume prune`, `system prune` önerme ve çalıştırma. Proje adı yalnız `atolye-erpnext`. Parolayı dosyaya yazma. İmaj etiketini değiştirme."
- Zorluk 2.
- Not: kök `erpnext/` klasörü (Docker ve veri betikleri) ile `mes_web/erpnext/` (MES kodu) ayrı şeylerdir.
- **B3.1-k (ikinci makine kabulü):** Kim: Zehra · Ön koşul: B3.1 birleşti · ~2 sa. Birleşmiş README'yi harfiyen izleyip kendi Mac'inde aynı ping ve giriş sonucunu alır, B3.2 betiklerini çalıştırıp aynı kayıtları görür (B3.8'den önce); README'de eksik görürse Zeynep'e küçük düzeltme PR'ı açtırır. Bitti: ekran görüntüsü `docs/atolye-v2/ortam-zehra.md`'ye eklendi.

**B3.2 ERPNext verileri: şirket + operasyonsuz BOM**
Kim: Zeynep · MASA · Ön koşul: B3.1 · ~5 sa
- Yap: iki betik; ikisi de tekrar çalıştırılabilir, herkes kendi makinesinde aynı veriyi kurar.
  - `erpnext/seed/01_kurulum_sihirbazi.py`: yeni site boş gelir. Şirket `Atolye Konveyor`, kısaltma `ATL`, TRY, Türkiye. Desen Ertunga'nın `01_setup_wizard.py`'si (Super MES'in `02` verisi alınmaz).
  - `erpnext/seed/03_seed_atolye_hatti.py`:
    - Kalemler: `ATL-KUTU-RENKSIZ` (hammadde), `ATL-BANT-<renk>` (3 renk), mamul `ATL-KUTU-<renk>` (3 renk).
    - BOM: 1 renksiz kutu + 2 bant, `with_operations=0`.
    - Açılış stoğu: Material Receipt.
    - Özel alanlar: `mes_notification_id` (benzersiz; ayrı sitede olduğu için Super MES ile çakışmaz), `mes_color`. `mes_color` değerleri MES'in yazımıyla aynı: `red`, `yellow`, `blue` (örnek: `mes_web/ferp_import/ferp_work_orders.json`).
    - Örnek emirler: `skip_transfer=1`, açıklama `MES-ATL <etiket>`. Ayrıca B3.7 için açıklaması tam `MES-TEST` olan 1 emir (3 kutu). Yalnız `tools/erpnext_smoke.py` (B3.7) bu emre yazar; başka hiçbir araç ve akış bu emre dokunmaz (normal yoklama da almaz).
    - İleriye hazırlık: 4 Operation ve Workstation kaydı yalnız ana veri olarak açılır, BOM'a bağlanmaz. Adlar `table.py` ile harfiyen aynı: `Kesim`/`Kesim Istasyonu`, `Bantlama`/`Bantlama Masasi`, `Renk Ayirma`/`Renk Ayirma Konveyoru`, `Paketleme`/`Paketleme Masasi`.
  - Adres yalnız `http://127.0.0.1:8081`; parola ve anahtar ortam değişkeninden.
- **Erken yap:** Zeynep B3.1 ve B3.2'yi ilk 48 saatte, B2.7'den önce bitirir; K6 sonucu kutu rayı başlamadan bilinsin (ERPNext modeli değişirse bağlı kartlar baştan doğru yazılır).
- **Kör noktayı burada kapat (K6):** ERPNext arayüzünde elle 1 emir aç → Start → Finish (Manufacture). Kabul edildi mi? Ekran görüntüsü yeni `docs/atolye-v2/erpnext-dogrulama.md`'ye. Kabul edilmezse dur: ERPNext modeli değişir, Ertunga karar verir.
- Dokun: `erpnext/seed/`, `docs/atolye-v2/erpnext-dogrulama.md`, `erpnext/README.md` (betik sırası).
- Dokunma: `mes_web/`, Super MES ERPNext'i.
- Bitti: iki betik iki kez çalışır, ikincisinde "var" der. Elle Manufacture kabul edildi (Zeynep'in Windows'unda; B3.4 ve B2.7 buna dayanır). Diğer öğrencinin kendi makinesinde aynı betiklerle aynı kayıtları görmesi B3.1-k'nın parçasıdır ve B3.8'den önce yapılır.
- AI'ye ekle: "Administrator parolasını dosyaya yazma, ortam değişkeninden oku. Adres 8081 değilse çalışma."
- Zorluk 2.

**B3.3 ERPNext istemcisi: okuma tarafı**
Kim: Zeynep (ilk oturum Atölye yanında) · MASA · Ön koşul: B1.6 (sahte sunucuyla); canlı ping için B3.2 · ~6 sa
- Yap: yeni `mes_web/erpnext/client.py` ve `mes_web/erpnext/errors.py`. İşlevler: `ping`, açık emirler (`production_item` `ATL-%` ile başlayan, submit edilmiş; açıklaması tam `MES-TEST` olan emir **hariç**: o emir normal yoklamaya hiç girmez), tek emir, BOM satırları, Item. `httpx` kullan (zaten `requirements.txt`'te). Bağlantı hatası → `ErpUnavailable`.
  - API anahtarı kodda, testte ve günlükte yer almaz. Takip edilmeyen bir yerden okunur; dosya adı ve `.gitignore` satırı ilk oturumda Atölye ile belirlenir. Değişken adı `MES_WEB_` ile başlamasın: başlatıcı bu önekli değişkenleri siler.
- Dokun: yeni `mes_web/erpnext/client.py`, `mes_web/erpnext/errors.py`, yeni `tests/test_erpnext_client.py`.
- Dokunma: `hooks.py`, `kapi.py`, kilitli dosyalar.
- Bitti: `httpx.MockTransport` ile sahte sunucuya karşı 6+ test yeşil. Canlı 8081'de `client.ping()` → `True` (B3.2 sonrası).
- AI'ye ekle: "Anahtarı kodda, testte, günlükte yazma. Hata izini ekrana basma. Yeni paket ekleme."
- Zorluk 3.

**B3.4 Eşleyici: ERPNext emri → MES emri**
Kim: Zeynep · MASA · Ön koşul: B3.2 ve B3.3 · ~5 sa
- Yap: yeni `mes_web/erpnext/mapper.py`. Bir ERPNext emri tek MES emrine dönüşür (`manager.import_work_orders` biçimi):
  - `orderId` = WO adı, `productColor` = `mes_color`, `quantity` = `qty`, `requirements=[{renk, qty}]`.
  - `materials` boş kalır: dolu olursa main onu paket emri sayar (`_is_package_work_order`).
  - ERPNext bilgisi (`name`, `creation`, `bom_no`) iş emri satırının `erpnext` alanına konur.
  - BOM "1 renksiz kutu + 2 bant" değilse emir atlanır, neden günlüğe yazılır. Kesim minimumu eşleyicinin işi değildir: her zaman kutu × 2 (`table.py` `per_box=2`).
  - Lot bölme yok. Emirler tek tek doğrulanır; bozuk olan atlanır, diğerleri girer.
- Dokun: yeni `mes_web/erpnext/mapper.py`, yeni `tests/test_erpnext_mapper.py`.
- Bitti: testler: eşlenen emir MES'e giriyor; BOM'u bozuk emir atlanıyor, diğerleri giriyor. **Ölç (K1):** eşlenmiş emir yüklenip aktifken `fake_mega` şablonuyla 2 aynı renk ENQ+bırakma → `completedQty 2` (desen: `tests/test_fake_cihazlar.py`). Hayırsa dur, Ertunga karar verir.
- AI'ye ekle: "`oee_state.py`'ye 'doğrulamayı gevşet' önerme. Eşleyici MES'in kurallarına uyar."
- Zorluk 3.

**B3.5 Çekme: `poll` kancasını doldur + `erp` başlatıcı argümanı**
Kim: Zeynep · MASA · Ön koşul: B3.4; başlatıcı satırları B5.4b ve B4.4 birleştikten sonra birleşir (Ek B sırası; Python kısmı beklemez) · ~6 sa
- Yap:
  - Yeni `mes_web/erpnext/source.py`; `hooks.poll` gövdesi bunu çağırır. İstemci → eşleyici → `manager.import_work_orders(emirler, replace_existing=False)`.
    - **`replace_existing=False` zorunlu.** Varsayılan `True`'dur ve listede olmayan bütün bekleyen emirleri siler: paket emirlerini ve bir önceki turda gelenleri (`oee_state.py` `import_work_orders`).
    - **Boş sonuç:** eşlenen emir yoksa `import_work_orders` çağrılmaz (boş listeye `ValueError("INVALID_WORK_ORDER_PAYLOAD")` atar) ve hiçbir şey silinmez.
    - **Silme yalnız kesin iptal ya da kapanışta:** ERPNext'te tek tek okunup `docstatus == 2` (iptal) ya da `status` `Closed`/`Stopped`/`Completed` olduğu görülen, MES'te hâlâ `queued` emirler → `manager.drop_queued_orders(ids)`. Listede "görünmemek" silme nedeni değildir (süzgeç, sayfa, yetki ya da ağ hatası olabilir).
  - Önbellek ve durum: `connected` / `degraded` / `offline`. Uç `GET /api/v2/erpnext` durumu gösterir.
  - Başlatıcıya ikinci argüman: `erp` → `MES_WEB_WORK_ORDER_SOURCE=erpnext`. Örnek `cmd /c "Baslaticilar\MES Web.cmd" demo erp`, macOS `"Baslaticilar/MES Web.command" demo erp`. Üç dosya birlikte değişir. (Başlatıcı dışarıdan gelen `MES_WEB_*` değişkenlerini sildiği için ERPNext kaynağı ancak böyle açılır.) Başlatıcı sahibi Zehra'dır; birleştirme sırası Ek B "Ortak dosyalar"da.
  - **Paket emri kaynağı:** `erp` kipinde MES açılışta dosyadaki emirleri yüklemez (`runtime.py`: dosya yalnız `MES_WEB_WORK_ORDER_SOURCE=file` iken yüklenir). Bu yüzden paket emri yoktur. Yeni `tools/paket_emri_yukle.py`: `mes_web/ferp_import/ferp_work_orders.json`'dan yalnız paket emirlerini (`materials` dolu) okur, çalışan MES'e `POST /api/modules/konveyor_main/work-orders/import` `{"orders": [...], "replace_existing": false}` ile ekler; adres yalnız `127.0.0.1`. Karar: paket emri dosyadan yüklenir ve ERPNext'e bildirilmez.
  - **Uyarı:** `erp` kipinde paneldeki iş emri "yeniden yükle" (`work-orders/reload`) `replace_existing=True` ile çalışır ve ERPNext'ten gelen bekleyen emirleri siler. Bu kipte kullanılmaz; `erpnext/README.md` ve B6.1 tablosu bunu yazar.
  - **Uyarı: aktif emir ERPNext'te iptal edilirse** (Ertunga kararı, 2026-12-13). Yoklama turu MES'te başlamış bir emrin ERPNext'te iptal edildiğini (`docstatus == 2`) görürse emir silinmez. Uyarı `bridge.progress` çıktısına girer (`order.uyari = "Bu iş emri ERPNext'te iptal edildi"`, `order.erp_iptal = true`; `GET /api/v2/istasyonlar`); kesim tableti (B2.1) ve bantlama tableti (B2.2) bu alanı kırmızı şerit olarak gösterir. Uyarı `kayit.kaydet` ile Excel'e de yazılır. Ana panel (`app.js`) değişmez. Her istasyon elindeki işi bitirir; o emir için yeni iş başlatılmaz. Sıra:
    1. Bayrak **emir düzeyinde** yazılır: `state["stations"]["orders"][oid]["erp_iptal"] = true` ve `erp_iptal_at` (görülme zamanı) (`manager.edit_stations`; istasyon satırı henüz yoksa da). Bu alanı Zeynep yazar, Zehra'nın B5.4b'si okur.
    2. Yeni iş yok: `bridge.basla` bu bayrakta 409 `ERP_IPTAL` verir (satırı oluşmamış istasyon dahil); B2.7'nin 1. adımı (yeni kutu) 409 `ERP_IPTAL`; B5.4b izin kuralı yanlış olur, izin hemen kapanır (olay 45, neden `erp_iptal`). Başlamış fiziksel kesim tamamlanır.
    3. Kesimi bitirme: minimum beklenmez, ama yalnız `state["stations"]["giyotin_durum"]` (B5.4a yazar) şunu gösterirken: `giyotin_durum.canli.at` iptal anından (`erp_iptal_at`, bayrakla birlikte yazılır) **sonra** ve aynı `canli` kaydında `izin == 0`, `busy == 0`, `(sayilan_boot, sayilan_n) == (canli.boot, canli.n)` (retained `STATE` bu kayda yazılmadığı için sayılmaz) (son kesimin `UP`'u ya da `STATE` telafisi kaydedilmiş); değilse 409 `GIYOTIN_SONUC_BEKLENIYOR`. B5.4b iptal bayrağını gördükten sonraki ilk 2 sn'lik turda `IZIN|0` gönderir. İptalde `bridge.bitir` mevcut `adet − minimum` aktarımının **yerine** kesilen bantların tamamını ara stoğa bir kez yazar (çift sayım yok).
    4. Kesim iptalden önce bitmiş ve bantlama başlamamışsa ayrılmış `minimum` bant iptal anında ara stoğa bir kez yazılır (`erp_iptal_stok` bayrağı tekrarı önler). Bantlama başladıysa açık kutu 5. adıma kadar tamamlanır; açık kutu varken bantlama bitir 409 `ACIK_KUTU`; sonra bitir minimumu beklemez ve kullanılmayan `2 × (kutu − bantlanan)` bant ara stoğa yazılır.
    5. Kapanış B2.8'in izleyicisindedir (sink oradan gelir): emir `erp_iptal`, başlamış istasyonlar `bitti` ve emre ait teslim edilmiş her kutu karar almışsa (onay ya da hurda; kararı gelmeyen kutuyu operatör B2.8'in kayıp kutu düğmesiyle kayıp hurdası yapar, otomatik karar yok) → `kapi.kapat_kisa(manager, "erp_iptal", expected_order_id=oid, config=AppConfig.from_env(), sink=ortam.get_sink())`. `activeOrderId` boşalır, sonraki emir başlayabilir. Bildirim B3.6'ya gider; B3.6 iptal emri `rejected` sayar, ERPNext'e hiçbir şey yazılmaz.
- Dokun: yeni `mes_web/erpnext/source.py`, `mes_web/erpnext/hooks.py` (yalnız `poll` gövdesi), `mes_web/stations/bridge.py` (yalnız `basla`, `bitir` ve `progress` işlevleri: emir düzeyi `erp_iptal` kuralları, ara stok aktarımı ve `progress.order.uyari` / `progress.order.erp_iptal` alanları; Atölye onayıyla, bölüm 4 `bridge.py` notu), `mes_web/stations/routes_erpnext.py` (1 uç), `Baslaticilar/MES Web.cmd`, `Baslaticilar/ps1/Start-MesKip.ps1`, `Baslaticilar/MES Web.command`, yeni `tools/paket_emri_yukle.py`, `erpnext/README.md` ("`erp` kipinde iş emri yeniden yükle kullanılmaz" ve `paket_emri_yukle.py` notu), yeni `tests/test_erpnext_source.py`.
- Dokunma: `hooks.report` (B3.6), `hooks.py` imzaları, `routes.py`, kilitli dosyalar.
- Bitti:
  - Testler: `replace_existing=False` ile çağrılıyor; önceden yüklü paket emri ve dosya emri turdan sonra duruyor; boş sonuçta `import_work_orders` çağrılmıyor, kuyruk değişmiyor; listede görünmeyen emir silinmiyor; yalnız `docstatus == 2` ya da kapalı okunan emir düşüyor; ERPNext kapalıyken tur atlanıyor.
  - İptal testleri: aktif emir `docstatus == 2` okununca emir silinmiyor, uyarı olayı bir kez yazılıyor, bayrak emir düzeyinde; satırı olmayan istasyonda da `basla` 409 `ERP_IPTAL`; minimumun altındaki kesimde `bitir_acik` true ama `canli.at` iptalden eskiyken (iptalden sonra yalnız retained `STATE` gelmişse) 409; iptalden sonra koşulları sağlayan canlı kayıt varken arkadan gelen retained `STATE` `canli`'yı değiştirmez ve bitir başarılı olur; `busy=1` ya da `(sayilan_boot, sayilan_n)` tutarsızken bitir 409 `GIYOTIN_SONUC_BEKLENIYOR`, taze `izin=0`/`busy=0`/tutarlı durumda bitiyor; ara stok: 3 kutu, 7 kesim, kesim yarıda iptal → +7 (8 değil); kesim bitti/bantlama başlamadı → +6 bir kez; bantlama 1 kutu sonra iptal → açık kutu yokken +4; tekrarlanan yoklama stoğu ikinci kez yazmıyor; `progress.order.uyari` ve `progress.order.erp_iptal` dolu (iptal uyarısının kabulü bu alanlarla yapılır; tabletteki kırmızı şeridin ekran görüntüsü B3.8'de alınır, çünkü B2.1/B2.2 B3.5'in ön koşulu değildir); sıfır kesimle iptal (kesim `basladi`, hiç `UP` yok, yeni `boot` tabanı alınmış) → taze canlı `izin=0`/`busy=0` ile bitir başarılı, ara stok +0, emir kapanıyor.
  - Elle: ERPNext'te emir Submit → **en geç ~25 sn** içinde `/istasyon/kesim` sırasında görünür. (Yoklama döngüsü `runtime._erpnext_loop`: tur bitince 15 sn bekler; periyot = ağ süresi + 15 sn. İstemci zaman aşımı ≤ 5 sn ise bir tur ≤ 20 sn, tablet 2 sn'de bir tazelenir.) ERPNext kapalıyken MES açılır ve kuyruk kaybolmaz. İptal edilen emir kuyruktan düşer. `paket_emri_yukle.py` sonrası paket emirleri ve ERPNext emirleri birlikte sırada. `check_launchers` → `MISSING = 0`. `demo erp` iki işletim sisteminde denendi (iki ekran görüntüsü).
- AI'ye ekle: "Ağ çağrısını kilit altında yapma. `import_work_orders`'ı yalnız `replace_existing=False` ile çağır. Listede görünmeyen emri silme. ERPNext kapalıyken örnek JSON'a düşme. `hooks.py` imzalarını değiştirme."
- Zorluk 3.

**B3.6 Geri yazım: tek Manufacture + eksikte kapatma**
Kim: Zeynep · MASA · Ön koşul: B3.5 ve B2.8 · ~6 sa
- Yap: `report` iş emri kapanınca çağrılır (kiosk onayı ya da B2.8 `kapat_kisa`; ikisi de `kapi.py`'den geçer).
  - **Kaynak süzgeci `report`'tadır.** `kapi.rapor_ver` emri kaynağına göre süzmez: paket emri ve dosyadan gelen emir onaylanınca da `report` çağrılır. `report` yalnız iş emri satırında **dolu ve geçerli** ERPNext kimliği olan emri outbox'a yazar (`order["erpnext"]["name"]` boş olmayan bir dize; B3.4 doldurur). Dikkat: çekirdek ERPNext dışı emirlere de boş `erpnext: {}` yazar (`oee_state.py` iş emri normalleştirme), bu yüzden yalnız alanın varlığına bakmak paket ve dosya emirlerini de raporlar; diğerlerine `{"status": "skipped", "reason": "erpnext_disi"}` döner.
  - `report` hızlıdır ve ağsızdır: yalnız outbox'a yazar (geçici dosya + yeniden adlandırma, yarım dosya kalmaz). Gönderim `poll` turunda yapılır (`source.py`'ye bir çağrı).
  - **Outbox yazımı başarısızsa** (disk dolu, izin): `report` istisnayı yükseltmez, `{"status": "error", "reason": "outbox_yazilamadi"}` döner (`kapi.rapor_ver` istisnayı da `error`'a çevirir). MES'te emir kapalı kalır, geri alınmaz. `goodQty` dosyada kalıcı olmadığı için (S6) sonradan yeniden üretilemez: hata MES konsoluna ve `GET /api/v2/erpnext`'in `hatalar` listesine yazılır, Manufacture ERPNext'e elle girilir. Bilinen sınır (bölüm 9).
  - Outbox klasörü `AppConfig.from_env().oee_runtime_state_path.parent / "erpnext_outbox"`. Böylece testlerde geçici klasöre, Demo'da `logs/demo/`'ya düşer.
  - İyi adet: `result["order"]["goodQty"]`. Dosyadan okunmaz: `goodQty` durum dosyasında kalıcı değil (S6).
  - Kısa kapama: `result.get("kisa_kapama")`.
  - (1) `goodQty > 0` → Manufacture Stock Entry, `fg_completed_qty = goodQty`.
  - (2) `goodQty < qty` → `close_work_order`.
  - (3) `goodQty == 0` → yalnız kapatma.
  - Kimlik `MES-<WO>-<creation özeti>-FG` / `-CLOSE` (`mes_notification_id`). Yazmadan önce emir yeniden okunur (`docstatus == 1`, açık).
  - İki adım outbox'ta ayrı izlenir. **Manufacture başarılı, kapatma başarısız:** `-FG` "gönderildi" işaretlenir, `-CLOSE` kuyrukta kalır ve sonraki turlarda yeniden denenir. Yeniden denemede `-FG` kimlikle bulunur, ikinci Stock Entry yazılmaz.
- Dokun: yeni `mes_web/erpnext/outbox.py`, `mes_web/erpnext/reporter.py`, `hooks.py` (`report` gövdesi), `source.py` (gönderim çağrısı), yeni `tests/test_erpnext_reporter.py`.
- Bitti (testler): (a) onay → 1 Manufacture; (a2) boş `erpnext: {}` taşıyan paket ve dosya emri → `skipped`, outbox'a yazılmaz; (b) aynı olay 2 kez → 1; (c) yanıt kaybı → kimlikle bulunur, ikinci kayıt yok; (d) eksik → kapatma; (e) 0 → yalnız kapatma; (f) iptal edilmiş emir → `rejected`; gerçek raporlayıcıyla (sahte ERPNext istemcisiyle) iptal emrinde Manufacture ve `close_work_order` çağrısı 0; (g) yeniden başlatmada kuyruk sürer; (h) `MES_WEB_KIP=sim` → hiç yazım yok; (i) paket emri ve dosya emri onayı → outbox'a hiçbir şey yazılmaz (`skipped`); (j) Manufacture başarılı, kapatma 500 → bir sonraki turda yalnız kapatma yeniden denenir, Stock Entry sayısı 1; (k) outbox klasörü yazılamaz → `report` istisna atmaz, `error` döner.
- AI'ye ekle: "Job Card yazma. Reddedilen kaydı otomatik yeniden deneme. `report` içinde ağ çağrısı yapma."
- Zorluk 3.

**B3.7 Canlı deneme (yalnız `MES-TEST` emri)**
Kim: Zeynep · MASA · Ön koşul: B3.6 · ~3 sa
- Yap: yeni `tools/erpnext_smoke.py`: yalnız açıklaması tam `MES-TEST` olan emre yazar (B3.2 bu emri açar; `MES-ATL <etiket>` emirlerine yazmaz); adres 8081 değilse çalışmaz.
- Dokun: `tools/erpnext_smoke.py`, `docs/atolye-v2/erpnext-dogrulama.md`.
- Bitti: `MES-TEST` emrinde 1 Stock Entry + kapatma. Tekrar gönderimde yeni kayıt yok. Job Card yok.
- AI'ye ekle: "Yalnız `MES-TEST` emrine yaz. Adres 8081 değilse çalışma."
- Zorluk 3.

**B3.8 Masa başında uçtan uca**
Kim: ikisi, her biri kendi bilgisayarında · MASA · Ön koşul: B3.7 ve B2.5 (B3.7 bölüm 8'in 6. maddesiyle kesildiyse: B3.6 ve B2.5; o zaman bu kart normal bir `MES-ATL` emriyle yapılır ve B3.7'nin "tekrar gönderimde yeni kayıt yok" ölçütünü de taşır: aynı kapanış bildirimi ikinci kez işlenince ERPNext'te ikinci Stock Entry oluşmaz) · ~3 sa/kişi
- Yap: kendi `atolye-erpnext`'inizi (8081) açın, `MES Web demo erp`. ERPNext emri (3 kutu) → kesim (`fake_giyotin`) → bantlama → `fake_mega` (1 yanlış renk) → eksik kapat. Biri Windows'ta, biri macOS'ta.
- Kesim izni: B5.4b birleştiyse otomatik (`fake_giyotin` bekçi açık, elle `IZIN` yok). Birleşmediyse B5.4a yöntemi: `fake_giyotin --bekci 0` + elle `IZIN|1` yalnız 18883'e.
- Ertunga'nın bilgisayarında denenecekse önce Ertunga Super MES ERPNext'ini durdurur (B6.3'teki sıra) ve iş bitince yine o başlatır.
- **Yalnız B3.7 kesildiyse:** tekrar gönderim denemesi bu karttaki normal emirle yapılır (B3.6 outbox'ındaki kapanış bildirimi bir kez daha gönderilir; ERPNext'te ikinci Stock Entry yok). `MES-TEST` kullanılmaz.
- Bitti: iki makinede ERPNext'te 1 Stock Entry (`qty − 1`) + emir `Closed`. Ayrıca ikinci bir emri MES'te başlatıp (kesim "Başla") sonra ERPNext'te iptal edip kesim ve bantlama tabletlerinde "Bu iş emri ERPNext'te iptal edildi" kırmızı şeridinin ekran görüntüsü (B3.5 uyarısının görsel kabulü). Excel'de 3 adet 47 (`Kesim`, `Bantlama`, `Renk Ayirma`). Ekran kaydı.
- Zorluk 3.

---

### Durak 4: İkiz ve SİM kip

Son ürün sırası: önce geçmiş kaydı oynatma (B4.5), AnyLogic adaptörü (B4.6) rayın son durağı ve ilk kesilen.

**B4.2 Babylon ikizini taşı, ayrı `/ikiz` sayfası**
Kim: Zehra · MASA · Ön koşul: B1.6 · ~5 sa
- Yap: `git checkout arsiv/at-zeze-a3843f7 -- mes_web/static/digital-twin mes_web/static/digital-twin.js mes_web/static/digital-twin.css mes_web/digital_twin` (ayrı commit, mesajda `a3843f7`). Gelenler: `static/digital-twin.js`, `digital-twin.css`, `digital-twin/analytics.mjs`, `digital-twin/analysis-view.mjs`, `digital-twin/test-telemetry.json`, `digital-twin/engine/model.js` (+ Babylon lisans dosyaları); `mes_web/digital_twin/` yalnız kaynaktır, derlenmez.
  - Yeni `mes_web/static/ikiz.html`. İçine arşivdeki `index.html`'in `<section id="tab-digital-twin">` bloğu (`git show arsiv/at-zeze-a3843f7:mes_web/static/index.html`, ~431-545. satırlar) **`hidden` sınıfı olmadan** alınır; kod `panel.classList.contains("hidden")` iken çizmez. `digital-twin.js`'in aradığı öğeler: `#tab-digital-twin`, `#digital-twin-canvas`, `#digital-twin-source`, `#digital-twin-scenario`, `#digital-twin-timeline`, `#digital-twin-speed`, `.digital-twin-playback`, `.digital-twin-views` (`[data-twin-view]` düğmeleri), `[data-twin-value]`, `[data-twin-status]`, `[data-twin-giyotin-status]`, `[data-twin-line]`, `[data-twin-diagram]`, `[data-twin-scene-status]`, `[data-twin-play]`, `[data-twin-pause]`, `[data-twin-restart]`, `[data-twin-playback-status]`, `[data-twin-time]`, `[data-twin-pose]` (içinde `form` ve `[data-twin-pose-note]`), `[data-twin-demo-controls]`, `[data-twin-source-badge]`. Biri eksikse sayfa açılışta hata verir.
  - Statik yollar: `ikiz.html` `/static/digital-twin.css` ve `/static/digital-twin.js`'i mutlak yolla yükler. `digital-twin.js` kendi içinde `./digital-twin/...`'i göreli çağırır; bu `/static/digital-twin/...`'e çözülür.
  - `GET /ikiz` Zehra'nın `mes_web/stations/routes_ikiz.py`'sinde (Ek B "Ortak dosyalar").
  - `digital-twin.js:122`'deki eski `/api/workspace/giyotin/cycle` çağrısını kaldır (bu dalda yok; B4.3 yerine olayları koyar).
- Dokun: taşınan dosyalar, `ikiz.html`, `mes_web/stations/routes_ikiz.py` (1 uç).
- Dokunma: `index.html`, `app.js`, `routes.py`, `engine/model.js` (2,5 MB derlenmiş dosya).
- Bitti: `/ikiz` örnek veriyle açılıyor, tarayıcı konsolunda 404 ve `null` öğe hatası yok, ana panel değişmedi.
- AI'ye ekle: "`npm install` yok, Babylon yeniden derleme yok. Yalnız göreli `./digital-twin/` yolları."
- Zorluk 2.

**B4.3 Kip rozeti ve olay bağlantısı**
Kim: Zehra · MASA · Ön koşul: B4.2; kesim kabulü (a) için B5.4a (izin: B5.4b birleştiyse otomatik, değilse B5.4a yöntemi `--bekci 0` + elle `IZIN|1` yalnız 18883) · ~3 sa
- Yap: yeni uç `GET /api/v2/kip` → `{"kip": "gercek"|"sim"}` (`AppConfig.from_env().kip`). Rozet kipten: **GERÇEK** (yeşil) / **SİM** (turuncu). İki ayrı panel yok: her süreç yalnız kendi olaylarını taşır. Kip okunamazsa kırmızı "KİP BİLİNMİYOR", sahne boş.
  - **Canlı veri iki kaynaktan, yeni uç uydurmadan:**
    - Konveyör: mevcut panel akışı. `ikiz-olaylar.js` `ws://<host>/ws/modules/konveyor_main`'e bağlanır; gelen `{"type": "dashboard_snapshot", "data": ...}` iletisinin `data`'sını **eşleyip** `digital-twin.js`'in dışa açık `acceptDashboardSnapshot(data)` işlevine verir.
    - **Eşleme (arşiv JS eski alan adlarını okur):** arşiv `connection.mega_status.state` ve `counts.total` okur; güncel snapshot `connection.mega_heartbeat.state` (`store.py`) ve `counts.red/yellow/blue` verir (`total` yok). `ikiz-olaylar.js` iletmeden önce kopyada `connection.mega_status = connection.mega_heartbeat` ve `counts.total = red + yellow + blue` kurar. `digital-twin.js`'te yalnız 122. satır değişir. Kopunca 1-5 sn aralıkla yeniden bağlanır (desen `app.js` `connectSocket`). Canlı kipi seçmek için sayfa `?twin=live` ile açılır (`digital-twin.js` kaynağı buradan seçer); `/ikiz` bunu kendisi ekler.
    - Kesim ve bantlama: 1 sn'de bir `/api/v2/olaylar?after=<seq>`. Olay 42 (`giyotin_buton`) gelince giyotin lambası "Çevrim sürüyor", olay 40 (`giyotin_kalkti`) gelince "Kesim yok" (sahte giyotinde `busy` hep 0 olduğu için `/api/v2/giyotin` `busy`'si kullanılmaz).
- Dokun: `ikiz.html`, yeni `mes_web/static/ikiz-olaylar.js`, `mes_web/stations/routes_ikiz.py` (1 uç), yeni `tests/test_kip_ucu.py`.
- Bitti: test: `MES_WEB_KIP=sim` ortamında uç `sim` döner. Demo'da `/ikiz` GERÇEK rozetli. Ayrı kabul senaryoları (ekran kaydı):
  - (a) Kesim: tablette Başla + sahte giyotinde 1 Enter → 1 sn içinde ikizde giyotin lambası yanıp söner.
  - (b) Konveyör: `fake_mega` yalnız `<kök>/logs` yayımlar; heartbeat ve `status` üretmez. Bu yüzden önce elle `mosquitto_pub -p 18883 -t sau/iot/mega/konveyor/heartbeat -m online` (10 sn geçerli), hemen ardından `fake_mega --renkler KIRMIZI`. Beklenen: ENQ ile kutu bantta görünür ve sayaç +1 (`counts` ENQ'da artar), `RELEASED` ile bırakılır. Heartbeat gönderilmezse kutular yine görünür ama sayaç "—" ve metin "Mega'dan güncel durum bekleniyor" kalır; bu da kabulde bir kez gösterilir. Broker kapalıyken "Fiziksel hat bağlantısı bekleniyor".
  - (c) Paketleme (kesilebilir alt madde, bölüm 8): arşiv ikizi paketleme olayı taşımaz (`analytics.mjs` `physicalLog`'da yok) ve snapshot'ta `station2` yok. Basit gösterim: `ikiz-olaylar.js` snapshot'ın `work_orders.active_order`'ı paket emriyse (`materials` dolu) ikizin yanına "Paketleme: <emir> <tamamlanan>/<adet>" metni ve `work_orders.inventory` satırlarını yazar. Kabul: Demo'da paket emri başlatılınca metin görünür. Kesilirse son ürünün "ikiz tüm akışı gösterir" maddesinden sapma olarak bölüm 9'a yazılır.
  - SİM rozetinin canlı kontrolü B4.4'te.
- AI'ye ekle: "Rozeti tahmin etme, yalnız `/api/v2/kip`'ten oku."
- Zorluk 2.

**B4.4 SİM kipi (aynı başlatıcıya yeni kip, port 8090)**
Kim: Zehra · MASA · Ön koşul: B4.3 · ~4 sa
- Yap: `MES Web.cmd sim` / `MES Web.command sim`. Üç başlatıcı dosyası birlikte değişir. (`AGENTS.md` 8090'ı SİM için zaten ayırdı.) `sim` kipi şu ortamla açar:
  - `MES_WEB_KIP=sim`, `MES_WEB_PORT=8090`, `MES_WEB_HOST=127.0.0.1`
  - `MES_WEB_TOPIC_ROOT=sau/iot/sim/mega/konveyor`, `MES_WEB_GIYOTIN_KOK=sau/iot/sim/giyotin`, `MES_WEB_GIYOTIN_IZIN=acik`
  - `MES_WEB_MQTT_HOST=broker.emqx.io`, `MES_WEB_MQTT_PORT=1883`, `MES_WEB_COMMAND_MODE=read_only`, `MES_WEB_PUBLISH_ENABLED=false`
  - `MES_WEB_OEE_RUNTIME_STATE_PATH=logs/sim/oee_runtime_state.json`, `MES_WEB_EXCEL_WORKBOOK_PATH=logs/sim/MES_SIM.xlsx`
  - FERP çıktıları: `MES_WEB_FERP_EXPORT_PENDING_DIR=logs/sim/ferp_exports/pending` **ve** `MES_WEB_FERP_EXPORT_EXAMPLES_DIR=logs/sim/ferp_exports/examples/ferp_xls_seeded`. İkincisi emir onayında yazılır (`app.py` `write_seeded_ferp_examples`). Demo bloğu aynı deseni `logs/demo/...` için zaten uyguluyor; SİM ona bakarak yazılır. Başlatıcı `logs/sim/ferp_exports/pending` klasörünü açar.
  - Salt okunan yollar aynı kalabilir: `MES_WEB_FERP_IMPORT_DIR` / `MES_WEB_WORK_ORDERS_DIR` (`mes_web/ferp_import`), şablon Excel. ERPNext outbox'ı durum dosyasının klasöründen türer (`logs/sim/erpnext_outbox`; SİM zaten yazmaz).
  - `MES_WEB_WORK_ORDER_SOURCE=file`; `sim` ile `erp` argümanı birlikte verilirse başlatıcı hata verir.
- Dokun: `Baslaticilar/MES Web.cmd`, `Baslaticilar/ps1/Start-MesKip.ps1`, `Baslaticilar/MES Web.command`, yeni `tests/test_sim_ayrim.py`.
- Dokunma: `config.py`, yeni başlatıcı dosyası açma.
- Bitti:
  - Test (başlatıcı metinlerini okur, iki işletim sistemi için): `sim` bloğunda port 8090, kökler `sau/iot/sim/`, **yazılabilir bütün yollar** (durum, Excel, FERP pending, FERP examples) `logs/sim/` altında, ERPNext kaynağı `file`; hiçbir yazılabilir yol ve kök Demo ya da gerçekle aynı değil.
  - Elle: `demo` (8080) ve `sim` (8090) aynı anda açık; `/ikiz` 8080'de GERÇEK, 8090'da SİM.
  - **Onaylı emirle ayrım kabulü:** onay ucu emir `pending_approval` değilse 400 `ACTIVE_WORK_ORDER_NOT_PENDING_APPROVAL` döner (`app.py` kiosk `accept-active`). Bu yüzden: SİM'e bölüm 2'deki uçla (port 8090) 1 kutuluk emir ekle (ör. kırmızı), SİM kiosk'undan vardiya aç ve emri başlat; `fake_mega --host broker.emqx.io --port 1883 --kok sau/iot/sim/mega/konveyor --renkler KIRMIZI` ile emri tamamlayan tek kutu → emir `pending_approval` → SİM kiosk'undan **onayla** (FERP çıktısı ancak onayda yazılır).
  - Karşılaştırma: SİM'den önce ve sonra `logs/demo/` ve gerçek `logs/` altındaki durum dosyası, Excel ve `ferp_exports/` klasörlerinin **dosya listesi ve içerik özeti** (Windows `Get-FileHash`, macOS `shasum -a 256`) aynı. Yeni FERP dosyaları yalnız `logs/sim/ferp_exports/` altında.
  - `check_launchers` → `MISSING = 0`. İki işletim sisteminde denendi.
- AI'ye ekle: "Gerçek `logs/` dosyalarına yazan hiçbir yol önerme. Broker yalnız `broker.emqx.io:1883`, konu kökü yalnız `sau/iot/sim/...` olsun; gerçek `sau/iot/mega/...` ve `sau/iot/giyotin/...` köklerine dokunma. Yeni başlatıcı dosyası açma."
- Zorluk 2.

**B4.5 `tools/sim_oynat.py`: geçmiş Excel'i SİM'e oynat**
Kim: Zehra · MASA · Ön koşul: B4.4 · ~6 sa
- Yap:
  - K12 kodda yanıtlandı: `99_Raw_Logs` her konveyör MQTT satırını **taşımaz**. Yalnız Mega `logs` satırları (`source_code=mega`, `source_topic` sabit `sau/iot/mega/konveyor/logs`; `excel_runtime.py` `consume_mega_log`) ile tablet ve sistem OEE satırları yazılır. `status`, `heartbeat`, `bridge` konuları Excel'e hiç yazılmaz (`mqtt_runtime.py` `_on_message`). Oynatılabilir olan Mega `logs` satırlarıdır.
  - Excel **kopyasını** okur. `source_code=mega` satırların `raw_payload`'ını `sau/iot/sim/mega/konveyor/logs`'a basar (`sau/iot/` → `sau/iot/sim/`). Konu izin listesi `logs` (ve kodun ürettiği `heartbeat`: SİM panelinin "bağlı" görmesi için 5 sn'de bir `online`; sayılmaz). `cmd` ve `time_sync` engellenir. Hız çarpanı var; `--kuru` yalnız listeler. Yalnız `broker.emqx.io` ve yalnız `sau/iot/sim/...` konuları.
  - Yayın hedefi yalnız `sau/iot/sim/...` olabilir; gerçek köklere (`sau/iot/mega/...`, `sau/iot/giyotin/...`) yayın kod tarafından reddedilir, test eder.
  - **Tam akış için hazırlık:** oynatmadan önce SİM MES'te (8090) vardiya açılır ve bir başlangıç emri başlatılır; yoksa ENQ'lar sayılır ama hiçbir emre yazılmaz. `sim_oynat --hazirla` bunu SİM'in mevcut uçlarıyla yapar (kiosk vardiya aç, iş emri başlat; adres yalnız `127.0.0.1:8090`) ya da kişi SİM kiosk'undan elle yapar.
  - İkinci yarı (kesilebilir): tablet ve giyotin olayları MQTT ham kaydında yok, `1_Olay_Logu`'nda. Başla / İşi bitir / bantlama adımları SİM MES'in (`127.0.0.1:8090`) uçlarına POST edilir; 42/43/40 satırları `sau/iot/sim/giyotin/evt`'e `BTN|n`, `DOWN|n`, `UP|n` olarak, `status` ve `heartbeat` ile birlikte basılır.
- Dokun: yeni `tools/sim_oynat.py`, yeni `tests/test_sim_oynat.py`, yeni `tests/sim_ornek/` (kilitli `tests/fixtures/` değil).
- Bitti: bir günün kopyası SİM'e oynatıldı; SİM Excel'inin `99_Raw_Logs`'unda `source_code=mega` satır sayısı kaynaktaki `source_code=mega` satır sayısına eşit (±%2). Başlangıç emri hazırlandıysa emrin `completedQty`'si arttı. Gerçek ve Demo dosyaları değişmedi. İkizde SİM rozetiyle akış görünüyor.
- AI'ye ekle: "Yayın hedefi yalnız `sau/iot/sim/...` olabilir; gerçek köklere (`sau/iot/mega/...`, `sau/iot/giyotin/...`) yayını kod reddetsin ve test etsin. Excel'in aslını açma."
- Zorluk 4. Gerekçe: iki kaynak (MQTT + HTTP), zamanlama, kayıp satır.

---

### Durak 5: Giyotin

Giyotin özünde tuşla inip kalkan basit yapıdır (Ertunga kararı, 2026-12-11). Tasarım: [giyotin-erpnext-tasarim.md](giyotin-erpnext-tasarim.md).
- **Gömülü kod en az düzeyde değişir.** Nano tabanı main'deki 94 satırlık kod (`Giyotin_kontrol/src/main.cpp`); üstüne ~100 satır eklenir, mevcut akış korunur (B5.2'de hangi satırların zorunlu değiştiği yazılı). ESP32 tabanı konveyörde çalışan düz metin köprü `CPP/esp32.cpp`. İki dosya da kilitlidir: **kopyalanır, kendileri değişmez.**
- **Taşınmayanlar:** protokol 4 (`arsiv/at-zeze-a3843f7` içindeki `Giyotin_kontrol/main.cpp`, 985 satır), `a0f7065` (protokol 3, 801 satır) ve JSON/oturum tabanlı eski `giyotin_esp` (504 satır). İzin numarası, EEPROM olay günlüğü, ack, oturum yok.
- **İzin mandalı:** `IZIN 1` gelince giyotin `IZIN 0` gelene kadar çalışır; izin 0 iken tuşa basılsa da hareket olmaz. Ağ bekçisi ESP32'de (10 sn). Nano'da yalnız seri yaşam sinyali denetimi var: ESP32 her 500 ms'de `HB` gönderir; Nano 4 sn hiç satır alamazsa izni düşürür (ESP32'nin elektriği giderse ya da kablo koparsa).
- **Ayar:** üst açı, alt açı ve hız MES'in mevcut "elle komut" kutusundan yazılır ve EEPROM'a kaydedilir (B5.4c). Yeni arayüz eklenmez. Varsayılanlar bugünkü değerler: üst 150, alt 0, hız 250 derece/sn.
- İki elle basma kalır (B5.1'de iki buton bulunursa).
- Protokolün tamamı Ek B'de; `fake_giyotin` (B1.8 eki) aynı yükleri konuşur, zamanlamayı taklit etmez (bölüm 2).
- **Kabul edilen riskler** (Ertunga kararı, 2026-12-11; oyuncak ölçekli hat): herkese açık broker (`broker.emqx.io`). ESP32'nin gücü giderse Nano izninin açık kalması artık risk değil: `HB` ile kapatıldı (2026-12-13, B5.2/B5.3). Bölüm 9'daki tabloda kalırlar. Yerel broker son ürünün parçası değildir; hat her zaman `broker.emqx.io` ile çalışır (Ertunga kararı, 2026-12-14). B5.5 (i) `HB` koşularını ölçer.

**B5.2 Nano izin + ayar yazılımı**
Kim: Zehra · MASA · Ön koşul: B5.1 (B1.8 eki hazır) · ~6 sa
- Yap: ayrı bir PlatformIO projesi aç: `Giyotin_kontrol/izin/`. (`Giyotin_kontrol/platformio.ini`'de `src_dir` yok, yani kaynak varsayılan `src/`; `src_dir` proje başınadır, env başına değil. Aynı projeye env eklemek yine kilitli `src/main.cpp`'yi derler.)
  - `Giyotin_kontrol/izin/platformio.ini`: üst projedekinin kopyası, env adı `nanoatmega328new_izin` (`platform = atmelavr`, `board = nanoatmega328new`, `lib_deps = arduino-libraries/Servo`, `upload_speed = 57600`).
  - `Giyotin_kontrol/src/main.cpp`'yi `Giyotin_kontrol/izin/src/main.cpp` olarak kopyala (ayrı commit, "kopya, değişiklik yok"). İlk satıra `// GIYOTIN_IZIN kopyası: Giyotin_kontrol/src/main.cpp` yorumu.
  - **Doğru kaynağın derlendiğini doğrula:** `pio run -d Giyotin_kontrol/izin -e nanoatmega328new_izin` çıktısında `Giyotin_kontrol/izin/.pio/build/nanoatmega328new_izin/firmware.hex` yeni oluşur; `Giyotin_kontrol/.pio/` değişmez. Kartta açılış satırı `BOOT|...` olur (eski kod `NANO_READY DISARMED` basar); bu kart denemesi B5.5'te yapılır (B5.2'de karta yükleme yok).
  - `Giyotin_kontrol/platformio.ini` değişmez.
- Ana kodla uzlaştırma ("en az değişiklik"): mevcut kod `const int POS_UP/POS_DOWN/STEP_DELAY_MS` sabitleri, `delay()`'li `moveSmooth` ve `readStringUntil` ile okuyan `handleSerial` kullanıyor. Yalnız eklemeyle ayar ve tamponlu okuma yapılamaz. Bu yüzden **yalnız şu satırlar değişir** (PR'da tek tek listelenir): üç sabit değişkene döner (EEPROM'dan yüklenir); `handleSerial` gövdesi karakter tamponlu okuyucuyla değişir; `moveSmooth`'un adım döngüsüne okuyucu, 5 sn `STATE` zamanlayıcı ve `HB` denetimi çağrısı eklenir; `doOneCut`'taki `delay(HOLD_DOWN_MS)` aynı süreyi bekleyen ama bu üç çağrıyı döngüde yapan `bekle(HOLD_DOWN_MS)` ile değişir (1,5 sn'lik bekleme seri okumayı ve `HB` denetimini durdurmasın); `loop()`'a da `HB` denetimi çağrısı eklenir. Pinler, `doOneCut` akışı, `HOLD_DOWN_MS`, `armed` bayrağı ve buton kenar algılama kalır. Eski `CUT_*`, `ARMED` satırları kalabilir; ESP32 onları yönlendirmez. Bunların dışında yalnız **ekle** (hedef ≤ 200 satır):
  - Komut ayrıştırıcı: büyük harfe çevirir; ayırıcı boşluk **ya da** `|`; fazla alanlar yok sayılır (`IZIN 1`, `IZIN|1`, `IZIN|1|wo=WO-7` hepsi geçer). Karakter tamponlu okuyucu, servo adımları arasında da çağrılır (64 baytlık tampon taşmasın). Desen gerekirse Atölye `a0f7065`'in ilgili satırlarını gösterir; dosya taşınmaz.
  - `IZIN 1` / `IZIN 0` (eski `ARM` / `DISARM` takma ad olarak kalır). Kesim sürerken gelen `IZIN 0` bayrağı hemen indirir, kesim yine de biter, bıçak yukarıda kalır.
  - **Seri yaşam sinyali (`HB`, Ertunga kararı 2026-12-13):** tamamlanan her seri satır (komut ya da `HB`, satır sonu `\n`) `sonSatirMs = millis()` yapar. `HB` satırına cevap verilmez (`OK` yok) ve `HB` izni açmaz. 64 baytı aşan satır atılır, komut olarak işlenmez (`ERR|KOMUT`). Derleme sabiti `HB_SURE_MS = 4000`. İzin 1 iken `(unsigned long)(millis() - sonSatirMs) >= HB_SURE_MS` olursa (`millis()` taşmasına dayanıklı) izin 0'a iner: `ERR|HB_KAYIP` ve `STATE|izin=0|...` basılır. Kesim sürüyorsa `IZIN 0` gibi davranılır: kesim biter, bıçak yukarıda kalır, sonraki basış hareket ettirmez. İzin yeniden yalnız `IZIN 1` ile açılır. Denetim `loop()`'ta, servo adımları arasında ve `bekle()` içinde çağrılır; düşüş gecikmesi en çok bir servo adımı (`STEP_DELAY_MS`) kadardır, yani 4,0-4,1 sn.
  - Ayar: `UST <0-180>`, `ALT <0-180>`, `HIZ <60-600>` (RAM'e; `OK|UST=140` gibi), `KAYDET` (RAM → EEPROM, `OK|KAYDET`), `AYAR?` (`AYAR|ust=|alt=|hiz=|kayitli=0/1|kaynak=eeprom/varsayilan`), `VARSAYILAN` (RAM'e 150/0/250; EEPROM'a yazmaz), `STATUS`. Başka komut `ERR|KOMUT`.
  - Hatalar: `ERR|ARALIK` (sınır dışı ya da `|UST−ALT| < 10`), `ERR|IZIN_ACIK` (izin 1 iken ayar), `ERR|MESGUL` (kesim sürerken).
  - Ayar komutu servoyu **oynatmaz**: yeni açı bir sonraki kesimin başında uygulanır. Ayar yalnız izin 0 ve boşta kabul edilir.
  - EEPROM (adres 0, 8 bayt): `struct Ayar { uint16_t sihir = 0x4759; uint8_t surum = 1; uint8_t ust, alt; uint16_t hiz; uint8_t toplam; }`; adres 16'da `uint16_t` açılış sayacı (her açılışta +1, `boot` kimliği). Okumada sihir + sürüm + toplam + sınırlar denetlenir; tutmazsa varsayılan RAM'e yüklenir, EEPROM'a yazılmaz. Yazma yalnız `KAYDET` ile.
  - Olay satırları (`fake_giyotin` ile aynı): kesim başında `n++` ve `BTN|n`, bıçak altta `DOWN|n`, üstte `UP|n`. `STATE|izin=|busy=|n=|boot=|ust=|alt=|hiz=` kesim başı ve sonunda ve 5 sn'de bir. Açılışta `BOOT|izin=0|boot=<hex>`, `AYAR|...`, `STATE|...`; izin 0, servo üstte.
  - İki el: derleme sabiti `IKI_EL` (B5.1 iki buton bulduysa `true`): ikisi de basılı, ikinci basış ilkinden ≤ 500 ms sonra; sonraki kesim için ikisi de ≥ 50 ms bırakılmış olmalı.
  - PlatformIO'yu VS Code eklentisi olarak kur; MES'in `.venv`'ine kurma.
- Dokun: yeni `Giyotin_kontrol/izin/` (kendi `platformio.ini`, `src/main.cpp`; ek olarak `src/mantik.h` ve `test/`, aşağıdaki sapma).
- **Sapma: küçük ortak başlık ve masaüstü testi (Atölye + Codex ONAY, 2026-12-16).** Karar mantığı Arduino'dan bağımsız düz C++ olarak `src/mantik.h`'ye çıkar: komut doğrulama (büyük harf, `|`/boşluk, 64 bayt sınırı, `ERR|KOMUT`), `HB` süre hesabı (`uint32_t`, taşma sınırı testli), `UST`/`ALT`/`HIZ` aralığı ve `|UST−ALT| ≥ 10`, `Ayar` toplamı (8 baytlık kayıt biçimi açıkça alan alan tanımlanır, `struct` belleğinden toplam alınmaz: dolgu/hizalama değişebilir), iki el penceresi (≤ 500 ms, ≥ 50 ms bırakma). `main.cpp` bunu `#include` eder; test ettiğimiz kod çalışan kodla aynıdır (kopya mantık yok). Seri G/Ç, servo akışı, EEPROM erişimi ve kesimi başlatan `armed && !busy` kapısı `main.cpp`'de kalır. `mantik.h` küçük tutulur; `main.cpp` ≤ 200 satır sınırı için kod `mantik.h`'ye taşınmaz. `String` ve `readStringUntil` yerine kartın öngördüğü sabit tampon kullanılır. Testler `Giyotin_kontrol/izin/test/` altında, tek `assert` dosyası ve bu bilgisayardaki `g++`/`clang++` ile (Unity ve PlatformIO `native` ortamı isteğe bağlı) çalışır; önce beklenen hata görülür, sonra geçer. `nanoatmega328new_izin` derlemesi etkilenmez. Kurulum 30 dakikada takılırsa testlerden vazgeçilir: hedef derleme, satır incelemesi ve genişletilmiş B5.5 yeter. PR'da bu ek dosyalar "sapma" olarak ayrı listelenir; derleme çıktısında Flash ve statik SRAM raporlanır (2 KB'den stack'e pay kalmalı). PC testi pin okumasını, seri tamponu, EEPROM yazımını ve gerçek zamanlamayı kanıtlamaz; bunlar B5.5'te kartta görülür.
- Dokunma: `Giyotin_kontrol/src/main.cpp` (kilitli; yalnız kopyalanır), `Giyotin_kontrol/platformio.ini`, `CPP/*`, protokol 4 ve `a0f7065` dosyaları (taşınmaz).
- Bitti: `pio run -d Giyotin_kontrol/izin -e nanoatmega328new_izin` (yalnız derleme) → `SUCCESS` ve yukarıdaki derleme doğrulaması (`firmware.hex` yeni, `Giyotin_kontrol/.pio/` değişmedi). `HB` masa denemesi B5.2'de yapılmaz (karta yükleme yok); B5.5'te, yükleme günü Ertunga yedeği aldıktan ve yazılım yüklendikten sonra yapılır (kart USB'de, ESP32 bağlı değil, seri monitör 9600 ve satır sonu "Newline"): (1) `IZIN 1` yaz, 4 sn hiçbir şey yazma → `ERR|HB_KAYIP` ve `STATE|izin=0`. (2) Ardından yalnız `HB` yaz → `STATE` `izin=0` kalır (HB izni açmaz). (3) `IZIN 1`, sonra 4 sn'den kısa aralıklarla `HB` → izin 1 kalır. (4) `IZIN 1`, butona bas, kesim sürerken sessiz kal → kesim biter, bıçak yukarıda, sonraki basışta hareket yok. (5) 70 karakterlik satır → `ERR|KOMUT`, izin değişmez. Dosya ≤ 200 satır. PR'da "değişen satırlar" ve "eklenenler" listesi ile `fake_giyotin` seri satır örnekleri yan yana. Ertunga okudu.
- AI'ye ekle: "EEPROM'a yalnız `Ayar` yapısı ve açılış sayacı yazılır; olay günlüğü, ack, oturum, CONFIG ekleme. Ayar komutu servoyu oynatmasın. Ağ bekçisi ekleme (ESP32'de); Nano'ya yalnız `HB` sessizlik denetimi eklenir. Yalnız listelenen satırları değiştir (üç sabit, `handleSerial` gövdesi, `moveSmooth` döngüsü, `doOneCut`'taki `delay(HOLD_DOWN_MS)` → `bekle(HOLD_DOWN_MS)`, `loop()`'a `HB` denetimi); başka satır silme. Yükleme komutu verme."
- Zorluk 3. Gerekçe: küçük taban, ekleme; risk EEPROM doğrulamasında ve iki el zamanlamasında.

**B5.3 ESP32 köprüsü (konveyör köprüsünden kopya)**
Kim: Zehra · MASA · Ön koşul: B5.2, B1.9 (konveyör ESP32 `platformio.ini`) · ~6 sa
- Yap: `CPP/esp32.cpp`'yi (düz metin, konveyörde çalışıyor) yeni `giyotin_esp/src/main.cpp` olarak kopyala (ayrı commit). Kod `WiFi.h` ve `PubSubClient.h` kullanıyor. `giyotin_esp/platformio.ini`'yi B1.9'daki `donanim/konveyor-esp32/platformio.ini`'den kopyala (kart ve kütüphane sürümü aynı kalır; `src_dir` ve filtre satırları çıkar) (`framework = arduino`, `platform = espressif32`, kart, `lib_deps` PubSubClient). Farklar (~250 satır):
  - Konular `sau/iot/giyotin/{cmd,evt,status,heartbeat,log}`. `heartbeat` `online`, LWT `offline` (retained) aynen.
  - Seri: 9600 baud, pinler 16/17 (Nano D0/D1, seviye dönüştürücüyle).
  - Nano satırı yönlendirme: `BTN|`, `DOWN|`, `UP|` → `evt`; `STATE|` → `status` (retained); `OK|`, `ERR|`, `AYAR|`, `BOOT|` → `log`. Konveyördeki `|BRIDGE_SEQ=` eki eklenmez: yükler `fake_giyotin` ile birebir kalsın.
  - `cmd` beyaz listesi: `IZIN|...`, `UST/ALT/HIZ n`, `KAYDET`, `AYAR?`, `VARSAYILAN`, `STATUS`. Diğerleri Nano'ya gitmez, `log`'a `ERR|KOMUT`.
  - **İzin bekçisi:** son `IZIN|1`'den 10 sn geçtiyse Nano'ya `IZIN|0`. Wi-Fi veya MQTT kopunca ve ESP32 açılışında da `IZIN|0`.
  - **Seri yaşam sinyali:** ESP32 her 500 ms'de Nano'ya `HB` satırı yollar (`millis()` zamanlayıcısı). `HB` MQTT'ye taşınmaz; `cmd` beyaz listesinde değildir (MQTT'den gelen `HB` → `ERR|KOMUT`). Nano'nun `ERR|HB_KAYIP` satırı diğer `ERR|` satırları gibi `log`'a gider (ESP32 o anda kapalıysa kaybolabilir; asıl kanıt `STATE`).
  - **Seri servis ağdan bağımsız görevde:** seri okuma/yazma, `HB` (500 ms) ve izin bekçisi ayrı bir FreeRTOS görevinde (`xTaskCreatePinnedToCore`) çalışır; Wi-Fi/MQTT bağlantısı ve yayın `loop()`'ta kalır. İki taraf iki kuyrukla konuşur (MQTT `cmd` → seri görev; Nano satırları → yayın). Seri görev kuyruklara **bloklamadan** yazar/okur (`xQueueSend`/`xQueueReceive` bekleme süresi 0): yayın kuyruğu doluysa satır atılır ve sayaç artar, görev beklemez. Zorunlu kapamada (`IZIN|0`) `cmd` kuyruğunda bekleyen eski `IZIN|1` komutları atılır (`xQueueReset`), kopuştan önce kuyruğa girmiş bir `IZIN|1` kapamadan sonra işlenemez. "MQTT bağlı" bilgisi ve son `IZIN|1` zamanı paylaşılan değişkenle taşınır. Ağ çağrısı ne kadar beklerse beklesin `HB` ve bekçi zamanında çalışır (ağ çağrılarının süresine güvenilmez). Kopyalanan koddaki `while` + `delay` bağlantı döngüleri de kaldırılır. Görev iskeleti hazır: `donanim/ornekler/esp32-seri-gorev-iskeleti/` (referans örnek; derlenmedi, sen B5.3'te kendi PlatformIO'nla derlersin; README'deki "Zehra için tuzak" kutusunu oku). Kabul için yalnız `KABUL_TESTI` derleme bayrağıyla açılan iki USB seri komutu eklenir: `TEST KUYRUK` (`cmd` kuyruğuna bir `IZIN|1` koyar, `kuyrukta=<sayı>` basar, hemen zorunlu kapamayı tetikler, `atilan=<sayı>` basar) ve `TEST DOLU` (düşen satır sayacını sıfırlar, 10 sn boyunca `loop()`'un yayın kuyruğunu boşaltmasını durdurur ve kuyruğu doldurur, böylece kuyruk bu süre boyunca kesin doludur; başta `dolu=1`, sonda bu koşudaki `dusen=<sayı>` basar, sonra boşaltmayı yeniden başlatır). `KABUL_TESTI` sürümünde seri görev Nano'dan okuduğu her satırı ve Nano'ya yazdığı her `HB`'yi (`HB_GONDERILDI t=<ms>`) kuyruktan bağımsız olarak ESP32'nin USB seri monitörüne de basar. Normal sürümde bu kod derlenmez.
  - **Açılış sırası:** `setup()`'ta önce `Serial2.begin(9600)`, hemen Nano'ya `IZIN|0` ve HB başlar; Wi-Fi ondan sonra.
  - **Zorunlu kapamalar filtrelenmez:** açılış, 10 sn bekçisi ve Wi-Fi/MQTT kopması `IZIN|0`'ı Nano'nun son `STATE`'ine bakmadan her zaman gönderir, ESP32'nin "son istenen izin" değerini 0 yapar ve son `STATE` önbelleğini "bilinmiyor"a çeker; bilinmiyorken MES'ten gelen ilk `IZIN|x` elenmeden geçer. Aşağıdaki "yalnız farklıysa geçir" kuralı yalnız MES'ten gelen tekrarlı `IZIN|x` için geçerlidir.
  - **Yeniden açılma:** ESP32 ya da kablo geri gelince Nano izni kapalıdır; MES kuralı hâlâ doğruysa MES'in 2 sn'lik `IZIN|1` tazelemesi izni yeniden açar. Bu istenen davranıştır (Wi-Fi geri gelmesiyle aynı); operatör onayı aranmaz.
  - `IZIN`'i Nano'ya yalnız istenen değer Nano'nun son `STATE` `izin` değerinden farklıysa geçir (MES'in 2 sn tazelemesi Nano'ya taşınmaz; Nano yeniden başlarsa izin yeniden verilir).
  - Wi-Fi ve broker bilgisi takip dışı `secrets.h`'tan; repoya yalnız `secrets.example.h`.
- Dokun: `giyotin_esp/`.
- Dokunma: `CPP/*` (kilitli; yalnız kopyalanır), konveyör konuları.
- Bitti: `pio run -d giyotin_esp` → `SUCCESS`, ~250 satır, Ertunga okudu.
- AI'ye ekle: "Konu kökü `sau/iot/giyotin/` dışına çıkma. `sau/iot/mega/konveyor` yazma. JSON ve oturum ekleme. Parolayı koda yazma."
- Zorluk 3.

**B5.4b Giyotin izni**
Kim: Zehra (ilk oturum Atölye yanında) · MASA · Ön koşul: B5.4a · ~6 sa
- Yap: `giyotin.py`'ye izin yayını. İki ayrı parça yaz ve ayrı test et:
  - **İzin hesabı (saf işlev):** `izin_hesapla(state, cihaz, simdi) -> (kural: bool, neden: str)`. Kural: vardiya açık (`state["shift"]["active"]`) **ve** kesim istasyonu `basladi` **ve** emir ERPNext'te iptal değil (`state["stations"]["orders"][oid].get("erp_iptal")` boş; B3.5 yazar) **ve** cihaz taze (heartbeat `online`, son `status` ≤ 10 sn). Ağ ve ortam değişkeni okumaz.
  - **Gönderim yetkisi:** `os.getenv("MES_WEB_GIYOTIN_IZIN", "kapali") == "acik"`. Yetki yoksa `<kök>/cmd`'ye **hiçbir şey** yayımlanmaz: açılıştaki `IZIN|0` dahil, ne `IZIN|1` ne `IZIN|0`. Olay 44/45 de yazılmaz (yalnız gönderilen izin değişimi olaydır). Uç `izin: false`, `kural: <hesap>`, `neden: "yayin_yetkisi_yok"` gösterir.
  - Yetki varsa: kural doğruysa 2 sn'de bir `<kök>/cmd` → `IZIN|1|wo=<id>`. **Yanlışsa da 2 sn'de bir `IZIN|0`** (değişimi beklemeden). Nano mandal olduğu için bu şart: herkese açık brokerda başkasının yazdığı `IZIN|1` en geç 2 sn'de ezilir.
  - Her gönderilen değişimde olay 44 ya da 45 + neden (`is_emri_bitti`, `vardiya_kapandi`, `baglanti_koptu`, `mes_yeniden_basladi`, `erp_iptal`).
  - Yetki varsa MES açılışında `IZIN|0` + 45 `mes_yeniden_basladi`. (MES yeniden başlayınca vardiya zaten kapanır: `deactivate_active_shift_on_startup`.)
  - Vardiya kapanınca 1 sn içinde `IZIN|0`. Bu şart: `bridge` vardiyayı yalnız Başla'da denetler (bölüm 9).
  - Başlatıcılar: `demo` (yerel broker 18883) ve `fiziksel` kipleri `MES_WEB_GIYOTIN_IZIN=acik` verir (`sim` kipi B4.4 ile geldi ve aynı satırı kendi bloğunda verir). `demo` konveyör için `read_only` olsa da giyotin yetkisi açıktır; bu iki ayar ayrıdır. `izle` vermez: hattı izlerken giyotine hiçbir komut gitmez. Varsayılan `kapali`.
  - `GET /api/v2/giyotin` `izin` (gönderilen), `kural` (hesap) ve `neden` alanlarını doldurur.
- Dokun: `mes_web/stations/giyotin.py`, `mes_web/stations/routes_giyotin.py`, `tests/test_stations_giyotin.py`, üç başlatıcı dosyası (1'er satır).
- Dokunma: `mqtt_runtime.py`, `config.py`, `app.py`, `routes.py`, konveyör kökü.
- Bitti:
  - Testler (hesap): kural her koşul için ayrı ayrı doğru/yanlış; ağ ve ortam olmadan çalışıyor.
  - İptal testi: emir `erp_iptal` bayrağı yazıldıktan sonraki ilk 2 sn'lik turda `IZIN|0` gönderiliyor ve olay 45 neden `erp_iptal` bir kez yazılıyor (sahte istemci, sahte saat).
  - Testler (gönderim): **yetki yokken (`izle` ortamı) MES açılışı + vardiya aç + Başla + heartbeat `offline` boyunca sahte istemcinin `publish` sayısı 0**; uç `izin false`, `kural true`. Yetki varken: vardiya kapalı → `IZIN|0`; Başla → `IZIN|1`; heartbeat `offline` → 1 sn içinde `IZIN|0` + 45 `baglanti_koptu`; İşi bitir → `IZIN|0` + 45 `is_emri_bitti`; vardiya kapanınca `IZIN|0` + 45 `vardiya_kapandi`; kural yanlışken dışarıdan gelen `IZIN|1` 2 sn içinde `IZIN|0` ile eziliyor; fazla kesim sayıldı.
  - Demo + `fake_giyotin` (bekçi açık, varsayılan 5 sn; elle `IZIN` yok) + 3 kutuluk emir: Başla → izin AÇIK → 7 kesim → İşi bitir → izin KAPALI; Excel'de 7 × 40. (MES 2 sn'de bir `IZIN` bastığı için sahte giyotin her seferinde `STATE` döner ve taze kalır.) Kesim tabletindeki rozetin canlı ekran kaydı PR'da.
  - `check_launchers` → `MISSING = 0`.
- AI'ye ekle: "İzin varsayılanı KAPALI. İzin hesabını gönderimden ayrı yaz. `MES_WEB_GIYOTIN_IZIN` `acik` değilse `cmd`'ye hiçbir şey yayınlama, açılıştaki `IZIN|0` dahil. Konveyörün MQTT istemcisini kullanma. Başka işletim sisteminin başlatıcısını (Mac'te `.cmd`/`.ps1`) çalıştırmaya ya da o ortamı kurmaya çalışma: yalnız satırı metin olarak ekle ve PR'a "yalnız metin, <işletim sistemi>'nde denenmedi" yaz. `check_launchers.py` çalışma kanıtı değildir; diğer işletim sisteminin sahibi öğrenci (kural 10) birleşmeden önce kendi makinesinde dener."
- Zorluk 5. Gerekçe: ağ, iş parçacığı, güvenli taraf kuralı. Projenin en riskli öğrenci adımı.

**B5.4c Elle komut kutusundan giyotin ayarı**
Kim: Zehra · MASA · Ön koşul: B5.4b (yayın yetkisi ve `giyotin.py` istemcisi oradan; B1.8 eki hazır) · ~3 sa
- Yap: Ertunga açı ve hızı MES panelindeki mevcut "Serbest Komut" kutusundan yazar: `giyotin UST 140`, `giyotin KAYDET`, `giyotin AYAR?`. Yeni arayüz yok.
  - `mes_web/static/app.js`: serbest komut gönderiminde `/^giyotin\s+(.+)$/i` yakalanır, yeni `sendGiyotinCommand` ile `POST /api/v2/giyotin/komut {"request_id", "komut": "UST 140"}` çağrılır; cevap mevcut geri bildirim alanında gösterilir. Diğer komutlar eskisi gibi konveyöre gider.
  - Uç `stations/giyotin.py`'de, B5.4a'nın kendi MQTT istemcisiyle `<kök>/cmd`'ye yazar.
  - Kapı: uç yalnız `MES_WEB_GIYOTIN_IZIN == "acik"` iken çalışır; değilse 409 `GIYOTIN_AYAR_KAPALI` (`izle` kipinde hiç açılmaz).
  - Beyaz liste (büyük harfe çevrilip): `^(UST|ALT|HIZ) \d{1,3}$`, `^(KAYDET|AYAR\?|VARSAYILAN)$`. Başka her şey 400 `GECERSIZ_KOMUT`. **`IZIN` kutudan gönderilemez**: izin yalnız MES kuralının işidir.
  - MES'te izin açıksa 409 `IZIN_ACIK` (Nano da ayrıca reddeder).
  - Uç `<kök>/log`'dan gelen ilk `OK|` / `ERR|` / `AYAR|` satırını ≤ 2 sn bekleyip döndürür; gelmezse `{"durum": "gonderildi", "yanit": null}`.
  - **Eşzamanlılık ve tekrar** (Nano yanıtında istek kimliği yok; yanıt yalnız sıradan eşleşir):
    - Aynı anda tek ayar isteği. Biri yanıt beklerken gelen ikinci istek yayımlanmaz, 409 `GIYOTIN_MESGUL`.
    - **Gecikmiş yanıt:** 2 sn içinde yanıt gelmezse istek "gönderildi" ile kapanır; sonraki 3 sn boyunca yeni istek yine 409 `GIYOTIN_MESGUL` alır. Bu pencerede gelen satır yalnız `son_yanit`'a yazılır, hiçbir isteğe bağlanmaz. Böylece geç gelen yanıt bir sonraki isteğe yanlış eşlenmez.
    - **Aynı `request_id` tekrarı:** komut yeniden yayımlanmaz; ilk sonucun kopyası `{"yinelenen": true}` ile döner (bellekte son 50 kimlik; olay 52 kullanılıyorsa `Kayit.kaydet` zaten tekrar yazmaz).
  - İsteğe bağlı iz: `table.py`'ye yeni olay `Olay(52, "giyotin_ayar", ...)` ve `Kayit.kaydet` ile Excel'e. (52 Zehra'nındır; Zeynep yeni olay gerekirse 53'ten alır.)
- Dokun: `mes_web/static/app.js` (yalnız serbest komut gönderim dalı + `sendGiyotinCommand`), `mes_web/stations/giyotin.py`, `mes_web/stations/routes_giyotin.py`, yeni `tests/test_giyotin_komut.py` (isteğe bağlı `table.py` 1 satır).
- Dokunma: `app.py`, `index.html`, `routes.py`, kilitli dosyalar, konveyörün MQTT istemcisi.
- Bitti: testler: beyaz liste, `IZIN` reddi, kapı (`MES_WEB_GIYOTIN_IZIN` yokken 409 ve `publish` sayısı 0), izin açıkken 409, eşzamanlı ikinci istek 409 `GIYOTIN_MESGUL`, gecikmiş yanıt sonraki isteğe bağlanmıyor, aynı `request_id` ikinci kez yayımlanmıyor. Kutu yalnız `fiziksel` kipte açık olduğu için Demo denemesi uçla yapılır, `fake_giyotin` açıkken → `OK|UST=140`:
  - Windows (PowerShell): `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/api/v2/giyotin/komut -ContentType 'application/json' -Body '{"request_id":"t1","komut":"UST 140"}'`
  - macOS: `curl -X POST http://127.0.0.1:8080/api/v2/giyotin/komut -H "Content-Type: application/json" -d '{"request_id":"t1","komut":"UST 140"}'`
  - Kutu dalı B5.5'te hat başında denenir.
- AI'ye ekle: "`app.js`'te yalnız serbest komut dalına dokun, başka işlev değiştirme. Konveyör komutlarının yolunu değiştirme. `IZIN` komutunu kutudan geçirme."
- Zorluk 2.

**B5.5 Yükle, bıçaksız kesim, izin ve ayar kabul testi** (HAT, H3)
Kim: Zehra + Ertunga · HAT · Ön koşul: B5.2, B5.3, B5.4b, B5.4c. Giyotine donanım eklenmez (O5 yok) · ~2,5 sa (+0,5 sa (i) kablo koşuları, H3 içinde)
- Yap: önce **yedek = kaynak kaydı** (Ertunga kararı, 2026-12-16: Nano'da `avrdude` senkron alınamadığı için hex okuması zorunlu değil): kartlardaki protokol 4 kodunun kaynağı `at-zeze/pre-sql-two-station` dalındaki `Giyotin_kontrol/main.cpp` (Nano, env `nanoatmega328new_protocol4`) ve `giyotin_esp/src/main.cpp` (ESP32; BOOT satırı ve konu adları MQTT dökümüyle birebir uyuşuyor); Zehra'nın hangi klasör/commit'ten yüklediği `giyotin-mevcut.md`'ye yazılır; `secrets.h` Zehra'nın bilgisayarında saklanır; EEPROM kalibrasyonu (`home 150`, `cycle 0`, `150 °/sn`) `giyotin-mevcut.md`'de kayıtlı. Hex okuması (Nano `avrdude`, ESP32 `esptool read_flash`) yalnız reset sorunu çözülürse ek güvence olarak alınır. Sonra iki kartı yükle. Hat bilgisayarında `atolye-mes-v2` ile `fiziksel` kip. Bıçaksız:
  - (a) İzin yokken butona bas → hareket 0.
  - (b) Başla → 20 kesim → Excel'de 20 × (42, 43, 40).
  - (c) Üç ayrı koşu. (c1) Kesim sırasında Wi-Fi'yi kes → kesim biter, bıçak yukarıda; ESP32 ≤ 5 sn içinde `IZIN|0`; bu sürede `ERR|HB_KAYIP` oluşmaz (HB ağdan bağımsız). Wi-Fi geri gelince izin ancak MES'in yeni `IZIN|1` tazelemesiyle açılır. (c3) `KABUL_TESTI` sürümü bir kez yüklenir (ESP32 USB seri monitörü): `TEST KUYRUK` → çıktıda `kuyrukta=1` ve `atilan=1`, Nano `STATE` `izin=0` kalır (kuyruktaki `IZIN|1` atıldı, işlenmedi); `TEST DOLU` → çıktıda `dolu=1` ve bu koşuda `dusen>0`; aynı 10 sn boyunca `HB_GONDERILDI` satırları kesintisiz ve ardışık zaman damgaları arası ≤ 600 ms (seri görev dolu kuyrukta beklemedi). Telin `HB`'yi Nano'ya taşıdığı (i2)'de ayrıca kanıtlanır. Bu sürede `STATE` yayınları da düştüğü için MES'in `IZIN|0` göndermesi (olay 45 `baglanti_koptu`) beklenen sonuçtur; ölçüt izin değil, `HB` zamanlamasıdır. Sonra normal sürüm geri yüklenir. (c2) MES'i kapat → ≤ 10 sn içinde izin kapalı (ESP32 bekçisi).
  - (d) Vardiyayı kapat → ≤ 3 sn içinde izin kapalı; ardından iki elle geçerli basış → hareket 0.
  - (f) Kutudan `giyotin UST 140` + `giyotin KAYDET` → gücü kes, aç → `giyotin AYAR?` aynı değeri gösteriyor.
  - (g) İzin açıkken `giyotin UST 140` → `ERR|IZIN_ACIK` (ya da MES'ten 409).
  - (h) `giyotin UST 200` → reddedildi (`ERR|ARALIK` ya da 400).
  - (i) ESP32-Nano seri hattı (`HB`), üç koşu; süreleri kronometreyle yaz. (i1) İzin açık ve kesim sürerken ESP32'nin gücünü kes → kesim biter, bıçak yukarıda; ≤ 4,5 sn sonra butona basınca hareket 0. ESP32 geri gelince `status` `izin=0`; ilk taze `STATE` ve `heartbeat` `online` görüldükten sonra MES kuralı doğruysa ≤ 6 sn içinde izin yeniden açılır (beklenen; ilk ölçüt ≤ 3 sn idi, Ertunga 22 Aralık 2026’da 6 sn’ye çıkardı). (i2) Önce kablo bağlıyken izni aç ve 10 sn bekle; 8. saniyede geçerli basış bir çevrim başlatmalı (izin `HB` sayesinde 4 sn'den uzun sürüyor). Sonra ESP32 TX → Nano RX kablosunu çıkar: Nano TX hâlâ bağlı olduğundan `log`'da `ERR|HB_KAYIP` ve `status`'ta `izin=1 → 0` geçişi ≤ 4,5 sn içinde görünmeli; ardından geçerli basış yeni çevrim başlatmaz. (i3) Nano TX → ESP32 RX kablosunu çıkar → Nano HB almaya devam eder ama MES `STATE` alamaz, `bagli=false` olur ve MES `IZIN|0` gönderir; kapanmayı Nano tarafında ölç: kabloyu giyotin **boştayken** çıkar, sonra her 3 sn'de bir geçerli basış yap (bir çevrim ~2,7 sn sürer, her basış önceki çevrim bittikten sonra gelir); kablo çıkarıldıktan **yeni çevrim başlamayan** ilk basışa kadar geçen süreyi yaz (ölçüm çözünürlüğü 3 sn) (kopuk TX yüzünden kapanış `STATE`'i MES'e ulaşmaz; beklenen ≤ 10 sn bağlılık + 2 sn + 3 sn ölçüm çözünürlüğü = 15 sn).
  - (j) İki el, bıçaksız: tek tuş → hareket 0; bir tuş basılı tutulurken diğeriyle tekrar deneme → hareket 0; ikinci basış ilkinden 500 ms'den geç → hareket 0; yeni kesim için iki tuş da en az 50 ms bırakılmalı (ikisi basılıyken ikinci kesim başlamaz). `IZIN 0` ya da `HB` kaybında başlamış kesim üstte biter, sonraki kesim engellenir.
- Dokun: yeni `docs/atolye-v2/giyotin-kabul.md`.
- Bitti: 9/9 madde (a-d, f-j), Ertunga imzası (video gerekmez, Ertunga kararı 2026-12-18); ayrıca B5.2'den ertelenen kart doğrulaması: açılışta `BOOT|...` satırı ve `HB` masa denemesinin beş adımı (B5.2 Bitti; ESP32 bağlı değilken, yükleme sonrası, (i) koşularından önce; süre B5.5'in 0,5 sa kablo payı içinde). Başarısızsa kaynaktan geri yüklenir (Nano `nanoatmega328new_protocol4`, ESP32 `giyotin_esp`).
- Zorluk 3 (fiziksel risk).

**B5.6 Hat başında prova** (HAT, H3, B5.5'ten sonra)
Kim: ikisi · HAT · Ön koşul: B5.5, B2.2, B2.8, B2.5 (eksik kapama düğmesi) · ~1,5 sa
- Yap: iş emri (3 kutu) → Başla → 7 kesim (1 fazla) → İşi bitir → 3 bantlama → konveyör (bilerek 1 yanlış renk) → eksik kapat.
- Bitti: fiziksel kesim sayısı = Excel'deki 40 satırı = tablet sayacı. Ara stok o renkte açılışa göre +1. 2 onay, 1 hurda; hurda kutunun rengi paketleme tamponunda artmadı (P-hurda).
- Zorluk 2.

---

### Durak 6: Kabul

**B6.1 Başlatıcı kipleri ve demo bilgisayarı provası**
Kim: Zehra (diğer işletim sistemi için 0,5 sa yardım) · MASA · Ön koşul: B3.5, B4.4, B5.4b · ~3,5 sa
- Yap:
  - Kip tablosunu iki işletim sisteminde doldur: `demo`, `demo erp`, `izle`, `fiziksel`, `fiziksel erp`, `sim`. Her biri için port, broker, kök, veri klasörü (gerçek `logs/` mu), konveyör komut yayını, giyotin yayın yetkisi, ERPNext kaynağı, elle komut kutusu açık mı, paket emri nereden. `izle` satırına "Arıza Bildir hattı durdurur (`docs/BILINEN-SORUNLAR.md` S22)" yaz; `erp` satırlarına "panelde iş emri yeniden yükle kullanılmaz (B3.5)" yaz.
  - `erp` verilince başlatıcı önce `http://127.0.0.1:8081/api/method/ping`'e bakar; cevap yoksa "ERPNext kapalı" uyarısı basar ve yine açılır (MES ERPNext'siz de açılır).
  - Ertunga'nın bilgisayarında prova (~1 sa, Ertunga'yla): Ertunga Super MES ERPNext'ini durdurur → `atolye-erpnext` kur (B3.1 README) ve verileri yükle (B3.2) → `MES Web.cmd fiziksel erp` açılıyor mu (8080 boş mu) → kapat → Ertunga Super MES ERPNext'ini geri başlatır.
- Dokun: üç başlatıcı dosyası (yalnız uyarı), yeni `docs/atolye-v2/baslatici-kipleri.md`. `docs/KURULUM.md`'yi Atölye günceller.
- Bitti: tablo iki işletim sisteminde dolu; Ertunga'nın bilgisayarında prova başarılı ve Super MES geri ayakta; `check_launchers` → `MISSING = 0`.
- AI'ye ekle: "Başlatıcıya parola veya anahtar yazma. Yeni başlatıcı dosyası açma. Super MES'in ERPNext dosyalarına dokunma."
- Zorluk 2.

**B6.2 Konveyör regresyonu** (HAT; ara koşu H2, son koşu H4)
Kim: ikisi + Ertunga · HAT · Ön koşul: H2'de birleşmiş ne varsa; H4'te B3.8 ve B5.6 (B5.6 yetişmez ve Ertunga bölüm 8'in 7. maddesine karar verdiyse B5.6 aranmaz, giyotin kapalı koşulur) · ~1 sa her koşu
- Yap: Ek A'daki 10 dakikalık listeyi `atolye-mes-v2` ile `fiziksel` kipte, Ertunga gözetiminde koş (B1.7 ile aynı kip; `izle`de başlat/stop 409 döner). Önce kural 16 yedeği. Ara koşu (H2) B1.7 tek koşusuyla birleşti; yalnız H1'den sonra birleşenler varsa tekrarlanır. H4'te (bölüm 8/7 kararı verildiyse yalnız kapalıyken) giyotin ve tabletler açıkken ve kapalıyken; ölçüt Ek A'nın mutlak ölçütleridir.
- Bitti: 10/10 geçti sayılır. Ertunga imzası.
- Zorluk 1.

**B6.3 Uçtan uca demo** (HAT, H4, Ertunga'nın bilgisayarında)
Kim: ikisi + Ertunga · HAT · Ön koşul: B6.1, B6.2 (H4 koşusu) ve B4.5 (5. adım); alternatif akışta B6.2 H4 koşusu ön koşul değil, gösterimin ikinci parçasıdır. B5.5/B5.6 yetişmezse ve Ertunga bölüm 8'in 7. maddesine karar verdiyse iki ayrı gösterim yapılır, aynı anda açılmaz (ikisi de 8080, ayrı durum dosyaları): önce **masa** — `demo erp` kipinde Atölye ERPNext'inden ayrı bir emirle tam zincir (`fake_giyotin` ile kesim, bantlama, `fake_mega` ile konveyör, paketleme, ERPNext'e tek Stock Entry); MES kapatılır; sonra **hat** — `fiziksel` kipte B6.2 H4 koşusu (giyotin kapalı) fiziksel konveyörü gösterir · ~2 sa
- Yap (sıra önemli):
  1. **Ertunga** Super MES ERPNext'ini durdurur: `C:\dev\nexterp\baslaticilar\ERPNext-Durdur.cmd` (veri kalır). Öğrenci bu adımı yapmaz.
  2. `atolye-erpnext`'i aç (8081), ping'e bak.
  3. `MES Web.cmd fiziksel erp` (8080). Sonra `tools/paket_emri_yukle.py` ile paket emirlerini ekle (B3.5).
  4. ERPNext emri → kesim (izin + iki el) → bantlama → konveyör (onay / hurda) → kutu emrini kapat → paket emri ile paketleme → ERPNext'te 1 Stock Entry (+ eksikse `Closed`). Paket emri ERPNext'e bildirilmez. İkizde GERÇEK rozeti.
  5. Aynı anda `MES Web.cmd sim` (8090) ile bir geçmiş gün oynatması (B4.5), SİM rozetli.
  6. Bitince atölye MES ve `atolye-erpnext` kapatılır; **Ertunga** Super MES ERPNext'ini geri başlatır.
- **Alternatif adımlar (yalnız bölüm 8/7 kararıyla):** 1-2 aynı. 3a. `MES Web.cmd demo erp`, sonra `tools/paket_emri_yukle.py` ile paket emirlerini ekle (B3.5); Atölye ERPNext'inde ayrı bir emir (3 kutu) → kesim `fake_giyotin` ile → bantlama → `fake_mega` ile konveyör (1 yanlış renk) → eksik kapat → paket emri ile paketleme → ERPNext'te 1 Stock Entry. MES kapatılır. 3b. `MES Web.cmd fiziksel`; B6.2 H4 koşusu (giyotin kapalı) fiziksel konveyörü gösterir. 5 (SİM, B4.5 oynatması) ve 6 aynı.
- Bitti: hocaya canlı gösterim (Ertunga kararı, 23 Aralık; kesintisiz video şartı kalktı). ERPNext'te SİM'den gelen kayıt yok. Super MES ERPNext'i demo sonrası ayakta. **Demo günü kod değişmez.**
- Zorluk 2.

**B6.4 Belgeler ve sözlü hakimiyet**
Kim: Zeynep (Zehra ~1 sa) · MASA · Ön koşul: B6.3 · ~5 sa (+1)
- Yap: güvenlik (O4, izin kuralı, ESP32 bekçisi, Nano `HB` denetimi), regresyon (B1.7 / B6.2 Ek A sonuçları), giyotin ayar kullanımı ve demo belgeleri `docs/atolye-v2/` altında. README'ye yalnız "atolye-mes-v2" bölümü. Tasarım raporuna girdi: ölçümler, kör noktaların sonuçları, bilinen sınırlar.
- Bitti: Ertunga bölüm 10'daki sorulardan sorar, her öğrenci kodu açmadan cevaplar.
- AI'ye ekle: "Her iddianın yanına dosya veya ekran görüntüsü koy. Belge uydurma."
- Zorluk 2.

---

### Kesilebilir kartlar (yalnız yukarıdakiler bittiyse, bu sırayla)

**B2.6 "5. istasyon" provası** · Kim: Zeynep · MASA · Ön koşul: B2.2 · ~1 sa
- Yap: geçici dalda `mes_web/stations/table.py` `STATIONS`'a tek satır: `Station("kalite", "Kalite", 5, "manual", "Kalite", "Kalite Masasi", "kutu", 1, needs="bantlama")`. Yeni olay numarası gerekmez (Başla / İşi bitir 46 / 47'yi kullanır). Dal birleştirilmez, sonra silinir.
- Bitti: `git diff --stat` → 1 dosya, 1 satır; testler yeşil. `/istasyon/kalite` açılıyor; bantlama bitmeden Başla 409 `BANTLAMA_BITMEDI`; bitince Başla → Excel'de 46, `station_id=kalite`. Ekran kaydı.
- AI'ye ekle: "Tek satır. Başka dosya değişirse deneme başarısız sayılır."
- Zorluk 1.

**B2.4 Kutu izleme ucu** · Kim: Zeynep · MASA · Ön koşul: B2.8 · ~4 sa
- Yap: `GET /api/v2/izleme/{box_id}` → kesim (iş emri) → bantlama adımları → `item_id` → onay / hurda. Paketleme `item_id` tutmuyor (K2 kapandı): zincir konveyörde biter, belge bunu söyler.
- Dokun: `mes_web/stations/routes_kutu.py`, yeni `docs/atolye-v2/id-zinciri.md`, yeni `tests/test_stations_trace.py`.
- Bitti: Ertunga bir kutuyu uçtan uca izledi. Zorluk 2.

**B4.1 AnyLogic dosyalarını taşı** · Kim: Zehra · MASA · Ön koşul: B4.5 · ~1,5 sa
- Yap: `git checkout arsiv/at-zeze-a3843f7 -- simulation/anylogic mes_web/prepare_anylogic.py mes_web/anylogic_assets`. Commit mesajında `a3843f7`. `anylogic_runner.py`, `anylogic_gateway.py`, `anylogic_mqtt.py`, `anylogic_broker.py` ve eski giyotin simülatörleri taşınmaz.
- Bitti: `git show --stat` → yalnız bu üç yol. Zorluk 1.

**B4.6 `tools/sim_hat.py`: AnyLogic → hat dili** · Kim: Zehra (ilk oturum Atölye yanında) · MASA · Ön koşul: B4.1 · ~8 sa
- Yap: AnyLogic'in `live-state.json` karelerini gerçek hat cümlelerine çevirir: Mega `MEGA|AUTO|QUEUE=ENQ|ITEM_ID=...` vb. (yalnız B1.2 sözleşme testindeki örneklerden), giyotin `BTN|n`, `DOWN|n`, `UP|n`, `STATE|...`. B4.5'in yayıncısıyla `sau/iot/sim/...`'e basar. `sau/iot/sim/giyotin/cmd` iznine uyar.
- Bitti: AnyLogic yokken örnek kare dosyasıyla SİM MES'te 1 iş emri uçtan uca biter. Test yeşil.
- AI'ye ekle: "Konveyör cümlelerini uydurma." Zorluk 5.

**B4.7 AnyLogic ile SİM koşusu** · Kim: Zehra · MASA (Ertunga'nın bilgisayarı, lisans orada) · Ön koşul: B4.6 · ~3 sa
- Bitti: AnyLogic → `sim_hat` → SİM MES; ikizde SİM rozeti; lisans türü belgede (K14). Zorluk 3.

**B4.8, B4.9 (opsiyonel):** hatta süre ölçümü ve AnyLogic senaryo karşılaştırması. Tasarım raporunun endüstri mühendisliği değerlendirmesi için değerli, ortak hedefin dışında.

---

## 6. Hat günleri

Haftada 2 hat günü, 2 hafta: 4 gün. Teslim 25 Aralık; son günler tasarım raporuna ayrılır. Tarih değil sıra bağlayıcıdır.

| Gün | Hafta | Adımlar | Önce hazır olmalı |
|---|---|---|---|
| H1 | 1 | B1.7 konveyör tek koşu (Ek A), B5.1 giyotin okuma, O4 acil durdurma | B1.6 iki makinede |
| H2 | 1 | B6.2 ara konveyör regresyonu (o güne kadar birleşenlerle); **erken giyotin denemesi** (kabul değil): B5.2 ve B5.3 masada derlendiyse Ertunga'yla yedek alınıp yüklenir, bıçaksız birkaç kesim B5.4a ile canlı dinlenir (izin: B5.4b birleştiyse `fiziksel` kipte vardiya açılır, bir deneme emrinde kesim "Başla"ya basılır ve cihaz taze olunca MES izni kendisi verir ve tazeler; birleşmediyse elle izni **yalnız Ertunga** gönderir (bölüm 2'deki kuralın tek istisnası): `mosquitto_pub -h broker.emqx.io -t sau/iot/giyotin/cmd -m "IZIN|1"` her 5 sn'de bir yeniden gönderilir (ESP32 bekçisi 10 sn tazelenmeyen izni düşürür), deneme bitince `IZIN|0`; ikisi de olmazsa deneme yalnız bağlantı ve `STATE` gözlemiyle sınırlı), sorunlar not edilir; sonra eski yazılım geri yüklenir. Amaç H3'ü düzeltme ve kabul günü yapmak | o güne kadar birleşen kartlar (erken deneme için B5.2, B5.3, B5.4a derlenmiş/birleşmiş) |
| H3 | 2 | B5.5 (yükle + bıçaksız kesim + izin ve ayar kabulü + ESP32-Nano `HB` koşuları), sonra B5.6 hat provası | B5.2, B5.3, B5.4b, B5.4c, B2.2, B2.8, B2.5 bitti |
| H4 | 2 | Normal akış: B6.2 son konveyör regresyonu, sonra B6.3 uçtan uca demo (Ertunga'nın bilgisayarında). Bölüm 8/7 kararıyla: önce B6.3'ün masa parçası (`demo erp`), sonra B6.2 H4 koşusu hatta (giyotin kapalı) | B5.6 (ya da bölüm 8/7 kararı), B3.8, B6.1, B4.5 bitti; demo bilgisayarı provası (B6.1) yapıldı |

- Hat gününden önceki masa günü, o günün "Önce hazır olmalı" sütunu kontrol edilir.
- **Kontrol noktası:** H3'ten önceki masa günü B5.4b birleşmemişse bölüm 8'in son çare maddesi devreye girer (Ertunga karar verir).
- B5.5 H3'te başarısız olursa: H4'ün ilk **3 saati** B5.5'in tamamının tekrarı (kablo koşuları dahil), ardından B5.6 (1,5 sa). O gün H4 en az ~7,5 sa sürer (B5.5 3 + B5.6 1,5 + B6.2 1 + B6.3 2). Gün buna yetmiyorsa ya da B5.5 yine olmazsa demo kesimi bölüm 8'deki son çareyle yapılır.

---

## 7. İlk gün ölçülecekler (kör noktalar)

| Kod | Soru | Ne zaman, kim |
|---|---|---|
| K5 | Haftada gerçekte kaç saat çalışabiliyorsunuz, hat günleri hangi iki gün? İş bölümü buna göre yapılır | İlk gün, ikisi |
| K17 | Python 3.11 ve Mosquitto (18883) iki makinede çalışıyor mu? `KURULUM.md` Python 3.11 (3.11.15 doğrulandı) ve `paho-mqtt>=2.0` der | B1.6, ikisi |
| K4 | Her öğrencinin bilgisayarı ERPNext'i kaldırıyor mu (RAM, ≥ 10 GB disk)? arm64 imajı doğrulandı; Mac'te çalışma süresi ve RAM denenmedi | B1.6'da ölçülür, B3.1'de kurulur |
| K3 | Giyotin kartında hangi yazılım var, kaç buton bağlı (`IKI_EL`), ESP32 nereye bağlı? | B5.1 (H1) · **kapandı 16 Ara (PR #35):** protokol 4, iki buton (`IKI_EL = true`), ESP32 Nano'nun D0/D1'ine bağlı; ayrıntı `giyotin-mevcut.md` |
| K18 | Servonun mekanik olarak güvenli üst / alt açısı (yazılım sınırı 0-180) | B5.1'de not, B5.5'te Ertunga onaylar |
| K6 | Operasyonsuz BOM'lu emirde Manufacture doğrudan kabul ediliyor mu? Hayırsa ERPNext modeli değişir | B3.2 sonu |
| K1 | ERPNext'ten eşlenen emir konveyör sayımını sürüyor mu (`completedQty` artıyor mu)? | B3.4 sonu (test) |
| K16 | Bloklayan servo + karakter tamponlu seri okuyucu kartta doğru çalışıyor mu; `HIZ` alt sınırında `STATE` aralığı 10 sn altında kalıyor mu (hesap var, ölçüm yok)? | B5.2 (derleme), B5.5 (kart) |
| K14 | AnyLogic lisansı ve `live-state.json` Mega cümlesi üretmeye yetiyor mu? | B4.6-B4.7 (kesilebilir) |

Kapananlar: K2 (paketleme `item_id` tutmuyor), K7 (main'de otomatik renk hurdası yok; B2.8 yazar), K8 (eksik kapama; `kapi.kapat_kisa`), K9 (tek aktif emir), K10 (evet, yanlış renkli kutu okunan rengin tamponuna giriyor, `_record_station1_transfer`; çözüm P-hurda prizi, B2.8), K12 (hayır, `99_Raw_Logs` yalnız Mega `logs` satırlarını taşır; `status`/`heartbeat`/`bridge` yok; B4.5).

---

## 8. Yol uzarsa önce ne kesilir

İlk kesilen en üstte:

1. B4.8, B4.9 (opsiyonel).
2. B4.6 + B4.7 + B4.1: AnyLogic adaptörü ve koşusu (−12,5 sa). SİM kip yalnız geçmiş kayıt oynatmayla teslim edilir.
3. B2.4 izleme ucu (yalnız `id-zinciri.md` belgesi kalır, −3 sa).
4. B4.5'in ikinci yarısı: tablet ve giyotin olaylarını oynatma (−2 sa). SİM yalnız konveyörü oynatır.
5. B2.6 5. istasyon provası (−1 sa).
5a. B4.3 (c) paketleme gösterimi (süre B4.3 içinde; kesilirse son üründen sapma olarak bölüm 9'a yazılır).
6. B3.7 ayrı yapılmaz; tekrar gönderim ölçütü B3.8'de normal `MES-ATL` emriyle denenir (−3 sa).
7. **Son çare (yalnız Ertunga kararıyla):** giyotin fiziksel kabulü (B5.5) ya da hat provası (B5.6) yetişmezse demo ikiye ayrılır: önce masada `demo erp` kipinde tam zincir (`fake_giyotin`, `fake_mega`, Atölye ERPNext'ine tek Stock Entry), MES kapatılır, sonra hatta `fiziksel` kipte B6.2 H4 koşusu (giyotin kapalı). Ayrıntı B6.3. B5.2-B5.4c yine teslim edilir.

**Kesilmez:** B1.6, B1.7, B2.1, B2.2, B2.3, B2.5, B2.7, B2.8, B3.1-B3.6, B3.8, B4.2-B4.4 (B4.3 (c) paketleme gösterimi hariç), B4.5 (konveyör yarısı), B5.1-B5.6 (B5.4a, B5.4b, B5.4c dahil), B6.1-B6.4, O4.

---

## 9. Bilinen sınırlar

Bunlar bilerek bırakıldı. Düzeltmeye kalkmayın; yapay zeka önerirse reddedin, gerekirse Atölye'ye sorun.

| Sınır | Ne olur | Ne yapılır |
|---|---|---|
| **Başla yarım kalabilir** | Kesim "Başla" main iş emrini başlatıp dosyayı yazar. Hemen ardından istasyon satırının yazımı (disk hatası gibi) başarısız olursa main emir aktif kalır, istasyon `bekliyor` görünür, olay 46 yazılmaz. Pencere çok dar | Başla'ya bir kez daha basın: emir zaten aktif olduğu için ikinci basış yalnız istasyon satırını tamamlar |
| **Vardiya yalnız Başla'da denetlenir** | `bridge.kesim_say` ve `bitir` vardiya kapalıyken de çalışır | Giyotin izni vardiya kapanınca 1 sn içinde kapanır (B5.4b'de zorunlu test). İzin yoksa Nano kesmez |
| **Masterdata uyarısı** | `MES_MASTERDATA_VALIDATION_ENABLED` açılırsa 40-51 için `LOOKUP_MISSING_IN_MASTERDATA` uyarısı çıkar | Başlatıcılar bunu kapalı tutar. Açmayın |
| **Olaylarda `operator_id` yok** | Tablet operatör kimliği göndermiyor; Excel'de `operator_id` boş, main emre `startedBy="OPERATOR"` yazar | Bu teslimin kapsamı dışında. Raporda sınır olarak yazılır |
| ESP32'nin gücü tamamen giderse ya da ESP32-Nano kablosu koparsa | Eskiden Nano izni açık kalırdı (izin mandal, bekçi ESP32'de) | Çözüldü (Ertunga, 2026-12-13): ESP32 her 500 ms `HB` yollar, Nano 4 sn sessizlikte izni düşürür; Nano TX yönü koparsa MES bağlantıyı kopuk görüp `IZIN|0` yollar (B5.2, B5.3); B5.5 (i) üç koşuda ölçer. Giyotine donanım eklenmez; fiziksel koruma iki elle basma. Kural 13 |
| Elle komut kutusu yalnız `fiziksel` kipte açık | Demo ve izle kipinde kutu kapalı | Demo'da ayar denemesi uçla (Windows `Invoke-RestMethod`, macOS `curl`; B5.4c) ya da `mosquitto_pub -p 18883` ile |
| **`izle`de Arıza Bildir hattı durdurur** | Kiosk arıza ucu yayın iznine bakmadan gerçek brokera `stop` yayımlar; `izle`de başlat/stop 409 döner ama arıza durdurur | Bilerek korunur, kod değişmez (Ertunga, 2026-12-11; `docs/BILINEN-SORUNLAR.md` S22). `izle` yalnız pasif gözlem; komutlu kabuller `fiziksel`de (kural 9) |
| `izle` gerçek `logs/`'a yazar | `izle` ve `fiziksel` durum dosyasını ve Excel'i gerçek `logs/` altında tutar | Hat başında önce kural 16 yedeği |
| ERPNext outbox yazılamazsa | Emir MES'te kapanır, `report` `error` döner; `goodQty` dosyada kalıcı olmadığı için rapor yeniden üretilemez | Hata `GET /api/v2/erpnext`'te görünür; Manufacture elle girilir (B3.6) |
| İkizde bağlantı kenar durumları | ESP32 heartbeat'i Mega'dan bağımsızdır: Mega kapalıyken ikiz "Mega bağlı, 0" gösterebilir. Mega kutu robottayken yeniden başlarsa (ITEM_ID yeniden 1) eski kutu nesnesi yeniden kullanılıp yeni kutu bantta başlamayabilir | İkiz yalnız gösterim sayfasıdır, komut yayınlamaz, MES kararlarına bağlı değildir; sayfa yenilenince düzelir. Bilinen sınır (Claude + Codex, 2026-12-15, PR #27) |
| Outbox kaydı kimliği doğrulanmaz | `erpnext_outbox` kaydındaki `id` dosya adı ve emir kimliğiyle karşılaştırılmaz; yalnız dosyaya elle müdahalede yanlış `-FG` ile arama yapılabilir | Kayıtları yalnız MES'in `report` kodu yazar; demo kabulünü engellemez. Tek satırlık doğrulama B3.7'ye ertelendi (Claude + Codex, 2026-12-15, PR #31) |
| Giyotin izni: kapanış yayını ve olay kaybı | MES kapanırken MQTT yayını tam o anda takılırsa `IZIN|0` atlanabilir; kapanışta disk hatasında 44/45 olayı bellekte kalıp kaybolabilir | İzni ESP32 10 sn bekçisi ve Nano `HB` denetimi kapatır (B5.5'te doğrulanır); olay yalnız iz kaydıdır. Bilinen sınır (Claude + Codex, 2026-12-15, PR #32) |
| `erp` kipinde iş emri yeniden yükleme | Panel "yeniden yükle" `replace_existing=True` ile ERPNext'ten gelen bekleyen emirleri siler | `erp` kipinde kullanılmaz (B3.5, B6.1 tablosu) |
| Sahte giyotin zamanlamayı taklit etmez | Periyodik `STATE` yok, bekçi yalnız Enter'da, `busy` hep 0 | Zamanlama kabulleri gerçek kartta (B5.5); bölüm 2 |
| Kayıp kutu: geç sonuç ve kimlik karışması | Kayıp sayılan kutu sonradan çıkarsa çekirdek onu sayabilir (bir adet sapma). Konveyör sonuçları kutulara geliş sırasıyla bağlandığı için ilk kutu konveyöre hiç ulaşmazsa ikinci kutunun sonucu ilkine yazılabilir (toplam doğru, kutu kimliği karışır) | Operatör kuralı: tablette önceki kutu konveyörde görünmeden sonrakini teslim etme. Kayıp yalnız bütün kutular teslim edilmiş ve konveyör boşken işaretlenir; sonradan çıkan kutu hurda kabına konur, Ertunga'ya bildirilir. Oyuncak ölçekli hatta bilinen sınır |
| Paketleme tampona bakmaz | `start_package_cycle` `componentBuffer`'ı denetlemez; hurda kutunun pakete girmesini yazılım engelleyemez | Fiziksel ayrım: tablet hurda kutu için "hurda kabına koy" der (B2.8, B2.5). P-hurda yalnız tampon göstergesini doğru tutar |
| Ertunga'nın bilgisayarında 8080 çakışması | Super MES ERPNext'i ve atölye MES ikisi de 8080 | Demo günü önce Super MES ERPNext'i durdurulur, sonra geri başlatılır (B6.3) |
| Excel en fazla bir kez | Süreç, durum yazıldıktan sonra ve Excel satırı gitmeden çökerse o satır kaybolur. Aynı `request_id` ile yeniden deneme yinelenen sayılır | Durum dosyası doğru kalır. Kabul edilen sınır |
| `receipts` 500 | 500'den eski bir `request_id` yeniden gelirse ikinci kez sayılır | Giyotin kimliği `(boot, n)` taşıdığı için pratikte olmaz |
| `goodQty` dosyada kalıcı değil (S6) | Dosyada kalıcı olan `completedQty` | B3.6 iyi adedi `result["order"]["goodQty"]`'den alır |
| Yönlendirici `config` almıyor | `build_station_router` yalnız manager, sink, saat ve statik klasör alır | `stations/` içinde `AppConfig.from_env()` okunur; başlatıcı ortamı verir |
| Giyotin olayları QoS 0 (K11) | Kayıp `UP`, `status` içindeki `n` atlamasıyla sayılır. Kayıp `BTN`/`DOWN` satırı geri gelmez | B5.4a testi |
| Excel'de `source_code` | Tablet ve giyotin satırları `tablet` görünür; ayrım `notes`'taki `kaynak=` ile. SİM Excel'inde `source_topic` metni `sau/iot/...` görünür (K13) | Kozmetik, belgelenir |
| Herkese açık broker | Hat bugün `broker.emqx.io` kullanıyor; oraya `IZIN|1` yazan herkes izni açabilir | Risk kabul edildi (Ertunga, 2026-12-11; oyuncak ölçekli hat). MES kural yanlışken 2 sn'de bir `IZIN|0` basar (B5.4b). Ek önlem yok; yerel broker son ürünün parçası değildir. Fiziksel koruma: iki elle basma |

---

## 10. Sözlü hakimiyet: her durak sonunda Ertunga'nın soruları

Kodu açmadan cevaplanır. Cevap verilemezse durak bitmiş sayılmaz.

| Durak | Sorular |
|---|---|
| 1 Ortam | (1) Testler neden gerçek `logs/`'a yazmıyor; bunu hangi satır sağlıyor? (2) `kilit_denetimi` 1 çıkarsa ne yaparsın? (3) PR'ın birleşmesi için GitHub'da hangi koşullar gerekiyor? |
| 2 İstasyon | (1) Bir giyotin `UP`'u Excel satırına kadar hangi dosya ve fonksiyonlardan geçer? (2) Aynı `UP` iki kez gelirse neden iki kez sayılmaz? (3) Kutu kimliği nerede doğar, konveyörün `item_id`'sine nasıl bağlanır, yanlış bağ ne zaman olur? |
| 3 ERPNext | (1) Sizin ERPNext'iniz Super MES'inkinden nasıl ayrılıyor; demo günü neden biri durdurulur? (2) Aynı Stock Entry'nin iki kez yazılmasını ne engeller? (3) ERPNext kapalıyken MES ne yapar, kuyruk neden kaybolmaz? |
| 4 İkiz ve SİM | (1) GERÇEK ile SİM'i hangi ayarlar ayırır? (2) Rozet neden tahmin edilmez? (3) `sim_oynat` neden gerçek köklere (`sau/iot/mega/...`, `sau/iot/giyotin/...`) yayın yapamaz, yalnız `sau/iot/sim/...`'e yapabilir ve bunu hangi test kanıtlar? |
| 5 Giyotin | (1) İzin hangi koşulların hepsi doğruysa açılır, kim kapatır? (2) Wi-Fi koparsa, MES kapanırsa kaç saniyede ne olur? (3) Ayar komutu neden servoyu oynatmaz ve EEPROM'a ne zaman yazılır? |
| 6 Kabul | (1) Demo günü bir şey bozulursa ne yaparsınız? (2) Yeni bir istasyon eklemek için hangi dosyada ne değişir? (3) Tam modele (Job Card) geçmek için ne eklenir, ne değişmez? |

---

## 11. İş listesi (bölüşme için)

Ertunga: "Önce yapılacakları oturtalım, iş planını ona göre bölelim." Bu tablo karar için hazırlandı; bölüşme Ertunga'nındır.

Beceri kısaltmaları: **Ekran** (HTML/JS/CSS), **Py** (Python, test), **FW** (Arduino/PlatformIO), **ERP** (Docker, ERPNext), **AL** (AnyLogic), **Belge**, **Hat** (fiziksel hat başı). "Paralel": ön koşulu sağlanınca öbür raydan bağımsız yürür mü.

### Öğrenci kartları

| No | Ad | Tür | Ön koşul | Saat | Beceri | Paralel | Not |
|---|---|---|---|---|---|---|---|
| B1.6 | Ortam provası | MASA | ilk gün | 1,5 × 2 | Py, Belge | ikisi ayrı | ortak |
| B1.7 | Konveyör tek koşu | HAT H1 | B1.6 | 1,5 × 2 | Hat, Belge | ortak | ortak |
| B1.9 | PlatformIO ayarları repoya | MASA | B1.6 | (B1.6 içinde) | FW | Zehra | |
| B5.1 | Giyotin kartında ne var | HAT H1 | - | 1 | Hat, FW | evet | |
| B2.1 | Kesim tableti | MASA | B1.6 | 4 | Ekran, Py | evet | |
| B5.4a | Giyotin olaylarını dinle | MASA | B1.6 | 4 | Py | evet | kritik yol, erken |
| B2.7 | Bantlama mantığı | MASA | B1.6, K6 (Windows) | 5 | Py | evet | |
| B2.2 | Bantlama tableti | MASA | B2.1, B2.7, B5.4a | 4 | Ekran | B2.1 ile aynı kişiye uygun | |
| B2.3 | Konveyöre devir | MASA | B5.4a, Ek B | 6 | Py | evet | zor (4) |
| B2.8 | Onay / hurda | MASA | B2.3, P-hurda (hazır) | 5 | Py | B2.3 ile aynı kişi | zor (4) |
| B2.5 | Eksik kapama düğmesi + Excel kanıtı | MASA | B2.2, B2.8 | 2 | Ekran, Belge | hayır (iki rayı birleştirir) | |
| B3.1 | ERPNext kurulumu (yazan; tek makinede biter) | MASA | B1.6 | 4 | ERP | evet | |
| B3.1-k | ERPNext kurulumu (ikinci makine kabulü, README ile) | MASA | B3.1 birleşti | 2 | ERP | evet | diğer öğrenci |
| B3.2 | ERPNext verileri + K6 | MASA | B3.1 | 5 | ERP, Py | evet | |
| B3.3 | ERPNext okuma istemcisi | MASA | B1.6 (sahte sunucu) | 6 | Py | evet | |
| B3.4 | Eşleyici | MASA | B3.2, B3.3 | 5 | Py, ERP | hayır | |
| B3.5 | Çekme + `erp` argümanı + paket emri yükleyici | MASA | B3.4 (başlatıcı satırları B5.4b, B4.4'ten sonra birleşir) | 6 | Py, başlatıcı | hayır | |
| B3.6 | Geri yazım | MASA | B3.5, B2.8 | 6 | Py, ERP | hayır | |
| B3.7 | Canlı deneme | MASA | B3.6 | 3 | Py, ERP | hayır | kesilebilir (6.) |
| B3.8 | Masa başında uçtan uca | MASA | B3.7, B2.5 (B3.7 kesildiyse B3.6, B2.5) | 3 × 2 | hepsi | ortak | ortak |
| B4.2 | İkiz sayfası | MASA | B1.6 | 5 | Ekran | evet | |
| B4.3 | Kip rozeti | MASA | B4.2; kesim kabulü için B5.4a | 3 | Ekran, Py | evet | |
| B4.4 | SİM kipi (8090) | MASA | B4.3 (başlatıcı: B5.4b'den sonra birleşir) | 4 | başlatıcı, Py | evet | iki OS'ta denenir |
| B4.5 | Geçmiş kaydı oynatma | MASA | B4.4 | 6 | Py | evet | ikinci yarısı kesilebilir |
| B5.2 | Nano izin + ayar | MASA | B5.1 | 6 | FW | evet | |
| B5.3 | ESP32 köprüsü | MASA | B5.2, B1.9 | 6 | FW | B5.2 ile aynı kişi | |
| B5.4b | Giyotin izni | MASA | B5.4a | 6 | Py | evet | en zor (5) |
| B5.4c | Elle komut → giyotin ayarı | MASA | B5.4b | 3 | Ekran, Py | B5.4b'den sonra | |
| B5.5 | Yükle + kabul testi | HAT H3 | B5.2-B5.4c | 3 (kablo koşuları dahil) | Hat, FW | hayır | + Ertunga |
| B5.6 | Hat provası | HAT H3 | B5.5, B2.2, B2.8, B2.5 | 1,5 × 2 | Hat | ortak | ortak |
| B6.1 | Başlatıcı kipleri + demo bilgisayarı provası | MASA | B3.5, B4.4, B5.4b | 3,5 | başlatıcı, ERP | hayır | |
| B6.2 | Konveyör regresyonu (H2 + H4) | HAT | H2: o güne kadar birleşenler; H4: B3.8 ve B5.6 (ya da bölüm 8/7 kararı) | 2 × 2 | Hat, Belge | ortak | ortak |
| B6.3 | Uçtan uca demo | HAT H4 | B6.1, B6.2 (H4), B4.5; bölüm 8/7 kararıyla B6.2 ön koşul değil, masa parçasından sonra koşulur | 2 × 2 | hepsi | ortak | ortak |
| B6.4 | Belgeler | MASA | B6.3 | 5 + 1 | Belge | evet | |
| B2.6 | 5. istasyon provası | MASA | B2.2 | 1 | Py | evet | kesilebilir |
| B2.4 | Kutu izleme ucu | MASA | B2.8 | 4 | Py, Belge | evet | kesilebilir |
| B4.1 | AnyLogic dosyalarını taşı | MASA | B4.5 | 1,5 | AL | evet | kesilebilir |
| B4.6 | AnyLogic → hat dili | MASA | B4.1 | 8 | Py, AL | evet | kesilebilir, zor (5) |
| B4.7 | AnyLogic SİM koşusu | MASA | B4.6 | 3 | AL | evet | kesilebilir; Ertunga'nın bilgisayarı |

### Toplam saat (tahmin)

| | Saat |
|---|---|
| Ortak kartlar (ikisi birlikte; kişi başı 11,5): B1.6, B1.7, B3.8, B5.6, B6.2, B6.3 | 23 |
| Tek kişilik temel kartlar (B3.1-k, B3.7 ve B4.5'in tamamı dahil; B5.5 3 sa) | 119,5 |
| **Tam temel senaryo** | **≈ 142,5 sa** (kişi başı ≈ 71; B1 69, B2 73,5) |
| Bölüm 8'in 4. ve 6. maddeleri uygulanırsa (B4.5 ikinci yarısı −2, B3.7 −3) | **≈ 137,5 sa** (B1 67, B2 70,5) |
| Kesilebilir kartlar: B2.6, B2.4, B4.1, B4.6, B4.7 | 17,5 |
| **Hepsi** | **≈ 160 sa** |

İki haftalık kapasite K5'le ölçülür. İlk 48 saat gerçek kapasite ölçümüdür: her kartın gerçek süresi, PR bekleme süresi ve kurulum sorunları `docs/atolye-v2/ortam-<ad>.md`'ye yazılır; H2 sonunda Ertunga kalan işi bu gerçekleşmelerle yeniden hesaplar. Tam temel senaryo bile yüklüdür; kesme sırası bölüm 8'de. 7. madde (son çare) süre düşürmez, B5.5'in hat riskini taşır.

### Atölye işleri (öğrenci kartı değil; Ertunga ve Claude)

| İş | Ne zaman | Durum |
|---|---|---|
| B1.8 eki: sahte giyotin ayar komutları (`3ee6aac`) | B5.2'den önce | tamam |
| **P-hurda prizi**: `OeeRuntimeStateManager.hurda_tampondan_dus(color, *, anahtar, adet=1)` → `{renk, onceki, sonraki, dusen, yinelenen}`; anahtar tekrarında düşmez; kilitli test `tests/test_hurda_prizi.py` (Ertunga onayı 2026-12-11). Paketleme tampona bakmaz: hurda ayrımı fizikseldir | B2.8'den önce | tamam |
| Demo başlatıcısında FERP örnek yolu `logs/demo/ferp_exports/examples/ferp_xls_seeded` | B4.4'ten önce | tamam |
| `izle`de Arıza Bildir istisnası `docs/BILINEN-SORUNLAR.md` S22 | - | tamam (kod değişmez) |
| Ortak yönlendirici iskeleti: `routes.py` (`RAYLAR`), `ortam.py` (`RayOrtami`), boş `routes_giyotin.py`, `routes_ikiz.py`, `routes_kutu.py`, `routes_erpnext.py`, kilitli `tests/test_stations_raylar.py` (Ek B "Ortak dosyalar") | B5.4a ve B2.7'den önce | tamam |
| `AGENTS.md` çalışma alanına kartların dokunduğu yeni yollar ve başlatıcı birleşme kuralı (Ek B "Ortak dosyalar") | ilk gün | tamam (kök `README.md` izni B6.4 için eklenecek) |
| Compose girdisi (`pwd.yml`): ayrı teslim gerekmez; B3.1 frappe_docker `d2593e8` sürümünden indirir | - | tamam |
| ESP32 PlatformIO girdisi: Atölye vermez; Zehra B1.9'da kendi `platformio.ini` dosyalarını `donanim/` altına ekler | B5.3'ten önce | Zehra (B1.9) |
| B3.1 birleşince `erpnext/pwd.yml`'i kilit listesine ekle | B3.1 sonrası | yapılacak |
| B5.3 için ESP32 FreeRTOS seri görev iskeleti örneği (kuyruklar, `HB`, bekçi): `donanim/ornekler/esp32-seri-gorev-iskeleti/` | B5.3'ten önce | tamam (derlenmedi, Codex 3 turda inceledi) |
| Super MES ERPNext'ini durdur / başlat (yalnız Ertunga) | B6.1 provası, B6.3 | demo günü |
| `docs/KURULUM.md` kip tablosu güncellemesi | B6.1 sonrası | yapılacak |
| İsteğe bağlı: `fake_giyotin` zamanlama iyileştirmeleri (periyodik `STATE`, 10 sn bekçi zamanlayıcısı, açılışta `BOOT|`/`AYAR|`) | B5.4b'den önce olursa iyi | karar Ertunga'nın |

### Karar (2026-12-11)

Ertunga Öneri B'yi (dikey dilim) seçti. Kişi ataması: **Zehra = B1 (giyotin rayı)**, **Zeynep = B2 (kutu + ERPNext rayı)**. Gerekçe: giyotin ve Arduino/ESP32 Zehra'nın ilk alanıydı; bantlama tableti ve kiosk Zeynep'in panel/kiosk alanına uyuyor. Atamayı Claude önerdi; Ertunga değiştirebilir.

### İki bölüşme önerisi (karar Ertunga'nın)

**Öneri A: beceriye göre.** Bir ray ekran / ikiz / SİM / belge, öbürü veri / ERPNext / giyotin. Ertunga'nın ilk alan ayrımına yakın.

| Ray | Kartlar | Saat (ortak 11,5 dahil) |
|---|---|---|
| A1 | B2.1, B2.7, B2.2, B2.5, B3.3, B3.5, B3.1-k, B4.2, B4.3, B4.4, B4.5, B5.4c, B6.1, B6.4 (5) | ≈ 70 |
| A2 | B5.1, B5.4a, B2.3, B2.8, B3.1, B3.2, B3.4, B3.6, B3.7, B5.2, B5.3, B5.4b, B5.5, B6.4 (1) | ≈ 72,5 |

- Artısı: her öğrenci tek tür beceride derinleşir. Ekran işleri birbirinin devamı.
- Eksisi: A2 kritik yolun ikisini de (giyotin H3'e, ERPNext H4'e) taşır. B3.3 ve B3.5 A1'de olduğu için ERPNext zinciri iki ray arasında gidip gelir (B3.2 → B3.3 → B3.4 → B3.5 → B3.6).

**Öneri B: dikey dilim.** Bir ray giyotin + kesim + ikiz + SİM, öbürü kutu (bantlama, konveyör) + ERPNext.

| Ray | Kartlar | Saat (ortak 11,5 dahil) |
|---|---|---|
| B1 | B1.9 (B1.6 içinde), B5.1, B2.1, B5.4a, B5.4b, B5.4c, B5.2, B5.3, B5.5, B4.2, B4.3, B4.4, B4.5, B6.1, B3.1-k, B6.4 (1) | ≈ 69 |
| B2 | B2.7, B2.2, B2.3, B2.8, B2.5, B3.1, B3.2, B3.3, B3.4, B3.5, B3.6, B3.7, B6.4 (5) | ≈ 73,5 |

- Artısı: kritik yollar ayrı raylarda (B1 giyotini H3'e, B2 ERPNext'i H4'e taşır). Her öğrenci bir parçayı baştan sona anlatabilir; sözlü hakimiyet kolaylaşır. ERPNext zinciri tek rayda.
- Eksisi: iki öğrenci de karışık beceri ister (B1: ekran + Python + firmware; B2: Python + ekran + Docker).

Ortak not: firmware (PlatformIO) ve Docker iki işletim sisteminde de çalışır. Başlatıcı değişiklikleri hangi raydaysa diğer öğrenci kendi işletim sisteminde dener (kural 10). AnyLogic kartları yalnız Ertunga'nın bilgisayarında koşar.

---

## Ek A: Sahada elle 10 dakikalık kontrol (B1.7 ve B6.2)

Kip: **`fiziksel`, Ertunga gözetiminde** (3-4. madde komut gönderir; `izle`de 409 `COMMAND_PUBLISH_DISABLED` döner). Önce kural 16 yedeği: kip gerçek `logs/`'a yazar. `izle` yalnız pasif gözlem içindir ve orada da kiosk "Arıza Bildir" hattı durdurur (S22).

Başlangıç: kol menzilinde kimse ve hiçbir şey yok (Mega açılışta kolu kendiliğinden oynatır). Acil durdurma elde. Bir madde başarısızsa birleştirme durur.

| Dk | Kontrol | Geçti sayılır |
|---|---|---|
| 0-1 | Hattı aç, Mega açılışı | Kol limite gidip durur, panelde `HOME_DONE` satırı, `STATUS=READY` |
| 1-2 | Dashboard | "Broker Online", köprü `WIFI=1|MQTT=1`, heartbeat 10 sn içinde yeşil |
| 2-3 | `status` preset | Panel 2 sn içinde `MEGA|STATUS` ile güncellenir (mod, bant, robot, kuyruk) |
| 3-4 | Kiosk "Sistemi başlat", sonra panelden `stop` | Bant döner, sonra durur. Komut → bant tepkisi 2 sn içinde |
| 4-7 | 3 kutu: kırmızı, sarı, mavi | Her biri ENQ → ölçüm → kol alır → doğru yere bırakır. Sayaç +1, renk doğru. Excel `1_Olay_Logu`'na satır düşer |
| 7-8 | Kiosk arıza başlat / temizle | Bant durur, arıza kaydı açılır / kapanır |
| 8-9 | Kopma: ESP32'yi resetle ya da Wi-Fi'yi 10 sn kapat | Panel "kopuk" gösterir, geri gelince kendiliğinden toparlar. Acil durdurma elde |
| 9-10 | Yeni istasyon yan etkisi: giyotin ve bantlama sayfası kapalıyken ve açıkken | Konveyör sayaçları, panel ve Excel satırları aynı |

Kanıt paketi: panelin ekran görüntüsü, ilk 5 `MEGA|STATUS` satırı, günlük Excel satır sayıları.

---

## Ek B: Raylar arası sözleşmeler

İki ray bazı ortak dosyalara dokunur ve birbirinin verisini okur. Buradaki adlar değişmez; değişecekse önce Atölye'ye sorulur.

### Ortak dosyalar: sahip ve birleştirme sırası

`app.py` yalnız `routes.build_station_router`'ı bağlar (tek `include_router`). Çakışmayı azaltmak için her ray kendi yönlendirici dosyasına yazar; `routes.py`'ye öğrenci dokunmaz. Atölye iskeleti kurdu: `routes.py` `RAYLAR` listesindeki her ray dosyasından `build_router(ortam)` alır ve bağlar; sunucu açılışında her rayın `baslat(ortam)`'ını, kapanışta `durdur()`'unu **bir kez** çağırır. `ortam` (`RayOrtami`): `get_manager`, `get_sink`, `now_text`, `static_dir`, `kayit`. Excel'e yalnız `ortam.kayit.kaydet` yazar; `get_sink` doğrudan Excel yazımı için **kullanılmaz** (tek izin: kilitli `kapi.kapat_kisa`'ya `sink=` olarak geçirmek). Ray dosyasında `router.on_startup` ve `router.on_shutdown` kullanılmaz (FastAPI 0.167'de birden çok kez çalışır). Hata davranışı (`routes.py`): açılışta bir rayın `baslat`'ı hata verirse o ana kadar başlamış raylar ters sırada durdurulur ve hata yukarı çıkar (MES açılmaz); kapanışta bir rayın `durdur` hatası yazdırılır, diğerlerinin kapanmasını engellemez. `routes.py`, `ortam.py` ve `tests/test_stations_raylar.py` kilitlidir.

| Dosya | Sahip | Kim, hangi kartta | Kural |
|---|---|---|---|
| `mes_web/stations/routes.py` | Atölye | - | Öğrenci değiştirmez; iskeleti Atölye bağlar |
| `mes_web/stations/routes_giyotin.py` | Zehra | B5.4a, B5.4b, B5.4c | `GET /api/v2/giyotin`, `POST /api/v2/giyotin/komut`, giyotin dinleyicisi `baslat`/`durdur` |
| `mes_web/stations/routes_ikiz.py` | Zehra | B4.2, B4.3 | `GET /ikiz`, `GET /api/v2/kip` |
| `mes_web/stations/routes_kutu.py` | Zeynep | B2.7, B2.3, B2.8, B2.4 | bantlama, kalite, kapat-eksik, izleme uçları; izleyici `baslat`/`durdur` |
| `mes_web/stations/routes_erpnext.py` | Zeynep | B3.5 | `GET /api/v2/erpnext` |
| `mes_web/static/istasyon.html`, `istasyon.js`, `istasyon.css` | Zehra | B2.1 | Zeynep `istasyon.html`'e yalnız script satırı ve bantlama kabını ekler; `istasyon.css`'e yalnız `.bantlama-` önekli kural |
| `mes_web/static/istasyon.bantlama.js` | Zeynep | B2.2, B2.5 | Zehra dokunmaz |
| `Baslaticilar/MES Web.cmd`, `Baslaticilar/MES Web.command`, `Baslaticilar/ps1/Start-MesKip.ps1` | Zehra | B5.4b, B4.4, B6.1 (Zehra); B3.5 (Zeynep) | Birleşme sırası B5.4b → B4.4 → B3.5 → B6.1. Sonra gelen PR kendi dalını `git fetch` + `git merge origin/atolye-mes-v2` ile günceller (kural 2; rebase ve zorla push yok), çakışmayı çözer, `check_launchers` ve `test_sim_ayrim`'i yeniden koşar. Her başlatıcı PR'ını diğer öğrenci kendi işletim sisteminde dener (kural 10) |
| `mes_web/stations/table.py` | ortak | B5.4c (olay 52, isteğe bağlı), B2.6 (geçici dal) | Olay 52 Zehra'nın; Zeynep yeni olay gerekirse 53'ten alır |
| `mes_web/static/app.js` | Zehra | B5.4c | Yalnız serbest komut dalı |

**Kartların `mes_web/stations/` ve `mes_web/erpnext/` dışında dokunduğu yollar.** `AGENTS.md` bunlara izin veriyor ("Kartların ayrıca izin verdiği dosyalar"; yalnız o kartta, "Dokun" satırı kadar). Durum: tamam; yalnız kök `README.md` (B6.4) izni bekliyor:
- `Baslaticilar/MES Web.cmd`, `Baslaticilar/MES Web.command`, `Baslaticilar/ps1/Start-MesKip.ps1` (B3.5, B4.4, B5.4b, B6.1)
- `mes_web/static/app.js` (B5.4c, yalnız serbest komut dalı)
- `mes_web/static/ikiz.html`, `mes_web/static/ikiz-olaylar.js`, `mes_web/static/digital-twin.js`, `mes_web/static/digital-twin.css`, `mes_web/static/digital-twin/` (B4.2, B4.3), `mes_web/digital_twin/` (B4.2, yalnız taşınır)
- `Giyotin_kontrol/izin/` (B5.2; `Giyotin_kontrol/src/main.cpp` ve `Giyotin_kontrol/platformio.ini` dışarıda kalır), `giyotin_esp/` (B5.3), `donanim/` (B1.9; yalnız `platformio.ini` ve README)
- kök `erpnext/` (B3.1, B3.2), `.gitignore` (B3.1, yalnız `!erpnext/.env.example`)
- `docs/atolye-v2/` (birçok kart); kök `README.md` ("atolye-mes-v2" bölümü, B6.4; AGENTS.md iznini Atölye ekleyecek)
- Kesilebilir: `simulation/anylogic`, `mes_web/prepare_anylogic.py`, `mes_web/anylogic_assets` (B4.1)

### Uçlar

| Uç | Yazan adım | Durum |
|---|---|---|
| `GET /istasyon/{id}`, `GET /api/v2/istasyonlar`, `POST /api/v2/istasyonlar/{id}/basla`, `POST /api/v2/istasyonlar/{id}/bitir`, `GET /api/v2/olaylar?after=` | Atölye (B1.4) | var |
| `GET /api/v2/giyotin` → `{bagli, izin, kural, neden, n, boot, ust, alt, hiz, son_yanit, son_gorulme}` | B5.4a (`izin`/`kural`/`neden` B5.4b) | yeni |
| `POST /api/v2/giyotin/komut` `{request_id, komut}` | B5.4c | yeni |
| `GET /api/v2/bantlama`, `POST /api/v2/bantlama/adim` `{request_id, adim}` | B2.7 | yeni |
| `GET /api/v2/kalite`, `POST /api/v2/is-emri/kapat-eksik` `{request_id, order_id}` | B2.8 | yeni |
| `GET /api/v2/erpnext` → `{durum: connected|degraded|offline, ...}` | B3.5 | yeni |
| `GET /ikiz`, `GET /api/v2/kip` | B4.2, B4.3 | yeni |
| `GET /api/v2/izleme/{box_id}` | B2.4 (kesilebilir) | yeni |

Her `POST` gövdesinde `request_id` zorunludur (yoksa 400 `REQUEST_ID_GEREKLI`).

### `state["stations"]` anahtarları

| Anahtar | Biçim | Yazan | Okuyan |
|---|---|---|---|
| `orders[oid][istasyon]` | `{durum, adet, basladi_at, bitti_at}` (+ bantlamada `kutular` listesi) | Atölye (`bridge`), B2.8 (`konveyor` satırı) | herkes |
| `ara_stok[renk]` | fazla bant sayısı | Atölye (`bridge.bitir`) | B2.2 |
| `events`, `receipts`, `seq` | olay günlüğü | yalnız `kayit.py` | B2.1, B4.3 |
| `kutular[box_id]` | `{order_id, adim, durum: bantlaniyor|teslim, basladi_at, teslim_at, karar: ""|onay|hurda}` | B2.7 (`karar`: B2.8) | B2.3, B2.8, B2.4 |
| `links[box_id]` | `{item_id, queued_at, measure_id}` (çevrim `item_id` + `queued_at` ile tanınır; B2.3) | B2.3 | B2.8, B2.4 |

### Ortam değişkenleri (yeni; `config.py` kilitli olduğu için kod `os.getenv` ile okur, başlatıcı verir)

| Değişken | Varsayılan | Kim verir |
|---|---|---|
| `MES_WEB_GIYOTIN_KOK` | `sau/iot/giyotin` | `sim` kipi `sau/iot/sim/giyotin` (B4.4) |
| `MES_WEB_GIYOTIN_IZIN` | `kapali` | `demo`, `sim`, `fiziksel` → `acik`; `izle` vermez (B5.4b). Giyotine gönderim yetkisidir (konveyörün `PUBLISH_ENABLED`'ından ayrı); `kapali` iken `cmd`'ye hiçbir şey gitmez. Elle komut ucunu da açar (B5.4c) |
| `MES_WEB_WORK_ORDER_SOURCE` | `file` | ikinci argüman `erp` → `erpnext` (B3.5) |

### Giyotin MQTT protokolü (Nano + ESP32; yükleri `tools/fake_giyotin.py` konuşur, zamanlamayı taklit etmez)

Komutlarda ayırıcı boşluk ya da `|`; büyük/küçük harf fark etmez; fazla alanlar yok sayılır.

| Konu | Yön | Yük |
|---|---|---|
| `<kök>/cmd` | MES → giyotin | `IZIN|1|wo=<id>` ve `IZIN|0` (her ikisi 2 sn'de bir, MES kuralına göre); ayar: `UST n`, `ALT n`, `HIZ n`, `KAYDET`, `AYAR?`, `VARSAYILAN`; `STATUS`. Başka her şey ESP32'de reddedilir |
| `<kök>/evt` | giyotin → MES | `BTN|n`, `DOWN|n` (bıçak altta), `UP|n` |
| `<kök>/status` (retained) | giyotin → MES | `STATE|izin=0|1|busy=0|1|n=<sayı>|boot=<kimlik>|ust=|alt=|hiz=`; kesim başı ve sonunda ve 5 sn'de bir |
| `<kök>/log` | giyotin → MES | `OK|...`, `ERR|KOMUT|ARALIK|IZIN_ACIK|MESGUL|HB_KAYIP`, `AYAR|ust=|alt=|hiz=|kayitli=|kaynak=`, `BOOT|izin=0|boot=` |
| `<kök>/heartbeat` (retained) | ESP32 → MES | `online`; LWT `offline` |

Sınırlar: `UST`, `ALT` 0-180 ve `|UST − ALT| ≥ 10`; `HIZ` 60-600 derece/sn. Varsayılan 150 / 0 / 250. Ayar yalnız izin 0 ve boşta kabul edilir, servoyu oynatmaz, EEPROM'a yalnız `KAYDET` ile yazılır.
İzin mandaldır. ESP32-Nano seri hattı: ESP32 her 500 ms `HB` yollar (MQTT'ye çıkmaz), Nano 4 sn hiç satır alamazsa izni düşürür ve `ERR|HB_KAYIP` basar; `fake_giyotin` bunu taklit etmez. Ağ bekçisi ESP32'de: 10 sn `IZIN|1` gelmezse, Wi-Fi/MQTT koparsa ve açılışta Nano'ya `IZIN|0`. `fake_giyotin --bekci` (varsayılan 5 sn) bunu yalnız kabaca temsil eder: süre yalnız Enter'da denetlenir, dolunca kendiliğinden `STATE` basmaz. Gerçek zamanlama B5.5'te ölçülür.
