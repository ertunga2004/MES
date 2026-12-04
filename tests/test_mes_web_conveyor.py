from dataclasses import replace
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mes_web.config import AppConfig
from mes_web.conveyor_control import ConveyorCommandError
from mes_web.mqtt_runtime import MqttIngestClient
from mes_web.store import DashboardStore


class ConveyorMqttTests(unittest.TestCase):
    def setUp(self):
        self.config = AppConfig(conveyor_control_enabled=True)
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

    def bridge(self, *, uptime=1000, queue=0, retain=False):
        self.receive("bridge_status", f"ESP32|BRIDGE|QUEUE={queue}|UPTIME_MS={uptime}|WIFI=1|MQTT=1", retain=retain)

    def mega(self, seq, line, *, age=None, rx=None, retain=False):
        topic = "status" if line.startswith("STATUS") else "logs"
        payload = f"MEGA|{line}|BRIDGE_SEQ={seq}|BRIDGE_RX_MS={rx if rx is not None else 1000 + seq}"
        if age is not None:
            payload += f"|BRIDGE_AGE_MS={age}"
        self.receive(topic, payload, retain=retain)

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
        self.bridge(retain=True)
        self.bridge(queue=2)
        self.mega(200, "STATUS|AUTO=0|CONVEYOR=STOP", rx=900)
        self.assertFalse(self.control.board()["canStart"])
        self.bridge()
        self.control.tick()
        self.mega(2, "STATUS|AUTO=0|CONVEYOR=STOP", age=5000)
        self.assertFalse(self.control.board()["canStart"])
        self.mega(3, "STATUS|AUTO=0|CONVEYOR=STOP")
        self.assertTrue(self.control.board()["canStart"])
        self.assertEqual(self.control.command("start"), "sent")
        self.assertEqual(self.control.command("start"), "pending")
        self.mega(200, "AUTO|CMD=START|STATE=SEARCHING", rx=950)
        self.mega(201, "STATUS|AUTO=1|CONVEYOR=RUN", rx=951)
        self.mega(3, "AUTO|CMD=START|STATE=SEARCHING")
        self.mega(3, "STATUS|AUTO=1|CONVEYOR=RUN")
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
        self.bridge()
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
        self.bridge(uptime=1100, queue=1)
        self.mega(5, "AUTO|CMD=STOP|STATE=STOPPED", rx=1098)
        self.mega(6, "STATUS|AUTO=0|CONVEYOR=STOP", rx=1099)
        self.assertFalse(self.control.board()["megaOnline"])
        self.bridge(uptime=1101)
        self.mega(6, "STATUS|AUTO=0|CONVEYOR=STOP", rx=1099)
        self.assertFalse(self.control.board()["megaOnline"])
        self.control.tick()
        self.assertEqual(list(self.publishes()), ["start", "stop", "status"])
        self.mega(7, "STATUS|AUTO=0|CONVEYOR=STOP", rx=1102)
        self.assertTrue(self.control.board()["canStart"])
        self.assertEqual(self.control.board()["result"]["state"], "unconfirmed")

    def test_higher_sequence_ack_from_before_command_does_not_confirm(self):
        self.bridge()
        self.mega(1, "STATUS|AUTO=0|CONVEYOR=STOP", rx=1001)
        self.bridge(uptime=1020)
        self.control.command("start")
        self.mega(2, "AUTO|CMD=START|STATE=SEARCHING", rx=1017)
        self.mega(3, "STATUS|AUTO=1|CONVEYOR=RUN", rx=1021)
        self.assertEqual(self.control.board()["pending"], "start")
        self.mega(4, "AUTO|CMD=START|STATE=RESUME", rx=1022)
        self.mega(5, "STATUS|AUTO=1|CONVEYOR=RUN", rx=1023)
        self.assertEqual(self.control.board()["result"], {"command": "start", "state": "confirmed"})

    def test_prior_confirmation_is_discarded_before_new_connection_status(self):
        for interruption in ('broker', 'esp32', 'status_timeout', 'new_mode'):
            with self.subTest(interruption=interruption):
                self.receive('heartbeat', 'boot')
                self.bridge()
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
                    self.bridge()
                elif interruption == 'esp32':
                    self.receive('heartbeat', 'boot')
                    self.bridge()
                elif interruption == 'status_timeout':
                    self.now += self.control.STATUS_TIMEOUT
                if interruption != 'new_mode':
                    self.mega(4, 'STATUS|AUTO=1|CONVEYOR=STOP')
                    self.assertIsNone(self.control.board()['result'])
                self.mega(5, 'STATUS|AUTO=0|CONVEYOR=STOP')
                self.assertIsNone(self.control.board()['result'])

    def test_project_broker_connects_without_credentials_and_has_no_host_specific_rejection(self):
        for config in (self.config, replace(self.config, mqtt_username="test-user", mqtt_password="test-password")):
            with self.subTest(auth=bool(config.mqtt_username)), patch("paho.mqtt.client.Client") as make_client:
                mqtt = MqttIngestClient(config, self.store)
                self.assertTrue(mqtt.conveyor.board()["enabled"])
                self.assertTrue(mqtt.start())
                client = make_client.return_value
                client.connect_async.assert_called_once_with("broker.emqx.io", 1883, config.mqtt_keepalive)
                self.assertEqual(client.username_pw_set.called, bool(config.mqtt_username))

    def test_main_status_still_updates_conveyor_and_robot_telemetry(self):
        store = DashboardStore(self.config)
        self.mqtt.store = store
        self.mqtt._on_connect(self.mqtt.client, None, None, 0)
        self.bridge()
        self.mega(1, "STATUS|AUTO=1|STATE=RUN|CONVEYOR=RUN|ROBOT=WAIT_ARM|LAST=KIRMIZI|DIR=FWD|"
                     "PWM=255|TRAVEL_MS=1234|LIM22=0|LIM23=1|STEP=1|STEP_HOLD=0|STEP_US=800|QUEUE=3|STOP_REQ=0")
        snapshot = store.get_dashboard_snapshot(self.config.module_id)
        system, hardware = snapshot["system_status"], snapshot["hardware_status"]
        self.assertEqual((system["conveyor_state"], system["robot_state"], hardware["pwm"], hardware["step_us"]),
                         ("run", "wait_arm", 255, 800))

    def test_read_only_session_explains_why_movement_is_unavailable(self):
        mqtt = MqttIngestClient(replace(self.config, command_mode="read_only"), self.store)
        board = mqtt.conveyor.board()
        self.assertFalse(board["canStart"])
        self.assertFalse(board["canStop"])
        self.assertIn("salt okunur", board["startReason"])
        with self.assertRaisesRegex(ConveyorCommandError, "salt okunur"):
            mqtt.conveyor.command("start")
