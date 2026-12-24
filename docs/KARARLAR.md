# Karar Kaydi

Son guncelleme: 2026-12-10 (`faz0-temizlik`, B0.7).

Bu belge "sistem neden boyle?" sorusunu cevaplar. Her karar: tarih, karar, neden, kaynak.

Kaynak turleri:

- **commit**: git gecmisi (`git show <sha>`).
- **E**: Ertunga'nin dogrudan karari (Atolye proje notlari `Kurallar.md`, `son-urun-atolye-v2.md`, 2026-12-10). Bu notlar repo disindadir.
- **plan**: Atolye plan belgeleri (`ray-revizyon.md`, `plan-haberlesme-fiziksel.md`, `faz0-rapor.md`; repo disi).
- **cikarim**: Kodda/commit mesajinda yazili gerekce yok; neden bizim yorumumuzdur. Dogru kabul etmeden once Ertunga'ya sorun.

Tarih: commit tarihi kararin **koda girdigi** gundur; kararin kendisi daha once verilmis olabilir.

## Ozet tablo

| No | Tarih | Karar | Durum |
|---|---|---|---|
| K1 | 2026-03-23 | Fiziksel karar Mega'da; ESP32 yalniz kopru; MQTT koku `sau/iot/mega/konveyor` | Gecerli |
| K2 | 2026-03-27 | Kalici kayit Excel workbook | Gecerli (gecici) |
| K3 | 2026-04-02 | Node-RED birakildi; tek uygulama `mes_web` | Gecerli |
| K4 | 2026-04-02 | Acilista acik vardiya otomatik kapatilir | Gecerli |
| K5 | 2026-04-02 | `__reset_counts__` Mega'ya gitmez, yerel | Gecerli |
| K6 | 2026-04-14 | Ayni anda tek aktif is emri; gec baslatmada sebep zorunlu | Gecerli |
| K7 | 2026-04-17 | Hurda urun depoya dusmez | Gecerli |
| K8 | 2026-04-20 | Sureler ms-first; acilis OEE disi, kapanis planli, ariza plansiz | Gecerli |
| K9 | 2026-04-20 | Kamera (vision) pasif gozlemci | Gecerli; K15 ile kamera kullanilmiyor |
| K10 | 2026-05/06 | OEE sayaci paketleme kalitesinden; konveyor urunu "bilesen transferi" | K26 ile degisti |
| K11 | 2026-11-24 / 12-10 | SQL denemesi geri alindi; Excel gecici veritabani, ileride SQLite | Gecerli |
| K12 | 2026-12-10 | Tek baslatici ve kipler (`demo`, `izle`, `fiziksel`) | Gecerli |
| K13 | 2026-12-10 | MES portu her kipte 8080; ERPNext 8081 | Gecerli |
| K14 | 2026-12-10 | `picktolight` modulu kaldirildi | Gecerli |
| K15 | 2026-12-10 | Raspberry kamera kullanilmiyor; kod duruyor | Gecerli |
| K16 | 2026-12-10 | Wi-Fi parolasinin repoda kalmasi riski kabul edildi | Gecerli |
| K17 | 2026-12-10 | FERP yerine ERPNext; sade model, tam modele hazir | Plan (`atolye-mes-v2`) |
| K18 | 2026-12-10 | Ogrenci dali `atolye-mes-v2`; kilitli dosyalar | Gecerli |
| K19 | 2026-12-10 | Yeni olay numaralari 40'tan | Plan |
| K20 | 2026-12-10 | GERCEK ve SIM ayri surec | Plan |
| K21 | 2026-12-10 | Konveyor sozlesmesi D1-D11 dokunulmaz | Gecerli |
| K22 | 2026-12-10 | Fiziksel sistem ve gomulu kod en az degisir; giyotinde iki elle basma | Gecerli |
| K23 | 2026-12-10 | Windows ve macOS ikisi de desteklenir | Gecerli |
| K24 | 2026-12-10 | AGENTS.md projeye ozel; yapay zeka cercevesi | Gecerli |
| K25 | 2026-12-10 | Yeni kod Excel'e tek "kayit kapisi" uzerinden yazar | Plan |
| K26 | 2026-12-24 | FERP ve paket emri kaldirildi; OEE sayaci konveyorde tamamlanan urunden | Gecerli (`atolye-mes-v2`) |

## Ayrinti

### K1. Fiziksel karar Mega'da, ESP32 kopru, MQTT koku sabit
- Tarih: 2026-03-23 (ilk commit `928a3ca`).
- Karar: Kutuyu algilama, renk karari, kuyruk ve robot kol tetigi Mega'da. ESP32 satirlari MQTT'ye tasir, komutu Mega'ya iletir; karar vermez. Kok `sau/iot/mega/konveyor/`.
- Neden: cikarim: zamanlama kritik hareket mikrodenetleyicide kalmali; ag kopsa da hat calisir.
- Kanit: `CPP/esp32.cpp:19-25`, `:139-142`; [architecture.md](architecture.md).

### K2. Kalici kayit Excel
- Tarih: 2026-03-27 (`e0e6b07` "Add MES Excel database template and generator").
- Karar: Gunluk tarihli workbook, sablondan kopyalanir. CSV degil.
- Neden: `docs/FERP_INTEGRATION.md` "Neden Workbook Merkezli" bolumu: saha Excel bekliyor, operator ve muhendis dogrudan acip bakabiliyor, olay/olcum/urun bir dosyada.
- Bugun: K11 ile "gecici veritabani" olarak yeniden tanimlandi.

### K3. Node-RED birakildi, tek uygulama `mes_web`
- Tarih: 2026-04-02 (`7a9873f` "Add MES web live dashboard and OEE runtime", `4a24557` "Refresh docs and remove Node-red from repo").
- Karar: Panel, OEE ve kayit FastAPI + WebSocket uygulamasinda. Node-RED repodan cikarildi.
- Neden: commit mesajinda yok. Cikarim: tek kod tabani, test edilebilir Python.

### K4. Acilista acik vardiya otomatik kapatilir
- Tarih: 2026-04-02 (`7a9873f`).
- Karar: Sunucu yeniden baslayinca onceki acik vardiya kapatilir; operator yeniden baslatir.
- Kanit: `mes_web/runtime.py:102`; `mes_web/oee_state.py:3609-3621`; test `test_startup_deactivation_closes_open_shift`.
- Neden: cikarim: kapali kalan sure OEE'yi bozmasin. `docs/SYSTEM_FLOW.md` bunu "gercek uretimde dogrulanmali" diye not ediyor.

### K5. `__reset_counts__` yerel
- Tarih: 2026-04-02 (`7a9873f`, `is_local_only_command` ilk kez).
- Karar: Sayac sifirlama Mega'ya gitmez, mes_web icinde yapilir.
- Kanit: `mes_web/command_policy.py:4-5`; `mes_web/app.py:1922-1933`.

### K6. Tek aktif is emri, gec baslatmada sebep
- Tarih: 2026-04-14 (`a5dcf2d`).
- Karar: Aktif ya da onay bekleyen emir varken yeni emir baslatilamaz. Onceki emir bittikten sonra tolerans (varsayilan 15 dk) asilirsa baslatma sebebi zorunlu.
- Kanit: `mes_web/oee_state.py:4506-4507`, `:4522-4530`, `:62`.
- Neden: commit mesajinda yok. Cikarim: is emri bazli sure ve OEE tek emre baglanabilsin.
- Etkisi: [BILINEN-SORUNLAR.md](BILINEN-SORUNLAR.md) S7.

### K7. Hurda depoya dusmez
- Tarih: 2026-04-17 (`2ece5cc`, `inventory_backfill_disabled` ilk kez); belgeye 2026-04-20 (`59548dc`).
- Karar: `SCRAP` urun depoya alinmaz; depodaki urun sonradan hurda olursa listeden cikar.
- Kanit: `mes_web/oee_state.py:2627-2635`, `:1477-1480`.

### K8. ms-first sureler ve sure siniflamasi
- Tarih: 2026-04-20 (`59548dc`).
- Karar: Sureler ms tutulur. Acilis kontrol listesi OEE disi; kapanis listesi planli durus; kiosk arizasi plansiz durus.
- Kanit: [OEE.md](OEE.md) bolum 3.
- Neden: commit mesajinda yok. Gecmis commit mesajlari (`988bf8d`, `a5dcf2d`, 2026-04-14: "kullanilabilirlik %300, performans %200") hatali oranlar gosteriyor; cikarim: birim karisikligi (sn/dk) bu duzeltmeyi tetikledi.

### K9. Kamera pasif gozlemci
- Tarih: 2026-04-20 (`59548dc`, belgelerde "Vision pasif").
- Karar: Siralama karari Mega'da kalir; kamera capraz kontrol icindir.
- Kod gercegi: kamera olayi yuksek guvenle gelirse urunun son rengini degistirebilir ve `epick` komutu yayinlayabilir (`mes_web/oee_state.py:5640-5662`). Yani tamamen pasif degil. Bugun kamera kullanilmadigi icin etkisi yok (K15).

### K10. OEE sayaci paketlemeden
- Tarih: 2026-05-16 ile 2026-06-01 arasi. `562e13b` (2026-05-16) kodunda yok; SQL oncesi kaynagin `6a9d67d` (2026-06-01) kodunda var; `main`'e `19d1e2b` (2026-11-24) ile girdi.
- Karar: Konveyorde biten urun "istasyon 1 bilesen transferi"dir, OEE'ye sayilmaz. OEE toplam/iyi/hurda sayilari paketleme cevriminin kalite kararindan gelir.
- Kanit: [OEE.md](OEE.md) bolum 2.
- Neden: belgelenmemis. Cikarim: OEE son urun (koli) uzerinden olculsun, konveyor kutusu ara urun sayilsin.

### K11. SQL geri alindi; Excel gecici veritabani
- Tarih: SQL calismasi Haziran 2026 (etiket `v0.1.0-sql-mvp-rc1` -> `4faf4d4`, 2026-06-16; `main` disinda). 2026-11-24: `main` SQL oncesi koda kuruldu (`19d1e2b`, etiket `v0-sql-oncesi`). 2026-12-10: SQL belgeleri `docs/referans/`'a tasindi (`4aebac0`).
- Karar (E, 2026-12-10): Excel MES'in gecici veritabanidir; mantik olay artirimlidir. Ileride SQLite'a gecilebilir.
- Neden: `19d1e2b` mesaji: "6f63a50 (2026-06-01, SQL oncesi) kaynagi, Ekim 2026'da calistirilan MES_pre_sql baslaticilariyla birlikte" alindi; sahada calisan surum SQL oncesiydi. SQL'in neden birakildigi commit'te yazmiyor.
- Planlanan: yeni kod Excel'e dogrudan degil, tek kayit katmani uzerinden yazacak; SQLite o katmanin arkasina girecek (K25).

### K12. Tek baslatici ve kipler
- Tarih: 2026-12-10 (`fad5c00`).
- Karar (E): MES her zaman tek dosyadan acilir: `Baslaticilar/MES Web.cmd` (macOS: `MES Web.command`). Ajanlar test ederken de. Pencere kapaninca sunucu kapanir. Kipler: bos (gunluk), `demo`, `izle`, `fiziksel`.
- Neden: eskiden kokte uc ayri `.cmd` ve `tools/Start-PreSql.ps1` vardi; ogrenciler ve ajanlar yanlis olani aciyordu (plan: `plan-temizlik.md` B2).
- Kanit: `Baslaticilar/MES Web.cmd:15-19`; `Baslaticilar/ps1/Start-MesKip.ps1`.

### K13. Port 8080, ERPNext 8081
- Tarih: 2026-12-10 (`fad5c00`).
- Karar: MES her kipte 8080. Eski kip baslaticisi 8081 kullaniyordu; 8081 Atolye'nin ERPNext kurulumuna birakildi.
- Neden: ERPNext varsayilan olarak da 8080 istiyor; ikisi ayni makinede acilmali (plan: `plan-erpnext.md`, `yol-B-main.md` Y4).
- Kanit: `Baslaticilar/ps1/Start-MesKip.ps1:16`; `mes_web/config.py:47`.

### K14. picktolight kaldirildi
- Tarih: 2026-12-10 (`c2f7059`).
- Karar: Ayri Tkinter pick-to-light modulu repodan silindi. `mes_web` onu hic kullanmiyordu.
- Kaynak: commit. Gecmiste duruyor (`git show c2f7059^:picktolight/README.md`).

### K15. Raspberry kamera kullanilmiyor, kod duruyor
- Tarih: 2026-12-10.
- Karar (E): Kamera kullanilmaz. `raspberry/` ve `.../vision/*` konulari oldugu gibi durur, kimse dokunmaz.
- Kanit: [../AGENTS.md](../AGENTS.md); `raspberry/` degismedi.

### K16. Wi-Fi parolasi riski kabul edildi
- Tarih: 2026-12-10.
- Karar (E): Wi-Fi parolasi `CPP/esp32.cpp` icinde ve git gecmisinde acik duruyor; repo herkese acik. Parola degistirilmez, repodan cikarilmaz.
- Neden: Ertunga riski kabul etti. Plan belgesinin onerisi (parolayi degistir, yer tutucu koy) bu kararla dustu.
- Not: Belgelere parola yazilmaz ([../AGENTS.md](../AGENTS.md) Guvenlik).

### K17. FERP yerine ERPNext
- Tarih: 2026-12-10.
- Karar (E): Hedef ERP ERPNext (Docker). Is emri ERPNext'ten otomatik MES'e duser; bitince sonuc ERPNext'e gider. Sade model: BOM operasyonsuz, tek stok girisi (Manufacture), ERPNext'e yalniz iyi adet. Mimari tam modele (4 operasyon, Job Card) gecise hazir kurulur.
- Yer: `atolye-mes-v2` dali. `main`'deki FERP XLS aktarimi bugun hala calisir (`mes_web/app.py:953-974`).

### K18. Ogrenci dali ve kilitli dosyalar
- Tarih: 2026-12-10.
- Karar (E): Ogrencilerin dali `atolye-mes-v2`. `main` ve `atolye-mes-v2` ogrencilere acik. Cekirdek dosyalar kilitli: ogrenci isi dokunmaz, yalniz Atolye degistirir.
- Kilitli liste ve kontrol komutu: [../AGENTS.md](../AGENTS.md).
- Neden (plan): `oee_state.py` ve `app.py` buyuk ve her sey onlara bagli; ogrenci adimi monolite dokunmasin, yeni istasyonlar `mes_web/stations/` altinda yeni dosyalarda yazilsin.

### K19. Yeni olay numaralari 40'tan
- Tarih: 2026-12-10.
- Karar (E onayli oneri): `main`'in 2-34 olay numaralari kaymaz. Giyotin, bantlama, konveyor onay/hurda olaylari 40'tan baslar.
- Kaynak: `son-urun-atolye-v2.md` bolum 3; numara tablosu `ray-revizyon.md`. Kodda henuz yok. Bkz. [data-model.md](data-model.md) 3.1.

### K20. GERCEK ve SIM ayri surec
- Tarih: 2026-12-10.
- Karar (E): Simulasyon (once gecmis Excel kaydini oynatma, sonra AnyLogic) ayri surec, ayri port (8090), ayri MQTT koku (`sau/iot/sim/...`, broker `broker.emqx.io`), ayri Excel ve durum dosyasi. SIM ERPNext'e yazmaz.
- Kaynak: `son-urun-atolye-v2.md` bolum 4; [../AGENTS.md](../AGENTS.md). Kodda henuz yok.

### K21. Konveyor sozlesmesi dokunulmaz
- Tarih: 2026-12-10 (AGENTS.md'ye `3d610f1` ile girdi).
- Karar: D1-D11 (MQTT konulari, seri hat, komut ve cumle sozdizimi, REST/WS yollari, istasyon kimlikleri, durum ve Excel semasi, istemci kimlikleri) degismez. Yeni alan eklenebilir, mevcut alan silinmez.
- Neden (plan): firmware'e gomulu; eski Excel'ler ve raporlar bu semayla yazildi; yeni istasyonlar eklenirken calisan hat bozulmasin.
- Ozet: [mqtt-topics.md](mqtt-topics.md) bolum 6.

### K22. Fiziksel sistem en az degisir
- Tarih: 2026-12-10.
- Karar (E): Fiziksel sistem ve gomulu kod en az duzeyde degisir. Giyotinde iki elle basma kalir.

### K23. Iki isletim sistemi
- Tarih: 2026-12-10 (`fad5c00`).
- Karar (E): Zeynep Windows, Zehra macOS kullanir. Baslaticilar, kurulum ve komutlar ikisinde de calismali.
- Kanit: `Baslaticilar/MES Web.command`; [KURULUM.md](KURULUM.md). macOS baslaticisi Mac'te henuz denenmedi (plan: `faz0-rapor.md` 6).

### K24. Projeye ozel AGENTS.md
- Tarih: 2026-12-10 (`3d610f1`).
- Karar: Eski genel (kisisel) ajan kurallari dosyasi yerine projeye ozel `AGENTS.md`; `CLAUDE.md` onu iceri alir. Ogrenci adimlarinda yapay zekaya once "yapay zeka cercevesi" metni verilir.

### K25. Kayit kapisi
- Tarih: 2026-12-10.
- Karar (E: "kayit gecis icin uygun mimari"; uygulama onerisi plan): Yeni kod Excel'e dogrudan yazmaz; tek bir kaydet katmani (`mes_web/stations/kayit.py`) uzerinden yazar. Katman otomatik calisir. SQLite'a gecis bu katmanin arkasinda kalir.
- Kaynak: `son-urun-atolye-v2.md` bolum 5; `ray-revizyon.md` kural 11. Kodda henuz yok.

### K26. FERP ve paket emri kaldirildi; OEE konveyorden sayar
- Tarih: 2026-12-24. Yalniz `atolye-mes-v2` hatti; `main` degismedi.
- Karar (E): FERP etiketleri, JSON/XLS ciktisi ve ornekleri tamamen silindi; ERP yalniz ERPNext'tir. Ayri paket emri ve kiosktaki station2 cevrimi kalkti. OEE adetleri konveyorde vardiya icinde tamamlanan urunlerden gelir (K10'un yerine).
- Neden: ayni numarayla yeniden yuklenen paket emri eski cevrimleri sayiyordu ve paketleme acilmiyordu (24 Aralik hat denemesi).
- Sema: `state["station2"]`, Excel sutunlari ve olay numaralari 30-34 eski dosyalar icin durur, davranis uretmez.
- Dosyadan is emri: `mes_web/ornek_emirler.json` (`MES_WEB_ORNEK_EMIRLER`).
- Kaynak: [atolye-v2/goal.md](atolye-v2/goal.md), [OEE.md](OEE.md) bolum 2.

### K27. Istasyon basina emir, Job Card bildirimi
- Tarih: 2026-12-24. Yalniz `atolye-mes-v2` hatti.
- Karar (E): Dort istasyon ayri kiosktur ve ayni anda farkli emirlerde calisabilir. Her istasyon ERPNext'teki kendi Job Card'ini tamamlar, paketleme bitince mamul girisi yapilir. Hurda emri buyutmez: ERPNext'te proses kaybi olur. Ekranlar ortak aga PIN'siz acilir.
- Kilit: ogrenci kilit listesi kalkti; yalniz firmware ve konveyor sozlesmesi kilitli.
- Kaynak: [atolye-v2/goal.md](atolye-v2/goal.md).

### K28. Acik karar: OEE performans ve kullanilabilirlik ERPNext verisinden
- Tarih: 2026-12-24 (E: vardiya bazli hedef adet kalkacak; hesap ERPNext ile iletisimden gelecek). Yontem henuz secilmedi, kod degismedi.
- Bugunku durum: performans = uretilen / beklenen; beklenen, panelden girilen vardiya hedefinin (14) gecen sureye dusen payidir. 24 Aralik hat denemesinde yaklasik 39 dakikada beklenen 6, uretilen 9 oldu; oran %100'e kirpildigi icin performans hic dusmedi.
- Oneri: performans = (islenen kutu x ERPNext operasyon standart suresi) / fiili calisma suresi. Standart sure is emrinin `operations.time_in_mins` alanindan gelir; elle hedef girilmez.
- Oneri: kullanilabilirlik = (planli sure - plansiz durus) / planli sure. Planli sure ERPNext is istasyonu calisma saatlerinden ya da emrin planli baslangic ve bitisinden gelir.
- Karar bekleyen: emirler arasi bekleme durus mu sayilir; standart sureler hatta olculecek mi; OEE yalniz konveyor icin mi, istasyon basina mi.
