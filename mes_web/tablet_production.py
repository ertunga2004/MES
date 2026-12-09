"""ERP-backed box production from cutting through packing."""

from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

from .cutting_workflow import TAPES_PER_BOX, apply_cutting_action
from .erp_contract import delivery_summary
from .manual_coating import manual_coating_order_key, manual_coating_progress
from .station_workflow import COLORS, confirmed, cutting, number, packing, require, taping, taping_steps, text


TABLET_ACTIONS = {
    "giyotin": {"cut"},
    "bantlama": {"start", "step", "pause", "resume", "finish"},
    "konveyor": {"match", "exit", "manual-exit"},
    "paketleme": {"pack", "park", "resume", "seal"},
}
DOWNSTREAM = {"konveyor", "paketleme"}


def has_packing_route(order):
    return bool(order and TABLET_ACTIONS.keys() <= order.get("stationOrders", {}).keys())


def boxes_per_package(order):
    route = order["stationOrders"]
    return route["bantlama"]["target_qty"] // route["paketleme"]["target_qty"]


def can_start_tablet_order(order):
    return (order.get("status") == "queued" and order.get("productColor") in COLORS
            and order.get("unit", "").strip().casefold() in {"", "adet"} and order.get("quantity", 0) > 0
            and order.get("stationOrders", {}).keys() == TABLET_ACTIONS.keys())


def panel_activation_reason(order):
    if order['status'] == 'completed':
        return 'Tamamlanmış iş emri yeniden etkinleştirilemez.'
    if order['status'] != 'queued':
        return 'Yalnızca sıradaki iş emirleri etkinleştirilebilir.'
    if order.get('remainingQty', 0) <= 0:
        return 'İş emrinde kalan üretim adedi yok.'
    if not can_start_tablet_order(order):
        return 'Dört istasyonlu üretim rotası, ürün rengi, adet birimi ve pozitif hedef gerekli.'
    return None


def routed_order(state, station, *, show_closed=False):
    work_orders = state["workOrders"]
    order_id = work_orders["activeOrderId"]
    if not order_id and show_closed and station == "paketleme":
        order_id = work_orders["lastCompletedOrderId"]
    order = work_orders["ordersById"].get(order_id)
    if station in DOWNSTREAM and not has_packing_route(order):
        return None
    progress = manual_coating_progress(state, cutting_enabled=True, order_id=order_id)
    if progress is None:
        return None
    route = order.get("stationOrders", {})
    return (order, progress, route) if {"giyotin", "bantlama"} <= route.keys() else None


def empty_order_run():
    return {
        "revision": 0,
        "activeBox": None,
        "boxes": [],
        "cutLog": [],
        "used": dict.fromkeys(COLORS, 0),
    }


def operation_sequence(state, order_id, station):
    release = state['erpIntegration']['routes'].get(order_id)
    if release:
        return next((op['operation_seq'] for op in release['route']['operations'] if op['station_code'] == station), None)
    return None


def tablet_view(order, progress, route, run, station):
    color = order["productColor"]
    box_target = route.get("bantlama", {}).get("target_qty", progress["target_qty"])
    station_order = route[station]
    goals = dict.fromkeys(COLORS, 0)
    cut = dict.fromkeys(COLORS, 0)
    if color in COLORS:
        goals[color] = progress["cutting"]["target_tapes"] // TAPES_PER_BOX if station == "giyotin" else box_target
        cut[color] = progress["cutting"]["cut_tapes"]
    box = run["activeBox"]
    available = max(0, (sum(cut.values()) - sum(run["used"].values())) // TAPES_PER_BOX)
    packed = dict.fromkeys(COLORS, 0)
    for row in run["boxes"]:
        if row["stage"] == "packed":
            packed[row["color"]] += 1
    return {
        "orders": [{"id": order["orderId"], "customer": order["stockName"],
                    "qty": box_target if station == "paketleme" else order["quantity"]}],
        "erpOrder": {
            "key": progress["order_key"], "stationOrderId": station_order["station_order_id"],
            "color": color, "open": progress["cutting"]["order_open"] and color in COLORS,
            "revision": run["revision"], "cutTapes": progress["cutting"]["cut_tapes"],
            "cutTapesTarget": progress["cutting"]["target_tapes"],
        },
        "goals": goals,
        "cut": cut,
        "used": run["used"],
        "cutLog": run["cutLog"],
        "activeBox": {**box, "steps": taping_steps(box)} if box else None,
        "boxes": run["boxes"],
        "packed": packed,
        "carton": run.get("carton", {"stage": "open", "reason": ""}),
        "erpDelivery": (run.get("erpDelivery") or {"status": "unknown", "exportId": run["erpClosure"]["export_id"]})
        if run.get("erpClosure") else None,
        "wip": [
            {"name": "Bantlamaya hazır", "occupied": available, "capacity": box_target},
            {"name": "Konveyöre hazır", "occupied": sum(row["stage"] == "handoff" for row in run["boxes"]),
             "capacity": box_target},
        ],
    }


def board_for_order(state, station):
    context = routed_order(state, station, show_closed=True)
    if context is None:
        return {}
    order, progress, route = context
    run = state["cuttingWorkflow"]["tabletRuns"].get(progress["order_key"])
    board = tablet_view(order, progress, route, run or empty_order_run(), station)
    if (sequence := operation_sequence(state, order['orderId'], station)) is not None:
        board['erpOrder']['operationSeq'] = sequence
    if station == "bantlama":
        board["emptyBoxesAvailable"] = sum(count for _, count in available_box_receipts(state, progress["order_key"]))
    board["boxes"] = [{"orderId": order["orderId"], **box} for box in board["boxes"]]
    if station == "paketleme" and board["erpDelivery"] and order["orderId"] in state["erpIntegration"]["routes"]:
        events = [event for event in state["erpIntegration"]["events"].values()
                  if event["work_order_no"] == order["orderId"]]
        status, _ = delivery_summary(events)
        board["erpDelivery"] = {"status": {"pending": "http_pending", "error": "http_attention",
                                           "processed": "http_delivered"}[status]}
    if station == "konveyor":
        board["sensorCount"] = len({
            measurement_identity(row) for row in order_measurements(state, progress["order_key"])
        })
        board["lineMeasurements"] = [
            {key: row[key] for key in ("item_id", "measure_id", "color")}
            for row in available_measurements(state, progress["order_key"], board["boxes"])
        ]
    return board


def completed_giyotin_order(state):
    work = state['workOrders']
    if work['activeOrderId']:
        return None
    order_id = work['lastCompletedOrderId']
    order = work['ordersById'].get(order_id)
    station_order = order.get('stationOrders', {}).get('giyotin') if order else None
    if not station_order or order['status'] != 'completed':
        return None
    progress = manual_coating_progress(state, cutting_enabled=True, order_id=order_id)
    cutting_progress = progress['cutting']
    return {'id': order_id, 'name': order['stockName'], 'stationOrderId': station_order['station_order_id'],
            'completed': cutting_progress['cut_tapes'], 'target': cutting_progress['target_tapes'], 'closed': True}


def giyotin_order_queue(runtime, completions):
    work = runtime['workOrders']
    active = work['activeOrderId']
    sequence = ([active] if active else []) + [key for key in work['orderSequence'] if key != active]
    pending = []
    for key in sequence:
        order = work['ordersById'].get(key)
        station_order = order.get('stationOrders', {}).get('giyotin') if order else None
        if not station_order or (key != active and order['status'] != 'queued'):
            continue
        order_key = manual_coating_order_key(order)
        if order_key not in completions:
            pending.append({'key': order_key, 'id': key, 'name': order['stockName'],
                            'stationOrderId': station_order['station_order_id'], 'target': station_order['target_qty'],
                            'unit': station_order['unit'], 'operationSeq': operation_sequence(runtime, key, 'giyotin')})
    completed = [{**row, 'operationSeq': operation_sequence(runtime, row['id'], 'giyotin')}
                 for row in reversed(completions.values())]
    return {'pending': pending, 'completed': completed}


def unavailable_order(state, station):
    orders = state["workOrders"]
    order = orders["ordersById"].get(orders["activeOrderId"])
    if order is None:
        return {"code": "no_order", "message": "Aktif iş emri yok."}
    route = order.get("stationOrders", {})
    if station not in route:
        return {"code": "station_missing", "message": "Bu istasyon aktif iş emrinin rotasında yok."}
    if route.keys() - TABLET_ACTIONS.keys():
        return {"code": "unsupported_route", "message": "İş emrinde üretim rotası dışında istasyon var."}
    return {"code": "incomplete_route", "message": "İş emrinin istasyon rotası eksik."}


def production_monitoring(state):
    work_orders = state["workOrders"]
    runs = state["cuttingWorkflow"]["tabletRuns"]
    active_run = runs.get(work_orders["activeOrderId"] and manual_coating_order_key(
        work_orders["ordersById"][work_orders["activeOrderId"]]), {})
    orders = [
        {"id": order["orderId"], "customer": order["stockName"], "qty": order["quantity"], "status": order["status"]}
        for order in work_orders["ordersById"].values()
        if order["status"] != "completed" or order["orderId"] == work_orders["lastCompletedOrderId"]
    ]
    boxes = [box for run in runs.values() for box in run["boxes"]]
    packed = Counter(box["color"] for box in boxes if box["stage"] == "packed")
    return {
        "orders": orders, "boxes": boxes, "packed": dict.fromkeys(COLORS, 0) | dict(packed),
        "activeBox": active_run.get("activeBox"), "cutLog": [row for run in runs.values() for row in run["cutLog"]],
        "carton": active_run.get("carton", {"stage": "open", "reason": ""}),
        "packingStops": [row for run in runs.values() for row in run.get("carton", {}).get("monitorStops", [])],
        "revision": sum(run["revision"] for run in runs.values()),
    }


def available_box_receipts(state, order_key):
    workflow = state["cuttingWorkflow"]
    run = workflow["tabletRuns"].get(order_key, {})
    boxes = [*run.get("boxes", []), run.get("activeBox") or {}]
    consumed = Counter(box["emptyBoxReceipt"] for box in boxes if "emptyBoxReceipt" in box)
    return [(reference, row["quantity"] - consumed[reference])
            for reference, row in workflow["emptyBoxReceipts"].items()
            if row["orderKey"] == order_key and row["quantity"] > consumed[reference]]


def material_order(state):
    context = routed_order(state, "bantlama")
    if context is None:
        return None
    order, progress, _ = context
    if not progress["cutting"]["order_open"]:
        return None
    key = progress["order_key"]
    return {"id": order["orderId"], "key": key,
            "emptyBoxesAvailable": sum(count for _, count in available_box_receipts(state, key))}


def receive_empty_boxes(state, fields, shift, *, require_full_route):
    reference = text(fields, "reference", "Depo fiş numarasını", 60)
    quantity = number(fields, "quantity", "boş kutu adedi", integer=True)
    receipts = state["cuttingWorkflow"]["emptyBoxReceipts"]
    prior = receipts.get(reference)
    if prior is not None:
        require((prior["orderKey"], prior["quantity"]) == (fields.get("orderKey"), quantity),
                "Depo fişi başka bir kayıt için kullanılmış.")
        return "Boş kutu girişi daha önce kaydedildi.", False
    order = material_order(state)
    require(order is not None and fields.get("orderKey") == order["key"], "Aktif ERP iş emri değişti. Ekranı yenileyin.")
    if require_full_route:
        require(state["workOrders"]["ordersById"][order["id"]]["stationOrders"].keys() == TABLET_ACTIONS.keys(),
                "İş emrinin istasyon rotası üretime uygun değil.")
    require(shift is not None, "Boş kutu girişi için Malzeme vardiyasını açın.")
    receipts[reference] = {"orderId": order["id"], "orderKey": order["key"], "quantity": quantity,
                           "operator": shift["operator"], "recordedAt": datetime.now(timezone.utc).isoformat()}
    return "Boş kutu girişi kaydedildi.", True


def station_event(order, station, kind, box, shift, recorded_at, **fields):
    return {
        "event_uid": f"{station}:{uuid4().hex}", "recorded_at": recorded_at,
        "production_order_id": order["orderId"], "station_order_id": order["stationOrders"][station]["station_order_id"],
        "station_code": station, "event_type_code": kind, "item_id": box["id"],
        "operator": shift["operator"], "quantity": 1, "unit": order["stationOrders"][station]["unit"], **fields,
    }


def box_measurements(state):
    return (row["lineMatch"] for run in state["cuttingWorkflow"]["tabletRuns"].values()
            for row in run["boxes"] if "lineMatch" in row)


def order_measurements(state, order_key):
    return (row for item in state["itemsById"].values() if (row := item.get("tabletMeasurement"))
            and row["order_key"] == order_key)


def measurement_identity(row):
    return row["item_id"], row["measure_id"], row["recorded_at"]


def available_measurements(state, order_key, boxes):
    waiting = [box["taping"]["at"] for box in boxes if box["stage"] == "handoff"]
    if not waiting:
        return []
    claimed = {measurement_identity(row) for row in box_measurements(state)}
    since = min(waiting)
    return [row for row in order_measurements(state, order_key)
            if row["at_ms"] >= since and measurement_identity(row) not in claimed]


def verify_exit(order, run, box, measurement):
    if box["stage"] != "transit" or not measurement.get("released_at"):
        return False
    match = box["lineMatch"]
    if any(match[key] != measurement[key] for key in ("item_id", "measure_id", "recorded_at", "color")):
        return False
    stamp = measurement["released_at"]
    box.update(stage="exited", completedAt=int(datetime.fromisoformat(stamp).timestamp() * 1000))
    box["exitEvent"] = station_event(order, "konveyor", "conveyor_exit_verified", box, {"operator": ""}, stamp,
                                     measure_id=match["measure_id"], color_code=match["color"], notes=f'MEGA ITEM_ID={match["item_id"]}')
    run["revision"] += 1
    return True


def observe_tablet_exit(state, order, measurement):
    run = state["cuttingWorkflow"]["tabletRuns"].get(manual_coating_order_key(order))
    if run:
        for box in run["boxes"]:
            if verify_exit(order, run, box, measurement):
                break


def match_conveyor_box(state, order, run, action, fields, shift):
    require(action == "match", "Fiziksel çıkış için eşleşen robot bırakma kaydı gerekli.")
    box = next((row for row in run["boxes"] if row["id"] == fields.get("box")), None)
    require(box is not None and box["outcome"] == "good", "Kutu konveyör teslimine hazır değil.")
    measure_id = text(fields, "measurement", "Hat ölçüm kimliğini", 60)
    item_id = text(fields, "lineItemId", "Hat parça kimliğini", 60)
    if box.get("lineMatch"):
        match = box["lineMatch"]
        require((item_id, measure_id) == (match["item_id"], match["measure_id"]), "Kutu başka bir ölçümle eşleşmiş.")
        return f'{box["id"]} ölçüm eşleşmesi daha önce kaydedildi.', False
    matches = [row for row in available_measurements(state, manual_coating_order_key(order), [box])
               if (row["item_id"], row["measure_id"]) == (item_id, measure_id)]
    require(len(matches) == 1, "Bu kutu için doğrulanabilir hat ölçümü bulunamadı.")
    measurement = matches[0]
    require(measurement["color"] == box["color"], "Ölçülen renk kutunun iş emrine uymuyor.")
    box.update(stage="transit", measurement=measure_id,
               lineMatch={key: measurement[key] for key in ("item_id", "measure_id", "recorded_at", "color")})
    box["matchEvent"] = station_event(order, "konveyor", "conveyor_matched", box, shift, datetime.now(timezone.utc).isoformat(),
                                      measure_id=measure_id, color_code=measurement["color"], notes=f"MEGA ITEM_ID={item_id}")
    verify_exit(order, run, box, measurement)
    return f'{box["id"]} hat ölçümüyle eşleştirildi.', True


def record_manual_conveyor_exit(order, run, fields, shift):
    box = next((row for row in run["boxes"] if row["id"] == fields.get("box")), None)
    require(box is not None and box["outcome"] == "good", "Kutu konveyör teslimine hazır değil.")
    color = fields.get("observedColor")
    require(color == box["color"], "Gözlenen renk kutunun iş emrine uymuyor.")
    confirmed(fields, "delivered", "Paketleme teslimi")
    reason = text(fields, "reason", "Elle doğrulama nedenini")
    prior = box.get("exitEvent") or {}
    if prior.get("event_type_code") == "conveyor_exit_manual":
        require(prior["notes"] == reason, "Kutu için farklı bir elle çıkış kaydı var.")
        return f'{box["id"]} için elle çıkış daha önce kaydedildi.', False
    require(box["stage"] == "handoff" and not box.get("lineMatch"), "Bu kutu elle çıkış için uygun değil.")
    now = datetime.now(timezone.utc)
    box.update(stage="exited", completedAt=int(now.timestamp() * 1000))
    box["exitEvent"] = station_event(order, "konveyor", "conveyor_exit_manual", box, shift, now.isoformat(),
                                     color_code=color, notes=reason)
    return f'{box["id"]} için operatörün çıkış kaydı alındı.', True


def reserve_cut_events(workflow, order_id, order_key, boxes):
    used = Counter()
    for box in boxes:
        used.update(box.get("cutEvents", {}))
    events = []
    for request_id, row in workflow["receipts"].items():
        action = row["action"]
        if action["operation"] == "cut" and (action["order_id"], action["order_key"]) == (order_id, order_key):
            events.append((row["recorded_at"], f"giyotin:manual:{request_id}", action["quantity"]))
    for event_id, row in workflow["protocol4"].get("events", {}).items():
        if row.get("count") and (row.get("orderId"), row.get("orderKey")) == (order_id, order_key):
            events.append((row["recordedAt"], f"giyotin:nano:{event_id}", row["count"]))
    allocated = {}
    remaining = TAPES_PER_BOX
    for _, uid, count in sorted(events):
        take = min(remaining, count - used[uid])
        if take > 0:
            allocated[uid] = take
            remaining -= take
        if not remaining:
            break
    return allocated


def record_tablet_action(state, station, action, fields, shift, finalize_order):
    workflow = state["cuttingWorkflow"]
    if station == "paketleme" and action == "seal" and isinstance(fields.get("orderKey"), str):
        closed = workflow["tabletRuns"].get(fields["orderKey"], {}).get("erpClosure")
        if closed:
            return "Koli kapanışı daha önce kaydedildi.", False
    context = routed_order(state, station)
    if context is None:
        require(not fields.get("orderKey"), "Aktif ERP iş emri değişti. Ekranı yenileyin.")
        return None, False
    order, progress, route = context
    require(fields.get("orderKey") == progress["order_key"], "Aktif ERP iş emri değişti. Ekranı yenileyin.")
    require(shift is not None, "Bu işleme başlamadan önce vardiyayı açın.")
    require(progress["cutting"]["order_open"], "ERP iş emri işleme açık değil.")
    require(order["productColor"] in COLORS, "ERP iş emrinin bant rengi belirli olmalı.")
    if action in {"cut", "start"}:
        require(fields.get("color") == order["productColor"], "Seçilen bant rengi ERP iş emrine uymuyor.")

    run = workflow["tabletRuns"].setdefault(progress["order_key"], empty_order_run())
    view = tablet_view(order, progress, route, run, station)
    working = {**view, "shifts": {station: shift}}
    if station == "giyotin":
        before = len(run["cutLog"])
        message = cutting(working, action, fields)
        if len(run["cutLog"]) == before:
            return message, False
        record = run["cutLog"][0]
        if record["result"] == "good":
            request_id = record["requestId"]
            require(request_id not in state["manualCoatingRecords"], "Kesim kayıt kimliği kullanımda.")
            try:
                duplicate = apply_cutting_action(state, progress, request_id, {
                    "operation": "cut", "order_id": order["orderId"], "order_key": progress["order_key"],
                    "operator": shift["operator"], "quantity": record["count"],
                })
            except ValueError as error:
                require(False, str(error))
            require(not duplicate, "Kesim kayıt kimliği kullanımda.")
    elif station == "bantlama":
        message = taping(working, action, fields)
        run["activeBox"] = working["activeBox"]
        if action == "start":
            receipts = available_box_receipts(state, progress["order_key"])
            require(receipts, "Bu iş emri için depodan boş kutu girişi gerekli.")
            reference, _ = receipts[0]
            box = run["activeBox"]
            box["emptyBoxReceipt"] = reference
            box["materialEvent"] = station_event(
                order, station, "empty_box_consumed", box, shift, datetime.now(timezone.utc).isoformat(),
                notes=f"Depo fişi: {reference}",
            )
            box["cutEvents"] = reserve_cut_events(workflow, order["orderId"], progress["order_key"], run["boxes"])
            require(sum(box["cutEvents"].values()) == TAPES_PER_BOX, "Bu kutu için doğrulanmış iki kesim kaydı gerekli.")
        if action == "finish":
            completed = run["boxes"][-1]
            completed.update(orderId=order["orderId"], cutEvents=view["activeBox"].get("cutEvents", {}))
            completed.update({key: view["activeBox"][key] for key in ("emptyBoxReceipt", "materialEvent")
                              if key in view["activeBox"]})
            outcome = completed["outcome"]
            completed["productionEvent"] = {
                "event_uid": f'bantlama:manual:{progress["order_key"]}:{completed["id"]}',
                "recorded_at": datetime.fromtimestamp(completed["taping"]["at"] / 1000, timezone.utc).isoformat(),
                "production_order_id": order["orderId"], "station_order_id": route[station]["station_order_id"],
                "station_code": station, "event_type_code": {"good": "taping_completed", "rework": "taping_rework",
                                                            "scrap": "taping_scrap"}[outcome], "item_id": completed["id"],
                "operator": shift["operator"], "quantity": 1, "unit": route[station]["unit"],
                "notes": "; ".join(filter(None, [completed["reason"],
                                                  *(f"{uid} ({count})" for uid, count in completed["cutEvents"].items())])),
            }
    elif station == "konveyor":
        if action == "manual-exit":
            message, changed = record_manual_conveyor_exit(order, run, fields, shift)
        else:
            message, changed = match_conveyor_box(state, order, run, action, fields, shift)
        if not changed:
            return message, False
    else:
        if action == "seal":
            confirmed(fields, "confirmed", "Paket kapanışı")
        message = packing(working, action, fields)
        run["carton"] = working["carton"]
        if action == "seal":
            packed = [box for box in run["boxes"] if box["stage"] == "packed"]
            stamp = datetime.now(timezone.utc).isoformat()
            package_size = boxes_per_package(order)
            for index in range(0, len(packed), package_size):
                package = packed[index:index + package_size]
                box = package[0]
                fields = {"measure_id": box.get("measurement", ""), "color_code": box["color"]}
                if package_size > 1:
                    fields["notes"] = "Kutu kimlikleri: " + ", ".join(row["id"] for row in package)
                box["packingEvent"] = station_event(order, station, "packing_closed", box, shift, stamp, **fields)
            finalize_order(state, order, run, packed, stamp)
    run["revision"] += 1
    return message, True
