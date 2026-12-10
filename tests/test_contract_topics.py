"""B1.2 / T1: konveyor MQTT sozlesmesini dondurur (D1, D2, D4, D6, D11).

Beklenen degerler 2026-12-11'de `v1-temiz-taban` kodundan okundu. Bu dosyadaki
bir literal degisiyorsa sozlesme degisiyor demektir: ayri karar, ayri PR,
sahada 10 dk testi ve Mega muhrunun yenilenmesi gerekir (plan-haberlesme-fiziksel 2).
Testi gecirmek icin kodu ya da beklenen degeri "duzeltmek" yasak.
"""
from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from mes_web.config import ALLOWED_PRESET_COMMANDS, AppConfig

REPO_ROOT = Path(__file__).resolve().parents[1]

BEKLENEN_KOK = "sau/iot/mega/konveyor"
BEKLENEN_KONULAR = {
    "status": "sau/iot/mega/konveyor/status",
    "logs": "sau/iot/mega/konveyor/logs",
    "heartbeat": "sau/iot/mega/konveyor/heartbeat",
    "bridge_status": "sau/iot/mega/konveyor/bridge/status",
    "tablet_log": "sau/iot/mega/konveyor/tablet/log",
    "command": "sau/iot/mega/konveyor/cmd",
    "vision_status": "sau/iot/mega/konveyor/vision/status",
    "vision_tracks": "sau/iot/mega/konveyor/vision/tracks",
    "vision_heartbeat": "sau/iot/mega/konveyor/vision/heartbeat",
    "vision_events": "sau/iot/mega/konveyor/vision/events",
}
BEKLENEN_PRESETLER = (
    "start",
    "stop",
    "rev",
    "status",
    "q",
    "pickplace",
    "__reset_counts__",
    "cal x",
    "cal k",
    "cal s",
    "cal m",
)


class MesKonuSozlesmesiTests(unittest.TestCase):
    def test_varsayilan_kok_ve_modul(self) -> None:
        config = AppConfig()
        self.assertEqual(config.topic_root, BEKLENEN_KOK)
        self.assertEqual(config.module_id, "konveyor_main")

    def test_konu_sozlugu_harf_harf_ayni(self) -> None:
        topics = AppConfig().topics
        self.assertEqual(topics, BEKLENEN_KONULAR)
        self.assertEqual(list(topics), list(BEKLENEN_KONULAR), "anahtar sirasi abone olma sirasini belirler")

    def test_from_env_varsayilani_ayni_konulari_uretir(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MES_WEB_TOPIC_ROOT", None)
            self.assertEqual(AppConfig.from_env().topics, BEKLENEN_KONULAR)

    def test_kok_degisince_butun_konular_yeni_kokun_altinda(self) -> None:
        with patch.dict(os.environ, {"MES_WEB_TOPIC_ROOT": "deneme/kok/"}, clear=False):
            topics = AppConfig.from_env().topics
        self.assertEqual(topics["command"], "deneme/kok/cmd")
        for anahtar, konu in BEKLENEN_KONULAR.items():
            self.assertEqual(topics[anahtar], "deneme/kok/" + konu[len(BEKLENEN_KOK) + 1 :])

    def test_konularda_joker_yok(self) -> None:
        for konu in AppConfig().topics.values():
            self.assertNotIn("#", konu)
            self.assertNotIn("+", konu)

    def test_izinli_preset_listesi_sira_dahil_ayni(self) -> None:
        self.assertEqual(ALLOWED_PRESET_COMMANDS, BEKLENEN_PRESETLER)
        self.assertEqual(AppConfig().allowed_presets, BEKLENEN_PRESETLER)
        self.assertEqual(AppConfig.from_env().allowed_presets, BEKLENEN_PRESETLER)

    def test_mes_istemci_kimligi_bicimi(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MES_WEB_MQTT_CLIENT_ID", None)
            self.assertRegex(AppConfig.from_env().mqtt_client_id, r"^mes-web-live-[A-Za-z0-9_-]+-\d+$")


class Esp32KonuSozlesmesiTests(unittest.TestCase):
    """`CPP/esp32.cpp` metin olarak okunur (derlenmez): konu, retained ve heartbeat duzeni."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.kaynak = (REPO_ROOT / "CPP" / "esp32.cpp").read_text(encoding="utf-8")

    def _sabit(self, ad: str) -> str:
        eslesme = re.search(rf'const char\*\s+{ad}\s*=\s*"([^"]*)"', self.kaynak)
        self.assertIsNotNone(eslesme, f"{ad} bulunamadi")
        return eslesme.group(1)

    def test_firmware_konulari_mes_konulariyla_ayni(self) -> None:
        self.assertEqual(self._sabit("TOPIC_ROOT"), BEKLENEN_KOK + "/")
        self.assertEqual(self._sabit("TOPIC_CMD"), BEKLENEN_KONULAR["command"])
        self.assertEqual(self._sabit("TOPIC_STATUS"), BEKLENEN_KONULAR["status"])
        self.assertEqual(self._sabit("TOPIC_LOGS"), BEKLENEN_KONULAR["logs"])
        self.assertEqual(self._sabit("TOPIC_HEARTBEAT"), BEKLENEN_KONULAR["heartbeat"])
        self.assertEqual(self._sabit("TOPIC_LWT"), BEKLENEN_KONULAR["heartbeat"])
        self.assertEqual(self._sabit("TOPIC_BRIDGE"), BEKLENEN_KONULAR["bridge_status"])

    def test_status_retained_logs_degil(self) -> None:
        self.assertIn('const bool retained = line.startsWith("MEGA|STATUS|");', self.kaynak)
        self.assertIn("const char* topic = retained ? TOPIC_STATUS : TOPIC_LOGS;", self.kaynak)
        self.assertIn("client.publish(topic, line.c_str(), retained)", self.kaynak)

    def test_bridge_status_retained(self) -> None:
        self.assertIn("client.publish(TOPIC_BRIDGE, payload.c_str(), true);", self.kaynak)

    def test_heartbeat_duzeni(self) -> None:
        self.assertIn('const char* willMsg = "offline";', self.kaynak)
        self.assertRegex(self.kaynak, r"client\.connect\(\s*clientId\.c_str\(\),\s*TOPIC_LWT,\s*0,\s*true,\s*willMsg\s*\)")
        self.assertIn('client.publish(TOPIC_HEARTBEAT, "online", true);', self.kaynak)
        self.assertIn('client.publish(TOPIC_HEARTBEAT, "boot", false);', self.kaynak)
        self.assertIn('client.publish(TOPIC_HEARTBEAT, "ok", false);', self.kaynak)
        self.assertIn("client.subscribe(TOPIC_CMD);", self.kaynak)

    def test_seri_hat_ve_istemci_kimligi(self) -> None:
        self.assertIn("constexpr uint32_t MEGA_BAUD = 57600;", self.kaynak)
        self.assertIn("constexpr int MEGA_RX_PIN = 16;", self.kaynak)
        self.assertIn("constexpr int MEGA_TX_PIN = 17;", self.kaynak)
        self.assertIn("Serial2.begin(MEGA_BAUD, SERIAL_8N1, MEGA_RX_PIN, MEGA_TX_PIN);", self.kaynak)
        self.assertIn('clientId = "ESP32_" + String((uint32_t)ESP.getEfuseMac(), HEX);', self.kaynak)
        mega = (REPO_ROOT / "CPP" / "mega.cpp").read_text(encoding="utf-8")
        self.assertIn("Serial1.begin(57600);", mega)


if __name__ == "__main__":
    unittest.main()
