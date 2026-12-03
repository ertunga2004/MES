"""Start MES with a generated work order and a simulated conveyor on loopback."""

import argparse
import asyncio
import errno
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import sys
import tempfile
from urllib.request import ProxyHandler, build_opener
import webbrowser

from .__main__ import _configure_event_loop_policy

HOST = "127.0.0.1"
PORT = 18880
BASE_URL = f"http://{HOST}:{PORT}"
MONITOR_URL = f"{BASE_URL}/monitoring"
IDENTITY_PATH = "/api/local/conveyor-mqtt-preview"
IDENTITY = {"mode": "conveyor-mqtt-preview"}
ORDER_ID = "TEST-KONVEYOR"
OPERATOR = "MQTT Test Operatörü"
TOPIC_ROOT = "local/mes/conveyor-test"


def preview_is_running():
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(BASE_URL + IDENTITY_PATH, timeout=2) as response:
            return json.load(response) == IDENTITY
    except (OSError, ValueError):
        return False


def prepare_state(data, broker_port, password):
    from .config import AppConfig
    from .oee_state import OeeRuntimeStateManager
    from .station_workflow import StationWorkflow

    for name in tuple(os.environ):
        if name.upper().startswith(("MES_WEB_", "MES_ANYLOGIC_")):
            del os.environ[name]
    os.environ.update(
        MES_WEB_HOST=HOST,
        MES_WEB_PORT=str(PORT),
        MES_WEB_STATION_PORTS_ENABLED="0",
        MES_WEB_WORKSPACE_PC_MODE="1",
        MES_WEB_OEE_RUNTIME_STATE_PATH=str(data / "state.json"),
        MES_WEB_WORK_ORDERS_DIR=str(data / "orders"),
        MES_WEB_EXCEL_ENABLED="0",
        MES_WEB_EXCEL_WORKBOOK_PATH=str(data / "workbook.xlsx"),
        MES_WEB_FERP_IMPORT_DIR=str(data / "ferp-input"),
        MES_WEB_FERP_EXPORT_PENDING_DIR=str(data / "ferp-output"),
        MES_WEB_FERP_EXPORT_EXAMPLES_DIR=str(data / "ferp-examples"),
        MES_WEB_CONVEYOR_CONTROL_ENABLED="1",
        MES_WEB_MANUAL_COMMAND_ENABLED="0",
        MES_WEB_MQTT_HOST=HOST,
        MES_WEB_MQTT_PORT=str(broker_port),
        MES_WEB_MQTT_USERNAME="mes-test",
        MES_WEB_MQTT_PASSWORD=password,
        MES_WEB_TOPIC_ROOT=TOPIC_ROOT,
    )
    config = AppConfig.from_env()
    manager = OeeRuntimeStateManager(config.oee_runtime_state_path)
    route = [
        {"station_code": station, "station_order_id": f"TEST-{station}",
         "target_qty": 2 if station == "giyotin" else 1, "unit": "adet"}
        for station in ("giyotin", "bantlama", "konveyor", "paketleme")
    ]
    manager.import_work_orders([
        {"order_id": ORDER_ID, "quantity": 1, "product_color": "blue", "unit": "adet", "station_orders": route},
    ])
    manager.start_work_order(ORDER_ID)
    workflow = StationWorkflow(manager)
    workflow.action("konveyor", "shift-start", {"operator": OPERATOR})
    workflow.action("konveyor", "check", {"speed": 0, "sensor": "on", "stop": "on"})
    return config


class SimulatedConveyor:
    def __init__(self, loop, topics, password):
        import paho.mqtt.client as mqtt

        self.loop = loop
        self.topics = topics
        self.running = False
        self.sequence = 0
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="mes-preview-esp32")
        self.client.username_pw_set("esp32-test", password)
        self.client.on_connect = self.subscribe
        self.client.on_message = self.receive

    def subscribe(self, client, _userdata, _flags, reason_code, _properties):
        if not reason_code.is_failure:
            client.subscribe(self.topics["command"])

    def receive(self, _client, _userdata, message):
        if not message.retain and message.payload in {b"status", b"start", b"stop"}:
            self.loop.call_soon_threadsafe(self.loop.call_later, 1.25, self.reply, message.payload.decode("ascii"))

    def publish_mega(self, topic, line):
        self.sequence += 1
        payload = f"MEGA|{line}|BRIDGE_SEQ={self.sequence}|BRIDGE_AGE_MS=0"
        self.client.publish(self.topics[topic], payload, retain=topic == "status")

    def status(self):
        motor = "RUN" if self.running else "STOP"
        self.publish_mega("status", f"STATUS|AUTO={int(self.running)}|CONVEYOR={motor}")

    def reply(self, command):
        if command != "status":
            self.running = command == "start"
            self.publish_mega("logs", f"AUTO|CMD={command.upper()}")
            print(f"Test Mega: {command.upper()}", flush=True)
        self.status()

    async def heartbeat(self):
        while True:
            if self.client.is_connected():
                self.client.publish(self.topics["heartbeat"], "ok")
                self.status()
            await asyncio.sleep(1)


async def announce(server, open_browser):
    while not server.started:
        await asyncio.sleep(.1)
    print(f"\nMQTT TESTİ · Sahte ESP32 ve Mega · {MONITOR_URL}\nKapatmak için Ctrl+C.", flush=True)
    if open_browser:
        await asyncio.to_thread(webbrowser.open, MONITOR_URL)


async def serve(listener, open_browser):
    import uvicorn
    from amqtt.broker import Broker
    from passlib.apps import custom_app_context

    class PreviewServer(uvicorn.Server):
        def handle_exit(self, sig, frame):
            # The broker shares this event loop and still needs to shut down after MES.
            if self.should_exit and sig == signal.SIGINT:
                self.force_exit = True
            self.should_exit = True

    local = Path(__file__).resolve().parents[1] / ".local"
    local.mkdir(exist_ok=True)
    data = Path(tempfile.mkdtemp(prefix="conveyor-mqtt-preview-", dir=local))
    password = secrets.token_urlsafe(24)
    users = data / "mqtt-users"
    users.write_text("\n".join(f"{user}:{custom_app_context.hash(password)}" for user in ("mes-test", "esp32-test")),
                     encoding="utf-8")
    with socket.socket() as endpoint:
        endpoint.bind((HOST, 0))
        broker_port = endpoint.getsockname()[1]
    config = prepare_state(data, broker_port, password)
    from .app import app

    @app.get(IDENTITY_PATH, include_in_schema=False)
    async def identify_preview():
        return IDENTITY

    broker = Broker({
        "listeners": {"default": {"type": "tcp", "bind": f"{HOST}:{broker_port}"}},
        "plugins": {"amqtt.plugins.authentication.FileAuthPlugin": {"password_file": str(users)}},
    })
    device = SimulatedConveyor(asyncio.get_running_loop(), config.topics, password)
    server = PreviewServer(uvicorn.Config(app, host=HOST, port=PORT))
    await broker.start()
    tasks = []
    try:
        device.client.connect_async(HOST, broker_port)
        device.client.loop_start()
        tasks = [asyncio.create_task(device.heartbeat()), asyncio.create_task(announce(server, open_browser))]
        await server.serve(sockets=[listener])
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        device.client.disconnect()
        device.client.loop_stop()
        await broker.shutdown()
    return 0 if server.started else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        listener = socket.create_server((HOST, PORT))
    except OSError as error:
        if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) != 10048:
            raise
        if not preview_is_running():
            sys.exit(f"{PORT} portu başka bir oturum tarafından kullanılıyor. Test başlatılamadı.")
        print(f"Konveyör MQTT testi zaten açık. {MONITOR_URL}")
        if not args.no_browser:
            webbrowser.open(MONITOR_URL)
        return 0
    with listener:
        try:
            _configure_event_loop_policy()
            return asyncio.run(serve(listener, not args.no_browser))
        except KeyboardInterrupt:
            return 0
        except ModuleNotFoundError as error:
            sys.exit(f"Eksik paket: {error.name}. mes_web/requirements-conveyor-mqtt.txt dosyasındaki paketleri kurun.")


if __name__ == "__main__":
    sys.exit(main())
