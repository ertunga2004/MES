#include <cassert>
#include <cstdint>
#include "../src/kopru_mantik.h"

int main() {
  assert(!kopruIzinAcmaKabul(1000, 1000));
  assert(!kopruIzinAcmaKabul(2499, 1000));
  assert(kopruIzinAcmaKabul(2500, 1000));
  assert(kopruIzinAcmaKabul(1000, UINT32_MAX - 600));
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
