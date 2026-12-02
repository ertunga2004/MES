"""Track the live ESP32/Mega connection and confirm physical conveyor commands."""

from threading import RLock
from time import monotonic

from .parsers import parse_int, parse_key_value_line, parse_status_line


class ConveyorCommandError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class ConveyorControl:
    BRIDGE_TIMEOUT = 25
    STATUS_TIMEOUT = 12
    PROBE_INTERVAL = 5
    COMMAND_TIMEOUT = 8
    MAX_UART_AGE_MS = 2000

    def __init__(self, config, publish, *, clock=monotonic):
        self.configuration_block = self._configuration_block(config)
        self.enabled = self.configuration_block is None
        self.allowed = config.allowed_presets
        self.publish = publish
        self.clock = clock
        self.lock = RLock()
        self.broker = False
        self.bridge_at = None
        self.status_at = None
        self.last_sequence = None
        self.probe_at = None
        self.mode = None
        self.motor = None
        self.pending = None
        self.deadline = None
        self.ack_sequence = None
        self.result = None

    @staticmethod
    def _configuration_block(config):
        if config.command_mode.strip().lower() == "read_only":
            return "Bu MES oturumu salt okunur."
        if config.mqtt_uses_legacy_public_broker:
            return "Genel MQTT brokerında fiziksel konveyör kontrolü kapalı. Yetkili atölye brokerı gerekiyor."
        if not config.mqtt_host.strip() or not config.mqtt_username or not config.mqtt_password:
            return "Atölye MQTT brokerı ve MES erişim bilgileri yapılandırılmamış."
        if not config.conveyor_control_enabled or not config.publish_enabled:
            return "Fiziksel konveyör kontrolü MES ayarlarında kapalı."
        return None

    def broker_connection(self, connected):
        with self.lock:
            self.broker = connected
            self._reset_devices()

    def _unconfirmed(self):
        if self.pending is not None:
            self.result = {"command": self.pending, "state": "unconfirmed"}
            self.pending = None
            self.deadline = None
            self.ack_sequence = None

    def _clear_confirmation(self):
        if self.result and self.result["state"] == "confirmed":
            self.result = None

    def _reset_devices(self):
        self._unconfirmed()
        self._clear_confirmation()
        self.bridge_at = self.status_at = self.last_sequence = self.probe_at = None
        self.mode = self.motor = None

    def _expire(self, now):
        if self.bridge_at is not None and now - self.bridge_at >= self.BRIDGE_TIMEOUT:
            self._reset_devices()
        if self.status_at is not None and not self._mega_live(now):
            self.status_at = None
            self._clear_confirmation()
        if self.deadline is not None and now >= self.deadline:
            self._unconfirmed()
            self.status_at = None
            self.probe_at = None

    def heartbeat(self, payload):
        with self.lock:
            if not self.broker:
                return
            now = self.clock()
            self._expire(now)
            if payload in {"offline", "boot"}:
                self._reset_devices()
            if payload in {"boot", "ok", "online"}:
                self.bridge_at = now

    def receive_mega(self, payload, *, status):
        parsed = parse_status_line(payload) if status else None
        if status:
            if not parsed or parsed["raw"].get("AUTO") not in {"0", "1"} or parsed["conveyor_state"] not in {"run", "stop"}:
                return
            fields = parsed["raw"]
        else:
            if not payload.startswith("MEGA|AUTO|CMD="):
                return
            _, fields = parse_key_value_line(payload, min_parts=2)
        sequence = parse_int(fields.get("BRIDGE_SEQ"))
        age = parse_int(fields.get("BRIDGE_AGE_MS"))
        if self.enabled and (sequence is None or age is None or not 0 <= age <= self.MAX_UART_AGE_MS):
            return
        with self.lock:
            now = self.clock()
            self._expire(now)
            if not self.broker or self.bridge_at is None:
                return
            if sequence is not None:
                if self.last_sequence is not None and sequence <= self.last_sequence:
                    return
                self.last_sequence = sequence
            if not status:
                if self.pending and fields.get("CMD") == self.pending.upper():
                    self.ack_sequence = sequence
                return
            self.status_at = now
            self.mode = parsed["mode"]
            self.motor = parsed["conveyor_state"]
            if self.result and not self._already_applied(self.result["command"]):
                self._clear_confirmation()
            if self.ack_sequence is not None and sequence is not None and sequence > self.ack_sequence:
                if self._already_applied(self.pending):
                    self.result = {"command": self.pending, "state": "confirmed"}
                    self.pending = self.deadline = self.ack_sequence = None

    def _already_applied(self, command):
        if command == "start":
            return self.mode == "auto"
        return command == "stop" and self.mode == "manual" and self.motor == "stop"

    def _mega_live(self, now):
        return self.status_at is not None and now - self.status_at < self.STATUS_TIMEOUT

    def tick(self):
        with self.lock:
            now = self.clock()
            self._expire(now)
            if (self.enabled and self.broker and self.bridge_at is not None
                and not self._mega_live(now)
                and (self.probe_at is None or now - self.probe_at >= self.PROBE_INTERVAL)):
                self.probe_at = now
                try:
                    self.publish("status")
                except RuntimeError:
                    # Probes retry on the next interval. Movement commands never retry.
                    pass

    def board(self, start_block=None):
        with self.lock:
            now = self.clock()
            self._expire(now)
            live = self._mega_live(now)
            start_reason = self._start_reason(now, start_block)
            return {
                "enabled": self.enabled,
                "brokerOnline": self.broker,
                "esp32Online": self.bridge_at is not None,
                "megaOnline": live,
                "mode": self.mode if live else None,
                "motor": self.motor if live else None,
                "startReason": start_reason,
                "canStart": start_reason is None and self.pending is None and not self._already_applied("start"),
                "canStop": self.enabled and self.broker and "stop" in self.allowed and self.pending != "stop",
                "pending": self.pending,
                "result": self.result,
            }

    def _start_reason(self, now, start_block):
        if self.configuration_block:
            return self.configuration_block
        if "start" not in self.allowed:
            return "MES ayarları Başlat komutuna izin vermiyor."
        if not self.broker:
            return "MQTT broker bağlantısı yok."
        if self.bridge_at is None:
            return "ESP32 bağlantısı yok."
        if not self._mega_live(now):
            return "Mega’dan güncel hat durumu bekleniyor."
        return start_block

    def command(self, command, *, start_block=None):
        with self.lock:
            now = self.clock()
            self._expire(now)
            if self.configuration_block:
                raise ConveyorCommandError(409, self.configuration_block)
            if command not in self.allowed or command not in {"start", "stop"}:
                raise ConveyorCommandError(409, "Bu konveyör komutuna izin verilmiyor.")
            if not self.broker:
                raise ConveyorCommandError(503, "MQTT broker bağlantısı yok.")
            if command == "start":
                reason = self._start_reason(now, start_block)
                if reason:
                    raise ConveyorCommandError(409 if self._mega_live(now) else 503, reason)
                if self.pending == "stop":
                    raise ConveyorCommandError(409, "Durdurma komutunun cihaz yanıtı bekleniyor.")
            if self.pending == command:
                return "pending"
            if self.pending is None and self._mega_live(now) and self._already_applied(command):
                return "already_applied"
            try:
                self.publish(command)
            except RuntimeError as exc:
                raise ConveyorCommandError(503, "MQTT komutu gönderilemedi.") from exc
            self.pending = command
            self.deadline = now + self.COMMAND_TIMEOUT
            self.result = self.ack_sequence = None
            return "sent"
