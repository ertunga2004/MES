#include <cassert>
#include <cstdint>
#include "Arduino.h"
#include "EEPROM.h"
uint32_t simtime=0,inject_at=0; int pinval[20]; std::string input,output,injected; SerialFake Serial; EEPROMFake EEPROM;
#include "../src/main.cpp"
void cycle_test();
void review_test();
int main() {
  assert(hb_kayip(true, 4000, 0)); assert(!hb_kayip(true,3999,0));
  assert(hb_kayip(true, 3990, UINT32_MAX-9)); assert(!hb_kayip(false,5000,0));
  assert(ayar_gecerli(150,0,250)); assert(!ayar_gecerli(8,0,250));
  assert(!ayar_gecerli(181,0,250)); assert(!ayar_gecerli(150,0,59)); assert(!ayar_gecerli(150,0,601));
  Ayar a={0x4759,1,150,0,250,0}; a.toplam=ayar_toplam(a); assert(ayar_kaydi_gecerli(a)); a.ust=149; assert(!ayar_kaydi_gecerli(a));
  char s[]="izin|1|wo=WO-7"; Komut k=komut_coz(s); assert(k.tip==IZIN && k.deger==1);
  char t[]="uSt 140"; k=komut_coz(t); assert(k.tip==UST && k.deger==140);
  char u[]="ARM"; assert(komut_coz(u).tip==ARM); char v[]="DISARM"; assert(komut_coz(v).tip==DISARM);
  char w[]="UST abc"; k=komut_coz(w); assert(k.tip==UST && k.deger==-1); char h[]="HB"; assert(komut_coz(h).tip==HB);
  IkiEl el; assert(!el.guncelle(false,false,0)); assert(!el.guncelle(false,false,49)); assert(!el.guncelle(false,false,50));
  assert(!el.guncelle(true,false,100)); assert(el.guncelle(true,true,600)); assert(!el.guncelle(true,true,601));
  assert(!el.guncelle(false,false,700)); assert(!el.guncelle(false,false,750)); assert(!el.guncelle(true,false,800)); assert(!el.guncelle(true,true,1301));
  review_test();
  cycle_test();
}

void cycle_test(){
 for(int &p:pinval)p=HIGH; setup(); input=std::string(70,'A')+"\n"; while(Serial.available()) handleSerial(); assert(output.find("ERR|KOMUT")!=std::string::npos && !armed); input="HB\n"; handleSerial(); assert(!armed); input="KAYDET\nUST 140\nAYAR?\n"; while(Serial.available()) handleSerial(); assert(output.find("AYAR|ust=140|alt=0|hiz=250|kayitli=1|kaynak=ram")!=std::string::npos); hiz=60; STEP_DELAY_MS=1000/hiz; input="IZIN 1\n"; handleSerial(); assert(armed);
 doOneCut(); assert(!armed && !busy && giyotin.read()==POS_UP); assert(output.find("ERR|HB_KAYIP")!=std::string::npos); auto count=n;
 pinval[2]=pinval[3]=HIGH; for(int i=0;i<60;++i){delay(1);loop();} pinval[2]=pinval[3]=LOW; loop(); assert(n==count);
 pinval[2]=pinval[3]=HIGH; for(int i=0;i<60;++i){delay(1);loop();} input="IZIN 1\n"; handleSerial(); inject_at=millis()+100; injected="IZIN 0\n"; doOneCut(); assert(!armed && !busy && giyotin.read()==POS_UP); count=n; pinval[2]=pinval[3]=LOW; loop(); assert(n==count);
}

void reset_case() {
  simtime=10000; input.clear(); output.clear(); inject_at=0; injected.clear();
  for (int &p:pinval) p=HIGH;
  armed=false; busy=false; lastBtn=HIGH; ikiEl=IkiEl(); n=0; sonSatirMs=simtime; sonStateMs=simtime;
  POS_UP=150; POS_DOWN=0; hiz=250; STEP_DELAY_MS=4; giyotin.write(POS_UP); uzunluk=0; tasma=false;
}
void release_for(uint32_t ms) { pinval[2]=pinval[3]=HIGH; loop(); delay(ms); loop(); }
void arm_loop() { input="ARM\n"; loop(); assert(armed); }
void review_test() {
  reset_case(); release_for(60); pinval[2]=LOW; loop(); arm_loop(); delay(100); pinval[3]=LOW; loop(); assert(n==0);
  release_for(50); pinval[2]=LOW; loop(); delay(500); pinval[3]=LOW; loop(); assert(n==1);
  reset_case(); arm_loop(); release_for(50); pinval[2]=LOW; loop(); delay(501); pinval[3]=LOW; loop(); assert(n==0);
  reset_case(); arm_loop(); release_for(50); pinval[2]=pinval[3]=LOW; loop(); assert(n==1);
  release_for(49); pinval[2]=pinval[3]=LOW; loop(); assert(n==1);
  release_for(50); pinval[2]=pinval[3]=LOW; loop(); assert(n==2);
  reset_case(); arm_loop(); release_for(50); input="IZIN 0\n"; loop(); pinval[2]=pinval[3]=LOW; loop(); assert(!armed && n==0 && giyotin.read()==POS_UP);
  reset_case(); arm_loop(); release_for(50); pinval[2]=pinval[3]=LOW; input="HB\nIZIN 0\n"; loop(); assert(!armed && n==0 && giyotin.read()==POS_UP);
  reset_case(); arm_loop(); release_for(50); pinval[2]=pinval[3]=LOW; input="HB\nHB\nHB\nHB\nHB\nIZIN 0\n"; loop(); assert(n==0); while(Serial.available()) loop(); assert(!armed && n==0);
  reset_case(); arm_loop(); release_for(50); for(int i=0;i<20;++i) input+="HB\n"; pinval[2]=LOW; loop(); delay(600); for(int i=0;i<20;++i) input+="HB\n"; pinval[3]=LOW; loop(); input.clear(); loop(); assert(n==0);
  reset_case(); arm_loop(); delay(4000); input="HB\n"; loop(); assert(!armed && output.find("ERR|HB_KAYIP")!=std::string::npos);
  reset_case(); input=std::string("ARM\0BAD\n",8); loop(); assert(!armed && output.find("ERR|KOMUT")!=std::string::npos);
}
