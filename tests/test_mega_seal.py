"""B1.2 / T5: Mega ve ESP32 firmware muhru (D3, D10).

`CPP/mega.cpp` ve `CPP/esp32.cpp`'nin satir sonu normalize edilmis (CRLF -> LF)
SHA-256 degeri sabittir. Muhur 2026-12-11'de `v1-temiz-taban` (a3954c5) uzerinde
alindi; dosyalarin son degisikligi 4f8982b.

Bu test kirilirsa: ya dosya yanlislikla degisti (geri al), ya da bilincli bir
firmware degisikligi var. O durumda ayri karar + ayri PR + sahada 10 dk testi
(plan-haberlesme-fiziksel 3.3) yapilir ve muhur ayni PR'da gerekcesiyle yenilenir.
Yalniz Atolye yeniler.
"""
from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

MUHURLER = {
    "CPP/mega.cpp": "af08eefe5b2c3f1c9e8fecdbccbfe1abdd88abe5bea9b503f488855bc1ec544f",
    "CPP/esp32.cpp": "49ee03d390037107bd8e6ebd9ad3a88b0bcc9fbfc8336694ad7d47ba2dfc404b",
}


def normalize_sha256(path: Path) -> str:
    veri = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(veri).hexdigest()


class MegaSealTests(unittest.TestCase):
    def test_firmware_muhru_degismedi(self) -> None:
        for goreli, beklenen in MUHURLER.items():
            with self.subTest(dosya=goreli):
                self.assertEqual(
                    normalize_sha256(REPO_ROOT / goreli),
                    beklenen,
                    f"{goreli} degisti: firmware sozlesmesi (D10). Bilincli degisiklikse muhru gerekcesiyle yenile.",
                )

    def test_satir_sonu_farki_muhru_bozmaz(self) -> None:
        veri = (REPO_ROOT / "CPP" / "esp32.cpp").read_bytes().replace(b"\r\n", b"\n")
        crlf = veri.replace(b"\n", b"\r\n")
        self.assertEqual(hashlib.sha256(crlf.replace(b"\r\n", b"\n")).hexdigest(), MUHURLER["CPP/esp32.cpp"])


if __name__ == "__main__":
    unittest.main()
