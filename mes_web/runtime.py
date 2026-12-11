from __future__ import annotations

import asyncio
import contextlib
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from .config import AppConfig
from .excel_runtime import ExcelRuntimeSink
from .mqtt_runtime import MqttIngestClient
from .oee_state import OeeRuntimeStateManager
from .store import DashboardStore, utc_now_text


class SnapshotHub:
    def __init__(self, store: DashboardStore, *, coalesce_ms: int) -> None:
        self.store = store
        self.coalesce_delay = max(coalesce_ms, 1) / 1000
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._queues: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._pending: set[str] = set()

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def register(self, module_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1)
        with self._lock:
            self._queues[module_id].add(queue)
        return queue

    async def unregister(self, module_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._queues[module_id].discard(queue)

    def _offer(self, queue: asyncio.Queue[dict[str, Any]], message: dict[str, Any]) -> None:
        if queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                queue.get_nowait()
        queue.put_nowait(message)

    def notify_change(self, module_id: str) -> None:
        if self._loop is None:
            return

        def schedule() -> None:
            if module_id in self._pending:
                return
            self._pending.add(module_id)
            asyncio.create_task(self._flush_after_delay(module_id))

        self._loop.call_soon_threadsafe(schedule)

    async def _flush_after_delay(self, module_id: str) -> None:
        try:
            await asyncio.sleep(self.coalesce_delay)
            snapshot = self.store.get_dashboard_snapshot(module_id)
            message = {
                "type": "dashboard_snapshot",
                "module_id": module_id,
                "data": snapshot,
            }
            with self._lock:
                queues = list(self._queues.get(module_id, set()))
            for queue in queues:
                self._offer(queue, message)
        finally:
            self._pending.discard(module_id)


class RuntimeService:
    def __init__(self, config: AppConfig, store: DashboardStore, hub: SnapshotHub) -> None:
        self.config = config
        self.store = store
        self.hub = hub
        self.excel_sink = ExcelRuntimeSink(config)
        self.oee_manager = OeeRuntimeStateManager(
            config.oee_runtime_state_path,
            heartbeat_timeout_sec=config.heartbeat_timeout_sec,
            vision_decision_deadline_ms=config.vision_decision_deadline_ms,
            min_remaining_travel_ms_for_early_pick=config.min_remaining_travel_ms_for_early_pick,
            vision_degraded_fps=config.vision_degraded_fps,
            vision_degraded_latency_ratio=config.vision_degraded_latency_ratio,
            vision_bad_window_threshold=config.vision_bad_window_threshold,
            vision_recovery_window_threshold=config.vision_recovery_window_threshold,
        )
        self.mqtt_client = MqttIngestClient(
            config,
            store,
            excel_sink=self.excel_sink,
            oee_state_manager=self.oee_manager,
        )
        self._watchdog_task: asyncio.Task[None] | None = None
        self._erpnext_task: asyncio.Task[None] | None = None
        self._last_fingerprint: tuple[Any, ...] | None = None
        self.store.register_listener(self.hub.notify_change)

    async def start(self) -> None:
        self.hub.attach_loop(asyncio.get_running_loop())
        if self.oee_manager.deactivate_active_shift_on_startup():
            self.store.refresh_oee_runtime_state(self.config.module_id, force=True)
        current_state = self.oee_manager.read_state()
        current_orders = ((current_state.get("workOrders") or {}) if isinstance(current_state.get("workOrders"), dict) else {}).get("ordersById")
        if self.config.work_order_source == "file" and (not isinstance(current_orders, dict) or not current_orders):
            candidates = sorted(self.config.work_orders_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
            if candidates:
                with contextlib.suppress(ValueError, OSError):
                    self.oee_manager.import_work_orders_from_file(
                        candidates[0],
                        replace_existing=True,
                        validate_ferp_labels=False,
                    )
                    self.store.refresh_oee_runtime_state(self.config.module_id, force=True)
                    current_state = self.oee_manager.read_state()
        self.store.refresh_oee_runtime_state(self.config.module_id, force=True)
        self.excel_sink.start()
        self.excel_sink.record_work_order_state(current_state, utc_now_text())
        self.mqtt_client.start()
        self._watchdog_task = asyncio.create_task(self._watchdog_loop())
        if self.config.work_order_source == "erpnext" and self.config.kip != "sim":  # SIM ERPNext'i yoklamaz
            self._erpnext_task = asyncio.create_task(self._erpnext_loop())

    async def stop(self) -> None:
        if self._erpnext_task is not None:
            self._erpnext_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._erpnext_task
        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watchdog_task
        self.mqtt_client.stop()
        self.excel_sink.stop()

    async def _erpnext_loop(self) -> None:
        # atolye-v2 B1.5: ag cagrisi ayri is parcaciginda ve oee_state kilidi disinda (erpnext/hooks.py).
        from .erpnext import hooks

        while True:
            try:
                if await asyncio.to_thread(hooks.poll, self.oee_manager, self.config):
                    self.store.refresh_oee_runtime_state(self.config.module_id, force=True)
            except Exception as exc:
                print(f"MES Web: ERPNext turu atlandi: {type(exc).__name__}")
            await asyncio.sleep(max(1.0, self.config.erpnext_poll_sec))

    async def _watchdog_loop(self) -> None:
        while True:
            await asyncio.sleep(1)
            tick_now = datetime.now().astimezone()
            tick_changed = self.oee_manager.tick(now=tick_now)
            self.store.refresh_oee_runtime_state(self.config.module_id, force=tick_changed)
            if tick_changed:
                self.excel_sink.record_work_order_state(self.oee_manager.read_state(), utc_now_text(tick_now))
            fingerprint = self.store.connection_fingerprint(
                self.config.module_id,
                now=datetime.now(timezone.utc),
            )
            if tick_changed or fingerprint != self._last_fingerprint:
                self._last_fingerprint = fingerprint
                self.hub.notify_change(self.config.module_id)
