// ============================================================
// FreeRTOS seri gorev iskeleti (ORNEK) - ESP32 <-> Nano koprusu
// ============================================================
// Amac: ag ne kadar beklerse beklesin Nano'ya 500 ms'de bir HB
// gitsin ve izin bekcisi zamaninda calissin.
//
//   loop()  (Wi-Fi/MQTT, yayin)         seriGorev  (Serial2, HB, bekci)
//   ------------------------------      ---------------------------------
//   MQTT cmd --> cmdKuyrugu  ---------> Nano'ya yaz (Serial2)
//   MQTT yayin <-- yayinKuyrugu <------ Nano'dan satir oku (Serial2)
//
// Kurallar:
//  - Seri gorev kuyruklara bekleme 0 ile erisir (bloklamaz).
//  - Yayin kuyrugu doluysa satir ATILIR, dusenSatir artar.
//  - Paylasilan durum std::atomic ile. Seri gorevde ag cagrisi yok.
//  - mqtt.connect() loop()'ta bekleyebilir; ogretilen sey seri gorev
//    ayrimidir, loop'un bloklamamasi degil.
//  - Baglanti nesli (baglantiNesli): her kurulus ve kopusta artar; komut
//    nesil etiketi tasir, eski baglantidan kalan komut Nano'ya gitmez.
//  - IZIN|0 MES'ten gelirse kuyruga girmez, kapamaIstegi olur (kuyruk
//    dolu olsa da kaybolmaz).
//
// ZEHRA ICIN TUZAK: gercek kopruye "yalniz farkliysa gecir" tekrar
// filtresi eklersen bekci icin "son MES IZIN|1 alma zamani" ile "UART'a
// son gonderim zamani" AYRI tutulmali (README'ye bak).
// MQTT konulari ve komut beyaz listesi YER TUTUCUDUR.
// Atomik sayac/exchange linki ilk derlemede dogrulanir.
// ============================================================
#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <atomic>
#include "komut.h"
#include "kopru_mantik.h"
#include "secrets.h"  // WIFI_SSID, WIFI_PAROLA, MQTT_SUNUCU, MQTT_PORT

// ---- Sabitler ----
static const int      NANO_RX = 16;       // Serial2 RX
static const int      NANO_TX = 17;       // Serial2 TX
static const uint32_t NANO_BAUD = 9600;
static const uint32_t HB_ARALIK_MS = 500; // Nano 4000 ms satir gormezse kapatir
static const uint32_t BEKCI_MS = 10000;   // son IZIN|1'den 10 sn
static const size_t   SATIR_MAX = 96;
static const int      TUR_CMD_MAX = 4;    // bir turda en cok 4 komut
static const int      TUR_UART_MAX = 64;  // bir turda en cok 64 bayt okuma
#ifdef KABUL_TESTI
static const uint32_t SERI_STACK = 6144;  // Serial.printf ile 4096 yetmeyebilir
#else
static const uint32_t SERI_STACK = 4096;  // BAYT (ESP32'de yigin bayt cinsinden)
#endif
static const char*    TOPIC_CMD = "sau/iot/giyotin/cmd";  // YER TUTUCU
static const char*    TOPIC_EVT = "sau/iot/giyotin/evt";  // YER TUTUCU

static const char* TOPIC_STATUS = "sau/iot/giyotin/status";
static const char* TOPIC_LOG = "sau/iot/giyotin/log";
static const char* TOPIC_HEARTBEAT = "sau/iot/giyotin/heartbeat";

struct Satir { char s[SATIR_MAX]; uint32_t nesil; uint32_t alinma; };  // sabit boyut, heap yok

// ---- Paylasilan durum (iki gorev arasi) ----
static QueueHandle_t cmdKuyrugu;    // loop -> seriGorev
static QueueHandle_t yayinKuyrugu;  // seriGorev -> loop
static bool initHata = false;       // kuyruk/gorev kurulamadi: yalniz IZIN|0
static std::atomic<bool>     mqttBagli(false);   // loop yazar
static std::atomic<uint32_t> baglantiNesli(0);   // loop artirir
static KopruBekciSaati sonIzin1;                 // MQTT kabul zamani (ms)
static std::atomic<uint32_t> dusenSatir(0);      // seriGorev artirir
static std::atomic<uint32_t> dusenCmd(0);        // cmd kuyrugu doluydu
static std::atomic<bool>     kapamaIstegi(false);
#ifdef KABUL_TESTI
static std::atomic<bool>     cmdDurdur(false);       // test: cmd okuma
static std::atomic<bool>     cmdDurdurOnay(false);   // seri gorev durdugunu bildirir
static std::atomic<bool>     doluTest(false);        // test: yayin bosaltma
static std::atomic<bool>     testKapamaIstegi(false);// yalniz test kapamasi
static std::atomic<uint32_t> testKapamaSayac(0);
static std::atomic<uint32_t> testAtilan(0);
#endif

static std::atomic<int> nanoIzin(-1);
static bool kapamaBekliyor = false;  // yalniz seri gorev
static uint32_t sonKapama = 0;
static bool onekMi(const char* s, const char* onek) {
  size_t n = strlen(onek);
  return strncmp(s, onek, n) == 0 && (s[n] == 0 || s[n] == '|');
}

// ---- Seri gorev ----
// Donus: atilan eski cmd sayisi.
static uint32_t zorunluKapama(const char* neden, bool& izinAcik, bool mesIstegi = false) {
  uint32_t atilan = uxQueueMessagesWaiting(cmdKuyrugu);
  xQueueReset(cmdKuyrugu);       // eski IZIN|1'ler atilir
  bool dahaOnceAcik = izinAcik;
  izinAcik = false;
  if (kopruKapamaGerekli(mesIstegi, dahaOnceAcik, nanoIzin.load())) kapamaBekliyor = true;
  if (!mesIstegi || dahaOnceAcik) nanoIzin = -1;
#ifdef KABUL_TESTI
  Serial.printf("KAPAMA neden=%s atilan=%u\n", neden, (unsigned)atilan);
#else
  (void)neden;
#endif
  return atilan;
}

// Kapama onceligi: ana dongu sirasi = (1) nesil degisti mi -> ONCE kapama
// (IZIN|0 + xQueueReset), SONRA bilinenNesil esitlenir; (2) kapamaIstegi;
// (3) cmdIsle. cmdIsle her komutu UART'a yazmadan HEMEN ONCE yeniden
// bakar: bekleyen kapama varsa (kapamaIstegi) ya da nesil guncel degilse
// (it.nesil != baglantiNesli) ya da kapama o nesil icin henuz bitmediyse
// (it.nesil != bilinenNesil = kapamaTamamNesil) komut atilir ve dongu
// kesilir; ana dongu kapamayi isler. Yeni neslin IZIN|1'i kapama
// tamamlanmadan UART'a yazilamaz.
static void cmdIsle(bool& izinAcik, uint32_t bilinenNesil) {
  Satir it;
  for (int i = 0; i < TUR_CMD_MAX; i++) {
    if (xQueuePeek(cmdKuyrugu, &it, 0) != pdTRUE) break;
    if (kapamaBekliyor || kapamaIstegi.load() || !mqttBagli ||
        it.nesil != baglantiNesli || it.nesil != bilinenNesil) break;
    bool izin1 = onekMi(it.s, "IZIN|1");
    if (!kopruKomutTaze(izin1, it.alinma, millis(), BEKCI_MS)) {
      xQueueReceive(cmdKuyrugu, &it, 0);
      continue;
    }
    bool filtre = izin1 && nanoIzin == 1;
    size_t hn = strlen(it.s);
    if (!filtre && !kopruYazilabilir(Serial2.availableForWrite(), hn + 1)) break;
    if (xQueueReceive(cmdKuyrugu, &it, 0) != pdTRUE) break;
    if (kapamaIstegi.load() || !mqttBagli || it.nesil != baglantiNesli) break;
    if (izin1) izinAcik = true;  // zaman yalniz MQTT geri cagrisinda yenilenir
    if (filtre) continue;
    char hat[SATIR_MAX + 2];
    memcpy(hat, it.s, hn);
    hat[hn] = '\n';
    Serial2.write(reinterpret_cast<const uint8_t*>(hat), hn + 1);
    if (izin1) nanoIzin = -1;  // Onceki kapali STATE yeni komutu onaylamaz.
  }
}

static void nanoSatirOku() {
  static char tampon[SATIR_MAX];
  static size_t n = 0;
  static bool tasti = false;  // satir cok uzunsa sonuna kadar yoksay
  static uint32_t satirNesli = 0;
  for (int k = 0; k < TUR_UART_MAX && Serial2.available(); k++) {
    char c = (char)Serial2.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (n == 0 && !tasti) satirNesli = mqttBagli.load() ? baglantiNesli.load() : 0;
      if (n < SATIR_MAX - 1) tampon[n++] = c; else tasti = true;
      continue;
    }
    if (n > 0 && !tasti) {
      tampon[n] = 0;
      if (strncmp(tampon,"BOOT|",5)==0) nanoIzin=-1;
      if (strncmp(tampon,"STATE|izin=",11)==0 && (tampon[11]=='0' || tampon[11]=='1') && tampon[12]=='|') nanoIzin=tampon[11]-'0';
#ifdef KABUL_TESTI
      Serial.printf("NANO> %s\n", tampon);  // kuyruktan bagimsiz yansit
#endif
      Satir it;
      strcpy(it.s, tampon);
      it.nesil = satirNesli;
      if (xQueueSend(yayinKuyrugu, &it, 0) != pdTRUE) dusenSatir++;  // bekleme 0
    }
    n = 0; tasti = false;
  }
}

static void seriGorev(void*) {
  bool izinAcik = false;
  uint32_t bilinenNesil = baglantiNesli;
  uint32_t sonHb = millis() - HB_ARALIK_MS;
  zorunluKapama("ACILIS", izinAcik);
  for (;;) {
    uint32_t g = baglantiNesli;
    if (g != bilinenNesil) {  // kopus/yeniden baglanma iki okuma arasina sigsa da yakalanir
      zorunluKapama("NESIL", izinAcik);
      bilinenNesil = g;
    }
    if (kapamaIstegi.exchange(false)) zorunluKapama("ISTEK", izinAcik, true);
#ifdef KABUL_TESTI
    if (testKapamaIstegi.exchange(false)) {
      testAtilan = zorunluKapama("TEST", izinAcik);
      testKapamaSayac++;
    }
#endif
    if (izinAcik && (uint32_t)(millis() - sonIzin1.son()) >= BEKCI_MS) zorunluKapama("BEKCI", izinAcik);
    uint32_t tKapama = millis();
    if (kopruKapamaTekrari(izinAcik, nanoIzin.load(), tKapama, sonKapama)) kapamaBekliyor = true;
    if (kapamaBekliyor && kopruYazilabilir(Serial2.availableForWrite(), 7)) {
      Serial2.write(reinterpret_cast<const uint8_t*>("IZIN|0\n"), 7);
      sonKapama = tKapama;
      kapamaBekliyor = false;
    }
#ifdef KABUL_TESTI
    if (cmdDurdur) cmdDurdurOnay = true;
    else { cmdDurdurOnay = false; cmdIsle(izinAcik, bilinenNesil); }
#else
    cmdIsle(izinAcik, bilinenNesil);
#endif
    nanoSatirOku();
    uint32_t t = millis();  // zaman damgasi UART yazimindan hemen once
    if ((uint32_t)(t - sonHb) >= HB_ARALIK_MS && kopruYazilabilir(Serial2.availableForWrite(), 3)) {
      sonHb = t;
      Serial2.print("HB\n");
#ifdef KABUL_TESTI
      Serial.printf("HB_GONDERILDI t=%u\n", (unsigned)millis());  // yazimdan sonra
#endif
    }
    vTaskDelay(pdMS_TO_TICKS(5));
  }
}

// ---- Yer tutucular (Zehra dolduracak) ----
// Tam satir dogrulama (halka acik broker girdisi: guvenli taraf RET).
// Gecerli: "IZIN|0", "IZIN|1", "IZIN|1|wo=<kimlik>" (kimlik 1-40 karakter,
// yalniz [A-Za-z0-9_-]). Baska her sey reddedilir: CR/LF/NUL/kontrol
// karakteri, 0x7E ustu bayt, bosluk, ek komut. Ornek: "IZIN|1|wo=x\nSTATUS"
// iki komut olarak Nano'ya GIDEMEZ (\n kimlikte gecersiz).
static void satiriYayinla(PubSubClient& c, const char* s) {
  if (!strncmp(s,"BTN|",4)||!strncmp(s,"DOWN|",5)||!strncmp(s,"UP|",3)) c.publish(TOPIC_EVT,s);
  else if (!strncmp(s,"STATE|",6)) c.publish(TOPIC_STATUS,s,true);
  else if (!strncmp(s,"OK|",3)||!strncmp(s,"ERR|",4)||!strncmp(s,"AYAR|",5)||!strncmp(s,"BOOT|",5)) c.publish(TOPIC_LOG,s);
}

// ---- Wi-Fi / MQTT (loop icinde durum makinesi) ----
static WiFiClient wifiIstemci;
static PubSubClient mqtt(wifiIstemci);
enum Durum { WIFI_BASLA, WIFI_BEKLE, MQTT_DENE, BAGLI };
static Durum durum = WIFI_BASLA;
static uint32_t tDurum = 0;
static KopruIzinPenceresi izinPenceresi;

static void mqttGelen(char* topic, byte* yuk, unsigned int uz) {
  if (!mqttBagli || strcmp(topic, TOPIC_CMD)) return;
  if (uz == 0 || uz > 64 || uz >= SATIR_MAX) { mqtt.publish(TOPIC_LOG,"ERR|KOMUT"); return; }  // sigmazsa TAMAMEN ret, kirpma yok
  Satir it;
  memcpy(it.s, yuk, uz);
  it.s[uz] = 0;  // gomulu NUL strlen'de kirpar: komutIzinliMi'ye uz ile de bak
  if (strlen(it.s) != uz) { mqtt.publish(TOPIC_LOG,"ERR|KOMUT"); return; }
  it.nesil = baglantiNesli;
  if (!komutIzinliMi(it.s)) { mqtt.publish(TOPIC_LOG,"ERR|KOMUT"); return; }
  if (strcmp(it.s, "IZIN|0") == 0) { kapamaIstegi = true; return; }  // kuyrukta kaybolmaz
  bool izin1 = onekMi(it.s,"IZIN|1");
  it.alinma = millis();
  if (izin1 && !izinPenceresi.izinKabul(it.alinma)) return;
  bool kuyrugaAlindi = xQueueSend(cmdKuyrugu, &it, 0) == pdTRUE;
  sonIzin1.kuyrugaAlindi(it.alinma, izin1, kuyrugaAlindi);
  if (!kuyrugaAlindi) {
    dusenCmd++;
#ifdef KABUL_TESTI
    Serial.printf("dusenCmd=%u\n", (unsigned)dusenCmd.load());
#endif
  }
}

static void agDurumMakinesi() {
  uint32_t simdi = millis();
  bool wifiTamam = (WiFi.status() == WL_CONNECTED);
  if (durum == BAGLI && (!wifiTamam || !mqtt.connected())) {
    baglantiNesli++;     // once nesil, sonra bayrak
    mqttBagli = false;   // seri gorev zorunlu kapamayi kendisi yapar
    durum = wifiTamam ? MQTT_DENE : WIFI_BASLA;
    tDurum = simdi - 5000;
  }
  switch (durum) {
    case WIFI_BASLA:
      WiFi.mode(WIFI_STA);
      WiFi.begin(WIFI_SSID, WIFI_PAROLA);
      tDurum = simdi;
      durum = WIFI_BEKLE;
      break;
    case WIFI_BEKLE:
      if (wifiTamam) { durum = MQTT_DENE; tDurum = simdi - 5000; }
      else if (simdi - tDurum > 15000) { WiFi.disconnect(); durum = WIFI_BASLA; }
      break;
    case MQTT_DENE:
      if (!wifiTamam) { durum = WIFI_BASLA; break; }
      if (simdi - tDurum >= 5000) {  // 5 sn arayla dene
        tDurum = simdi;
        // connect() bekleyebilir; setSocketTimeout(3) TCP icin 3 sn ust sinir
        // GARANTISI vermez. Seri gorev bundan etkilenmez.
        String clientId = "GIYOTIN_" + String((uint32_t)ESP.getEfuseMac(), HEX);
        if (mqtt.connect(clientId.c_str(), TOPIC_HEARTBEAT, 0, true, "offline")) {
          izinPenceresi.yeniBaglanti();
          mqtt.subscribe(TOPIC_CMD);
          mqtt.publish(TOPIC_HEARTBEAT,"online",true);
          baglantiNesli++;   // yeni nesil, sonra bayrak
          mqttBagli = true;
          durum = BAGLI;
        }
      }
      break;
    case BAGLI:
      mqtt.loop();
      izinPenceresi.loopBitti(millis());
      break;
  }
}

static void yayinKuyrugunuBosalt() {
#ifdef KABUL_TESTI
  if (doluTest) return;  // test: kuyruk dolu kalsin
#endif
  Satir it;
  while (xQueueReceive(yayinKuyrugu, &it, 0) == pdTRUE) {
    if (kopruYayinGecerli(durum == BAGLI, it.nesil, baglantiNesli.load()))
      satiriYayinla(mqtt, it.s);
  }
}

// ---- Kabul testi (yalniz -DKABUL_TESTI) ----
#ifdef KABUL_TESTI
static uint32_t doluBas = 0;

static bool bekle200(bool (*kosul)()) {
  for (int i = 0; i < 40; i++) {
    if (kosul()) return true;
    vTaskDelay(pdMS_TO_TICKS(5));
  }
  return kosul();
}
static bool onayVar() { return cmdDurdurOnay; }

static void testKuyruk() {
  cmdDurdur = true;
  if (!bekle200(onayVar)) { Serial.println("TEST HATA onay"); cmdDurdur = false; return; }
  Satir it; strcpy(it.s, "IZIN|1|wo=test"); it.nesil = baglantiNesli; it.alinma = millis();
  if (xQueueSend(cmdKuyrugu, &it, 0) != pdTRUE) {
    Serial.println("TEST HATA kuyruk"); cmdDurdur = false; return;
  }
  Serial.printf("kuyrukta=%u\n", (unsigned)uxQueueMessagesWaiting(cmdKuyrugu));
  uint32_t once = testKapamaSayac;  // yalniz test kapamasi sayilir
  testKapamaIstegi = true;
  bool bitti = false;
  for (int i = 0; i < 40 && !bitti; i++) {
    bitti = (testKapamaSayac != once);
    if (!bitti) vTaskDelay(pdMS_TO_TICKS(5));
  }
  if (bitti) Serial.printf("atilan=%u\n", (unsigned)testAtilan.load());
  else Serial.println("TEST HATA kapama");
  cmdDurdur = false;
}

static void testDoluBasla() {
  dusenSatir = 0;
  doluTest = true;
  Satir it; strcpy(it.s, "TEST"); it.nesil = 0;
  while (xQueueSend(yayinKuyrugu, &it, 0) == pdTRUE) {}  // tam dolsun
  doluBas = millis();
  Serial.printf("dolu=%d gecen_ms=0\n", uxQueueSpacesAvailable(yayinKuyrugu) == 0 ? 1 : 0);
}

static void testBitisKontrol() {  // loop basinda, ag islemlerinden once
  if (doluTest && (uint32_t)(millis() - doluBas) >= 10000) {
    Serial.printf("dusen=%u gecen_ms=%u\n", (unsigned)dusenSatir.load(),
                  (unsigned)(millis() - doluBas));
    xQueueReset(yayinKuyrugu);  // TEST dolgu satirlarini at
    doluTest = false;
  }
}

static void testKomutOku() {
  static char t[32]; static size_t n = 0;
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c != '\n') { if (n < sizeof(t) - 1) t[n++] = c; continue; }
    t[n] = 0; n = 0;
    if (strcmp(t, "TEST KUYRUK") == 0) testKuyruk();
    else if (strcmp(t, "TEST DOLU") == 0 && !doluTest) testDoluBasla();
  }
}
#endif

// ---- Arduino girisi ----
void setup() {
  Serial.begin(115200);
  // 1) ONCE Nano seri hatti ve hemen IZIN|0 (Wi-Fi'den once)
  Serial2.begin(NANO_BAUD, SERIAL_8N1, NANO_RX, NANO_TX);
  Serial2.print("IZIN|0\n");
  // 2) kuyruklar ve seri gorev (HB burada baslar)
  cmdKuyrugu = xQueueCreate(8, sizeof(Satir));
  yayinKuyrugu = xQueueCreate(16, sizeof(Satir));
  // loop (oncelik 1) cekirdek 1'de; seri gorev ayni cekirdekte daha
  // yuksek oncelikle, loop'u kesebilir.
  if (!cmdKuyrugu || !yayinKuyrugu ||
      xTaskCreatePinnedToCore(seriGorev, "seri", SERI_STACK, nullptr, 3, nullptr, 1) != pdPASS) {
    initHata = true;  // MQTT baglanma/abone BASLATILMAZ
    return;
  }
  // 3) Wi-Fi/MQTT ayari: baglanma loop()'ta
  mqtt.setServer(MQTT_SUNUCU, MQTT_PORT);
  mqtt.setCallback(mqttGelen);
  mqtt.setSocketTimeout(3);
}

void loop() {
  if (initHata) {  // izinKapaliHata: Nano'ya surekli IZIN|0 (gorev yok, Serial2 bizim)
    Serial2.print("IZIN|0\n");
#ifdef KABUL_TESTI
    Serial.println("HATA init");
#endif
    delay(HB_ARALIK_MS);
    return;
  }
#ifdef KABUL_TESTI
  testBitisKontrol();
#endif
  agDurumMakinesi();
  yayinKuyrugunuBosalt();
#ifdef KABUL_TESTI
  testKomutOku();
#endif
  delay(1);
}
