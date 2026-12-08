from __future__ import annotations
from contextlib import nullcontext
import copy
import hmac
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictInt, StrictStr
from starlette.concurrency import run_in_threadpool

from .command_policy import is_device_setting_write, is_local_only_command
from .config import AppConfig
from .conveyor_handoff import handoff_view
from .erp_contract import RouteRejected
from .erp_delivery import LOOPBACK_HOSTS
from .ferp_export import write_packing_closure
from .ferp_xls_export import write_seeded_ferp_examples, write_work_order_xls_export
from .kiosk_designer import create_kiosk_router
from .manual_coating import manual_coating_progress
from .masterdata import load_kiosk_masterdata
from .oee_state import WorkOrderTransitionReasonRequired, build_work_order_snapshot
from .parsers import normalize_color
from .plant_projection import equipment
from .runtime import RuntimeService, SnapshotHub
from .store import DashboardStore, parse_iso_text, utc_now_text
from .station_access import RELEASE_ROUTE_PATH, listener_station, workspace_url
from .station_workspace import StationWorkspace, json_write
from .telemetry_journal import LOCAL_TIME, filter_query
from .windows_asyncio import install_windows_connection_reset_filter


config = AppConfig.from_env()
store = DashboardStore(config)
hub = SnapshotHub(store, coalesce_ms=config.ws_coalesce_ms)
runtime_service = RuntimeService(config, store, hub)
oee_state_manager = runtime_service.oee_manager


class LocalStationRequest(BaseModel):
    request_id: StrictStr
    order_id: StrictStr
    order_key: StrictStr
    operator: StrictStr


class ManualCoatingBatch(LocalStationRequest):
    quantity: StrictInt


class CuttingRequest(LocalStationRequest):
    action: Literal["cut"] = "cut"
    quantity: StrictInt


class HandoffResolution(BaseModel):
    handoff_id: StrictStr
    item_id: StrictStr = ""
    measure_id: StrictStr = ""


def _require_local_coating(request: Request) -> None:
    loopback = {"127.0.0.1", "::1"}
    if not request.client or request.client.host not in loopback or request.url.hostname not in loopback | {"localhost"}:
        raise HTTPException(status_code=403, detail="COATING_LOCAL_ONLY")
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(status_code=403, detail="COATING_ORIGIN_FORBIDDEN")


def _local_station_operator(request: Request, batch: LocalStationRequest) -> str:
    _require_local_coating(request)
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="COATING_JSON_REQUIRED")
    operator = batch.operator.strip()
    if not 0 < len(operator) <= 100 or not batch.order_id or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", batch.request_id):
        raise HTTPException(status_code=422, detail="COATING_INVALID_BATCH")
    return operator


def _is_benign_socket_disconnect_error(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and getattr(exc, "winerror", None) in {121, 10054}


def _catalog_operator(catalog: dict[str, Any], token: Any) -> dict[str, str] | None:
    normalized = str(token or "").strip()
    if not normalized:
        return None
    for row in catalog.get("operators", []):
        if not isinstance(row, dict):
            continue
        if normalized in {
            str(row.get("operator_id") or "").strip(),
            str(row.get("operator_code") or "").strip(),
        }:
            return {
                "operator_id": str(row.get("operator_id") or "").strip(),
                "operator_code": str(row.get("operator_code") or "").strip(),
                "operator_name": str(row.get("operator_name") or "").strip(),
            }
    return None


def _catalog_station(catalog: dict[str, Any], station_id: Any) -> dict[str, str] | None:
    normalized = str(station_id or "").strip()
    if not normalized:
        return None
    for row in catalog.get("stations", []):
        if not isinstance(row, dict):
            continue
        if normalized in {
            str(row.get("station_id") or "").strip(),
            str(row.get("station_code") or "").strip(),
        }:
            return {
                "station_id": str(row.get("station_id") or "").strip(),
                "station_code": str(row.get("station_code") or "").strip(),
                "station_name_tr": str(row.get("station_name_tr") or "").strip(),
                "line_id": str(row.get("line_id") or "").strip(),
            }
    return None


def _find_kiosk_item_state(state: dict[str, Any], item_id: str, completed_at: str) -> dict[str, Any] | None:
    items = state.get("itemsById") if isinstance(state.get("itemsById"), dict) else {}
    exact_match: dict[str, Any] | None = None
    fallback: tuple[str, dict[str, Any]] | None = None
    for item in items.values():
        if not isinstance(item, dict):
            continue
        if str(item.get("item_id") or "").strip() != item_id:
            continue
        item_completed_at = str(item.get("completed_at") or "").strip()
        if not item_completed_at:
            continue
        if item_completed_at == completed_at:
            exact_match = item
            break
        rank = item_completed_at
        if fallback is None or rank > fallback[0]:
            fallback = (rank, item)
    return exact_match or (fallback[1] if fallback is not None else None)


def _display_color_code(*values: Any) -> str:
    for candidate in values:
        text = str(candidate or "").strip()
        if not text:
            continue
        normalized = normalize_color(text)
        if normalized in {"red", "yellow", "blue"}:
            return normalized
        upper = text.upper()
        if "KIRMIZI" in upper or "RED" in upper:
            return "red"
        if "MAVI" in upper or "BLUE" in upper:
            return "blue"
        if "SARI" in upper or "YELLOW" in upper:
            return "yellow"
    return ""


def _display_color_label(color_code: Any) -> str:
    return {
        "red": "Kirmizi",
        "blue": "Mavi",
        "yellow": "Sari",
    }.get(str(color_code or "").strip().lower(), "Bilinmeyen")


def _project_kiosk_requirements(order: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int], str]:
    raw_requirements = order.get("requirements") if isinstance(order.get("requirements"), list) else []
    projected: list[dict[str, Any]] = []
    content_counts = {"red": 0, "blue": 0, "yellow": 0}
    for index, row in enumerate(raw_requirements, start=1):
        if not isinstance(row, dict):
            continue
        color_code = _display_color_code(
            row.get("color"),
            row.get("matchKey"),
            row.get("stockCode"),
            row.get("stockName"),
        )
        qty = max(0, round(float(row.get("quantity") or row.get("qty") or 0)))
        projected.append(
            {
                "line_id": str(row.get("lineId") or row.get("line_id") or index),
                "stock_code": str(row.get("stockCode") or row.get("stock_code") or ""),
                "stock_name": str(row.get("stockName") or row.get("stock_name") or ""),
                "color": color_code,
                "color_label": _display_color_label(color_code),
                "qty": qty,
            }
        )
        if color_code in content_counts:
            content_counts[color_code] += qty
    if not projected:
        color_code = _display_color_code(
            order.get("productColor"),
            order.get("matchKey"),
            order.get("stockCode"),
            order.get("stockName"),
        )
        qty = max(0, round(float(order.get("quantity") or 0)))
        projected.append(
            {
                "line_id": "default",
                "stock_code": str(order.get("stockCode") or ""),
                "stock_name": str(order.get("stockName") or ""),
                "color": color_code,
                "color_label": _display_color_label(color_code),
                "qty": qty,
            }
        )
        if color_code in content_counts:
            content_counts[color_code] += qty
    content_summary = " | ".join(
        f"{_display_color_label(color_code)} {content_counts[color_code]}"
        for color_code in ("red", "blue", "yellow")
    )
    return projected, content_counts, content_summary


def _queued_order_ids(raw_orders: dict[str, Any], sequence: list[Any]) -> list[str]:
    queued: list[str] = []
    seen: set[str] = set()
    for raw_order_id in sequence:
        order_id = str(raw_order_id or "").strip()
        order = raw_orders.get(order_id)
        if not order_id or order_id in seen or not isinstance(order, dict):
            continue
        if str(order.get("status") or "").strip() != "queued":
            continue
        queued.append(order_id)
        seen.add(order_id)
    for raw_order_id, order in raw_orders.items():
        order_id = str(raw_order_id or "").strip()
        if not order_id or order_id in seen or not isinstance(order, dict):
            continue
        if str(order.get("status") or "").strip() != "queued":
            continue
        queued.append(order_id)
        seen.add(order_id)
    return queued


def _project_kiosk_work_order(order_id: str, order: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    snapshot = build_work_order_snapshot(state, order)
    quantity = int(snapshot.get("targetQty") or 0)
    completed_qty = int(snapshot.get("fulfilledQty") or 0)
    remaining_qty = int(snapshot.get("remainingQty") or 0)
    requirements, content_counts, content_summary = _project_kiosk_requirements(order)
    return {
        "order_id": str(order_id or ""),
        "status": str(order.get("status") or "queued"),
        "acceptance_pending": str(order.get("status") or "") == "pending_approval",
        "stock_code": str(order.get("stockCode") or ""),
        "stock_name": str(order.get("stockName") or ""),
        "product_color": str(order.get("productColor") or ""),
        "requirements": requirements,
        "content_counts": content_counts,
        "content_summary": content_summary,
        "qty": quantity,
        "completed_qty": completed_qty,
        "remaining_qty": remaining_qty,
        "progress_pct": round((completed_qty / quantity) * 100.0, 1) if quantity > 0 else 0.0,
        "started_at": order.get("startedAt"),
        "completed_at": order.get("completedAt"),
        "started_by": str(order.get("startedBy") or ""),
        "started_by_name": str(order.get("startedByName") or ""),
        "transition_reason": str(order.get("transitionReason") or ""),
    }


def _checklist_ready(session: dict[str, Any] | None) -> bool:
    if not isinstance(session, dict):
        return False
    for step in session.get("steps") if isinstance(session.get("steps"), list) else []:
        if not isinstance(step, dict):
            continue
        if bool(step.get("required", True)) and not bool(step.get("completed")):
            return False
    return True


def _find_open_help_request(state: dict[str, Any], device_id: str, bound_station_id: str) -> dict[str, Any] | None:
    help_request = state.get("helpRequest") if isinstance(state.get("helpRequest"), dict) else {}
    requests_by_key = help_request.get("requestsByKey") if isinstance(help_request.get("requestsByKey"), dict) else {}
    request = requests_by_key.get(f"{device_id}:{bound_station_id}")
    if isinstance(request, dict) and str(request.get("status") or "") in {"open", "acknowledged"}:
        return request
    for row in requests_by_key.values():
        if not isinstance(row, dict):
            continue
        if str(row.get("deviceId") or "").strip() != device_id:
            continue
        if str(row.get("status") or "").strip() not in {"open", "acknowledged"}:
            continue
        return row
    return None


def _kiosk_big_action(
    *,
    operational_state: str,
    active_order: dict[str, Any] | None,
    queue_orders: list[dict[str, Any]],
    opening_session: dict[str, Any] | None,
    closing_session: dict[str, Any] | None,
) -> dict[str, Any]:
    if operational_state == "opening_checklist":
        return {
            "action": "maintenance_complete",
            "label": "Acilis Bakimini Tamamla",
            "enabled": _checklist_ready(opening_session),
            "phase": "opening",
        }
    if operational_state == "manual_fault_active":
        return {
            "action": "wait",
            "label": "Ariza Grubundan Kapat",
            "enabled": False,
            "phase": "",
        }
    if operational_state == "closing_checklist":
        return {
            "action": "maintenance_complete",
            "label": "Kapanis Bakimini Tamamla ve Vardiyayi Kapat",
            "enabled": _checklist_ready(closing_session),
            "phase": "closing",
        }
    if operational_state == "idle_ready":
        return {
            "action": "shift_start",
            "label": "Vardiya Baslat",
            "enabled": True,
            "phase": "opening",
        }
    if isinstance(active_order, dict) and str(active_order.get("status") or "") == "pending_approval":
        return {
            "action": "work_order_accept",
            "label": "Onayla ve Kapat",
            "enabled": True,
            "phase": "",
        }
    if isinstance(active_order, dict) and str(active_order.get("status") or "") == "active":
        return {
            "action": "wait",
            "label": "Aktif Is Emri Calisiyor",
            "enabled": False,
            "phase": "",
        }
    if queue_orders:
        return {
            "action": "work_order_start_next",
            "label": "Siradaki Isi Baslat",
            "enabled": True,
            "phase": "",
        }
    return {
        "action": "wait",
        "label": "Is Emri Bekleniyor",
        "enabled": False,
        "phase": "",
    }


def _build_kiosk_snapshot(module_id: str, device_id: str) -> dict[str, Any]:
    dashboard = store.get_dashboard_snapshot(module_id)
    state = oee_state_manager.read_state()
    catalog = load_kiosk_masterdata(config)
    device_registry = state.get("deviceRegistry") if isinstance(state.get("deviceRegistry"), dict) else {}
    device_sessions = state.get("deviceSessions") if isinstance(state.get("deviceSessions"), dict) else {}
    device_entry = device_registry.get(device_id) if isinstance(device_registry.get(device_id), dict) else {}
    session_entry = device_sessions.get(device_id) if isinstance(device_sessions.get(device_id), dict) else {}
    bound_station_id = (
        str(device_entry.get("boundStationId") or "").strip()
        or str(session_entry.get("boundStationId") or "").strip()
        or str(((catalog.get("defaults") or {}) if isinstance(catalog.get("defaults"), dict) else {}).get("bound_station_id") or "").strip()
    )
    current_operator = _catalog_operator(
        catalog,
        session_entry.get("operatorId") or device_entry.get("lastOperatorId") or "",
    )
    active_help_request = _find_open_help_request(state, device_id, bound_station_id)
    work_orders_payload = state.get("workOrders") if isinstance(state.get("workOrders"), dict) else {}
    raw_orders = work_orders_payload.get("ordersById") if isinstance(work_orders_payload.get("ordersById"), dict) else {}
    sequence = work_orders_payload.get("orderSequence") if isinstance(work_orders_payload.get("orderSequence"), list) else []
    queued_order_ids = _queued_order_ids(raw_orders, sequence)
    ordered_orders: list[dict[str, Any]] = []
    seen_order_ids: set[str] = set()
    for raw_order_id in sequence:
        order_id = str(raw_order_id or "").strip()
        order = raw_orders.get(order_id)
        if not order_id or not isinstance(order, dict):
            continue
        ordered_orders.append(_project_kiosk_work_order(order_id, order, state))
        seen_order_ids.add(order_id)
    for order_id, order in raw_orders.items():
        normalized_id = str(order_id or "").strip()
        if not normalized_id or normalized_id in seen_order_ids or not isinstance(order, dict):
            continue
        ordered_orders.append(_project_kiosk_work_order(normalized_id, order, state))
    active_order = next(
        (
            row
            for row in ordered_orders
            if str(row.get("status") or "") in {"active", "pending_approval"}
        ),
        None,
    )
    queue_orders = [row for row in ordered_orders if str(row.get("status") or "") == "queued"]
    top_queue_order_id = queued_order_ids[0] if queued_order_ids else ""
    for index, row in enumerate(queue_orders, start=1):
        row["queue_rank"] = index
        row["is_top_queue"] = str(row.get("order_id") or "") == top_queue_order_id
    opening_session = ((state.get("maintenance") or {}) if isinstance(state.get("maintenance"), dict) else {}).get("openingSession")
    closing_session = ((state.get("maintenance") or {}) if isinstance(state.get("maintenance"), dict) else {}).get("closingSession")
    recent_items: list[dict[str, Any]] = []
    for row in (dashboard.get("oee") or {}).get("recent_items", [])[:5]:
        if not isinstance(row, dict):
            continue
        item_id = str(row.get("item_id") or "").strip()
        completed_at = str(row.get("completed_at") or "").strip()
        state_item = _find_kiosk_item_state(state, item_id, completed_at)
        work_order_id = str((state_item or {}).get("work_order_id") or "").strip()
        work_order_status = ""
        if work_order_id:
            work_order_status = str(((raw_orders.get(work_order_id) or {}) if isinstance(raw_orders.get(work_order_id), dict) else {}).get("status") or "").strip()
        can_override = bool(completed_at) and (not work_order_id or work_order_status in {"active", "pending_approval"})
        projected = copy.deepcopy(row)
        projected["work_order_id"] = work_order_id
        projected["work_order_status"] = work_order_status
        projected["can_override"] = can_override
        projected["override_reason_text"] = str((state_item or {}).get("override_reason_text") or "")
        projected["display_color"] = _display_color_code(
            row.get("final_color"),
            row.get("color"),
            row.get("sensor_color"),
            (state_item or {}).get("final_color"),
            (state_item or {}).get("color"),
            (state_item or {}).get("sensor_color"),
        )
        projected["color_label"] = _display_color_label(projected["display_color"])
        recent_items.append(projected)
    operational_state = str(state.get("operationalState") or "idle_ready")
    permissions = store.command_permissions()
    return {
        "device": {
            "device_id": device_id,
            "device_name": str(device_entry.get("deviceName") or device_id),
            "device_role": str(device_entry.get("deviceRole") or "operator_kiosk"),
            "bound_station_id": bound_station_id,
            "last_operator_id": str(device_entry.get("lastOperatorId") or ""),
            "last_seen_at": device_entry.get("lastSeenAt"),
        },
        "operator": current_operator,
        "operators": copy.deepcopy(catalog.get("operators") or []),
        "fault_options": [
            {
                **copy.deepcopy(row),
                "fault_reason_tr": (
                    "Robot Kol S\u0131k\u0131\u015fmas\u0131"
                    if str((row or {}).get("fault_type_code") or "").strip() == "robot_arm_jam"
                    else str((row or {}).get("fault_reason_tr") or "")
                ),
            }
            for row in (catalog.get("fault_options") or [])
            if isinstance(row, dict)
        ],
        "stations": copy.deepcopy(catalog.get("stations") or []),
        "line_status": {
            "header": copy.deepcopy(((dashboard.get("oee") or {}) if isinstance(dashboard.get("oee"), dict) else {}).get("header") or {}),
            "kpis": copy.deepcopy(((dashboard.get("oee") or {}) if isinstance(dashboard.get("oee"), dict) else {}).get("kpis") or {}),
            "production": copy.deepcopy(((dashboard.get("oee") or {}) if isinstance(dashboard.get("oee"), dict) else {}).get("production") or {}),
        },
        "work_orders": {
            "active_order": copy.deepcopy(active_order),
            "ordered": copy.deepcopy(ordered_orders),
            "queue": copy.deepcopy(queue_orders),
        },
        "recent_items": recent_items,
        "quality_options": ["GOOD", "REWORK", "SCRAP"],
        "operational_state": operational_state,
        "active_fault": copy.deepcopy(state.get("activeFault")),
        "help_request": copy.deepcopy(active_help_request),
        "system_start": {
            "enabled": bool(permissions.get("publish_enabled")) and "start" in set(permissions.get("allowed_presets") or []) and operational_state in {"idle_ready", "shift_active_running"},
            "label": "Sistem Start",
        },
        "maintenance": {
            "opening_session": copy.deepcopy(opening_session),
            "closing_session": copy.deepcopy(closing_session),
            "opening_steps": copy.deepcopy((((catalog.get("maintenance") or {}) if isinstance(catalog.get("maintenance"), dict) else {}).get("opening_steps")) or []),
            "closing_steps": copy.deepcopy((((catalog.get("maintenance") or {}) if isinstance(catalog.get("maintenance"), dict) else {}).get("closing_steps")) or []),
        },
        "big_action": _kiosk_big_action(
            operational_state=operational_state,
            active_order=active_order,
            queue_orders=queue_orders,
            opening_session=opening_session if isinstance(opening_session, dict) else None,
            closing_session=closing_session if isinstance(closing_session, dict) else None,
        ),
        "timestamps": {
            "snapshot_at": utc_now_text(),
            "last_updated_at": state.get("lastUpdatedAt"),
        },
    }


def _duration_ms_between(start_value: Any, end_value: Any) -> int:
    start_at = parse_iso_text(str(start_value or ""))
    if isinstance(end_value, datetime):
        end_at = end_value.astimezone()
    else:
        end_at = parse_iso_text(str(end_value or ""))
    if start_at is None or end_at is None or end_at < start_at:
        return 0
    return max(0, int((end_at - start_at).total_seconds() * 1000))


def _duration_text(duration_ms: Any) -> str:
    total_seconds = max(0, int(float(duration_ms or 0) // 1000))
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _request_event_at(row: dict[str, Any]) -> datetime | None:
    candidates = [
        parse_iso_text(str(row.get("resolvedAt") or "")),
        parse_iso_text(str(row.get("acknowledgedAt") or "")),
        parse_iso_text(str(row.get("lastRequestedAt") or "")),
        parse_iso_text(str(row.get("createdAt") or "")),
    ]
    parsed = [candidate for candidate in candidates if candidate is not None]
    return max(parsed) if parsed else None


def _sort_floor_datetime() -> datetime:
    return datetime(1970, 1, 1, tzinfo=timezone.utc)


def _sort_ceiling_datetime() -> datetime:
    return datetime(9999, 12, 31, tzinfo=timezone.utc)


def _active_fault_matches_request(active_fault: dict[str, Any] | None, row: dict[str, Any]) -> bool:
    if not isinstance(active_fault, dict):
        return False
    request_fault_id = str(row.get("faultId") or "").strip()
    active_fault_id = str(active_fault.get("faultId") or "").strip()
    if request_fault_id and active_fault_id and request_fault_id == active_fault_id:
        return True
    request_device_id = str(row.get("deviceId") or "").strip()
    active_device_id = str(active_fault.get("deviceId") or "").strip()
    request_station_id = str(row.get("boundStationId") or "").strip()
    active_station_id = str(active_fault.get("boundStationId") or "").strip()
    return bool(
        (request_device_id and active_device_id and request_device_id == active_device_id)
        or (request_station_id and active_station_id and request_station_id == active_station_id)
    )


def _project_technician_request(
    row: dict[str, Any],
    *,
    catalog: dict[str, Any],
    active_fault: dict[str, Any] | None,
    now: datetime,
) -> dict[str, Any]:
    status = str(row.get("status") or "open").strip() or "open"
    station = _catalog_station(catalog, row.get("boundStationId"))
    station_id = str(row.get("boundStationId") or "").strip()
    station_name = (
        str(row.get("stationName") or "").strip()
        or str((station or {}).get("station_name_tr") or "").strip()
        or str((station or {}).get("station_code") or "").strip()
        or station_id
    )
    line_id = str(row.get("lineId") or "").strip() or str((station or {}).get("line_id") or "").strip()
    created_at = str(row.get("createdAt") or "")
    acknowledged_at = str(row.get("acknowledgedAt") or "")
    resolved_at = str(row.get("resolvedAt") or "")
    response_duration_ms = int(row.get("responseDurationMs") or 0)
    repair_duration_ms = int(row.get("repairDurationMs") or 0)
    total_duration_ms = int(row.get("totalDurationMs") or 0)
    if status == "open":
        response_duration_ms = _duration_ms_between(created_at, now)
        repair_duration_ms = 0
        total_duration_ms = response_duration_ms
    elif status == "acknowledged":
        response_duration_ms = response_duration_ms or _duration_ms_between(created_at, acknowledged_at)
        repair_duration_ms = _duration_ms_between(acknowledged_at, now)
        total_duration_ms = _duration_ms_between(created_at, now)
    else:
        response_duration_ms = response_duration_ms or _duration_ms_between(created_at, acknowledged_at)
        repair_duration_ms = repair_duration_ms or _duration_ms_between(acknowledged_at, resolved_at)
        total_duration_ms = total_duration_ms or _duration_ms_between(created_at, resolved_at)
    reason = str(row.get("reason") or "").strip()
    if not reason and _active_fault_matches_request(active_fault, row):
        reason = str((active_fault or {}).get("reason") or "").strip()
    fault_code = str(row.get("faultCode") or "").strip()
    if not fault_code and _active_fault_matches_request(active_fault, row):
        fault_code = str((active_fault or {}).get("reasonCode") or "").strip()
    fault_started_at = str(row.get("faultStartedAt") or "").strip()
    if not fault_started_at and _active_fault_matches_request(active_fault, row):
        fault_started_at = str((active_fault or {}).get("startedAt") or "").strip()
    return {
        "request_id": str(row.get("requestId") or ""),
        "status": status,
        "repeat_count": int(row.get("repeatCount") or 1),
        "line_id": line_id,
        "station_id": station_id,
        "station_name": station_name,
        "device_id": str(row.get("deviceId") or ""),
        "device_name": str(row.get("deviceName") or row.get("deviceId") or ""),
        "operator_id": str(row.get("operatorId") or ""),
        "operator_code": str(row.get("operatorCode") or ""),
        "operator_name": str(row.get("operatorName") or ""),
        "fault_id": str(row.get("faultId") or ""),
        "fault_code": fault_code,
        "reason": reason,
        "fault_started_at": fault_started_at,
        "created_at": created_at,
        "last_requested_at": str(row.get("lastRequestedAt") or ""),
        "acknowledged_at": acknowledged_at,
        "resolved_at": resolved_at,
        "technician_name": str(row.get("technicianName") or ""),
        "response_duration_ms": response_duration_ms,
        "repair_duration_ms": repair_duration_ms,
        "total_duration_ms": total_duration_ms,
        "response_duration_text": _duration_text(response_duration_ms),
        "repair_duration_text": _duration_text(repair_duration_ms),
        "total_duration_text": _duration_text(total_duration_ms),
        "is_active_fault": _active_fault_matches_request(active_fault, row),
    }


def _build_technician_snapshot(module_id: str, device_id: str, technician_name: str = "") -> dict[str, Any]:
    state = oee_state_manager.read_state()
    catalog = load_kiosk_masterdata(config)
    now = datetime.now().astimezone()
    help_request = state.get("helpRequest") if isinstance(state.get("helpRequest"), dict) else {}
    requests_by_key = help_request.get("requestsByKey") if isinstance(help_request.get("requestsByKey"), dict) else {}
    history = help_request.get("history") if isinstance(help_request.get("history"), list) else []
    latest_by_id: dict[str, dict[str, Any]] = {}
    latest_rank: dict[str, datetime] = {}
    for raw_row in list(requests_by_key.values()) + [row for row in history if isinstance(row, dict)]:
        if not isinstance(raw_row, dict):
            continue
        request_id = str(raw_row.get("requestId") or "").strip()
        if not request_id:
            continue
        event_at = _request_event_at(raw_row) or _sort_floor_datetime()
        if request_id not in latest_by_id or event_at >= latest_rank[request_id]:
            latest_by_id[request_id] = raw_row
            latest_rank[request_id] = event_at
    active_fault = state.get("activeFault") if isinstance(state.get("activeFault"), dict) else None
    projected = [
        _project_technician_request(row, catalog=catalog, active_fault=active_fault, now=now)
        for row in latest_by_id.values()
    ]
    projected.sort(
        key=lambda row: (
            parse_iso_text(str(row.get("resolved_at") or row.get("acknowledged_at") or row.get("last_requested_at") or row.get("created_at") or ""))
            or _sort_floor_datetime()
        ),
        reverse=True,
    )
    active_requests = [
        row
        for row in projected
        if str(row.get("status") or "") in {"open", "acknowledged"}
    ]
    active_requests.sort(
        key=lambda row: (
            0 if str(row.get("status") or "") == "open" else 1,
            parse_iso_text(str(row.get("created_at") or "")) or _sort_ceiling_datetime(),
        )
    )
    today = now.date()
    resolved_today = [
        row
        for row in projected
        if str(row.get("status") or "") == "resolved"
        and (parse_iso_text(str(row.get("resolved_at") or "")) or _sort_floor_datetime()).astimezone().date() == today
    ]
    recent_requests = projected[:10]
    device_registry = state.get("deviceRegistry") if isinstance(state.get("deviceRegistry"), dict) else {}
    device_entry = device_registry.get(device_id) if isinstance(device_registry.get(device_id), dict) else {}
    open_count = sum(1 for row in active_requests if str(row.get("status") or "") == "open")
    acknowledged_count = sum(1 for row in active_requests if str(row.get("status") or "") == "acknowledged")
    return {
        "module": {
            "module_id": module_id,
            "title": config.module_title,
            "snapshot_at": utc_now_text(now),
        },
        "device": {
            "device_id": device_id,
            "device_name": str(device_entry.get("deviceName") or device_id),
            "device_role": str(device_entry.get("deviceRole") or "technician_kiosk"),
            "last_seen_at": device_entry.get("lastSeenAt"),
        },
        "technician": {
            "technician_name": str(technician_name or "").strip(),
        },
        "summary": {
            "open_count": open_count,
            "acknowledged_count": acknowledged_count,
            "resolved_today_count": len(resolved_today),
            "recent_count": len(recent_requests),
        },
        "active_requests": copy.deepcopy(active_requests),
        "resolved_today": copy.deepcopy(resolved_today),
        "recent_requests": copy.deepcopy(recent_requests),
    }


def create_app() -> FastAPI:
    app = FastAPI(title="MES Web", version="0.1.0")
    static_dir = Path(config.static_dir)
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    app.include_router(create_kiosk_router(static_dir, lambda: (config, oee_state_manager), _require_local_coating))

    def record_physical_station_state(received_at: str) -> None:
        runtime_service.excel_sink.record_work_order_state(oee_state_manager.read_state(), received_at)

    def record_packing_closure(order_key: str) -> None:
        store.refresh_oee_runtime_state(config.module_id, force=True)
        routes = oee_state_manager.read_state()["erpIntegration"]["routes"]
        uses_http = any(entry["order_key"] == order_key for entry in routes.values())
        export_dir = config.ferp_http_audit_dir if uses_http else config.ferp_export_pending_dir
        try:
            status = oee_state_manager.queue_packing_export(
                order_key, lambda package: write_packing_closure(package, export_dir)
            )
        except OSError as exc:
            if uses_http:
                return
            raise HTTPException(503, "ERP aktarım durumu kaydedilemedi.") from exc
        if uses_http:
            return
        if status == "error":
            raise HTTPException(503, "Koli MES’te kapandı. ERP aktarımını tekrar deneyin.")
        if status == "missing":
            raise HTTPException(404, "Bu iş emri için koli kapanışı bulunamadı.")
        if status == "unknown":
            raise HTTPException(409, "Önceki ERP aktarımının durumunu doğrulayın.")

    publish_giyotin = runtime_service.mqtt_client.publish_giyotin if config.giyotin_protocol4_enabled else None

    def on_order_changed() -> None:
        store.refresh_oee_runtime_state(config.module_id, force=True)
        record_physical_station_state(utc_now_text())

    workspace = StationWorkspace(app, static_dir, config, oee_state_manager, publish_giyotin,
                                 record_physical_station_state, record_packing_closure,
                                 conveyor=getattr(getattr(runtime_service, "mqtt_client", None), "conveyor", None),
                                 equipment_snapshot=lambda: store.get_dashboard_snapshot(config.module_id),
                                 on_order_changed=on_order_changed)

    def sync_work_order_runtime(state: dict[str, Any] | None = None) -> None:
        if workspace.giyotin is not None:
            workspace.giyotin.tick()
        runtime_state = state if isinstance(state, dict) else oee_state_manager.read_state()
        runtime_service.excel_sink.record_work_order_state(runtime_state, utc_now_text())

    def _ferp_export_acceptance_result(result: dict[str, Any]) -> dict[str, Any]:
        try:
            order = result.get("order") if isinstance(result.get("order"), dict) else {}
            example_files = write_seeded_ferp_examples(config.ferp_xls_dir, config.ferp_export_examples_dir)
            export = write_work_order_xls_export(
                order,
                source_dir=config.ferp_xls_dir,
                pending_dir=config.ferp_export_pending_dir,
            )
            return {
                "status": "pending",
                "export_id": export.export_id,
                "directory": str(export.directory),
                "files": [str(path) for path in export.files],
                "example_files": [str(path) for path in example_files],
                "warnings": list(export.warnings),
            }
        except Exception as exc:
            return {
                "status": "error",
                "message": str(exc),
            }

    def _ensure_module(module_id: str) -> None:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

    def _device_defaults(device_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        state = oee_state_manager.read_state()
        registry = state.get("deviceRegistry") if isinstance(state.get("deviceRegistry"), dict) else {}
        sessions = state.get("deviceSessions") if isinstance(state.get("deviceSessions"), dict) else {}
        catalog = load_kiosk_masterdata(config)
        return (
            registry.get(device_id) if isinstance(registry.get(device_id), dict) else {},
            sessions.get(device_id) if isinstance(sessions.get(device_id), dict) else {},
            catalog,
        )

    def _resolve_kiosk_actor(payload: dict[str, Any]) -> dict[str, str]:
        device_id = str(payload.get("device_id") or payload.get("deviceId") or "").strip()
        if not device_id:
            raise HTTPException(status_code=400, detail="DEVICE_ID_REQUIRED")
        device_entry, session_entry, catalog = _device_defaults(device_id)
        station_token = (
            str(payload.get("bound_station_id") or payload.get("boundStationId") or "").strip()
            or str(device_entry.get("boundStationId") or "").strip()
            or str(session_entry.get("boundStationId") or "").strip()
            or str(((catalog.get("defaults") or {}) if isinstance(catalog.get("defaults"), dict) else {}).get("bound_station_id") or "").strip()
        )
        station = _catalog_station(catalog, station_token)
        if station_token and station is None:
            raise HTTPException(status_code=400, detail="INVALID_BOUND_STATION")
        operator_token = (
            str(payload.get("operator_id") or payload.get("operatorId") or "").strip()
            or str(payload.get("operator_code") or payload.get("operatorCode") or "").strip()
            or str(session_entry.get("operatorId") or "").strip()
            or str(device_entry.get("lastOperatorId") or "").strip()
        )
        operator = _catalog_operator(catalog, operator_token) if operator_token else None
        if operator_token and operator is None:
            raise HTTPException(status_code=400, detail="INVALID_OPERATOR")
        return {
            "device_id": device_id,
            "device_name": str(payload.get("device_name") or payload.get("deviceName") or device_entry.get("deviceName") or device_id).strip() or device_id,
            "device_role": str(payload.get("device_role") or payload.get("deviceRole") or device_entry.get("deviceRole") or "operator_kiosk").strip() or "operator_kiosk",
            "bound_station_id": str((station or {}).get("station_id") or station_token or ""),
            "operator_id": str((operator or {}).get("operator_id") or ""),
            "operator_code": str((operator or {}).get("operator_code") or ""),
            "operator_name": str((operator or {}).get("operator_name") or ""),
        }

    def _station_context_for_actor(actor: dict[str, str]) -> dict[str, str]:
        catalog = load_kiosk_masterdata(config)
        station = _catalog_station(catalog, actor.get("bound_station_id"))
        return {
            "line_id": str((station or {}).get("line_id") or ""),
            "station_name": str((station or {}).get("station_name_tr") or (station or {}).get("station_code") or ""),
        }

    def _resolve_technician_actor(payload: dict[str, Any]) -> dict[str, str]:
        device_id = str(payload.get("device_id") or payload.get("deviceId") or "").strip()
        device_name = str(payload.get("device_name") or payload.get("deviceName") or device_id or "Teknisyen Ekrani").strip()
        technician_name = str(payload.get("technician_name") or payload.get("technicianName") or "").strip() or "Teknisyen"
        return {
            "device_id": device_id,
            "device_name": device_name,
            "technician_name": technician_name,
        }

    def _record_kiosk_event(event_type: str, payload: dict[str, Any], *, received_at: str) -> None:
        runtime_service.excel_sink.record_kiosk_event(event_type, payload, received_at)

    def _refresh_after_kiosk_write(module_id: str, state: dict[str, Any] | None) -> None:
        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(state)

    @app.on_event("startup")
    async def on_startup() -> None:
        install_windows_connection_reset_filter()
        if hasattr(workspace.anylogic, "start"):
            workspace.anylogic.start()
        if workspace.giyotin is not None:
            runtime_service.mqtt_client.giyotin = workspace.giyotin
        await runtime_service.start()

    @app.on_event("shutdown")
    async def on_shutdown() -> None:
        workspace.anylogic.close()
        await runtime_service.stop()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "time": utc_now_text()}

    @app.post(RELEASE_ROUTE_PATH)
    async def release_erp_route(request: Request) -> JSONResponse:
        settings = runtime_service.erp
        if settings is None:
            raise HTTPException(status_code=404, detail="ERP_INTEGRATION_DISABLED")
        if request.url.scheme != "https" and (
            not request.client or request.client.host not in LOOPBACK_HOSTS or request.url.hostname not in LOOPBACK_HOSTS
        ):
            raise HTTPException(status_code=403, detail="ERP_HTTPS_REQUIRED")
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode("utf-8"), settings.command_token.encode("utf-8")):
            raise HTTPException(status_code=401, detail="ERP_AUTHENTICATION_REQUIRED", headers={"WWW-Authenticate": "Bearer"})
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            error = RouteRejected("VALIDATION_ERROR", "Send the request as application/json.", status=415)
            return JSONResponse(error.response(), status_code=error.status)
        try:
            body = json.loads((await request.body()).decode("utf-8"))
        except (ValueError, RecursionError):
            error = RouteRejected("VALIDATION_ERROR", "Send a valid UTF-8 JSON request.")
            return JSONResponse(error.response(), status_code=error.status)
        try:
            status, response, changed = await run_in_threadpool(
                oee_state_manager.release_erp_route, body, settings.catalog, allow_test_jobs=settings.allow_test_jobs
            )
        except RouteRejected as error:
            return JSONResponse(error.response(body.get("request_id") if error.status == 409 else None),
                                status_code=error.status)
        except OSError:
            return JSONResponse({"error": {"code": "INTERNAL_ERROR", "message": "MES could not confirm the write."}},
                                status_code=503)
        if changed:
            store.refresh_oee_runtime_state(config.module_id, force=True)
        return JSONResponse(response, status_code=status)

    @app.get("/")
    async def index(request: Request, tab: str = "") -> Response:
        station = listener_station(request)
        if station:
            return workspace.tablet_page(request, station)
        if tab.startswith("operations/"):
            return workspace.tablet_page(request, tab.removeprefix("operations/"))
        if tab == "monitoring":
            return workspace.monitor_page(request)
        if tab == "designer":
            return workspace.designer_redirect(request)
        if tab in {"", "line", "work-orders", "conveyor-colors", "stations", "parameters", "history", "management"}:
            return workspace.html('hat-paneli.html', {})
        return FileResponse(
            static_dir / "index.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/kiosk/{device_id}")
    async def kiosk_index(device_id: str) -> FileResponse:
        if not str(device_id or "").strip():
            raise HTTPException(status_code=400, detail="DEVICE_ID_REQUIRED")
        return FileResponse(
            static_dir / "kiosk.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/kaplama")
    async def manual_coating_index(request: Request) -> Response:
        _require_local_coating(request)
        orders = oee_state_manager.read_state()["workOrders"]
        order = orders["ordersById"].get(orders["activeOrderId"], {})
        if "bantlama" in order.get("stationOrders", {}):
            return RedirectResponse("/bantlama", status_code=307, headers={"Cache-Control": "no-store"})
        return FileResponse(static_dir / "manual-coating.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/manual-coating")
    async def get_manual_coating(request: Request) -> dict[str, Any]:
        _require_local_coating(request)
        state = oee_state_manager.read_state()
        progress = manual_coating_progress(state, cutting_enabled=config.cutting_input_enabled)
        status = {"progress": progress}
        if config.conveyor_handoff_enabled:
            status["handoff"] = handoff_view(state, progress)
        return status

    @app.post("/api/manual-coating/handoff/start")
    async def request_conveyor_handoff(request: Request, batch: LocalStationRequest) -> dict[str, Any]:
        operator = _local_station_operator(request, batch)
        if not config.conveyor_handoff_enabled:
            raise HTTPException(404, "HANDOFF_DISABLED")
        try:
            result = oee_state_manager.start_conveyor_handoff(
                request_id=batch.request_id, order_id=batch.order_id, order_key=batch.order_key, operator=operator,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, "OEE_STATE_WRITE_FAILED") from exc
        store.refresh_oee_runtime_state(config.module_id, force=True)
        return result

    @app.post("/api/manual-coating/handoff/{action}")
    async def resolve_conveyor_handoff(request: Request, action: Literal["confirm", "close"], batch: HandoffResolution) -> dict[str, Any]:
        _require_local_coating(request)
        if not config.conveyor_handoff_enabled:
            raise HTTPException(404, "HANDOFF_DISABLED")
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "COATING_JSON_REQUIRED")
        try:
            result = oee_state_manager.resolve_conveyor_handoff(batch.handoff_id, action, batch.item_id, batch.measure_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, "OEE_STATE_WRITE_FAILED") from exc
        store.refresh_oee_runtime_state(config.module_id, force=True)
        return result

    @app.post("/api/manual-coating")
    async def post_manual_coating(request: Request, batch: ManualCoatingBatch) -> dict[str, Any]:
        operator = _local_station_operator(request, batch)
        if batch.quantity <= 0:
            raise HTTPException(status_code=422, detail="COATING_INVALID_BATCH")
        try:
            result = oee_state_manager.record_manual_coating(
                request_id=batch.request_id, order_id=batch.order_id, order_key=batch.order_key,
                operator=operator, quantity=batch.quantity, cutting_enabled=config.cutting_input_enabled,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        record_physical_station_state(utc_now_text())
        store.refresh_oee_runtime_state(config.module_id, force=True)
        return result

    @app.get("/giyotin")
    async def cutting_index(request: Request) -> Response:
        orders = oee_state_manager.read_state()["workOrders"]
        order = orders["ordersById"].get(orders["activeOrderId"], {})
        if workspace.giyotin is not None or "giyotin" in order.get("stationOrders", {}):
            return workspace.tablet_page(request, "giyotin")
        _require_local_coating(request)
        if not config.cutting_workflow_enabled:
            raise HTTPException(status_code=404, detail="CUTTING_DISABLED")
        return FileResponse(static_dir / "manual-coating.html", headers={"Cache-Control": "no-store"})

    @app.post("/api/cutting-workflow")
    async def post_cutting_workflow(request: Request, batch: CuttingRequest) -> dict[str, Any]:
        if workspace.giyotin is not None:
            raise HTTPException(status_code=409, detail="CUTTING_PROTOCOL4_REQUIRED")
        operator = _local_station_operator(request, batch)
        if not config.cutting_workflow_enabled:
            raise HTTPException(status_code=404, detail="CUTTING_DISABLED")
        if batch.quantity <= 0:
            raise HTTPException(status_code=422, detail="CUTTING_INVALID_QUANTITY")
        try:
            result = oee_state_manager.record_cutting_action(batch.request_id, {
                "operation": batch.action, "order_id": batch.order_id, "order_key": batch.order_key,
                "operator": operator, "quantity": batch.quantity,
            })
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        record_physical_station_state(utc_now_text())
        store.refresh_oee_runtime_state(config.module_id, force=True)
        return result

    @app.get("/technician/{device_id}")
    async def technician_index(device_id: str) -> FileResponse:
        if not str(device_id or "").strip():
            raise HTTPException(status_code=400, detail="DEVICE_ID_REQUIRED")
        return FileResponse(
            static_dir / "technician.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/atolye-onizleme")
    async def atolye_onizleme(request: Request, tab: str = "", istasyon: str = "bantlama") -> Response:
        if tab == 'tablet':
            return workspace.tablet_page(request, istasyon)
        if tab == 'monitor':
            return workspace.monitor_page(request)
        return FileResponse(
            static_dir.parent / "templates" / "atolye-onizleme.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/tablet-ekrani")
    async def legacy_tablet(request: Request, istasyon: str | None = None) -> Response:
        if istasyon is None:
            return RedirectResponse('/', headers={"Cache-Control": "no-store"})
        workspace.access.tablet(request, istasyon, write=False)
        return RedirectResponse(workspace_url(f'operations/{istasyon}'), headers={"Cache-Control": "no-store"})

    @app.get("/calisan-izleme")
    async def legacy_monitor() -> Response:
        return RedirectResponse(workspace_url('monitoring'), headers={"Cache-Control": "no-store"})

    @app.get("/api/modules")
    async def list_modules() -> list[dict[str, Any]]:
        return store.modules_summary()

    @app.get("/api/modules/{module_id}/dashboard")
    async def get_dashboard(module_id: str) -> dict[str, Any]:
        try:
            return store.get_dashboard_snapshot(module_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND") from exc

    @app.get('/api/modules/{module_id}/system-status')
    def system_diagnostics(module_id: str):
        _ensure_module(module_id)
        now = datetime.now(timezone.utc)
        snapshot = store.get_dashboard_snapshot(module_id, now=now)
        devices = equipment(snapshot, now, config.heartbeat_timeout_sec)
        events = []
        database = 'online' if store.journal.path is not None else 'disabled'
        try:
            events = store.journal.system_events()
        except (sqlite3.Error, OSError):
            database = 'error'
        return JSONResponse({'server': 'online', 'database': database, 'journal_error': store.journal_error,
                             'uptime_seconds': int(monotonic() - store.started), 'connection': snapshot['connection'],
                             'devices': devices, 'events': events, 'fault': snapshot['oee']['fault']},
                            headers={'Cache-Control': 'no-store'})

    @app.get('/api/modules/{module_id}/camera-records')
    def camera_records(module_id: str, request: Request, page: int = Query(1, ge=1), limit: int = Query(25, ge=1, le=100)):
        _ensure_module(module_id)
        try:
            data = store.journal.camera_page(request.query_params, page=page, limit=limit, today=datetime.now(LOCAL_TIME).date().isoformat())
        except ValueError as exc:
            raise HTTPException(422, 'Tarih, saat ve sonuç filtrelerini kontrol edin.') from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(503, 'Kamera kayıt deposuna ulaşılamıyor.') from exc
        return JSONResponse({**data, 'ingest_enabled': config.vision_ingest_enabled}, headers={'Cache-Control': 'no-store'})

    @app.get('/api/workspace/conveyor-colors')
    def conveyor_colors(page: int = Query(1, ge=1), limit: int = Query(50, ge=1, le=100)):
        try:
            data = store.conveyor_journal.conveyor_colors(page=page, limit=limit)
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(503, 'Konveyör renk kayıtlarına ulaşılamıyor.') from exc
        return JSONResponse(data, headers={'Cache-Control': 'no-store'})

    @app.get('/api/modules/{module_id}/camera-records/export')
    def export_camera_records(module_id: str, request: Request):
        _ensure_module(module_id)
        try:
            filters = filter_query(request.query_params)
        except ValueError as exc:
            raise HTTPException(422, 'Tarih, saat ve sonuç filtrelerini kontrol edin.') from exc
        if store.journal.path is not None:
            try:
                # Verify access before starting the download response.
                with store.journal.connection() as conn:
                    conn.execute('SELECT 1 FROM camera_records LIMIT 1').fetchone()
            except (sqlite3.Error, OSError) as exc:
                raise HTTPException(503, 'Kamera kayıt deposuna ulaşılamıyor.') from exc
        return StreamingResponse(store.journal.camera_csv(filters), media_type='text/csv',
                                 headers={'Content-Disposition': 'attachment; filename="kamera-kayitlari.csv"', 'Cache-Control': 'no-store'})

    @app.get('/api/modules/{module_id}/camera-records/{record_id}')
    def camera_record_detail(module_id: str, record_id: str):
        _ensure_module(module_id)
        try:
            row = store.journal.camera_detail(record_id)
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(503, 'Kamera kayıt deposuna ulaşılamıyor.') from exc
        if row is None:
            raise HTTPException(404, 'Kamera kaydı bulunamadı.')
        return JSONResponse(row, headers={'Cache-Control': 'no-store'})

    @app.get("/api/modules/{module_id}/kiosk/bootstrap")
    async def get_kiosk_bootstrap(module_id: str, device_id: str) -> dict[str, Any]:
        _ensure_module(module_id)
        if not str(device_id or "").strip():
            raise HTTPException(status_code=400, detail="DEVICE_ID_REQUIRED")
        store.refresh_oee_runtime_state(module_id, force=True)
        return _build_kiosk_snapshot(module_id, str(device_id).strip())

    @app.get("/api/modules/{module_id}/technician/bootstrap")
    async def get_technician_bootstrap(module_id: str, device_id: str, technician_name: str = "") -> dict[str, Any]:
        _ensure_module(module_id)
        if not str(device_id or "").strip():
            raise HTTPException(status_code=400, detail="DEVICE_ID_REQUIRED")
        store.refresh_oee_runtime_state(module_id, force=True)
        return _build_technician_snapshot(module_id, str(device_id).strip(), technician_name)

    @app.post("/api/modules/{module_id}/kiosk/register")
    async def register_kiosk_device(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        try:
            result = oee_state_manager.register_kiosk_device(
                device_id=actor["device_id"],
                device_name=actor["device_name"],
                device_role=actor["device_role"],
                bound_station_id=actor["bound_station_id"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
            )
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|REGISTER|DEVICE={actor['device_id']}|OPERATOR={actor['operator_code'] or actor['operator_id']}",
            topic="local/kiosk",
        )
        return {
            "status": "accepted",
            "device": result.get("device") if isinstance(result.get("device"), dict) else {},
            "session": result.get("session") if isinstance(result.get("session"), dict) else {},
        }

    @app.post("/api/modules/{module_id}/kiosk/shift/start")
    async def kiosk_shift_start(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        catalog = load_kiosk_masterdata(config)
        try:
            result = oee_state_manager.begin_maintenance_session(
                "opening",
                steps=copy.deepcopy((((catalog.get("maintenance") or {}) if isinstance(catalog.get("maintenance"), dict) else {}).get("opening_steps")) or []),
                device_id=actor["device_id"],
                device_name=actor["device_name"],
                device_role=actor["device_role"],
                bound_station_id=actor["bound_station_id"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        session = result.get("session") if isinstance(result.get("session"), dict) else {}
        _record_kiosk_event(
            "maintenance_opening_started",
            {
                **actor,
                "session_id": str(session.get("sessionId") or ""),
                "phase": "opening",
                "status": "active",
            },
            received_at=stamp,
        )
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|SHIFT_START_REQUEST|DEVICE={actor['device_id']}|OPERATOR={actor['operator_code'] or actor['operator_id']}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "session": session,
        }

    @app.post("/api/modules/{module_id}/kiosk/shift/stop")
    async def kiosk_shift_stop(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        catalog = load_kiosk_masterdata(config)
        try:
            result = oee_state_manager.begin_maintenance_session(
                "closing",
                steps=copy.deepcopy((((catalog.get("maintenance") or {}) if isinstance(catalog.get("maintenance"), dict) else {}).get("closing_steps")) or []),
                device_id=actor["device_id"],
                device_name=actor["device_name"],
                device_role=actor["device_role"],
                bound_station_id=actor["bound_station_id"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        session = result.get("session") if isinstance(result.get("session"), dict) else {}
        _record_kiosk_event(
            "maintenance_closing_started",
            {
                **actor,
                "session_id": str(session.get("sessionId") or ""),
                "phase": "closing",
                "status": "active",
            },
            received_at=stamp,
        )
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|SHIFT_STOP_REQUEST|DEVICE={actor['device_id']}|OPERATOR={actor['operator_code'] or actor['operator_id']}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "session": session,
        }

    @app.post("/api/modules/{module_id}/kiosk/maintenance/complete")
    async def kiosk_complete_maintenance(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        phase = str(payload.get("phase") or payload.get("maintenance_phase") or "").strip().lower()
        if phase not in {"opening", "closing"}:
            raise HTTPException(status_code=400, detail="INVALID_MAINTENANCE_PHASE")
        try:
            result = oee_state_manager.complete_maintenance_session(
                phase,
                completed_steps=payload.get("completed_steps") or payload.get("completedSteps") or [],
                note=str(payload.get("note") or "").strip(),
                device_id=actor["device_id"],
                device_name=actor["device_name"],
                device_role=actor["device_role"],
                bound_station_id=actor["bound_station_id"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        updated_state = result.get("state") if isinstance(result.get("state"), dict) else None
        _refresh_after_kiosk_write(module_id, updated_state)
        session = result.get("session") if isinstance(result.get("session"), dict) else {}
        for step in session.get("steps") if isinstance(session.get("steps"), list) else []:
            if not isinstance(step, dict) or not bool(step.get("completed")):
                continue
            _record_kiosk_event(
                "maintenance_step_completed",
                {
                    **actor,
                    "session_id": str(session.get("sessionId") or ""),
                    "phase": phase,
                    "step_code": str(step.get("stepCode") or ""),
                    "step_label": str(step.get("stepLabel") or ""),
                    "note": str(session.get("note") or ""),
                },
                received_at=str(step.get("completedAt") or stamp),
            )
        _record_kiosk_event(
            "maintenance_completed",
            {
                **actor,
                "session_id": str(session.get("sessionId") or ""),
                "phase": phase,
                "status": "completed",
                "note": str(session.get("note") or ""),
            },
            received_at=str(session.get("endedAt") or stamp),
        )
        system_line = str(result.get("system_line") or "").strip()
        if system_line:
            store.append_system_log(module_id, system_line, topic="local/oee", received_at=stamp)
            runtime_service.excel_sink.record_system_oee_log(system_line, stamp)
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "session": session,
        }

    @app.post("/api/modules/{module_id}/kiosk/fault/start")
    async def kiosk_start_fault(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        station_context = _station_context_for_actor(actor)
        fault_code = str(payload.get("reason_code") or payload.get("reasonCode") or "").strip()
        fault_text = str(payload.get("reason_text") or payload.get("reasonText") or "").strip()
        catalog = load_kiosk_masterdata(config)
        if fault_code and not fault_text:
            for option in catalog.get("fault_options", []):
                if not isinstance(option, dict):
                    continue
                if fault_code in {str(option.get("fault_type_code") or "").strip(), str(option.get("fault_type_id") or "").strip()}:
                    fault_text = str(option.get("fault_reason_tr") or fault_code)
                    break
        if not fault_code and not fault_text:
            raise HTTPException(status_code=400, detail="FAULT_REASON_REQUIRED")
        try:
            runtime_service.mqtt_client.publish_command("stop")
        except RuntimeError as exc:
            detail = str(exc)
            status_code = 503 if detail.startswith("MQTT_") else 500
            raise HTTPException(status_code=status_code, detail=detail) from exc
        try:
            result = oee_state_manager.start_manual_fault(
                device_id=actor["device_id"],
                reason_code=fault_code,
                reason_text=fault_text,
                device_name=actor["device_name"],
                device_role=actor["device_role"],
                bound_station_id=actor["bound_station_id"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        fault = result.get("fault") if isinstance(result.get("fault"), dict) else {}
        try:
            help_result = oee_state_manager.request_help(
                device_id=actor["device_id"],
                device_name=actor["device_name"],
                bound_station_id=actor["bound_station_id"],
                line_id=station_context["line_id"],
                station_name=station_context["station_name"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
                fault_id=str(fault.get("faultId") or ""),
                fault_code=fault_code,
                reason=fault_text,
                fault_started_at=str(fault.get("startedAt") or ""),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        updated_state = help_result.get("state") if isinstance(help_result.get("state"), dict) else None
        _refresh_after_kiosk_write(module_id, updated_state)
        _record_kiosk_event(
            "kiosk_fault_started",
            {
                **actor,
                "fault_code": fault_code,
                "reason": fault_text,
                "status": "open",
            },
            received_at=str(fault.get("startedAt") or stamp),
        )
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|FAULT_START|DEVICE={actor['device_id']}|REASON={fault_text or fault_code}",
            topic="local/kiosk",
            received_at=stamp,
        )
        request_row = help_result.get("request") if isinstance(help_result.get("request"), dict) else {}
        _record_kiosk_event(
            "help_requested",
            {
                **actor,
                "status": str(request_row.get("status") or "open"),
                "repeat_count": int(request_row.get("repeatCount") or 1),
                "fault_code": str(request_row.get("faultCode") or fault_code),
                "reason": str(request_row.get("reason") or fault_text),
            },
            received_at=str(request_row.get("lastRequestedAt") or stamp),
        )
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|HELP_REQUEST|DEVICE={actor['device_id']}|REPEAT={int(request_row.get('repeatCount') or 1)}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "fault": fault,
            "request": request_row,
        }

    @app.post("/api/modules/{module_id}/kiosk/fault/clear")
    async def kiosk_clear_fault(module_id: str) -> dict[str, Any]:
        _ensure_module(module_id)
        state_before = oee_state_manager.read_state()
        active_fault = state_before.get("activeFault") if isinstance(state_before.get("activeFault"), dict) else {}
        try:
            result = oee_state_manager.clear_manual_fault()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        _record_kiosk_event(
            "kiosk_fault_cleared",
            {
                "device_id": str(active_fault.get("deviceId") or ""),
                "bound_station_id": str(active_fault.get("boundStationId") or ""),
                "operator_id": str(active_fault.get("operatorId") or ""),
                "fault_code": str(active_fault.get("reasonCode") or ""),
                "reason": str(active_fault.get("reason") or ""),
                "status": "resolved",
            },
            received_at=stamp,
        )
        store.append_system_log(module_id, "SYSTEM|KIOSK|FAULT_CLEAR", topic="local/kiosk", received_at=stamp)
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
        }

    @app.post("/api/modules/{module_id}/kiosk/help/request")
    async def kiosk_request_help(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        station_context = _station_context_for_actor(actor)
        try:
            result = oee_state_manager.request_help(
                device_id=actor["device_id"],
                device_name=actor["device_name"],
                bound_station_id=actor["bound_station_id"],
                line_id=station_context["line_id"],
                station_name=station_context["station_name"],
                operator_id=actor["operator_id"],
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        request_row = result.get("request") if isinstance(result.get("request"), dict) else {}
        _record_kiosk_event(
            "help_requested",
            {
                **actor,
                "status": str(request_row.get("status") or "open"),
                "repeat_count": int(request_row.get("repeatCount") or 1),
            },
            received_at=str(request_row.get("lastRequestedAt") or stamp),
        )
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|HELP_REQUEST|DEVICE={actor['device_id']}|REPEAT={int(request_row.get('repeatCount') or 1)}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "request": request_row,
        }

    @app.post("/api/modules/{module_id}/technician/requests/{request_id}/acknowledge")
    async def technician_acknowledge_request(module_id: str, request_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_technician_actor(payload)
        try:
            result = oee_state_manager.acknowledge_help_request(
                request_id,
                technician_name=actor["technician_name"],
                technician_device_id=actor["device_id"],
                technician_device_name=actor["device_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        request_row = result.get("request") if isinstance(result.get("request"), dict) else {}
        _record_kiosk_event(
            "help_acknowledged",
            {
                "device_id": str(request_row.get("deviceId") or ""),
                "bound_station_id": str(request_row.get("boundStationId") or ""),
                "operator_id": str(request_row.get("operatorId") or ""),
                "fault_code": str(request_row.get("faultCode") or ""),
                "reason": str(request_row.get("reason") or ""),
                "status": str(request_row.get("status") or "acknowledged"),
                "technician_name": actor["technician_name"],
                "response_duration_ms": int(request_row.get("responseDurationMs") or 0),
            },
            received_at=str(request_row.get("acknowledgedAt") or stamp),
        )
        store.append_system_log(
            module_id,
            f"SYSTEM|TECHNICIAN|HELP_ACK|REQUEST={request_id}|TECHNICIAN={actor['technician_name']}",
            topic="local/technician",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "request": request_row,
        }

    @app.post("/api/modules/{module_id}/technician/requests/{request_id}/resolve")
    async def technician_resolve_request(module_id: str, request_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_technician_actor(payload)
        try:
            result = oee_state_manager.resolve_help_request(
                request_id,
                technician_name=actor["technician_name"],
                technician_device_id=actor["device_id"],
                technician_device_name=actor["device_name"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        _refresh_after_kiosk_write(module_id, result.get("state") if isinstance(result.get("state"), dict) else None)
        request_row = result.get("request") if isinstance(result.get("request"), dict) else {}
        _record_kiosk_event(
            "help_resolved",
            {
                "device_id": str(request_row.get("deviceId") or ""),
                "bound_station_id": str(request_row.get("boundStationId") or ""),
                "operator_id": str(request_row.get("operatorId") or ""),
                "fault_code": str(request_row.get("faultCode") or ""),
                "reason": str(request_row.get("reason") or ""),
                "status": str(request_row.get("status") or "resolved"),
                "technician_name": actor["technician_name"],
                "response_duration_ms": int(request_row.get("responseDurationMs") or 0),
                "repair_duration_ms": int(request_row.get("repairDurationMs") or 0),
                "total_duration_ms": int(request_row.get("totalDurationMs") or 0),
            },
            received_at=str(request_row.get("resolvedAt") or stamp),
        )
        closed_fault = result.get("closed_fault") if isinstance(result.get("closed_fault"), dict) else None
        if closed_fault is not None:
            _record_kiosk_event(
                "kiosk_fault_cleared",
                {
                    "device_id": str(closed_fault.get("deviceId") or ""),
                    "bound_station_id": str(closed_fault.get("boundStationId") or ""),
                    "operator_id": str(closed_fault.get("operatorId") or ""),
                    "fault_code": str(closed_fault.get("reasonCode") or ""),
                    "reason": str(closed_fault.get("reason") or ""),
                    "status": "resolved",
                },
                received_at=str(request_row.get("resolvedAt") or stamp),
            )
        store.append_system_log(
            module_id,
            f"SYSTEM|TECHNICIAN|HELP_RESOLVE|REQUEST={request_id}|TECHNICIAN={actor['technician_name']}",
            topic="local/technician",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "request": request_row,
            "fault_closed": closed_fault is not None,
        }

    @app.post("/api/modules/{module_id}/kiosk/system/start")
    async def kiosk_system_start(module_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        _ensure_module(module_id)
        json_write(request)
        actor = _resolve_kiosk_actor(payload)
        message, dispatch = await run_in_threadpool(workspace.conveyor_action, request, "start")
        if dispatch == "sent":
            store.append_system_log(
                module_id,
                f"SYSTEM|KIOSK|SYSTEM_START|DEVICE={actor['device_id']}|OPERATOR={actor['operator_code'] or actor['operator_id']}",
                topic="local/kiosk",
            )
        return {
            "status": "accepted",
            "summary": message,
        }

    @app.post("/api/modules/{module_id}/kiosk/work-orders/start")
    async def kiosk_start_work_order(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        actor = _resolve_kiosk_actor(payload)
        current_state = oee_state_manager.read_state()
        if str(current_state.get("operationalState") or "") != "shift_active_running":
            raise HTTPException(status_code=400, detail="KIOSK_WORK_ORDER_START_BLOCKED")
        work_orders = current_state.get("workOrders") if isinstance(current_state.get("workOrders"), dict) else {}
        orders_by_id = work_orders.get("ordersById") if isinstance(work_orders.get("ordersById"), dict) else {}
        queued_order_ids = _queued_order_ids(
            orders_by_id,
            work_orders.get("orderSequence") if isinstance(work_orders.get("orderSequence"), list) else [],
        )
        top_queue_order_id = queued_order_ids[0] if queued_order_ids else ""
        order_id = str(payload.get("order_id") or payload.get("orderId") or "").strip()
        if not order_id:
            order_id = top_queue_order_id
        if not order_id:
            raise HTTPException(status_code=400, detail="WORK_ORDER_NOT_FOUND")
        transition_reason = str(payload.get("transition_reason") or payload.get("transitionReason") or "").strip()
        requested_order = orders_by_id.get(order_id) if isinstance(orders_by_id.get(order_id), dict) else None
        if (
            top_queue_order_id
            and order_id != top_queue_order_id
            and isinstance(requested_order, dict)
            and str(requested_order.get("status") or "").strip() == "queued"
            and not transition_reason
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "KIOSK_QUEUE_REASON_REQUIRED",
                    "requested_order_id": order_id,
                    "priority_order_id": top_queue_order_id,
                },
            )
        try:
            result = oee_state_manager.start_work_order(
                order_id,
                operator_code=actor["operator_code"],
                operator_name=actor["operator_name"],
                transition_reason=transition_reason,
                started_at=str(payload.get("started_at") or payload.get("startedAt") or ""),
            )
        except WorkOrderTransitionReasonRequired as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "WORK_ORDER_REASON_REQUIRED",
                    "order_id": exc.order_id,
                    "previous_order_id": exc.previous_order_id,
                    "elapsed_ms": int(exc.elapsed_ms),
                    "elapsed_minutes": round(exc.elapsed_minutes, 1),
                    "tolerance_ms": int(exc.tolerance_ms),
                    "tolerance_minutes": round(exc.tolerance_minutes, 1),
                },
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        updated_state = result.get("state") if isinstance(result.get("state"), dict) else None
        _refresh_after_kiosk_write(module_id, updated_state)
        order = result.get("order") if isinstance(result.get("order"), dict) else {}
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|WORK_ORDER_START|ORDER={order_id}|OPERATOR={actor['operator_code'] or actor['operator_id']}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "order_id": str(order.get("orderId") or order_id),
        }

    @app.post("/api/modules/{module_id}/kiosk/work-orders/accept-active")
    async def kiosk_accept_active_work_order(module_id: str) -> dict[str, Any]:
        _ensure_module(module_id)
        state = oee_state_manager.read_state()
        active_order_id = str((((state.get("workOrders") or {}) if isinstance(state.get("workOrders"), dict) else {}).get("activeOrderId") or "")).strip()
        active_order = (((state.get("workOrders") or {}) if isinstance(state.get("workOrders"), dict) else {}).get("ordersById") or {}).get(active_order_id) if active_order_id else None
        if not isinstance(active_order, dict) or str(active_order.get("status") or "") != "pending_approval":
            raise HTTPException(status_code=400, detail="ACTIVE_WORK_ORDER_NOT_PENDING_APPROVAL")
        try:
            result = oee_state_manager.accept_active_work_order()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        updated_state = result.get("state") if isinstance(result.get("state"), dict) else None
        _refresh_after_kiosk_write(module_id, updated_state)
        order = result.get("order") if isinstance(result.get("order"), dict) else {}
        ferp_export = _ferp_export_acceptance_result(result)
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|WORK_ORDER_ACCEPT|ORDER={str(order.get('orderId') or '')}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "order_id": str(order.get("orderId") or ""),
            "ferp_export": ferp_export,
        }

    @app.post("/api/modules/{module_id}/kiosk/quality/override")
    async def kiosk_quality_override(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _ensure_module(module_id)
        item_id = str(payload.get("item_id") or payload.get("itemId") or "").strip()
        classification = str(payload.get("classification") or "").strip().upper()
        if not item_id:
            raise HTTPException(status_code=400, detail="INVALID_ITEM_ID")
        try:
            result = oee_state_manager.apply_kiosk_quality_override(
                item_id,
                classification,
                reason_text=str(payload.get("reason_text") or payload.get("reasonText") or ""),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
        stamp = utc_now_text()
        updated_state = result.get("state") if isinstance(result.get("state"), dict) else None
        _refresh_after_kiosk_write(module_id, updated_state)
        override = result.get("override") if isinstance(result.get("override"), dict) else None
        if override is not None:
            runtime_service.excel_sink.record_quality_override(
                str(override.get("item_id") or item_id),
                str(override.get("classification") or classification),
                str(override.get("applied_at") or stamp),
            )
        store.append_system_log(
            module_id,
            f"SYSTEM|KIOSK|QUALITY_OVERRIDE|ITEM={item_id}|CLASS={classification}",
            topic="local/kiosk",
            received_at=stamp,
        )
        return {
            "status": "accepted",
            "summary": str(result.get("summary") or ""),
            "item_id": item_id,
            "classification": classification,
        }

    @app.post("/api/modules/{module_id}/commands")
    async def publish_command(module_id: str, payload: dict[str, str], request: Request) -> dict[str, str]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        kind = str(payload.get("kind") or "").strip().lower()
        value = str(payload.get("value") or "").strip()
        if kind not in {"preset", "manual"} or not value or any(char in value for char in "\r\n\0"):
            raise HTTPException(status_code=400, detail="INVALID_COMMAND_PAYLOAD")
        if is_device_setting_write(value):
            raise HTTPException(status_code=409, detail="DEVICE_SETTINGS_READ_ONLY")

        permissions = store.command_permissions()
        if kind == "preset" and value not in permissions["allowed_presets"]:
            raise HTTPException(status_code=400, detail="UNKNOWN_PRESET_COMMAND")
        if not permissions["publish_enabled"]:
            raise HTTPException(status_code=409, detail="COMMAND_PUBLISH_DISABLED")
        if kind == "manual" and not permissions["manual_command_enabled"]:
            raise HTTPException(status_code=409, detail="MANUAL_COMMAND_DISABLED")

        if value.lower() in {"start", "stop"}:
            json_write(request)
            await run_in_threadpool(workspace.conveyor_action, request, value.lower())
            return {"status": "accepted", "kind": kind, "value": value, "dispatch": "mqtt"}

        if is_local_only_command(kind, value):
            stamp = utc_now_text()
            runtime_result: dict[str, Any] | None = None
            try:
                runtime_result = oee_state_manager.reset_runtime_counts()
            except OSError as exc:
                raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc
            store.reset_counts(module_id, received_at=stamp)
            store.refresh_oee_runtime_state(module_id, force=True)
            sync_work_order_runtime(runtime_result.get("state") if isinstance(runtime_result, dict) and isinstance(runtime_result.get("state"), dict) else None)
            runtime_service.excel_sink.record_local_counts_reset(stamp)
            return {"status": "accepted", "kind": kind, "value": value, "dispatch": "local_only"}

        try:
            runtime_service.mqtt_client.publish_command(value)
        except RuntimeError as exc:
            detail = str(exc)
            status_code = 503 if detail.startswith("MQTT_") else 500
            raise HTTPException(status_code=status_code, detail=detail) from exc
        store.append_system_log(module_id, f"SYSTEM|CMD|PUBLISH|KIND={kind.upper()}|VALUE={value}", topic="local/command")

        return {"status": "accepted", "kind": kind, "value": value, "dispatch": "mqtt"}

    @app.post("/api/modules/{module_id}/oee/control")
    async def update_oee_control(module_id: str, payload: dict[str, Any]) -> dict[str, str]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        action = str(payload.get("action") or "").strip().lower()
        value = payload.get("value")
        try:
            result = oee_state_manager.apply_control(action, value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        recent_log = str(result.get("recent_log") or "").strip()
        if recent_log:
            store.append_system_log(module_id, recent_log, topic="local/oee")
            runtime_service.excel_sink.record_system_oee_log(recent_log, utc_now_text())

        return {
            "status": "accepted",
            "action": action,
            "summary": str(result.get("summary") or ""),
        }

    @app.post("/api/modules/{module_id}/oee/quality-override")
    async def apply_oee_quality_override(module_id: str, payload: dict[str, Any]) -> dict[str, str]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        item_id = str(payload.get("item_id") or "").strip()
        classification = str(payload.get("classification") or "").strip().upper()
        try:
            result = oee_state_manager.apply_quality_override(item_id, classification)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        override = result.get("override") if isinstance(result.get("override"), dict) else None
        if override is not None:
            runtime_service.excel_sink.record_quality_override(
                str(override.get("item_id") or item_id),
                str(override.get("classification") or classification),
                str(override.get("applied_at") or utc_now_text()),
            )
        return {
            "status": "accepted",
            "item_id": item_id,
            "classification": classification,
            "summary": str(result.get("summary") or ""),
        }

    @app.post("/api/modules/{module_id}/work-orders/import")
    async def import_work_orders(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        orders = payload.get("orders")
        replace_existing = bool(payload.get("replace_existing", True))
        try:
            result = oee_state_manager.import_work_orders(orders, replace_existing=replace_existing)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        summary = str(result.get("summary") or "Is emri listesi guncellendi.")
        store.append_system_log(module_id, f"SYSTEM|WORK_ORDER|IMPORT|COUNT={int(result.get('total_count') or 0)}", topic="local/work-orders")
        return {
            "status": "accepted",
            "summary": summary,
            "queued_count": int(result.get("queued_count") or 0),
            "total_count": int(result.get("total_count") or 0),
            "warnings": list(result.get("warnings") or []),
        }

    @app.post("/api/modules/{module_id}/work-orders/reload")
    async def reload_work_orders(module_id: str) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        candidates = sorted(config.work_orders_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        if not candidates:
            raise HTTPException(status_code=404, detail="WORK_ORDER_SOURCE_NOT_FOUND")
        try:
            result = oee_state_manager.import_work_orders_from_file(candidates[0], replace_existing=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        summary = str(result.get("summary") or "Is emri kaynagi yenilendi.")
        store.append_system_log(module_id, f"SYSTEM|WORK_ORDER|RELOAD|FILE={candidates[0].name}", topic="local/work-orders")
        return {
            "status": "accepted",
            "summary": summary,
            "source_file": candidates[0].name,
            "warnings": list(result.get("warnings") or []),
        }

    @app.post("/api/modules/{module_id}/work-orders/tolerance")
    async def update_work_order_tolerance(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        try:
            tolerance_value = payload.get("tolerance_ms")
            if tolerance_value in (None, ""):
                tolerance_value = payload.get("minutes", payload.get("tolerance_minutes"))
            else:
                try:
                    tolerance_value = float(tolerance_value) / 60_000.0
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=400, detail="INVALID_TOLERANCE_MS") from exc
            result = oee_state_manager.set_work_order_tolerance(tolerance_value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        summary = str(result.get("summary") or "Is emri toleransi guncellendi.")
        store.append_system_log(module_id, f"SYSTEM|WORK_ORDER|TOLERANCE|{result.get('tolerance_minutes')}", topic="local/work-orders")
        return {
            "status": "accepted",
            "summary": summary,
            "tolerance_ms": int(result.get("tolerance_ms") or 0),
            "tolerance_minutes": float(result.get("tolerance_minutes") or 0.0),
        }

    @app.post("/api/modules/{module_id}/work-orders/reorder")
    async def reorder_work_orders(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        try:
            result = oee_state_manager.reorder_work_orders(payload.get("order_ids") or payload.get("orderIds"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        summary = str(result.get("summary") or "Is emri sirasi guncellendi.")
        store.append_system_log(module_id, "SYSTEM|WORK_ORDER|REORDER", topic="local/work-orders")
        return {
            "status": "accepted",
            "summary": summary,
        }

    @app.post("/api/modules/{module_id}/work-orders/start")
    def start_work_order(module_id: str, request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        panel_activation = 'expectedActiveOrderId' in payload
        expected_active_id = payload.get('expectedActiveOrderId')
        if panel_activation:
            json_write(request)
            if not workspace.pc_request(request):
                raise HTTPException(403, 'Aktif ana iş emri yalnızca Atölye MES ana panelinden değiştirilebilir.')
            if not isinstance(expected_active_id, str):
                raise HTTPException(422, 'Onaylanan aktif iş emri gerekli.')

        def activate():
            return oee_state_manager.start_work_order(
                str(payload.get("order_id") or payload.get("orderId") or ""),
                operator_code=str(payload.get("operator_code") or payload.get("operatorCode") or ""),
                operator_name=str(payload.get("operator_name") or payload.get("operatorName") or ""),
                transition_reason=str(payload.get("transition_reason") or payload.get("transitionReason") or ""),
                started_at=str(payload.get("started_at") or payload.get("startedAt") or ""),
                expected_active_order_id=expected_active_id if panel_activation else None,
            )

        try:
            if panel_activation:
                def activate_if_idle(_state):
                    workspace.check_order_activation_devices()
                    return activate()

                with workspace.giyotin.lock if workspace.giyotin is not None else nullcontext():
                    result = oee_state_manager.with_locked_state(activate_if_idle)
            else:
                result = activate()
        except WorkOrderTransitionReasonRequired as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "WORK_ORDER_REASON_REQUIRED",
                    "order_id": exc.order_id,
                    "previous_order_id": exc.previous_order_id,
                    "elapsed_ms": int(exc.elapsed_ms),
                    "elapsed_minutes": round(exc.elapsed_minutes, 1),
                    "tolerance_ms": int(exc.tolerance_ms),
                    "tolerance_minutes": round(exc.tolerance_minutes, 1),
                },
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409 if panel_activation else 400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        if panel_activation:
            record_physical_station_state(utc_now_text())
        else:
            sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        order = result.get("order") if isinstance(result.get("order"), dict) else {}
        summary = str(result.get("summary") or "Is emri baslatildi.")
        store.append_system_log(
            module_id,
            f"SYSTEM|WORK_ORDER|START|ORDER={order.get('orderId') or ''}|OPERATOR={order.get('startedBy') or ''}",
            topic="local/work-orders",
        )
        return {
            "status": "accepted",
            "summary": summary,
            "inventory_used": int(result.get("inventory_used") or 0),
            "order_id": str(order.get("orderId") or ""),
        }

    @app.post("/api/modules/{module_id}/work-orders/accept-active")
    async def accept_active_work_order(module_id: str) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        try:
            result = oee_state_manager.accept_active_work_order()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        order = result.get("order") if isinstance(result.get("order"), dict) else {}
        summary = str(result.get("summary") or "Is emri operator onayi ile kapatildi.")
        ferp_export = _ferp_export_acceptance_result(result)
        store.append_system_log(
            module_id,
            f"SYSTEM|WORK_ORDER|ACCEPT|ORDER={order.get('orderId') or ''}",
            topic="local/work-orders",
        )
        return {
            "status": "accepted",
            "summary": summary,
            "order_id": str(order.get("orderId") or ""),
            "ferp_export": ferp_export,
        }

    def rollback_work_order(expected_order_id: str | None = None) -> dict[str, Any]:
        module_id = config.module_id
        try:
            result = oee_state_manager.rollback_active_work_order(expected_order_id=expected_order_id)
        except ValueError as exc:
            raise HTTPException(status_code=409 if expected_order_id is not None else 400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        order = result.get("order") if isinstance(result.get("order"), dict) else {}
        summary = str(result.get("summary") or "Aktif is emri geri alindi.")
        store.append_system_log(
            module_id,
            (
                f"SYSTEM|WORK_ORDER|ROLLBACK|ORDER={order.get('orderId') or ''}"
                f"|RETURNED={int(result.get('returned_to_inventory') or 0)}"
            ),
            topic="local/work-orders",
        )
        return {
            "status": "accepted",
            "summary": summary,
            "order_id": str(order.get("orderId") or ""),
            "returned_to_inventory": int(result.get("returned_to_inventory") or 0),
        }

    @app.post("/api/modules/{module_id}/work-orders/rollback-active")
    async def rollback_active_work_order(module_id: str) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")
        return rollback_work_order()

    @app.post("/api/workspace/line/rollback-active")
    def rollback_line_order(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        json_write(request)
        if not workspace.pc_request(request):
            raise HTTPException(status_code=403, detail="İş emri yalnızca Atölye MES bilgisayarından geri alınabilir.")
        expected_order_id = payload.get("orderId")
        if not isinstance(expected_order_id, str) or not expected_order_id.strip():
            raise HTTPException(status_code=422, detail="Geri alınacak iş emri gerekli.")
        return rollback_work_order(expected_order_id)

    @app.post("/api/modules/{module_id}/work-orders/reset")
    async def reset_work_orders(module_id: str) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        try:
            result = oee_state_manager.reset_work_orders()
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        summary = str(result.get("summary") or "Is emirleri sifirlandi.")
        store.append_system_log(
            module_id,
            f"SYSTEM|WORK_ORDER|RESET|CLEARED={int(result.get('cleared_item_count') or 0)}",
            topic="local/work-orders",
        )
        return {
            "status": "accepted",
            "summary": summary,
            "cleared_item_count": int(result.get("cleared_item_count") or 0),
        }

    @app.post("/api/modules/{module_id}/work-orders/inventory/remove")
    async def remove_inventory_stock(module_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if module_id != config.module_id:
            raise HTTPException(status_code=404, detail="MODULE_NOT_FOUND")

        try:
            result = oee_state_manager.remove_inventory_stock(
                str(payload.get("match_key") or payload.get("matchKey") or ""),
                payload.get("quantity", 1),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="OEE_STATE_WRITE_FAILED") from exc

        store.refresh_oee_runtime_state(module_id, force=True)
        sync_work_order_runtime(result.get("state") if isinstance(result.get("state"), dict) else None)
        summary = str(result.get("summary") or "Depo stogu guncellendi.")
        store.append_system_log(
            module_id,
            (
                f"SYSTEM|WORK_ORDER|INVENTORY_REMOVE|MATCH_KEY={result.get('match_key') or ''}"
                f"|QTY={int(result.get('removed_qty') or 0)}"
            ),
            topic="local/work-orders",
        )
        return {
            "status": "accepted",
            "summary": summary,
            "match_key": str(result.get("match_key") or ""),
            "removed_qty": int(result.get("removed_qty") or 0),
            "remaining_qty": int(result.get("remaining_qty") or 0),
        }

    @app.websocket("/ws/modules/{module_id}/kiosk/{device_id}")
    async def kiosk_stream(websocket: WebSocket, module_id: str, device_id: str) -> None:
        if module_id != config.module_id or not str(device_id or "").strip():
            await websocket.close(code=4404)
            return
        try:
            oee_state_manager.register_kiosk_device(device_id=str(device_id).strip())
            store.refresh_oee_runtime_state(module_id, force=True)
        except OSError:
            pass
        await websocket.accept()
        queue = await hub.register(module_id)
        try:
            await websocket.send_json(
                {
                    "type": "kiosk_snapshot",
                    "module_id": module_id,
                    "device_id": str(device_id).strip(),
                    "data": _build_kiosk_snapshot(module_id, str(device_id).strip()),
                }
            )
            while True:
                await queue.get()
                await websocket.send_json(
                    {
                        "type": "kiosk_snapshot",
                        "module_id": module_id,
                        "device_id": str(device_id).strip(),
                        "data": _build_kiosk_snapshot(module_id, str(device_id).strip()),
                    }
                )
        except WebSocketDisconnect:
            pass
        except OSError as exc:
            if not _is_benign_socket_disconnect_error(exc):
                raise
        finally:
            await hub.unregister(module_id, queue)

    @app.websocket("/ws/modules/{module_id}/technician/{device_id}")
    async def technician_stream(websocket: WebSocket, module_id: str, device_id: str) -> None:
        if module_id != config.module_id or not str(device_id or "").strip():
            await websocket.close(code=4404)
            return
        technician_name = str(websocket.query_params.get("technician_name") or "").strip()
        try:
            oee_state_manager.register_kiosk_device(
                device_id=str(device_id).strip(),
                device_name=str(device_id).strip(),
                device_role="technician_kiosk",
            )
            store.refresh_oee_runtime_state(module_id, force=True)
        except OSError:
            pass
        await websocket.accept()
        queue = await hub.register(module_id)
        try:
            await websocket.send_json(
                {
                    "type": "technician_snapshot",
                    "module_id": module_id,
                    "device_id": str(device_id).strip(),
                    "data": _build_technician_snapshot(module_id, str(device_id).strip(), technician_name),
                }
            )
            while True:
                await queue.get()
                await websocket.send_json(
                    {
                        "type": "technician_snapshot",
                        "module_id": module_id,
                        "device_id": str(device_id).strip(),
                        "data": _build_technician_snapshot(module_id, str(device_id).strip(), technician_name),
                    }
                )
        except WebSocketDisconnect:
            pass
        except OSError as exc:
            if not _is_benign_socket_disconnect_error(exc):
                raise
        finally:
            await hub.unregister(module_id, queue)

    @app.websocket("/ws/modules/{module_id}")
    async def module_stream(websocket: WebSocket, module_id: str) -> None:
        if module_id != config.module_id:
            await websocket.close(code=4404)
            return

        await websocket.accept()
        queue = await hub.register(module_id)
        try:
            await websocket.send_json(
                {
                    "type": "dashboard_snapshot",
                    "module_id": module_id,
                    "data": store.get_dashboard_snapshot(module_id),
                }
            )
            while True:
                message = await queue.get()
                await websocket.send_json(message)
        except WebSocketDisconnect:
            pass
        except OSError as exc:
            if not _is_benign_socket_disconnect_error(exc):
                raise
        finally:
            await hub.unregister(module_id, queue)

    return app


app = create_app()
