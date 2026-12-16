#ifndef GIYOTIN_MANTIK_H
#define GIYOTIN_MANTIK_H
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

enum Tip { GECERSIZ, HB, IZIN, ARM, DISARM, UST, ALT, HIZ, KAYDET, AYAR, VARSAYILAN, STATUS };
struct Komut { Tip tip; long deger; };
inline Komut komut_coz(char *satir) {
  for (char *p=satir; *p; ++p) *p=(char)toupper((unsigned char)*p);
  char *save=0, *ad=strtok_r(satir," |\r\t",&save); if (!ad) return {GECERSIZ,0};
  if (!strcmp(ad,"HB")) return {HB,0};
  if (!strcmp(ad,"ARM")) return {ARM,1};
  if (!strcmp(ad,"DISARM")) return {DISARM,0};
  if (!strcmp(ad,"KAYDET")) return {KAYDET,0};
  if (!strcmp(ad,"AYAR?")) return {AYAR,0};
  if (!strcmp(ad,"VARSAYILAN")) return {VARSAYILAN,0};
  if (!strcmp(ad,"STATUS")) return {STATUS,0};
  Tip tip=!strcmp(ad,"IZIN")?IZIN:!strcmp(ad,"UST")?UST:!strcmp(ad,"ALT")?ALT:!strcmp(ad,"HIZ")?HIZ:GECERSIZ;
  if (tip==GECERSIZ) return {tip,0};
  char *s=strtok_r(0," |\r\t",&save); if (!s || !*s) return {tip==IZIN?GECERSIZ:tip,-1};
  long n=0; for (char *p=s; *p; ++p) { if (*p<'0'||*p>'9') return {tip==IZIN?GECERSIZ:tip,-1}; if (n>10000) return {tip==IZIN?GECERSIZ:tip,-1}; n=n*10+(*p-'0'); }
  if (tip==IZIN && n>1) return {GECERSIZ,0};
  return {tip,n};
}
constexpr uint32_t HB_SURE_MS=4000;
inline bool hb_kayip(bool izin,uint32_t now,uint32_t son) { return izin && uint32_t(now-son)>=HB_SURE_MS; }
inline bool ayar_gecerli(long u,long a,long h) { return u>=0 && u<=180 && a>=0 && a<=180 && labs(u-a)>=10 && h>=60 && h<=600; }
struct Ayar { uint16_t sihir; uint8_t surum,ust,alt; uint16_t hiz; uint8_t toplam; };
inline uint8_t ayar_toplam(const Ayar &a) { return uint8_t((a.sihir&255)+(a.sihir>>8)+a.surum+a.ust+a.alt+(a.hiz&255)+(a.hiz>>8)); }
inline bool ayar_kaydi_gecerli(const Ayar &a) { return a.sihir==0x4759 && a.surum==1 && a.toplam==ayar_toplam(a) && ayar_gecerli(a.ust,a.alt,a.hiz); }
struct IkiEl {
  bool hazir=false, once1=false, once2=false, bekle=false; uint32_t birakma=0, ilk=0;
  bool guncelle(bool b1,bool b2,uint32_t simdi) {
    if (!b1 && !b2) { if (!bekle) { birakma=simdi; bekle=true; } if (uint32_t(simdi-birakma)>=50) hazir=true; }
    else { bekle=false; if (hazir) {
      if ((b1&&!once1&&!b2)||(b2&&!once2&&!b1)) ilk=simdi;
      if (b1&&b2 && (!once1||!once2)) { bool ok=(!once1&&!once2)||uint32_t(simdi-ilk)<=500; hazir=false; once1=b1; once2=b2; return ok; }
    }}
    once1=b1; once2=b2; return false;
  }
};
#endif
