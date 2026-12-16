# FreeRTOS seri gorev iskeleti (ORNEK)

Zehra icin referans: giyotin ESP32 koprusu (B5.3) bu kalibi izleyecek.
Bu dosya bir ORNEKTIR; MQTT konulari, beyaz liste ve satir yonlendirme
yer tutucudur.

## Neyi gosterir
- `xTaskCreatePinnedToCore` ile ayri seri gorev: Serial2 okuma/yazma,
  500 ms `HB`, 10 sn izin bekcisi. Wi-Fi/MQTT ve yayin `loop()`'ta.
- Iki kuyruk: `cmdKuyrugu` (MQTT -> seri gorev), `yayinKuyrugu`
  (Nano -> loop). Seri gorev kuyruga bekleme 0 ile erisir; yayin
  kuyrugu doluysa satir atilir, `dusenSatir` artar.
- "Bloklamasiz" yalniz bu kuyruk erisimi (bekleme 0) icin dogrudur.
  `mqtt.connect()` `loop()`'ta bekleyebilir. Ogretilen sey seri gorevin
  ayri olmasidir: HB ve bekci ag beklemesinden etkilenmez.
- `setSocketTimeout(3)` TCP baglantisi icin 3 sn ust sinir garantisi
  vermez; seri gorevin ayri olmasinin nedeni budur.
- Zorunlu kapama (acilis, 10 sn bekci `>=`, Wi-Fi/MQTT kopmasi, MES
  `IZIN|0`): her zaman `IZIN|0` + `xQueueReset(cmdKuyrugu)`.
- MES `IZIN|0` komutu kuyruga girmez, `kapamaIstegi` olur (kuyruk
  dolu olsa da kaybolmaz). `IZIN|1` kuyruga gider; kuyruk doluysa
  `dusenCmd` artar.
- Baglanti nesli: `baglantiNesli` her baglanti kurulusunda ve
  kopusunda artar; her komut nesil etiketi tasir. Seri gorev nesil
  degisimini gorunce hemen zorunlu kapama yapar; eski nesil komutlari
  Nano'ya gitmez. Kopus+yeniden baglanma iki okuma arasina sigsa da
  fark yakalanir. Yeniden baglanma nesil degistirdigi icin kapama
  tetikler; bu aninda gelen gecerli `IZIN|1` atilabilir, MES'in 2 sn
  tazelemesi izni geri acar.
- UART'a onceden teslim edilmis baytlar bu garantinin disindadir.
- Retained `IZIN|1` yeniden abonelikte gelirse YENI nesil etiketi alir ve
  gecer; nesil bunu elemez. PubSubClient geri cagrisi retained bayragini
  gostermez, bu yuzden gercek koprude retained `cmd` mesaji engellenemez.
  Risk sinirli (izin en fazla 10 sn bekci suresi acik kalir; MES kural
  yanlisken 2 sn'de bir `IZIN|0` yollar) ama bilinen sinirdir. MES
  retained kullanmaz.
- Kapama onceligi: `cmdIsle` her komutu UART'a yazmadan hemen once
  `kapamaIstegi` ve nesil durumuna tekrar bakar; bekleyen kapama varsa
  komut atilir. Yeni neslin `IZIN|1`'i, o nesil icin kapama bitmeden
  UART'a yazilmaz (sira kodda yorumlu).
- Satir enjeksiyonu: `komutIzinliMi` tam satir dogrular (`IZIN|0`,
  `IZIN|1`, `IZIN|1|wo=<1-40 karakter [A-Za-z0-9_-]>`). Yuk `SATIR_MAX`'a
  sigmazsa mesaj tamamen reddedilir (kirpma yok). `IZIN|1|wo=x\nSTATUS`
  Nano'ya iki komut olarak gidemez.
- Bir turda en cok 4 komut ve 64 bayt UART okunur: bekci/HB gecikmez.
  Zaman damgasi UART yazimindan hemen once alinir.
- Paylasilan durum `std::atomic` ile; kilit tutarken ag cagrisi yok.
  Atomik sayac/`exchange` linki Zehra'nin ilk derlemesinde dogrulanir.
- Acilis: `Serial2.begin(9600, SERIAL_8N1, 16, 17)`, hemen `IZIN|0`,
  sonra gorev (HB), sonra Wi-Fi. Baglanma `loop()`'ta durum makinesi
  (`while` + `delay` yok).
- Kuyruk veya gorev kurulamazsa (`izinKapaliHata`): `loop()` her 500 ms
  Nano'ya `IZIN|0` yollar, MQTT baglanma/abone baslatilmaz; kabul
  derlemesinde `HATA init` basilir.
- Gorev yigini 4096 BAYT. Kabul surumunde `Serial.printf` ile yetmeyebilir;
  kodda 6144 secilmistir, sorun olursa artir.

## ZEHRA ICIN TUZAK (tekrar filtresi ve bekci)
- Gercek kopruye "yalniz farkliysa gecir" tekrar filtresi eklersen, MES'in
  2 sn'lik `IZIN|1` tazelemesi Nano'ya gitmez. Nano zaten aciksa bekci
  yenilenmez ve izin 10 sn'de kesilir. Bu yuzden bekci icin "son MES
  IZIN|1 alma zamani" ile "UART'a son gonderim zamani" AYRI tutulmali;
  bekci MES alma zamanina bakar.
- Zorunlu kapamada son `STATE` onbellegi gecersiz kilinmali ve ilk MES
  izni filtresiz gecirilmeli.
- Eski retained `IZIN|1` yeniden abonelikte gelebilir (bkz. nesil notu).

## Sifre
`secrets.h` repoya girmez. Bu klasorde `secrets.example.h` hazir;
`secrets.h` adiyla kopyala ve degerleri yaz (derleme icin sart).
`secrets.h` `iskelet.cpp` ile ayni klasorde durur.

## Derleme
- Uretim: `pio run -e mhetesp32devkit` (`default_envs` de bu)
- Kabul testi: `pio run -e kabul` (`-DKABUL_TESTI`)
- Yukleme komutu bu iskeletle calistirilmadi.
- Durum: **derlenmedi** (bu bilgisayarda `pio` yok; hicbir sey kurulmadi).
  Yalniz statik inceleme; Zehra B5.3'te kendi PlatformIO'sunda derleyecek.

## Kabul testleri (yalniz `kabul` derlemesi, USB seri 115200)
Monitorde bu iki komut yazilir. Uretim derlemesinde yoktur.

On kosul yerine: `TEST KUYRUK` icin MQTT bagli ve izin kapaliyken baslat.
Bekci/nesil kapamasi test ogesini onceden silerse sonuc gecersizdir; testi
tekrar et.

1. `TEST KUYRUK`
   Seri gorev durdugunu onaylar (200 ms, olmazsa `TEST HATA onay`), test
   `IZIN|1|wo=test` yazar (olmazsa `TEST HATA kuyruk`), kapamayi ayri
   test istegiyle tetikler (olmazsa `TEST HATA kapama`).
   Beklenen: `kuyrukta=1`, `KAPAMA neden=TEST ...`, `atilan=1`.
2. `TEST DOLU` (10 sn surer)
   Beklenen: basta `dolu=1 gecen_ms=0`; sure boyunca `HB_GONDERILDI t=...`
   (UART yazimindan sonra alinan zaman) her ~500 ms akar; sonda
   `dusen=<sayi> gecen_ms=<~10000>`. `mqtt.connect()` `loop()`'ta bloklayabildigi icin pencere uzayabilir;
   `gecen_ms` ile oku. Bitis kontrolu `loop()` basinda,
   ag islemlerinden once calisir.
   `dusen > 0` beklentisi yalniz Nano bagliyken ve satir yollarken gecerli.
   Nano satir yollamiyorsa `dusen=0` normaldir; kabul icin Nano bagli olmali.
3. Ek gozlem: Nano satirlari `NANO> ...` ile yansir.
