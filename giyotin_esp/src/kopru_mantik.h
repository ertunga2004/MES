#pragma once
#include <stdint.h>
#include <stddef.h>
#include <atomic>
inline bool kopruIzinAcmaKabul(uint32_t simdi, uint32_t abone) { return (uint32_t)(simdi - abone) >= 1500; }
inline bool kopruKapamaTekrari(bool acik, int nano, uint32_t simdi, uint32_t son) { return !acik && nano != 0 && (uint32_t)(simdi - son) >= 1000; }
inline bool kopruMesKapamaGonder(int nano) { return nano != 0; }
inline bool kopruKapamaGerekli(bool mes, bool acik, int nano) { return !mes || acik || kopruMesKapamaGonder(nano); }
inline bool kopruYazilabilir(size_t yer, size_t uzunluk) { return yer >= uzunluk; }
inline bool kopruBekciYenile(bool izin, bool kuyrukta) { return izin && kuyrukta; }

// Yalniz ag gorevi kullanir; callback ilk mqtt.loop icinde de cagrilabilir.
struct KopruIzinPenceresi {
  bool ilkLoopBitti = false;
  uint32_t baslangic = 0;
  void yeniBaglanti() { ilkLoopBitti = false; }
  void loopBitti(uint32_t simdi) {
    if (!ilkLoopBitti) { baslangic = simdi; ilkLoopBitti = true; }
  }
  bool izinKabul(uint32_t simdi) const {
    return ilkLoopBitti && kopruIzinAcmaKabul(simdi, baslangic);
  }
};
inline bool kopruYayinGecerli(bool bagli, uint32_t satirNesli, uint32_t mevcutNesil) {
  return bagli && satirNesli != 0 && satirNesli == mevcutNesil;
}

// Yalniz ag gorevi zamani degistirir; seri gorev salt okur.
struct KopruBekciSaati {
private:
  std::atomic<uint32_t> deger{0};
public:
  void kuyrugaAlindi(uint32_t zaman, bool izin, bool alindi) {
    if (kopruBekciYenile(izin, alindi)) deger.store(zaman);
  }
  uint32_t son() const { return deger.load(); }
};
inline bool kopruKomutTaze(bool izin, uint32_t alindi, uint32_t simdi,
                           uint32_t sinir) {
  return !izin || (uint32_t)(simdi - alindi) < sinir;
}
