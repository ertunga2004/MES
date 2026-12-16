"""B4.4: Windows ve macOS başlatıcılarının SİM ayarlarını metinden denetle."""

from pathlib import Path
import unittest


BASLATICILAR = Path(__file__).resolve().parents[1] / "Baslaticilar"

SIM_AYARLARI = {
    "KIP": "sim",
    "HOST": "127.0.0.1",
    "MQTT_HOST": "broker.emqx.io",
    "MQTT_PORT": "1883",
    "TOPIC_ROOT": "sau/iot/sim/mega/konveyor",
    "GIYOTIN_KOK": "sau/iot/sim/giyotin",
    "GIYOTIN_IZIN": "acik",
    "COMMAND_MODE": "read_only",
    "PUBLISH_ENABLED": "false",
    "WORK_ORDER_SOURCE": "file",
}

SIM_DOSYALARI = {
    "OEE_RUNTIME_STATE_PATH": "oee_runtime_state.json",
    "EXCEL_WORKBOOK_PATH": "MES_SIM.xlsx",
    "FERP_EXPORT_PENDING_DIR": "ferp_exports/pending",
    "FERP_EXPORT_EXAMPLES_DIR": "ferp_exports/examples/ferp_xls_seeded",
}


class SimAyrimTests(unittest.TestCase):
    def sim_satirlari(self, dosya, baslangic, son):
        metin = (BASLATICILAR / dosya).read_text(encoding="utf-8")
        once, ayirac, sonrasi = metin.partition(baslangic)
        self.assertTrue(ayirac, f"{dosya}: SİM kipi bulunamadı")
        blok, ayirac, kalan = sonrasi.partition(son)
        self.assertTrue(ayirac, f"{dosya}: SİM bloğu tamamlanmamış")
        for deger in ("sau/iot/sim/", "logs/sim", "logs\\sim"):
            self.assertNotIn(deger, once + kalan)
        return {satir.strip() for satir in blok.splitlines()}

    def test_macos_sim_ayarlari(self):
        satirlar = self.sim_satirlari(
            "MES Web.command", 'if [ "$MODE" = "Sim" ]; then\n', "\nfi\n"
        )
        for satir in (
            "PORT=8090",
            'export MES_WEB_PORT="$PORT"',
            'SIM_DIR="$REPO_ROOT/logs/sim"',
            'mkdir -p "$SIM_DIR/ferp_exports/pending"',
        ):
            self.assertIn(satir, satirlar)
        for ayar, deger in SIM_AYARLARI.items():
            with self.subTest(ayar=ayar):
                self.assertIn(f"export MES_WEB_{ayar}={deger}", satirlar)
        for ayar, dosya in SIM_DOSYALARI.items():
            with self.subTest(ayar=ayar):
                self.assertIn(f'export MES_WEB_{ayar}="$SIM_DIR/{dosya}"', satirlar)

    def test_windows_sim_ayarlari(self):
        satirlar = self.sim_satirlari(
            "ps1/Start-MesKip.ps1", "if ($Mode -eq 'Sim') {\n", "\n}\n"
        )
        for satir in (
            "$Port = 8090",
            "$env:MES_WEB_PORT = [string]$Port",
            "$simDir = Join-Path $projectRoot 'logs\\sim'",
            r"New-Item -ItemType Directory -Force -Path (Join-Path $simDir 'ferp_exports\pending') | Out-Null",
        ):
            self.assertIn(satir, satirlar)
        for ayar, deger in SIM_AYARLARI.items():
            with self.subTest(ayar=ayar):
                self.assertIn(f"$env:MES_WEB_{ayar} = '{deger}'", satirlar)
        for ayar, dosya in SIM_DOSYALARI.items():
            with self.subTest(ayar=ayar):
                dosya = dosya.replace("/", "\\")
                self.assertIn(f"$env:MES_WEB_{ayar} = Join-Path $simDir '{dosya}'", satirlar)
