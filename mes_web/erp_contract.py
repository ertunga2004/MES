"""Validation and persisted state for the ERP full-route pilot."""

import hashlib
import json
import re
from datetime import datetime, timezone
from uuid import UUID

from .cutting_workflow import TAPES_PER_BOX
from .station_events import iter_station_events
from .station_workflow import COLORS


PILOT_STATIONS = ("giyotin", "bantlama", "konveyor", "paketleme")
JOB_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,39}")
PRODUCTION_EVENTS = {
    "giyotin": {"giyotin_cut_completed", "manual_cut_recorded"},
    "bantlama": {"taping_completed"},
    "konveyor": {"conveyor_exit_verified", "conveyor_exit_manual"},
    "paketleme": {"packing_closed"},
}


def delivery_summary(events):
    errors = [row for row in events if row['status'] == 'attention' or (
        row['status'] == 'pending' and row.get('attempts', 0) > 0
    ) or row.get('outcome') == 'IGNORED_STALE']
    if errors:
        return 'error', errors
    if not events or any(row['status'] == 'pending' for row in events):
        return 'pending', []
    return 'processed', []


class RouteRejected(ValueError):
    def __init__(self, code, message, *, status=422, **details):
        super().__init__(message)
        self.status = status
        self.error = {"code": code, "message": message}
        if details:
            self.error["details"] = details

    def response(self, request_id=None):
        return {
            "contract_version": "3",
            "request_id": request_id,
            "result": "REJECTED",
            "error": self.error,
        }


def json_bytes(value, *, sort_keys=False):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=sort_keys, allow_nan=False).encode("utf-8")


def request_key(body):
    if isinstance(body, dict) and isinstance(body.get("request_id"), str):
        try:
            return str(UUID(body["request_id"]))
        except ValueError:
            pass
    raise RouteRejected("VALIDATION_ERROR", "request_id must be a UUID.")


def request_digest(body):
    return hashlib.sha256(json_bytes(body, sort_keys=True)).hexdigest()


def utc_text(stamp):
    return stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def required_text(body, field, *, limit=128):
    value = body.get(field)
    if not isinstance(value, str) or not 0 < len(value) <= limit or value != value.strip() or not value.isprintable():
        raise RouteRejected("VALIDATION_ERROR", f"{field} must be a nonempty string.", field=field)
    return value


def validate_release(body, catalog, *, allow_test_jobs=False):
    if body.get("contract_version") != "3":
        raise RouteRejected("UNSUPPORTED_CONTRACT_VERSION", "The route endpoint supports contract version 3.")
    if body.get("command") != "RELEASE_ROUTE":
        raise RouteRejected("VALIDATION_ERROR", "command must be RELEASE_ROUTE.", field="command")
    issued_at = required_text(body, "issued_at")
    try:
        issued = datetime.fromisoformat(issued_at)
        if not issued_at.endswith("Z") or "T" not in issued_at or issued.utcoffset() is None:
            raise ValueError
    except ValueError:
        raise RouteRejected("VALIDATION_ERROR", "issued_at must be an ISO 8601 UTC timestamp ending in Z.") from None
    order_no = required_text(body, "work_order_no")
    product_code = required_text(body, "product_code")
    color = required_text(body, "product_color")
    unit = required_text(body, "unit")
    target = body.get("target_qty")
    if type(target) is not int or target <= 0 or unit != "adet":
        raise RouteRejected("TARGET_INVALID", "The pilot requires a positive integer target in adet.", field="target_qty")

    product = catalog["products"].get(product_code)
    if not product or color not in COLORS or product.get("color") != color:
        raise RouteRejected("ITEM_UNKNOWN", "The product and color are not mapped.", product_code=product_code)
    boxes_per_package = product.get("boxes_per_package", 1)
    if type(boxes_per_package) is not int or boxes_per_package < 1 or target * boxes_per_package * TAPES_PER_BOX >= 2**53:
        raise RouteRejected("TARGET_INVALID", "The package ratio exceeds the supported target range.")
    station_targets = (target * boxes_per_package * TAPES_PER_BOX,
                       target * boxes_per_package, target * boxes_per_package, target)
    operations = body.get("operations")
    if not isinstance(operations, list) or len(operations) != len(PILOT_STATIONS):
        raise RouteRejected("VALIDATION_ERROR", "Provide the four pilot operations in order.", field="operations")

    route = []
    used_ids = {order_no}
    previous_seq = 0
    for station, station_target, row in zip(PILOT_STATIONS, station_targets, operations):
        if not isinstance(row, dict):
            raise RouteRejected("VALIDATION_ERROR", "Each operation must be an object.", field="operations")
        seq = row.get("operation_seq")
        if type(seq) is not int or seq <= previous_seq:
            raise RouteRejected("VALIDATION_ERROR", "Operation sequences must be positive and strictly increasing.")
        previous_seq = seq
        work_center = required_text(row, "work_center_code")
        if row.get("station_code") != station or catalog["work_centers"].get(work_center) != station:
            raise RouteRejected("WORK_CENTER_UNKNOWN", "The station and ERP work center do not match the pilot route.",
                                work_center_code=work_center, station_code=station)
        job_id = required_text(row, "mes_job_id")
        if not JOB_ID_PATTERN.fullmatch(job_id) or job_id in used_ids:
            raise RouteRejected("MES_JOB_ID_INVALID", "Provide a unique, valid mes_job_id.", mes_job_id=job_id)
        if job_id.startswith("TEST-") and not allow_test_jobs:
            raise RouteRejected("TEST_JOB_ID_FORBIDDEN", "Test operation IDs require a test deployment.")
        used_ids.add(job_id)
        if type(row.get("target_qty")) is not int or row["target_qty"] != station_target or row.get("unit") != unit:
            raise RouteRejected("TARGET_INVALID", "Operation target or unit does not match the pilot route.", station_code=station)
        step_type = "PASS_THROUGH" if station == "konveyor" else "TRANSFORM"
        if row.get("step_type") != step_type:
            raise RouteRejected("VALIDATION_ERROR", "step_type does not match the pilot operation.", station_code=station)
        output = required_text(row, "output_item_code")
        if output != product["outputs"].get(station):
            raise RouteRejected("ITEM_UNKNOWN", "The operation output item is not mapped.", station_code=station)
        route.append({
            "operation_seq": seq, "mes_job_id": job_id, "work_center_code": work_center, "station_code": station,
            "target_qty": station_target, "unit": unit, "step_type": step_type, "output_item_code": output,
        })
    return {
        "work_order_no": order_no, "product_code": product_code, "product_color": color,
        "target_qty": target, "unit": unit, "operations": route,
    }


def to_mes_order(route):
    return {
        "order_id": route["work_order_no"], "stock_code": route["product_code"],
        "product_color": route["product_color"], "quantity": route["target_qty"], "unit": route["unit"],
        "station_orders": [
            {"station_code": op["station_code"], "station_order_id": op["mes_job_id"],
             "target_qty": op["target_qty"], "unit": op["unit"]}
            for op in route["operations"]
        ],
    }


def queue_production(state):
    integration = state["erpIntegration"]
    routes, events, totals = (integration[key] for key in ("routes", "events", "totals"))
    operations = {
        (order_no, op["station_code"]): (entry["order_key"], op)
        for order_no, entry in routes.items()
        for op in entry["route"]["operations"]
    }
    added = []
    for event, event_order_key in iter_station_events(state):
        order_no, station = event["production_order_id"], event["station_code"]
        operation = operations.get((order_no, station))
        source_id = event["event_uid"]
        if len(source_id) > 128:
            source_id = "sha256:" + hashlib.sha256(source_id.encode("utf-8")).hexdigest()
        quantity = event.get("package_credit", event["quantity"]) if station == "paketleme" else event["quantity"]
        if (operation is None or source_id in events or event["event_type_code"] not in PRODUCTION_EVENTS[station]
                or type(quantity) is not int or quantity <= 0):
            continue
        order_key, op = operation
        if event["station_order_id"] != op["mes_job_id"] or event_order_key != order_key:
            continue
        try:
            occurred_at = datetime.fromisoformat(event["recorded_at"])
        except (TypeError, ValueError):
            continue
        if occurred_at.tzinfo is not None:
            added.append((occurred_at, source_id, order_no, op, quantity))

    for occurred_at, source_id, order_no, op, quantity in sorted(added, key=lambda row: row[:2]):
        if source_id in events:
            continue
        job_id = op["mes_job_id"]
        previous = totals.get(job_id, 0)
        total = previous + quantity
        event_type = "TARGET_REACHED" if previous < op["target_qty"] <= total else "PROGRESS"
        body = {
            "contract_version": "2", "source_event_id": source_id, "mes_job_id": job_id, "event_type": event_type,
            "occurred_at_utc": utc_text(occurred_at), "work_order_no": order_no,
            "operation_seq": op["operation_seq"], "work_center_code": op["work_center_code"], "unit": op["unit"],
            "payload": {"completed_qty_total": total},
        }
        totals[job_id] = total
        events[source_id] = {"work_order_no": order_no, "body": json_bytes(body).decode("utf-8"),
                             "attempts": 0, "next_attempt": 0, "status": "pending"}
