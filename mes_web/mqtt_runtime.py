from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from .config import AppConfig
from .conveyor_control import ConveyorControl
from .oee_state import OeeRuntimeStateManager
from .parsers import parse_bridge_status_line, parse_mega_event_from_log
from .store import DashboardStore, utc_now_text

if TYPE_CHECKING:
    from .excel_runtime import ExcelRuntimeSink


class MqttIngestClient:
    def __init__(
        self,
        config: AppConfig,
        store: DashboardStore,
        *,
        excel_sink: "ExcelRuntimeSink | None" = None,
        oee_state_manager: OeeRuntimeStateManager | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.excel_sink = excel_sink
        self.oee_state_manager = oee_state_manager
        self._mqtt: Any | None = None
        self.client: Any | None = None
        self.connected = False
        self.giyotin = None
        self.conveyor = ConveyorControl(config, self.publish_command)

    def _record_work_order_state(self, received_at: str) -> None:
        if self.excel_sink is None or self.oee_state_manager is None:
            return
        self.excel_sink.record_work_order_state(self.oee_state_manager.read_state(), received_at)

    def _link_camera_output(self, payload):
        parsed = parse_mega_event_from_log(payload)
        if not parsed or parsed['event_type'] not in {'pick_released', 'pickplace_done'}:
            return
        item_id, measure_id = parsed['item_id'], parsed['measure_id']
        if not item_id or not measure_id:
            return
        items = self.oee_state_manager.read_state().get('itemsById', {})
        matching = [row for row in items.values() if row.get('item_id') == item_id and row.get('measure_id') == measure_id and row.get('completed_at')]
        if len(matching) == 1:
            item = matching[0]
            try:
                self.store.journal.link_camera(item_id, measure_id, item.get('work_order_id'), item.get('classification'),
                                               item.get('detected_at') or item.get('queued_at'), item['completed_at'])
            except (OSError, sqlite3.Error):
                self.store.report_journal_error()

    def start(self) -> bool:
        if not self.config.mqtt_host.strip():
            self.store.set_mqtt_connection(False)
            return False
        try:
            import paho.mqtt.client as mqtt
        except ModuleNotFoundError:
            self.store.set_mqtt_connection(False)
            return False

        self._mqtt = mqtt
        try:
            callback_api = getattr(mqtt, "CallbackAPIVersion", None)
            if callback_api is not None:
                self.client = mqtt.Client(callback_api.VERSION2, client_id=self.config.mqtt_client_id)
            else:
                self.client = mqtt.Client(client_id=self.config.mqtt_client_id)
        except TypeError:
            self.client = mqtt.Client(client_id=self.config.mqtt_client_id)

        self.client.enable_logger()
        if self.config.mqtt_username:
            self.client.username_pw_set(self.config.mqtt_username, self.config.mqtt_password)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.connect_async(self.config.mqtt_host, self.config.mqtt_port, self.config.mqtt_keepalive)
        self.client.loop_start()
        return True

    def stop(self) -> None:
        if self.client is None:
            return
        try:
            self.client.disconnect()
        finally:
            self.client.loop_stop()
            self.connected = False
            self.conveyor.broker_connection(False)
            self.store.set_mqtt_connection(False)

    def _on_connect(self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        del userdata, flags, properties
        success = getattr(reason_code, "value", reason_code) == 0
        self.connected = bool(success)
        self.conveyor.broker_connection(self.connected)
        self.store.set_mqtt_connection(self.connected)
        if not self.connected:
            return
        for topic_name, topic in self.config.topics.items():
            if topic_name == "command":
                continue
            client.subscribe(topic)
        if self.giyotin is not None:
            for topic in self.config.giyotin_topics:
                client.subscribe(topic)

    def _on_disconnect(
        self,
        client: Any,
        userdata: Any,
        disconnect_flags: Any = None,
        reason_code: Any = 0,
        properties: Any = None,
    ) -> None:
        del client, userdata, disconnect_flags, reason_code, properties
        self.connected = False
        self.conveyor.broker_connection(False)
        self.store.set_mqtt_connection(False)
        self.store.clear_heartbeat(self.config.module_id)
        if self.giyotin is not None:
            self.giyotin.disconnect()

    def _decode(self, payload: Any) -> str:
        if isinstance(payload, bytes):
            return payload.decode("utf-8", errors="replace")
        return str(payload)

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        del client, userdata
        topic = str(message.topic)
        payload = self._decode(message.payload)
        module_id = self.config.module_id
        topics = self.config.topics

        if self.giyotin is not None and topic in self.config.giyotin_topics:
            stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            self.giyotin.receive_mqtt(self.config.giyotin_topics[topic], payload, stamp,
                                      retained=bool(getattr(message, "retain", False)))
            return

        stamp = utc_now_text()
        retained = bool(getattr(message, "retain", False))
        if topic == topics["status"]:
            if retained:
                self.store.apply_status_line(module_id, payload, received_at=stamp, retained=True)
            else:
                self.conveyor.receive_mega(payload, status=True)
                self.store.apply_status_line(module_id, payload, received_at=stamp)
            return
        if topic == topics["logs"]:
            if retained:
                return
            self.conveyor.receive_mega(payload, status=False)
            self.store.apply_log_line(module_id, payload, topic=topic, received_at=stamp)
            if self.excel_sink is not None:
                self.excel_sink.record_mega_log(payload, stamp)
            if self.oee_state_manager is not None and self.oee_state_manager.apply_mega_log(payload, stamp):
                self.store.refresh_oee_runtime_state(module_id, force=True)
                self._record_work_order_state(stamp)
                self._link_camera_output(payload)
            return
        if topic == topics["heartbeat"]:
            heartbeat = payload.strip().lower()
            if not retained:
                self.conveyor.heartbeat(heartbeat)
                if heartbeat == "offline":
                    self.store.clear_heartbeat(module_id)
                elif heartbeat in {"boot", "ok", "online"}:
                    self.store.apply_heartbeat(module_id, received_at=stamp)
            return
        if topic == topics["bridge_status"]:
            if not retained:
                bridge = parse_bridge_status_line(payload)
                if bridge is not None:
                    self.conveyor.bridge_status(bridge)
            self.store.apply_bridge_status(module_id, payload, received_at=stamp)
            return
        if topic == topics["tablet_log"]:
            if self.oee_state_manager is not None and self.oee_state_manager.apply_tablet_fault_log(payload, stamp):
                self.store.refresh_oee_runtime_state(module_id, force=True)
                self._record_work_order_state(stamp)
            self.store.apply_tablet_log(module_id, payload, received_at=stamp)
            if self.excel_sink is not None:
                self.excel_sink.record_tablet_log(payload, stamp)
            return
        if topic == topics["vision_status"]:
            self.store.apply_vision_status(module_id, payload, received_at=stamp)
            if self.oee_state_manager is not None and self.oee_state_manager.apply_vision_status(payload, stamp):
                self.store.refresh_oee_runtime_state(module_id, force=True)
            return
        if topic == topics["vision_tracks"]:
            self.store.apply_vision_tracks(module_id, payload, received_at=stamp)
            if self.oee_state_manager is not None and self.oee_state_manager.apply_vision_tracks(payload, stamp):
                self.store.refresh_oee_runtime_state(module_id, force=True)
            return
        if topic == topics["vision_heartbeat"]:
            self.store.apply_vision_heartbeat(module_id, payload, received_at=stamp)
            if self.oee_state_manager is not None and self.oee_state_manager.apply_vision_heartbeat(payload, stamp):
                self.store.refresh_oee_runtime_state(module_id, force=True)
            return
        if topic == topics["vision_events"]:
            vision_result = (
                self.oee_state_manager.apply_vision_event(payload, stamp)
                if self.oee_state_manager is not None
                else {"changed": False, "publish_command": None, "item_id": "", "payload": payload}
            )
            vision_payload = vision_result.get("payload") if isinstance(vision_result, dict) else payload
            self.store.apply_vision_event(module_id, vision_payload, received_at=stamp, wire=payload)
            if self.excel_sink is not None and self.config.vision_ingest_enabled:
                self.excel_sink.record_vision_event(vision_payload, stamp)
            if isinstance(vision_result, dict) and vision_result.get("changed"):
                self.store.refresh_oee_runtime_state(module_id, force=True)
            command = str((vision_result or {}).get("publish_command") or "").strip() if isinstance(vision_result, dict) else ""
            item_id = str((vision_result or {}).get("item_id") or "").strip() if isinstance(vision_result, dict) else ""
            if command:
                try:
                    self.publish_command(command)
                except RuntimeError as exc:
                    self.store.append_system_log(
                        module_id,
                        f"SYSTEM|VISION|EARLY_PICK_REQUEST_FAILED|ITEM_ID={item_id}|ERROR={str(exc)}",
                        topic="local/vision",
                        received_at=stamp,
                    )
                else:
                    self.store.append_system_log(
                        module_id,
                        f"SYSTEM|VISION|EARLY_PICK_REQUEST_SENT|ITEM_ID={item_id}|COMMAND={command}",
                        topic="local/vision",
                        received_at=stamp,
                    )
                    if self.oee_state_manager is not None and item_id:
                        self.oee_state_manager.apply_early_pick_request(item_id, stamp)
                        self.store.refresh_oee_runtime_state(module_id, force=True)
                    if self.excel_sink is not None and item_id:
                        self.excel_sink.record_early_pick_request(item_id, stamp)

    def publish_command(self, payload: str) -> None:
        self._publish(self.config.topics["command"], payload)

    def publish_giyotin(self, payload: dict[str, Any]) -> None:
        if self.giyotin is None:
            raise RuntimeError("MQTT_GIYOTIN_DISABLED")
        topic = self.config.giyotin_command_topic
        if topic == self.config.topics['command']:
            raise RuntimeError('MQTT_GIYOTIN_TOPIC_CONFLICT')
        self._publish(topic, json.dumps(payload), giyotin=True)

    def _publish(self, topic: str, payload: str, *, giyotin: bool = False) -> None:
        allowed = self.config.giyotin_publish_allowed if giyotin else self.config.mqtt_publish_allowed
        if not allowed:
            raise RuntimeError("MQTT_PUBLISH_DISABLED")
        if self.client is None or self._mqtt is None:
            raise RuntimeError("MQTT_UNAVAILABLE")
        if not self.connected:
            raise RuntimeError("MQTT_OFFLINE")
        message_info = self.client.publish(topic, payload, qos=0, retain=False)
        if message_info.rc != self._mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("MQTT_PUBLISH_FAILED")
