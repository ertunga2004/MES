#include <cassert>
#include <cstdint>
#include "Arduino.h"
#include "EEPROM.h"
uint32_t simtime=0,inject_at=0; int pinval[20]; std::string input,output,injected; SerialFake Serial; EEPROMFake EEPROM;
#include "../src/main.cpp"
void cycle_test();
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
  cycle_test();
}

void cycle_test(){
 for(int &p:pinval)p=HIGH; setup(); input=std::string(70,'A')+"\n"; while(Serial.available()) handleSerial(); assert(output.find("ERR|KOMUT")!=std::string::npos && !armed); input="HB\n"; handleSerial(); assert(!armed); input="KAYDET\nUST 140\nAYAR?\n"; while(Serial.available()) handleSerial(); assert(output.find("AYAR|ust=140|alt=0|hiz=250|kayitli=1|kaynak=ram")!=std::string::npos); hiz=60; STEP_DELAY_MS=1000/hiz; input="IZIN 1\n"; handleSerial(); assert(armed);
 doOneCut(); assert(!armed && !busy && giyotin.read()==POS_UP); assert(output.find("ERR|HB_KAYIP")!=std::string::npos); auto count=n;
 pinval[2]=pinval[3]=HIGH; for(int i=0;i<60;++i){delay(1);loop();} pinval[2]=pinval[3]=LOW; loop(); assert(n==count);
 pinval[2]=pinval[3]=HIGH; for(int i=0;i<60;++i){delay(1);loop();} input="IZIN 1\n"; handleSerial(); inject_at=millis()+100; injected="IZIN 0\n"; doOneCut(); assert(!armed && !busy && giyotin.read()==POS_UP); count=n; pinval[2]=pinval[3]=LOW; loop(); assert(n==count);
}
