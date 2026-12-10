"""B1.2 / T3: `MqttIngestClient` yonlendirmesini dondurur (D1, D2, D4).

Sahte paho istemcisi ve `SimpleNamespace(topic, payload)` mesajlariyla:
abonelik listesi, her konunun hangi isleyiciye gittigi ve komut yayininin
bayt bayt ayni gitmesi. Beklenen degerler `v1-temiz-taban` kodundan okundu.
"""
from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from mes_web.config import AppConfig
from mes_web.mqtt_runtime import MqttIngestClient

ZAMAN = "2026-01-01T00:00:00.000000Z"
KOK = "sau/iot/mega/konveyor"
MODUL = "konveyor_main"
BEKLENEN_ABONELIKLER = [
    f"{KOK}/status",
    f"{KOK}/logs",
    f"{KOK}/heartbeat",
    f"{KOK}/bridge/status",
    f"{KOK}/tablet/log",
    f"{KOK}/vision/status",
    f"{KOK}/vision/tracks",
    f"{KOK}/vision/heartbeat",
    f"{KOK}/vision/events",
]


class _SahtePahoIstemci:
    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.subscribed: list[str] = []
        self.published: list[tuple[str, object, int, bool]] = []
        self.connect_args: tuple | None = None
        self.loop_started = False
        self.publish_rc = 0

    def enable_logger(self) -> None:
        pass

    def connect_async(self, host, port, keepalive) -> None:
        self.connect_args = (host, port, keepalive)

    def loop_start(self) -> None:
        self.loop_started = True

    def loop_stop(self) -> None:
        self.loop_started = False

    def disconnect(self) -> None:
        pass

    def subscribe(self, topic) -> None:
        self.subscribed.append(topic)

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))
        return SimpleNamespace(rc=self.publish_rc)


def _sahte_paho_modulu() -> types.ModuleType:
    modul = types.ModuleType("paho.mqtt.client")
    modul.Client = _SahtePahoIstemci
    modul.CallbackAPIVersion = SimpleNamespace(VERSION2="V2")
    modul.MQTT_ERR_SUCCESS = 0
    return modul


def _mesaj(konu: str, yuk) -> SimpleNamespace:
    return SimpleNamespace(topic=konu, payload=yuk)


class MqttIngestRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = AppConfig(mqtt_client_id="test-istemci", mqtt_host="127.0.0.1", mqtt_port=1883, mqtt_keepalive=60)
        self.store = MagicMock(name="store")
        self.excel = MagicMock(name="excel_sink")
        self.oee = MagicMock(name="oee_state_manager")
        self.oee.read_state.return_value = {"durum": "x"}
        self.oee.apply_mega_log.return_value = False
        self.oee.apply_tablet_fault_log.return_value = False
        self.oee.apply_vision_status.return_value = False
        self.oee.apply_vision_tracks.return_value = False
        self.oee.apply_vision_heartbeat.return_value = False
        self.oee.apply_vision_event.return_value = {"changed": False, "publish_command": None, "item_id": "", "payload": "p"}
        self.client = MqttIngestClient(self.config, self.store, excel_sink=self.excel, oee_state_manager=self.oee)
        zaman_yamasi = patch("mes_web.mqtt_runtime.utc_now_text", return_value=ZAMAN)
        zaman_yamasi.start()
        self.addCleanup(zaman_yamasi.stop)

    def _bagla(self) -> _SahtePahoIstemci:
        paho = _SahtePahoIstemci()
        self.client.client = paho
        self.client._mqtt = _sahte_paho_modulu()
        self.client.connected = True
        return paho

    def _gonder(self, konu: str, yuk) -> None:
        self.client._on_message(None, None, _mesaj(konu, yuk))

    # --- baglanti ve abonelik -------------------------------------------------

    def test_start_sahte_paho_ile_kimlik_ve_adres(self) -> None:
        paket = types.ModuleType("paho")
        alt = types.ModuleType("paho.mqtt")
        modul = _sahte_paho_modulu()
        paket.mqtt = alt
        alt.client = modul
        with patch.dict(sys.modules, {"paho": paket, "paho.mqtt": alt, "paho.mqtt.client": modul}):
            self.assertTrue(self.client.start())
        paho = self.client.client
        self.assertIsInstance(paho, _SahtePahoIstemci)
        self.assertEqual(paho.args, ("V2",))
        self.assertEqual(paho.kwargs, {"client_id": "test-istemci"})
        self.assertEqual(paho.connect_args, ("127.0.0.1", 1883, 60))
        self.assertTrue(paho.loop_started)
        self.assertEqual(paho.on_connect, self.client._on_connect)
        self.assertEqual(paho.on_message, self.client._on_message)
        self.assertEqual(paho.on_disconnect, self.client._on_disconnect)

    def test_on_connect_tam_dokuz_konuya_abone_olur_cmd_ve_joker_yok(self) -> None:
        paho = _SahtePahoIstemci()
        self.client._on_connect(paho, None, {}, 0)
        self.assertEqual(paho.subscribed, BEKLENEN_ABONELIKLER)
        self.assertNotIn(f"{KOK}/cmd", paho.subscribed)
        self.assertFalse(any("#" in konu or "+" in konu for konu in paho.subscribed))
        self.assertTrue(self.client.connected)
        self.store.set_mqtt_connection.assert_called_with(True)

    def test_on_connect_basarisizsa_abone_olmaz(self) -> None:
        paho = _SahtePahoIstemci()
        self.client._on_connect(paho, None, {}, SimpleNamespace(value=5))
        self.assertEqual(paho.subscribed, [])
        self.assertFalse(self.client.connected)
        self.store.set_mqtt_connection.assert_called_with(False)

    def test_on_disconnect_baglantiyi_kapatir(self) -> None:
        self.client.connected = True
        self.client._on_disconnect(None, None)
        self.assertFalse(self.client.connected)
        self.store.set_mqtt_connection.assert_called_with(False)

    # --- konu -> isleyici -----------------------------------------------------

    def test_status_yalniz_apply_status_line(self) -> None:
        self._gonder(f"{KOK}/status", b"MEGA|STATUS|AUTO=1")
        self.store.apply_status_line.assert_called_once_with(MODUL, "MEGA|STATUS|AUTO=1", received_at=ZAMAN)
        self.oee.apply_mega_log.assert_not_called()
        self.excel.record_mega_log.assert_not_called()

    def test_logs_store_excel_ve_oee_zinciri(self) -> None:
        satir = "MEGA|AUTO|EVENT=PICKPLACE_DONE|ITEM_ID=7|COLOR=RED"
        self._gonder(f"{KOK}/logs", satir.encode("utf-8"))
        self.store.apply_log_line.assert_called_once_with(MODUL, satir, topic=f"{KOK}/logs", received_at=ZAMAN)
        self.excel.record_mega_log.assert_called_once_with(satir, ZAMAN)
        self.oee.apply_mega_log.assert_called_once_with(satir, ZAMAN)
        self.store.refresh_oee_runtime_state.assert_not_called()
        self.excel.record_work_order_state.assert_not_called()

    def test_logs_oee_degisince_yenile_ve_is_emri_durumu_yaz(self) -> None:
        self.oee.apply_mega_log.return_value = True
        self._gonder(f"{KOK}/logs", "MEGA|AUTO|QUEUE=ENQ|ITEM_ID=1")
        self.store.refresh_oee_runtime_state.assert_called_once_with(MODUL, force=True)
        self.excel.record_work_order_state.assert_called_once_with({"durum": "x"}, ZAMAN)

    def test_heartbeat_yuke_bakmaz(self) -> None:
        for yuk in (b"online", b"boot", b"ok", b"offline"):
            self._gonder(f"{KOK}/heartbeat", yuk)
        self.assertEqual(self.store.apply_heartbeat.call_args_list, [call(MODUL, received_at=ZAMAN)] * 4)

    def test_bridge_status(self) -> None:
        self._gonder(f"{KOK}/bridge/status", "ESP32|BRIDGE|QUEUE=0")
        self.store.apply_bridge_status.assert_called_once_with(MODUL, "ESP32|BRIDGE|QUEUE=0", received_at=ZAMAN)

    def test_tablet_log(self) -> None:
        self.oee.apply_tablet_fault_log.return_value = True
        self._gonder(f"{KOK}/tablet/log", "x|Tablet|Ariza|K:V")
        self.oee.apply_tablet_fault_log.assert_called_once_with("x|Tablet|Ariza|K:V", ZAMAN)
        self.store.refresh_oee_runtime_state.assert_called_once_with(MODUL, force=True)
        self.store.apply_tablet_log.assert_called_once_with(MODUL, "x|Tablet|Ariza|K:V", received_at=ZAMAN)
        self.excel.record_tablet_log.assert_called_once_with("x|Tablet|Ariza|K:V", ZAMAN)

    def test_vision_status_tracks_heartbeat(self) -> None:
        for alt, store_ad, oee_ad in (
            ("vision/status", "apply_vision_status", "apply_vision_status"),
            ("vision/tracks", "apply_vision_tracks", "apply_vision_tracks"),
            ("vision/heartbeat", "apply_vision_heartbeat", "apply_vision_heartbeat"),
        ):
            with self.subTest(konu=alt):
                self._gonder(f"{KOK}/{alt}", "{}")
                getattr(self.store, store_ad).assert_called_once_with(MODUL, "{}", received_at=ZAMAN)
                getattr(self.oee, oee_ad).assert_called_once_with("{}", ZAMAN)

    def test_vision_event_erken_alma_komutu_yayinlar(self) -> None:
        paho = self._bagla()
        self.oee.apply_vision_event.return_value = {
            "changed": True,
            "publish_command": "epick 12",
            "item_id": "12",
            "payload": {"event": "x"},
        }
        self._gonder(f"{KOK}/vision/events", '{"event":"x"}')
        self.store.apply_vision_event.assert_called_once_with(MODUL, {"event": "x"}, received_at=ZAMAN)
        self.excel.record_vision_event.assert_called_once_with({"event": "x"}, ZAMAN)
        self.assertEqual(paho.published, [(f"{KOK}/cmd", "epick 12", 0, False)])
        self.store.append_system_log.assert_called_once_with(
            MODUL,
            "SYSTEM|VISION|EARLY_PICK_REQUEST_SENT|ITEM_ID=12|COMMAND=epick 12",
            topic="local/vision",
            received_at=ZAMAN,
        )
        self.oee.apply_early_pick_request.assert_called_once_with("12", ZAMAN)
        self.excel.record_early_pick_request.assert_called_once_with("12", ZAMAN)

    def test_cmd_ve_bilinmeyen_konu_hicbir_isleyiciye_gitmez(self) -> None:
        for konu in (f"{KOK}/cmd", f"{KOK}/bilinmeyen", "sau/iot/giyotin/evt"):
            self._gonder(konu, "start")
        self.assertEqual(self.store.mock_calls, [])
        self.assertEqual(self.excel.mock_calls, [])
        self.assertEqual(self.oee.mock_calls, [])

    def test_bayt_yuk_utf8_cozulur_bozuk_bayt_degistirilir(self) -> None:
        self._gonder(f"{KOK}/bridge/status", b"ESP32|BRIDGE|\xff")
        self.store.apply_bridge_status.assert_called_once_with(MODUL, "ESP32|BRIDGE|�", received_at=ZAMAN)

    # --- komut yayini ---------------------------------------------------------

    def test_publish_command_bayt_bayt_ayni_qos0_retain_yok(self) -> None:
        paho = self._bagla()
        for komut in ("start", "stop", "cal x", "speed 180", "epick 5"):
            self.client.publish_command(komut)
        self.assertEqual(
            paho.published,
            [(f"{KOK}/cmd", komut, 0, False) for komut in ("start", "stop", "cal x", "speed 180", "epick 5")],
        )

    def test_publish_command_hatalari(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "MQTT_UNAVAILABLE"):
            self.client.publish_command("start")
        paho = self._bagla()
        self.client.connected = False
        with self.assertRaisesRegex(RuntimeError, "MQTT_OFFLINE"):
            self.client.publish_command("start")
        self.client.connected = True
        paho.publish_rc = 4
        with self.assertRaisesRegex(RuntimeError, "MQTT_PUBLISH_FAILED"):
            self.client.publish_command("start")


if __name__ == "__main__":
    unittest.main()
