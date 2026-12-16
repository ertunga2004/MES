// GIYOTIN_IZIN kopyası: Giyotin_kontrol/src/main.cpp
#include <Arduino.h>
#include <Servo.h>
#include <EEPROM.h>
#include "mantik.h"

Servo giyotin;

// PINLER
const int SERVO_PIN = 9;
const int BTN_PIN   = 2;

// SERVO POZISYONLARI (senin mekanige gore degistirebilirsin)
int POS_UP   = 150;
int POS_DOWN = 0;

// ZAMANLAR
int STEP_DELAY_MS = 4;
const int HOLD_DOWN_MS  = 1500;

// DURUM
bool busy = false;
bool lastBtn = HIGH;
bool armed = false;   // <<< is secilmeden FALSE

const bool IKI_EL=true;
uint32_t sonSatirMs=0, sonStateMs=0, n=0;
uint16_t boot=0, hiz=250;
bool kayitli=false;
Ayar kayitliAyar={};
IkiEl ikiEl;
char satir[65]; uint8_t uzunluk=0; bool tasma=false;
void handleSerial();
void state() {
  Serial.print(F("STATE|izin=")); Serial.print(armed?1:0);
  Serial.print(F("|busy=")); Serial.print(busy?1:0);
  Serial.print(F("|n=")); Serial.print(n);
  Serial.print(F("|boot=")); Serial.print(boot,HEX);
  Serial.print(F("|ust=")); Serial.print(POS_UP);
  Serial.print(F("|alt=")); Serial.print(POS_DOWN);
  Serial.print(F("|hiz=")); Serial.println(hiz); sonStateMs=millis();
}
void ayarYaz() {
  Serial.print(F("AYAR|ust=")); Serial.print(POS_UP);
  Serial.print(F("|alt=")); Serial.print(POS_DOWN);
  Serial.print(F("|hiz=")); Serial.print(hiz);
  Serial.print(F("|kayitli=")); Serial.print(kayitli?1:0);
  bool ayni=kayitli && POS_UP==kayitliAyar.ust && POS_DOWN==kayitliAyar.alt && hiz==kayitliAyar.hiz;
  bool varsayilan=!kayitli && POS_UP==150 && POS_DOWN==0 && hiz==250;
  Serial.print(F("|kaynak=")); Serial.println(ayni?F("eeprom"):varsayilan?F("varsayilan"):F("ram"));
}
void servis() {
  if (hb_kayip(armed, millis(), sonSatirMs)) {
    armed=false; Serial.println(F("ERR|HB_KAYIP")); state();
  }
  handleSerial();
  if (uint32_t(millis()-sonStateMs)>=5000U) state();
}
void bekle(uint32_t ms) { uint32_t bas=millis(); while (uint32_t(millis()-bas)<ms) { servis(); delay(1); } }
void moveSmooth(int from, int to) {
  if (from < to) {
    for (int p = from; p <= to; p++) { giyotin.write(p); servis(); delay(STEP_DELAY_MS); }
  } else {
    for (int p = from; p >= to; p--) { giyotin.write(p); servis(); delay(STEP_DELAY_MS); }
  }
  giyotin.write(to);
}

void olay(const __FlashStringHelper *ad) { Serial.print(ad); Serial.println(n); }
void doOneCut() {
  if (busy) return;
  busy = true;
  ++n; olay(F("BTN|")); state();

  Serial.println("CUT_START");

  moveSmooth(giyotin.read(), POS_UP);

  moveSmooth(POS_UP, POS_DOWN);
  Serial.println("CUT_DOWN");
  olay(F("DOWN|"));
  bekle(HOLD_DOWN_MS);

  moveSmooth(POS_DOWN, POS_UP);
  Serial.println("CUT_UP");
  olay(F("UP|"));

  Serial.println("CUT_DONE");
  busy = false;
  state();
}

void kaydet() {
  Ayar a={0x4759,1,(uint8_t)POS_UP,(uint8_t)POS_DOWN,hiz,0}; a.toplam=ayar_toplam(a);
  EEPROM.update(0,a.sihir&255); EEPROM.update(1,a.sihir>>8); EEPROM.update(2,a.surum);
  EEPROM.update(3,a.ust); EEPROM.update(4,a.alt); EEPROM.update(5,a.hiz&255);
  EEPROM.update(6,a.hiz>>8); EEPROM.update(7,a.toplam);
  kayitli=true; kayitliAyar=a;
}
void yukle() {
  Ayar a={(uint16_t)(EEPROM.read(0)|(uint16_t(EEPROM.read(1))<<8)),EEPROM.read(2),EEPROM.read(3),EEPROM.read(4),(uint16_t)(EEPROM.read(5)|(uint16_t(EEPROM.read(6))<<8)),EEPROM.read(7)};
  if (ayar_kaydi_gecerli(a)) { POS_UP=a.ust; POS_DOWN=a.alt; hiz=a.hiz; kayitli=true; kayitliAyar=a; }
  STEP_DELAY_MS=1000/hiz;
  boot=(uint16_t)(EEPROM.read(16)|(uint16_t(EEPROM.read(17))<<8)); ++boot;
  EEPROM.update(16,boot&255); EEPROM.update(17,boot>>8);
}
void komutIsle(char *s) {
  Komut k=komut_coz(s);
  if (k.tip==HB) return;
  if (k.tip==IZIN || k.tip==ARM || k.tip==DISARM) { bool yeni=(k.tip==ARM || (k.tip==IZIN && k.deger==1)); if (yeni && !armed) ikiEl=IkiEl(); armed=yeni; state(); return; }
  if (k.tip==STATUS) { state(); return; }
  if (k.tip==AYAR) { ayarYaz(); return; }
  if (k.tip==GECERSIZ) { Serial.println(F("ERR|KOMUT")); return; }
  if (busy) { Serial.println(F("ERR|MESGUL")); return; }
  if (armed) { Serial.println(F("ERR|IZIN_ACIK")); return; }
  if (k.tip==KAYDET) { kaydet(); Serial.println(F("OK|KAYDET")); return; }
  if (k.tip==VARSAYILAN) { POS_UP=150; POS_DOWN=0; hiz=250; STEP_DELAY_MS=4; Serial.println(F("OK|VARSAYILAN")); return; }
  long u=k.tip==UST?k.deger:POS_UP, a=k.tip==ALT?k.deger:POS_DOWN, h=k.tip==HIZ?k.deger:hiz;
  if (!ayar_gecerli(u,a,h)) { Serial.println(F("ERR|ARALIK")); return; }
  POS_UP=u; POS_DOWN=a; hiz=h; STEP_DELAY_MS=1000/hiz;
  Serial.print(k.tip==UST?F("OK|UST="):k.tip==ALT?F("OK|ALT="):F("OK|HIZ=")); Serial.println(k.deger);
}
void handleSerial() {
  uint8_t okunan=0;
  while (Serial.available() && okunan++ < 16) {
    char c=Serial.read();
    if (c=='\n') {
      sonSatirMs=millis();
      if (tasma) Serial.println(F("ERR|KOMUT"));
      else { satir[uzunluk]=0; komutIsle(satir); }
      uzunluk=0; tasma=false;
      break;
    } else if (c=='\0') { tasma=true; }
    else if (!tasma) { if (uzunluk<64) satir[uzunluk++]=c; else tasma=true; }
  }
}

void setup() {
  Serial.begin(9600);
  yukle();

  pinMode(BTN_PIN, INPUT_PULLUP);
  pinMode(3, INPUT_PULLUP);
  giyotin.attach(SERVO_PIN);
  giyotin.write(POS_UP);

  delay(700);
  Serial.println("NANO_READY DISARMED");
  Serial.print(F("BOOT|izin=0|boot=")); Serial.println(boot,HEX); ayarYaz(); state();
}

void loop() {
  servis();
  for (uint8_t i=0; i<4 && Serial.available(); ++i) servis();
  bool btn = digitalRead(BTN_PIN);
  bool cift = ikiEl.guncelle(btn==LOW,digitalRead(3)==LOW,millis());
  if (Serial.available()) { lastBtn=btn; return; }

  // buton sadece ARM iken calissin
  if (armed && !busy && lastBtn == HIGH && btn == LOW) {
    if (!IKI_EL || cift) {
    Serial.println("BTN_PRESS");
    doOneCut();
    delay(50); // debounce
    }
  }

  if (IKI_EL && cift && armed && !busy && !(lastBtn == HIGH && btn == LOW)) {
    Serial.println("BTN_PRESS"); doOneCut(); delay(50);
  }
  lastBtn = btn;
}
