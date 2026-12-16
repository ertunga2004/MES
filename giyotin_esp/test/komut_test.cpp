#include <cassert>
#include "../src/komut.h"
int main() {
  assert(komutIzinliMi("IZIN|1|wo=WO-7"));
  assert(komutIzinliMi("IZIN|0")); assert(komutIzinliMi("UST 140"));
  assert(komutIzinliMi("KAYDET")); assert(komutIzinliMi("AYAR?"));
  assert(!komutIzinliMi("HB")); assert(!komutIzinliMi("IZIN|1|wo=x\nSTATUS"));
  assert(!komutIzinliMi("IZIN|1|wo=")); assert(!komutIzinliMi("UST 140\nIZIN|1"));
}
