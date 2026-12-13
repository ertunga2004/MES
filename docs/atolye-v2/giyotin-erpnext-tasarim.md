# Giyotin izni, giyotin kalibrasyonu ve ERPNext paylaşımı: tasarım önerisi (2026-12-11)

Kapsam: Ertunga'nın 2026-12-11 kararları G1 (izin mandalı), G2 (MES'ten açı/hız ayarı + EEPROM) ve G3 (ERPNext paylaşımı). Salt okunur araştırma. Hiçbir repo dosyası değişmedi, donanıma yazılmadı, firmware derlenmedi, container başlatılmadı.

Kısaltmalar: **V2** = `C:\dev\atolye-mes-v2` (`atolye-mes-v2`, `v2-taban`), **M** = `C:\dev\mes` (`main`), **AZ** = `C:\dev\atolye-mes` `a3843f7`, **A0F** = `git -C C:\dev\mes show a0f7065:Giyotin_kontrol/src/main.cpp`, **NX** = `C:\dev\nexterp`, **SM** = `C:\dev\super_mes`, **RP** = `ray-plani-atolye-mes-v2.md`.

## 0. Özet kararlar

| Konu | Öneri |
|---|---|
| Nano tabanı | **M'deki 94 satırlık kod** (`Giyotin_kontrol/src/main.cpp`), kilitli dosya değişmeden yeni `Giyotin_kontrol/izin/main.cpp` olarak kopyalanır. ~+100 satır: `IZIN`, `UST/ALT/HIZ/KAYDET/AYAR?/VARSAYILAN`, EEPROM, `BTN/DOWN/UP/STATE` satırları, iki el. Protokol 4 sökümü bırakılır. |
| İzin bekçisi | Nano'da ağ bekçisi **yok**; izin `IZIN 0` gelene ya da seri `HB` 4 sn susana kadar açık; güncelleme 2026-12-13: Nano'ya yalnız seri yaşam sinyali (`HB`, 500 ms / 4 sn) denetimi eklendi, ayrıntı ray planı B5.2/B5.3. Ağ bekçisi ESP32'ye taşınır: 10 sn `IZIN|1` tazelenmezse ve Wi-Fi/MQTT koparsa ESP32 Nano'ya `IZIN|0` yollar. MES'in 2 sn tazelemesi (B5.4b) aynen kalır. |
| ESP32 tabanı | `CPP/esp32.cpp` (sahada çalışan düz metin köprü, 365 satır) kopyalanıp konular `sau/iot/giyotin/` yapılır. JSON/oturum tabanlı `giyotin_esp` (504 satır) küçültülmez. |
| Elle komut kutusu | Kilitli dosyaya dokunmadan: `app.js`'te `giyotin ` öneki yakalanır (~12 satır), yeni `POST /api/v2/giyotin/komut` ucu `stations/giyotin.py`'de kendi MQTT istemcisiyle `sau/iot/giyotin/cmd`'ye yazar (~30 satır). Tuş eklemek daha kolay değil. |
| ERPNext | **Ayrı Docker projesi**: `name: atolye-erpnext`, `127.0.0.1:8081`, aynı imaj etiketi `frappe/erpnext:v16.62.0`, seed betikleri repoda. Aynı ERPNext'te yeni şirket **önerilmez** (Super MES tüm Work Order'ları çeker). LAN/Tailscale ile Ertunga'nın ERPNext'ine erişim önerilmez. |

---

## 1. Renk sensörü kalibrasyonu ve "elle komut" kutusu

### 1.1 Mega kalibrasyonu bugün nasıl çalışıyor

- Sözdizimi (Mega küçük harfe çevirir, `V2 CPP/mega.cpp:2153-2160`): `cal x` (boş zemin) → `cal r|k` → `cal y|s` → `cal b|m`; `cal reset`, `cal show` (`mega.cpp:2281-2287`, dağıtım `:2567-2579`).
- Sıra denetimi: önce `cal x`; yanlış adımda `Beklenen sira:` yazar (`mega.cpp:1350-1376`).
- Her adım 10 örnek medyan alır ve **hemen** EEPROM'a yazar (`mega.cpp:1378-1412`, `saveCalibrationEEPROM` `:844-848`).
- EEPROM düzeni: adres 0, `CalibData {uint32 magic=0xC0A1B123, uint8 version=1, uint8 flags, 12×uint16 değer, uint16 checksum}` (`mega.cpp:777-799`). Okumada sihirli sayı + sürüm + bayt toplamı denetlenir, tutmazsa gömülü varsayılanlar yüklenir ve yazılır (`mega.cpp:821-842`, `setup` `:2293-2303`).
- Yanıt MQTT `logs` konusundan MES günlük paneline düşer: `MEGA|TCS3200|CAL_RESULT|TARGET=...|R=|G=|B=` (`mega.cpp:1389-1397`).

### 1.2 Kutunun yolu (uçtan uca)

| Halka | Kanıt |
|---|---|
| UI: Komut Paneli → "Serbest Komut" (`manual-command-input`, "Gonder") | `V2 mes_web/static/index.html:69-82` |
| JS: submit → `sendCommand("manual", value)` → `POST /api/modules/{id}/commands {kind, value}` | `static/app.js:1972-1978`, `:1658-1673` |
| JS: kutu `publish_enabled && manual_command_enabled` değilse **disabled** | `app.js:969-985` |
| Python: `publish_command` → izin denetimi → `runtime_service.mqtt_client.publish_command(value)` | `mes_web/app.py:1915-1954` |
| MQTT: `config.topics["command"]` = `<MES_WEB_TOPIC_ROOT>/cmd` = `sau/iot/mega/konveyor/cmd`, QoS 0, retain yok | `mqtt_runtime.py:184-191`, `config.py:188-197, 212` |
| ESP32: `cmd` → `Serial2.println(msg)` → Mega | `CPP/esp32.cpp:71-89` |
| İzin: `command_permissions()` (`read_only` → kapalı, `preset_live` → elle kapalı) | `store.py:1249-1267` |

Kiplere göre kutu: `MES_WEB_MANUAL_COMMAND_ENABLED` varsayılanı `True` (`config.py:220`), ama başlatıcı her kipte önce `false` + `read_only` verir; yalnız **fiziksel** kipte `full_live` + `true` olur (`Baslaticilar/ps1/Start-MesKip.ps1:35-38, 64-68`; macOS `MES Web.command:88-91, 118-122`). Yani kutu **demo ve izle kipinde kapalı**, yalnız fiziksel kipte açık.

### 1.3 Kutudan giyotine en küçük yol

Seçenekler:

| | Ne değişir | Kilitli dosya | Not |
|---|---|---|---|
| **A (öneri)** | `app.js` submit'inde `/^giyotin\s+(.+)$/i` yakalanır, `POST /api/v2/giyotin/komut {"komut": "UST 140"}` çağrılır (~12 satır JS). Uç `stations/giyotin.py`'de (B5.4a'nın kendi paho istemcisi) `<kök>/cmd`'ye yayınlar; `routes.py`'ye 1 kayıt (~30 satır Python + test). | **Yok** | `app.js` kilit listesinde değil (RP:123). Konveyörün MQTT istemcisi kullanılmaz (RP B5.4a/B5.4b kuralı). |
| B | `app.py:1915` `publish_command` içinde `value.lower().startswith("giyotin ")` dalı; konveyör istemcisiyle `sau/iot/giyotin/cmd`'ye yayın. ~8 satır + test. | **Evet** (`app.py`, Atölye işi) | Konveyör istemcisini giyotin için kullanır; RP'nin "ayrı istemci" kuralına aykırı. |
| C | Kod yok: `mosquitto_pub -t sau/iot/giyotin/cmd -m "UST 140"` ya da MQTTX. | Yok | G2'nin "MES'ten" şartını karşılamaz; demo/yedek yol. |
| D | Yeni tuş/form | Yok | `index.html` + `app.js` + CSS + yeni form: G2'nin "yeni arayüz yok" isteğine ters, A'dan büyük. **Daha kolay değil.** |

A'nın kuralları:
- Kapı: uç yalnız `MES_WEB_GIYOTIN_IZIN == "acik"` iken çalışır (B5.4b'nin anahtarı; `izle` kipinde hiç açılmaz). Değilse 409 `GIYOTIN_AYAR_KAPALI`.
- Beyaz liste (büyük harfe çevirip): `^(UST|ALT|HIZ) \d{1,3}$`, `^(KAYDET|AYAR\?|VARSAYILAN)$`. Başka her şey 400 `GECERSIZ_KOMUT`. **`IZIN` kutudan gönderilemez**: izin yalnız MES kuralının işidir.
- MES tarafında izin açıksa (`izin == true`) 409 `IZIN_ACIK`; Nano da ayrıca reddeder.
- İsteğe bağlı: uç `<kök>/log`'dan ilk `OK|`/`ERR|`/`AYAR|` satırını ≤2 sn bekleyip döndürür; `app.js` bunu `setFeedback` ile gösterir (`app.js:484`). Yoksa yalnız "gönderildi".
- İsteğe bağlı iz: yeni olay 52 `giyotin_ayar` (`table.py` açık, yeni satır eklenebilir, RP:175) `Kayit.kaydet` ile Excel'e.
- Sınır: kutu demo kipinde kapalı olduğu için demo/fake denemesi `curl -X POST .../api/v2/giyotin/komut` ya da `mosquitto_pub -p 18883` ile yapılır.

---

## 2. Nano: en az değişiklik yolu

### 2.1 Üç taban

| | (a) M 94 satır | (b) A0F (protokol 3) | (c) AZ protokol 4 |
|---|---|---|---|
| Dosya/satır | `M Giyotin_kontrol/src/main.cpp`, 94 | 801 (AZ `Giyotin_v2/Nano/GiyotinNano/GiyotinNano.ino` ile bayt bayt aynı); `main`'de **yok**, yalnız `codex/mes-local-2026-12-02` dalında | `AZ Giyotin_kontrol/main.cpp`, 985 |
| İzin modeli | `ARM`/`DISARM` mandal, açılışta `DISARMED` (`:21, 58-62, 78`) → **G1'in aynısı** | `PERMIT` + hedef kesim sayısı + 15 sn zaman aşımı/`RENEW` (`A0F:46, 247-251, 573-690, 767-775`) | "bir izin = bir kesim", `SESSION`, `EVENT_ACK` (rapor-fiziksel §2) |
| İki el D2+D3 | Yok, tek D2 (`:8, 84-91`) | Var: debounce, eşzaman penceresi, bırakma kurma (`A0F:27-28, 388-466`) | Var |
| Bloklamayan servo | Yok, `delay` döngüsü (`:23-30`) | Var (`A0F:362-369, 777-790`) | Var |
| Olay satırları | `BTN_PRESS`, `CUT_START`, `CUT_DOWN`, `CUT_UP`, `CUT_DONE` | `EVENT|CYCLE_STARTED`, `CUT_DOWN` (bıçak inmeden basılıyor, `A0F:358-359`), `CUT_UP`, `CYCLE_COMPLETED` | JSON'a çevrilen `EVENT|...` |
| Kalibrasyon/EEPROM | Yok; sabit `POS_UP=150`, `POS_DOWN=0`, `STEP_DELAY_MS=4` (`:11-16`) | Var: `CALIBRATE|rev|ust|alt|hiz`, 2 yuva, CRC16, nesil sayacı (`A0F:131-186, 480-498`) | Var + 24 yuvalı olay günlüğü |
| G1+G2'ye götüren fark | **~+100 satır**, silme yok | ~-400/+150 (izin protokolü sökülür, olay biçimi değişir) | ~-800/+100 (RP B5.2'nin yolu) |

**Öneri: (a).** G1 zaten bu kodda var; G2 yalnız ekleme. (b) ve (c) "ilk hal"e dönmek için çok satır siler; (c) ayrıca B5.2'nin yazdığı gibi "zorluk 4" risklidir (yapay zeka güvenlik dalını silebilir). İki el ve karakter tamponlu seri okuyucu için A0F yalnız başvuru olarak okunur.

### 2.2 Önerilen Nano yazılımı (`Giyotin_kontrol/izin/main.cpp`, hedef ≤ 200 satır)

Değişmeyen: D9 servo, `moveSmooth` mantığı, `doOneCut` sırası (üst → alt → bekle 1500 ms → üst), açılışta servo üstte, izin 0.

Komutlar (Nano büyük harfe çevirir; ayırıcı boşluk **ya da** `|`; fazla alanlar yok sayılır, böylece `IZIN 1`, `IZIN|1`, `IZIN|1|wo=WO-7` hepsi geçer):

| Komut | Etki | Yanıt |
|---|---|---|
| `IZIN 1` / `IZIN 0` (`ARM`/`DISARM` takma ad, pc_app uyumu) | izin mandalı | `STATE|...` |
| `UST <0-180>` | RAM'de üst açı | `OK|UST=140` |
| `ALT <0-180>` | RAM'de alt açı | `OK|ALT=5` |
| `HIZ <60-600>` (derece/sn; 250 = bugünkü 4 ms/derece) | RAM'de hız | `OK|HIZ=200` |
| `KAYDET` | RAM → EEPROM | `OK|KAYDET` |
| `AYAR?` | — | `AYAR|ust=..|alt=..|hiz=..|kayitli=0/1|kaynak=eeprom/varsayilan` |
| `VARSAYILAN` | RAM'e 150/0/250 (EEPROM'a yazmaz, `KAYDET` gerekir) | `OK|VARSAYILAN` |
| `STATUS` | — | `STATE|...` |
| başka | — | `ERR|KOMUT` |

Hata yanıtları: `ERR|ARALIK` (sınır dışı ya da `|UST-ALT| < 10`), `ERR|IZIN_ACIK` (izin 1 iken ayar), `ERR|MESGUL` (kesim sürerken).

Kurallar:
- Ayar komutu servoyu **oynatmaz**. Yeni `UST` bir sonraki kesimin başında uygulanır (mevcut `moveSmooth(giyotin.read(), POS_UP)`, `M :37`). Uzaktan beklenmedik hareket olmaz.
- Ayar yalnız izin 0 ve boşta kabul edilir.
- Olay satırları `fake_giyotin` ile aynı (RP Ek B): kesim başında `n++`, `BTN|n`, bıçak altta `DOWN|n`, üstte `UP|n`; kesim başı ve sonunda `STATE|izin=|busy=|n=|boot=|ust=|alt=|hiz=`. Ek alanlar `boot`'tan sonra gelir; `key=value` ayrıştırıcı bozulmaz.
- `STATE` ayrıca 5 sn'de bir basılır (B5.4a'nın "son status ≤ 10 sn" şartı, RP:335). Bloklayan kesim en uzun `2×180/60 + 1,5 ≈ 7,5 sn` sürer, bu yüzden `HIZ` alt sınırı 60: aralık 10 sn'yi aşmaz.
- Seri okuma `readStringUntil` yerine karakter tamponlu okuyucu (desen `A0F:719-742`), `moveSmooth` adımlarında da çağrılır: Nano'nun 64 baytlık RX tamponu uzun kesimde taşmaz. Kesim sürerken gelen `IZIN 0` bayrağı hemen indirir; kesim yine de biter (RP B5.2 kuralı).
- İki el: derleme sabiti `IKI_EL = true` (Ertunga kararı: "iki elle basma kalır"). İkisi de basılı, ikinci basış ilkinden ≤500 ms sonra, sonraki kesim için ikisi de ≥50 ms bırakılmış olmalı (~20 satır). B5.1 (K3) tek buton bulursa `false`.
- Açılış: izin 0, servo `UST`'e, `BOOT|izin=0|boot=<hex>` + `AYAR|...` + `STATE|...`.

EEPROM düzeni (adres 0, 8 bayt; eski A0F/protokol 4 kayıtları (adres 0'da `0xC3` işareti) sihirli sayıyla ayrışır ve yok sayılır):

```
struct Ayar { uint16_t sihir;  // 0x4759 ("GY")
              uint8_t  surum;  // 1
              uint8_t  ust, alt;
              uint16_t hiz;    // derece/sn
              uint8_t  toplam; // ilk 7 baytın toplamı & 0xFF
};  // adres 16: uint16_t boot_sayaci (her açılışta +1, boot kimliği)
```

Okumada sihir + sürüm + toplam + sınırlar (`ust,alt ≤ 180`, `|ust-alt| ≥ 10`, `60 ≤ hiz ≤ 600`) denetlenir. Tutmazsa varsayılan **150 / 0 / 250** (bugünkü `M :11-15`) RAM'e yüklenir, EEPROM'a **yazılmaz** (Mega'dan farkı: yazma yalnız `KAYDET` ile). `EEPROM.put` AVR'de bayt bazında `update` kullandığı için aynı değer yeniden yazılmaz.

Kalan risk (2026-12-13'te kapatıldı): ESP32'nin gücü tamamen giderse Nano izni açık kalıyordu. Karar: donanım eklenmez (O5 yok), Nano seri `HB` sessizliğinde (4 sn) izni düşürür (ray planı B5.2/B5.3); fiziksel koruma iki el; RP kural 13 zaten "yazılım izni güvenlik işlevi değildir" diyor. (Eski "15 sn seri sessizlik" önerisi `HB` kararıyla yerini 500 ms / 4 sn tasarımına bıraktı.)

### 2.3 ESP32 köprüsü

- Main'de giyotin köprüsü yok; M'de Nano'ya `ARM` PC'den USB ile gidiyordu (`M Giyotin_kontrol/pc_app/serial_bridge.py`, COM12). Köprü yalnız AZ'de: `giyotin_esp/src/main.cpp` (504, JSON + oturum, Nano D0/D1) ve `Giyotin_kontrol/esp32/main.cpp` (458, eski, Nano D10/D11 SoftwareSerial bekliyor, hiçbir Nano kodu bunu kullanmıyor; rapor-fiziksel §3.4).
- **Öneri:** `CPP/esp32.cpp` (365 satır, düz metin, konveyörde çalışıyor) şablon alınır, yeni `giyotin_esp/src/main.cpp` olarak yazılır (~250 satır). Farklar:
  - Konular `sau/iot/giyotin/{cmd,evt,status,heartbeat,log}`; `heartbeat` `online`, LWT `offline` (retained) zaten aynı (`CPP/esp32.cpp:247-266`).
  - Baud 9600, pinler 16/17 (Nano D0/D1, seviye dönüştürücü; AZ `giyotin_esp/src/main.cpp:19-21`).
  - Nano satırı yönlendirme: `BTN|`, `DOWN|`, `UP|` → `evt`; `STATE|` → `status` (retained); diğerleri (`OK|`, `ERR|`, `AYAR|`, `BOOT|`) → `log`. Konveyördeki `|BRIDGE_SEQ=` eki eklenmez (`CPP/esp32.cpp:109-112`): yükler `fake_giyotin` ile birebir kalsın.
  - `cmd` beyaz listesi: `IZIN|...`, `UST/ALT/HIZ n`, `KAYDET`, `AYAR?`, `VARSAYILAN`, `STATUS`. Diğerleri Nano'ya gitmez, `log`'a `ERR|KOMUT`.
  - **İzin bekçisi (ESP32'de):** son `IZIN|1`'den 10 sn geçtiyse Nano'ya `IZIN|0`. Wi-Fi/MQTT kopunca ve ESP32 açılışında `IZIN|0`.
  - `IZIN`'i Nano'ya yalnız istenen değer Nano'nun son `STATE` `izin` değerinden farklıysa geçir: 2 sn'lik MES tazelemesi Nano'ya taşınmaz, Nano yeniden başlarsa izin yeniden verilir.
  - Wi-Fi/broker bilgisi `secrets.h`'tan (RP B5.3).
- Bekçinin yeri değiştiği için `fake_giyotin --bekci` artık "Nano + ESP32 birlikte" davranışını temsil eder; anlamı korunur.

---

## 3. MES tarafı

### 3.1 İzin nerede açılır/kapanır

B5.4b'nin seviye tabanlı kuralı (RP:602-608) G1 ile uyumlu; `bridge.py`'ye kanca eklemek gerekmez, `giyotin.py` döngüsü durumu okur:

| Olay | Tetik | Kanıt |
|---|---|---|
| Aç (44) | kesim `basladi` + vardiya açık + cihaz taze + `MES_WEB_GIYOTIN_IZIN=acik` | `bridge.basla_kaydi` `stations/bridge.py:202`, `basla` vardiya denetimi `:83-90` |
| Kapat `is_emri_bitti` | kesim `bitti` | `bridge.bitir_kaydi` `:215`, `bitir` `:151-170` |
| Kapat `vardiya_kapandi` | `shift.active == false` | `oee_state.py:3406` `_stop_shift_runtime`, çağrı `:3727, :3954` |
| Kapat `baglanti_koptu` | `heartbeat offline` ya da `status` > 10 sn | B5.4a/B5.4b |
| Kapat `mes_yeniden_basladi` | açılış; vardiya zaten kapanır | `runtime.py:103`, `oee_state.py:3621` |

G1 için tek ek öneri: kural yanlışken de **2 sn'de bir `IZIN|0`** yayınla (yalnız değişimde değil). Herkese açık brokerda (RP §9) başkasının yazdığı `IZIN|1` en geç 2 sn'de ezilir; Nano mandal olduğu için bu artık gerekli.

### 3.2 `tools/fake_giyotin.py` (85 satır) uyumu

- Uyuyor: `IZIN|1`, `IZIN|1|wo=`, `IZIN|0`, `BTN/DOWN/UP|n`, `STATE|izin=|busy=|n=|boot=`, `heartbeat online/offline` (`fake_giyotin.py:29-52, 68-69`).
- Değişmesi gereken (Atölye işi, B1.8 eki):
  - Ayırıcı boşluk ya da `|` (`:33` yalnız `|`).
  - G2 komutları ve sınırlar; izin açıkken `ERR|IZIN_ACIK`; yanıtlar `<kök>/log`'a.
  - `STATE`'e `ust/alt/hiz`.
  - "EEPROM" bellekte; `KAYDET` → `kayitli=1`.
- `tests/test_fake_cihazlar.py:70-101` bekçiyi `bekci_sn=5.0` ile açıkça sınar. Bekçi özelliği kaldırılmazsa mevcut test değişmez. Yeni davranış için yeni testler eklenir.

---

## 4. ERPNext (G3)

### 4.1 Mevcut yapı

- NX: `frappe_docker/pwd.yml` (frappe_docker `d2593e8`), imaj `frappe/erpnext:v16.62.0`, `mariadb:11.8`, `redis:6.2-alpine`; ön yüz `127.0.0.1:8080:8080`; site `frontend`; Administrator ve DB root parolası dosyada açık (varsayılan değer) (`pwd.yml` `create-site`, `db`). Compose `-p` olmadan çağrılıyor (`baslaticilar/ps1/Invoke-Erpnext.ps1:15, 58, 74, 79`), yani proje adı klasör adından `frappe_docker` olur (Docker kapalı olduğu için `docker compose ls` ile **doğrulanmadı**).
- Seed: `seed/01_setup_wizard.py` (şirket `SUPER MES Pilot`, `SMP`), `02_seed_masterdata.py` (`SMP-*` ürünler, operasyonlu BOM, `MFG-WO-2026-00001`), `erp_client.py` (`127.0.0.1:8080`, varsayılan yönetici bilgisi).
- SM bağımlılığı: ERP adresi **yalnız** `127.0.0.1|localhost:8080` kabul edilir (`SM src/mes/core/config.py:166-171`). Sabitler `COMPANY="SUPER MES Pilot"`, `PRODUCT="SMP-URUN-001"`, `SEED="MFG-WO-2026-00001"`, entegrasyon kullanıcısı, `mes_notification_id` (`src/mes/prepare.py:22-29`). `Job Card` ve `Stock Entry` üzerinde `unique` Custom Field `mes_notification_id` (`prepare.py:126-137`). **Emir akışı şirket ya da ürün süzmeden** bütün gönderilmiş Work Order'ları çeker (`integration/erpnext/feed.py:45-49`). Uymayanları "ERP emri alınamadı" uyarısıyla atlar (`integration/worker.py:156-196`).

### 4.2 Seçenekler

| | (i) Aynı ERPNext'te yeni şirket | (ii) Ayrı Docker projesi `atolye-erpnext` |
|---|---|---|
| Super MES'e risk | **Yüksek.** Öğrenci emirleri SM akışına düşer (feed süzmüyor) ya da sağlık bandında kalıcı uyarı üretir. `mes_notification_id` alanı iki MES arasında paylaşılır ve tekildir. Öğrenci seed hatası SM sitesini bozar. Yedek/geri dönüş birlikte. | **Düşük.** Ayrı volume ve ağ (compose proje adı öneki). Tek tehlike yanlış proje adı ya da `down -v`/`volume prune`. |
| Öğrenci bilgisayarı | Kullanılamaz: NX `127.0.0.1`'e bağlı, öğrencinin makinesinde zaten yok | Aynı `pwd.yml` + seed ile her makinede kurulur |
| GitHub ile paylaşım | Yalnız veri betiği; kurulum yine NX'e bağlı | `erpnext/pwd.yml` + `erpnext/seed/*.py` + başlatıcılar: herkes aynı ana veriyi kurar |
| Ertunga'nın PC'si | 1 yığın | 2 yığın; imaj katmanları ortak (aynı etiket), ek disk yalnız veri volume'u (~1-3 GB, doğrulanmadı) |

**Öneri: (ii).** Ayrıntılar:
- `erpnext/pwd.yml` NX'teki dosyanın kopyası: üstüne `name: atolye-erpnext` (unutulan `-p` yüzünden `frappe_docker` volume'larına bağlanmayı engeller), ön yüz `127.0.0.1:8081:8080`, imaj etiketi aynı (`v16.62.0`, `latest` değil).
- Parolalar: `--admin-password=${ATL_ADMIN_PASSWORD:?}` ve DB root için ortam değişkeni, `erpnext/.env.example` repoda, `.env` git dışında. Bugünkü `pwd.yml` parolayı açık yazdığı için RP B3.1'in "parola repoya yazılmaz" kuralıyla çelişir.
- Seed: `01_kurulum_sihirbazi.py` (NX `01`'in kopyası; şirket örn. `Atolye Konveyor`, kısaltma `ATL`, TRY, Türkiye) + B3.2'nin `03_seed_atolye_hatti.py`'si. İkisi de tekrar çalıştırılabilir. NX'in `02` (SMP verisi) alınmaz.
- **Port çakışması (Ertunga'nın PC'si):** atölye MES her kipte `127.0.0.1:8080` (`Start-MesKip.ps1:16`, `MES Web.command:14`); NX ERPNext de `127.0.0.1:8080`. İkisi aynı anda açılamaz. SM 8080'e kilitli olduğu için NX taşınamaz. Demo günü önce `C:\dev\nexterp\baslaticilar\ERPNext-Durdur.cmd` (`stop`, veri kalır), sonra `atolye-erpnext` (8081) + atölye MES (8080). Super MES (8000) ile ERPNext'i ancak atölye MES kapalıyken birlikte çalışır.
- Kaynak: Ertunga'nın PC'sinde iki ERPNext yığını birlikte çalıştırılabilir görünüyor, ama gerek yok (yukarıdaki port nedeniyle). Yığın başına RAM ölçülmedi; RP K4'teki ~6 GB tahmini **doğrulanmadı**.
- Apple Silicon (`docker manifest inspect`, 2026-12-11): `frappe/erpnext:v16.62.0` linux/amd64 + **linux/arm64** (sıkıştırılmış ~1,52 GB arm64, ~1,59 GB amd64); `mariadb:11.8` arm64 var (~0,1 GB); `redis:6.2-alpine` arm64 var. **Doğrulandı.** Çalışma zamanı (create-site süresi, RAM) Mac'te denenmedi.
- Windows: Docker Desktop (WSL2). İlk `create-site` ~5 dk (NX README). Gerekli boş disk ≥ 10 GB önerisi (tahmin).

### 4.3 Ek seçenek: Ertunga'nın ERPNext'ine LAN/Tailscale ile erişim

- Artı: öğrencide Docker yok, tek veri.
- Eksi:
  - NX `127.0.0.1`'e bağlı. Açmak için NX `pwd.yml` (Super MES'in kurulumu) değişir ya da vekil sunucu kurulur.
  - Administrator ve DB root parolası varsayılan değerde.
  - Öğrenci denemeleri SM'nin sitesine yazar, SM akışı bunları çeker.
  - Ertunga'nın PC'si açık olmalı. İki öğrenci aynı veriye aynı anda yazar.
  - Tailscale her cihazda hesap ister.
  - Atölye MES `MES_WEB_ERPNEXT_URL` ile uzak adrese bağlanabilir (`config.py:243`), ama testler ağa bağımlı olur.
- **Öneri: hayır.** Yalnız yedek: bir öğrencinin makinesi K4'ü geçemezse **NX'i değil** `atolye-erpnext`'i (8081) Tailscale üzerinden açmak, geçici ve parola değiştirilmiş olarak.

---

## 5. Ray planı kart değişiklikleri

| Kart | Değişiklik |
|---|---|
| Durak 5 girişi (RP:569) | "kalibrasyon parçaları taşınmaz… servo açıları değişmez" → "Taban main'in 94 satırlık kodu; ayar G2 komutlarıyla EEPROM'a yazılır; varsayılan açılar 150/0 kalır; izin mandalı (G1); bekçi ESP32'de." |
| Bölüm 4 `tools/` + Ek B protokol (RP:209, 840-849) | Komut tablosuna `UST/ALT/HIZ/KAYDET/AYAR?/VARSAYILAN`, yeni `<kök>/log` konusu, `STATE`'e `ust/alt/hiz`, ayırıcı boşluk ya da `|`. "Bekçi" satırı: "ESP32 (fake'te `--bekci`) 10 sn". |
| **B1.8** fake_giyotin (Atölye) | §3.2'deki ekler + yeni testler; mevcut test değişmez. |
| **B5.1** | Ek ölçüm: buton sayısı `IKI_EL`'i belirler. Nano EEPROM'unda eski kayıt var mı (`BOOT` satırı yeterli; okuma yok). |
| **B5.2** | (1) taşıma commit'i isteğe bağlı başvuru olur. (2) Yeni `Giyotin_kontrol/izin/main.cpp` **M `src/main.cpp`'nin kopyasından** (kilitli dosya değişmez). Silinen mekanizma listesi yerine "eklenenler listesi". "AI'ye ekle": "EEPROM yalnız `Ayar` yapısı + boot sayacı; olay günlüğü, ack, oturum, CONFIG ekleme. Ayar komutu servoyu oynatmasın. Bekçi ekleme (ESP32'de). Yükleme komutu verme." Bitti: ≤200 satır, `pio run -e nanoatmega328new_izin` SUCCESS, `fake_giyotin` ile satır örnekleri yan yana. |
| **B5.3** | Taban `CPP/esp32.cpp` kopyası (`CPP/*` kilitli; yalnız okunur/kopyalanır). Ekler: satır yönlendirme, `cmd` beyaz listesi, 10 sn izin bekçisi, kopuşta/açılışta `IZIN|0`, IZIN'i yalnız değişimde geçir. ~250 satır. |
| **B5.4a** | `STATE` ek alanlarını oku (`ust/alt/hiz`) ve `GET /api/v2/giyotin`'e koy. `<kök>/log`'a abone ol, son yanıtı sakla. Bilinmeyen satırı yok say. |
| **B5.4b** | Kural aynı. Ek: kural yanlışken de 2 sn'de bir `IZIN|0`. Test: dışarıdan gelen `IZIN|1` 2 sn içinde ezilir. |
| **Yeni B5.4c** "elle komut → giyotin" (Zeynep ya da Zehra, MASA, ~3 sa, ön koşul B5.4a) | Dokun: `mes_web/static/app.js` (yalnız submit dalı + `sendGiyotinCommand`), `stations/giyotin.py`, `routes.py`, yeni `tests/test_giyotin_komut.py`. Dokunma: `app.py`, `index.html`, kilitliler. Bitti: beyaz liste, kapı (`izle` → 409), izin açıkken 409, `fake_giyotin` ile `giyotin UST 140` → `OK|UST=140`. |
| **B5.5** | Ek maddeler: (f) `giyotin UST 140` + `KAYDET` → güç kes/aç → `AYAR?` aynı. (g) izin açıkken `UST` → `ERR|IZIN_ACIK`. (h) `UST 200` → `ERR|ARALIK`. (c) değişir: Wi-Fi kes → ESP32 `IZIN|0` ≤5 sn; MES kapat → ≤10 sn (ESP32 bekçisi). |
| **B3.1** | `name: atolye-erpnext`, `127.0.0.1:8081`, sabit etiket `v16.62.0`, parolalar `.env`'den. README'ye: "Ertunga'nın PC'sinde önce NX'i durdur (8080)". Apple Silicon imaj kontrolü yapıldı; K4 yalnız RAM/disk. |
| **B3.2** | `01_kurulum_sihirbazi.py` eklenir (yeni site boş gelir). `mes_notification_id` artık ayrı sitede, çakışma yok. |
| **B3.8 / B6.3** | Demo günü sırası: NX durdur → `atolye-erpnext` → MES. |
| Kilit listesi (RP:123-127) | `Giyotin_kontrol/src/main.cpp` kilitli kalır (kopyalanır). B3.1 birleşince `erpnext/pwd.yml` eklenmeli (proje adı ve port korunur). Protokol 4 başvuru notu, B5.2(1) yapılmazsa düşer. |
| plan-erpnext.md §278 | "Aynı ERPNext sitesi paylaşılıyor, `ATL-%` süzülür" varsayımı geçersiz: SM akışı süzmüyor. |

---

## 6. Doğrulanmayanlar

- Hattaki Nano ve ESP32'de hangi yazılımın yüklü olduğu, buton sayısı, ESP32'nin bağlı olup olmadığı (B5.1, K3).
- `docker compose ls/ps/image ls`: Docker Desktop kapalıydı. NX'in proje adı (`frappe_docker`) ve volume adları koddan çıkarıldı.
- ERPNext yığınının gerçek RAM/disk kullanımı. Mac'te çalışma zamanı.
- Bloklayan servo + karakter tamponlu okuyucunun kartta davranışı. `HIZ` alt sınırında `STATE` aralığının 10 sn altında kaldığı (hesap, ölçüm değil).
- Servo açılarının mekanik güvenli aralığı (0-180 yazılım sınırı; mekanik sınır B5.1/B5.5'te Ertunga belirler).
