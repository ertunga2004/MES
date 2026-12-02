from dataclasses import replace
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from mes_web.config import AppConfig
from mes_web.conveyor_control import ConveyorCommandError
from mes_web.mqtt_runtime import MqttIngestClient


class ConveyorMqttTests(unittest.TestCase):
    def setUp(self):
        self.config = AppConfig(conveyor_control_enabled=True, mqtt_host="127.0.0.1",
                                mqtt_username="mes", mqtt_password="test")
        self.store = Mock()
        self.mqtt = MqttIngestClient(self.config, self.store)
        self.mqtt.client = Mock()
        self.mqtt.client.publish.return_value.rc = 0
        self.mqtt._mqtt = SimpleNamespace(MQTT_ERR_SUCCESS=0)
        self.control = self.mqtt.conveyor
        self.now = 100.0
        self.control.clock = lambda: self.now
        self.mqtt._on_connect(self.mqtt.client, None, None, 0)

    def receive(self, topic, line, *, retain=False):
        message = SimpleNamespace(topic=self.config.topics[topic], payload=line, retain=retain)
        self.mqtt._on_message(self.mqtt.client, None, message)

    def mega(self, seq, line, *, age=0, retain=False):
        topic = "status" if line.startswith("STATUS") else "logs"
        self.receive(topic, f"MEGA|{line}|BRIDGE_SEQ={seq}|BRIDGE_AGE_MS={age}", retain=retain)

    def publishes(self):
        for call in self.mqtt.client.publish.call_args_list:
            topic, command = call.args
            self.assertEqual(topic, "sau/iot/mega/konveyor/cmd")
            self.assertEqual(call.kwargs, {"qos": 0, "retain": False})
            yield command

    def test_movement_needs_fresh_status_and_a_command_acknowledgement(self):
        self.receive("heartbeat", "online", retain=True)
        self.mega(1, "STATUS|AUTO=0|CONVEYOR=STOP", retain=True)
        self.assertFalse(self.control.board()["esp32Online"])
        self.receive("heartbeat", "ok")
        self.control.tick()
        self.mega(2, "STATUS|AUTO=0|CONVEYOR=STOP", age=5000)
        self.assertFalse(self.control.board()["canStart"])
        self.mega(3, "STATUS|AUTO=0|CONVEYOR=STOP")
        self.assertTrue(self.control.board()["canStart"])
        self.assertEqual(self.control.command("start"), "sent")
        self.assertEqual(self.control.command("start"), "pending")
        self.mega(4, "STATUS|AUTO=1|CONVEYOR=RUN")
        self.assertEqual(self.control.board()["pending"], "start")
        self.mega(5, "AUTO|CMD=START", age=5000)
        self.mega(6, "STATUS|AUTO=1|CONVEYOR=RUN")
        self.assertEqual(self.control.board()["pending"], "start")
        self.mega(7, "AUTO|CMD=START")
        self.mega(8, "STATUS|AUTO=1|CONVEYOR=RUN", retain=True)
        self.assertEqual(self.control.board()["pending"], "start")
        self.mega(9, "STATUS|AUTO=1|CONVEYOR=RUN")
        self.assertEqual(self.control.board()["result"], {"command": "start", "state": "confirmed"})
        self.assertEqual(self.control.command("start"), "already_applied")

        self.assertEqual(self.control.command("stop"), "sent")
        self.assertEqual(self.control.command("stop"), "pending")
        self.mega(10, "AUTO|CMD=STOP")
        self.mega(11, "STATUS|AUTO=0|CONVEYOR=STOP")
        self.assertEqual(self.control.board()["result"], {"command": "stop", "state": "confirmed"})
        self.assertEqual(list(self.publishes()), ["status", "start", "stop"])

    def test_offline_timeout_and_reconnect_never_replay_movement(self):
        self.receive("heartbeat", "boot")
        self.mega(1, "STATUS|AUTO=0|CONVEYOR=STOP")
        self.control.command("start")
        self.now += self.control.COMMAND_TIMEOUT
        self.assertEqual(self.control.board()["result"], {"command": "start", "state": "unconfirmed"})
        self.mega(2, "AUTO|CMD=START")
        self.mega(3, "STATUS|AUTO=1|CONVEYOR=RUN")
        self.assertEqual(self.control.board()["result"]["state"], "unconfirmed")

        self.receive("heartbeat", "offline")
        self.store.clear_heartbeat.assert_called_with(self.config.module_id)
        self.mega(4, "STATUS|AUTO=0|CONVEYOR=STOP")
        self.assertFalse(self.control.board()["megaOnline"])
        with self.assertRaisesRegex(ConveyorCommandError, "ESP32"):
            self.control.command("start")
        self.control.command("stop")
        self.mqtt._on_disconnect(self.mqtt.client, None)
        self.assertFalse(self.control.board()["brokerOnline"])
        self.assertEqual(self.control.board()["result"], {"command": "stop", "state": "unconfirmed"})
        self.mqtt._on_connect(self.mqtt.client, None, None, 0)
        self.receive("heartbeat", "online", retain=True)
        self.mega(1, "STATUS|AUTO=0|CONVEYOR=STOP", retain=True)
        self.control.tick()
        self.assertEqual(list(self.publishes()), ["start", "stop"])
        self.receive("heartbeat", "ok")
        self.control.tick()
        self.assertEqual(list(self.publishes()), ["start", "stop", "status"])

    def test_prior_confirmation_is_discarded_before_new_connection_status(self):
        for interruption in ('broker', 'esp32', 'status_timeout', 'new_mode'):
            with self.subTest(interruption=interruption):
                self.receive('heartbeat', 'boot')
                self.mega(1, 'STATUS|AUTO=0|CONVEYOR=STOP')
                self.assertEqual(self.control.command('start'), 'sent')
                self.mega(2, 'AUTO|CMD=START', age=0)
                self.mega(3, 'STATUS|AUTO=1|CONVEYOR=STOP')
                self.assertEqual(self.control.board()['result'], {'command': 'start', 'state': 'confirmed'})
                self.assertEqual(self.control.board()['motor'], 'stop')

                if interruption == 'broker':
                    self.mqtt._on_disconnect(self.mqtt.client, None)
                    self.mqtt._on_connect(self.mqtt.client, None, None, 0)
                    self.receive('heartbeat', 'ok')
                elif interruption == 'esp32':
                    self.receive('heartbeat', 'boot')
                elif interruption == 'status_timeout':
                    self.now += self.control.STATUS_TIMEOUT
                if interruption != 'new_mode':
                    self.mega(4, 'STATUS|AUTO=1|CONVEYOR=STOP')
                    self.assertIsNone(self.control.board()['result'])
                self.mega(5, 'STATUS|AUTO=0|CONVEYOR=STOP')
                self.assertIsNone(self.control.board()['result'])

    def test_public_broker_cannot_enable_conveyor_controls(self):
        config = AppConfig(conveyor_control_enabled=True, mqtt_username="mes", mqtt_password="test")
        mqtt = MqttIngestClient(config, self.store)
        board = mqtt.conveyor.board()
        self.assertFalse(board["enabled"])
        self.assertFalse(board["canStart"])
        self.assertIn("Genel MQTT brokerında", board["startReason"])
        with self.assertRaisesRegex(ConveyorCommandError, "Genel MQTT brokerında"):
            mqtt.conveyor.command("start")
        self.assertFalse(mqtt.start())
        self.assertIsNone(mqtt.client)

    def test_read_only_session_explains_why_movement_is_unavailable(self):
        mqtt = MqttIngestClient(replace(self.config, command_mode="read_only"), self.store)
        board = mqtt.conveyor.board()
        self.assertFalse(board["canStart"])
        self.assertFalse(board["canStop"])
        self.assertIn("salt okunur", board["startReason"])
        with self.assertRaisesRegex(ConveyorCommandError, "salt okunur"):
            mqtt.conveyor.command("start")
