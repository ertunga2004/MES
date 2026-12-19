#include <cassert>
#include <cstdint>
#include <deque>
#include "../src/kopru_mantik.h"

int main() {
  KopruBekciSaati bekci;
  bekci.kuyrugaAlindi(1000, true, true);
  bekci.kuyrugaAlindi(2000, true, true);
  assert(kopruKomutTaze(true, 1000, 2100, 10000));
  assert(bekci.son() == 2000);
  bekci.kuyrugaAlindi(2500, true, false);
  assert(bekci.son() == 2000);
  KopruIzinPenceresi pencere;
  pencere.yeniBaglanti();
  assert(!pencere.izinKabul(3000)); // ilk loop oncesi gecikmis retained
  pencere.loopBitti(3000);
  assert(!pencere.izinKabul(5999));
  assert(pencere.izinKabul(6000));
  pencere.yeniBaglanti();
  assert(!pencere.izinKabul(9000));
  pencere.loopBitti(UINT32_MAX - 500);
  assert(!pencere.izinKabul(2498));
  assert(pencere.izinKabul(2499));
  assert(!kopruYayinGecerli(false, 4, 4));
  assert(!kopruYayinGecerli(true, 3, 4)); // onceki baglanti
  assert(kopruYayinGecerli(true, 4, 4)); // ilk yeni satir
  assert(!kopruYayinGecerli(true, 0, 4)); // kopukken olusan satir
  std::deque<uint32_t> durumKuyrugu = {0, 3, 4};
  unsigned yayimlanan = 0;
  while (!durumKuyrugu.empty()) {
    uint32_t nesil = durumKuyrugu.front();
    durumKuyrugu.pop_front();
    if (kopruYayinGecerli(true, nesil, 4)) {
      assert(nesil == 4);
      ++yayimlanan;
    }
  }
  assert(yayimlanan == 1);

  assert(!kopruIzinAcmaKabul(1000, 1000));
  assert(!kopruIzinAcmaKabul(3999, 1000));
  assert(kopruIzinAcmaKabul(4000, 1000));
  assert(kopruIzinAcmaKabul(2399, UINT32_MAX - 600));
  assert(kopruKapamaTekrari(false, -1, 1000, 0));
  assert(!kopruKapamaTekrari(false, 0, 1000, 0));
  assert(!kopruKapamaTekrari(true, 1, 1000, 0));
  assert(!kopruKapamaTekrari(false, 1, 999, 0));
  assert(!kopruMesKapamaGonder(0));
  assert(kopruMesKapamaGonder(-1));
  assert(kopruMesKapamaGonder(1));
  assert(!kopruYazilabilir(7, 8));
  assert(kopruYazilabilir(8, 8));
  assert(kopruKapamaGerekli(false, false, 0));
  assert(kopruKapamaGerekli(false, true, 0));
  assert(!kopruKapamaGerekli(true, false, 0));
  assert(kopruKapamaGerekli(true, false, 1));
  assert(!kopruBekciYenile(true, false));
  assert(kopruBekciYenile(true, true));
  assert(!kopruBekciYenile(false, true));
}
