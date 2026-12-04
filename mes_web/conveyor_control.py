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
        self.bridge_uptime = None
        self.bridge_rx_floor = None
        self.status_at = None
        self.last_sequence = None
        self.probe_at = None
        self.mode = None
        self.motor = None
        self.pending = None
        self.deadline = None
        self.ack_sequence = None
        self.command_rx_floor = None
        self.result = None

    @staticmethod
    def _configuration_block(config):
        if config.command_mode.strip().lower() == "read_only":
            return "Bu MES oturumu salt okunur."
        if not config.mqtt_host.strip():
            return "MQTT broker adresi yapılandırılmamış."
        if not config.conveyor_control_enabled or not config.mqtt_publish_allowed:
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
            self.command_rx_floor = None

    def _clear_confirmation(self):
        if self.result and self.result["state"] == "confirmed":
            self.result = None

    def _reset_devices(self):
        self._unconfirmed()
        self._clear_confirmation()
        self.bridge_at = self.status_at = self.last_sequence = self.probe_at = None
        self.bridge_uptime = self.bridge_rx_floor = None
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

    def bridge_status(self, bridge):
        uptime = parse_int(bridge["raw"].get("UPTIME_MS"))
        queue = parse_int(bridge["raw"].get("QUEUE"))
        if not bridge["wifi_connected"] or not bridge["mqtt_connected"] or uptime is None or uptime < 0:
            return
        with self.lock:
            if not self.broker:
                return
            now = self.clock()
            self._expire(now)
            if self.bridge_uptime is not None and uptime < self.bridge_uptime:
                self._reset_devices()
            self.bridge_at, self.bridge_uptime = now, uptime
            # A live empty-queue report follows the buffered UART lines on this MQTT connection.
            if queue == 0 and self.bridge_rx_floor is None:
                self.bridge_rx_floor = uptime
                self.probe_at = None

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
        rx_time = parse_int(fields.get("BRIDGE_RX_MS"))
        if "BRIDGE_AGE_MS" in fields:
            age = parse_int(fields["BRIDGE_AGE_MS"])
            if age is None or not 0 <= age <= self.MAX_UART_AGE_MS:
                return
        with self.lock:
            now = self.clock()
            self._expire(now)
            if not self.broker or self.bridge_at is None:
                return
            if self.enabled and (self.bridge_rx_floor is None or rx_time is None or rx_time <= self.bridge_rx_floor
                                 or sequence is None or sequence < 0):
                return
            if sequence is not None:
                if self.last_sequence is not None and sequence <= self.last_sequence:
                    return
                self.last_sequence = sequence
            if not status:
                if (self.pending and fields.get("CMD") == self.pending.upper()
                        and (self.command_rx_floor is None or rx_time > self.command_rx_floor)):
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
                    self.command_rx_floor = None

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
            if (self.enabled and self.broker and self.bridge_rx_floor is not None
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
        if self.bridge_rx_floor is None:
            return "ESP32’nin bekleyen mesajları tamamlaması bekleniyor."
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
            self.command_rx_floor = self.bridge_uptime
            return "sent"
