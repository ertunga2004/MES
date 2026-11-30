"""Yield the persisted station event records and their production-run keys."""


def iter_station_events(state):
    workflow = state.get("cuttingWorkflow") or {}
    for event_id, record in (workflow.get("protocol4") or {}).get("events", {}).items():
        if record.get("count") and not record.get("unresolved"):
            yield {
                "event_uid": f"giyotin:nano:{event_id}", "recorded_at": record.get("recordedAt"),
                "production_order_id": record.get("orderId"), "station_order_id": record.get("stationOrderId"),
                "station_code": "giyotin", "event_type_code": "giyotin_cut_completed",
                "operator": record.get("operator"), "quantity": record["count"], "unit": record.get("unit") or "adet",
                "notes": "operator_reconciled" if record.get("resolution") == "completed" else "",
            }, record.get("orderKey")

    for station, event_type, records in (
        ("giyotin", "manual_cut_recorded", workflow.get("receipts") or {}),
        ("kaplama", "coating_completed", state.get("manualCoatingRecords") or {}),
    ):
        for request_id, record in records.items():
            action = record.get("action", record)
            yield {
                "event_uid": f"{station}:manual:{request_id}", "recorded_at": record.get("recorded_at"),
                "production_order_id": action.get("order_id"), "station_order_id": record.get("station_order_id"),
                "station_code": station, "event_type_code": event_type,
                "operator": action.get("operator"), "quantity": action.get("quantity"),
                "unit": record.get("unit") or "adet",
            }, action.get("order_key")

    for order_key, run in (workflow.get("tabletRuns") or {}).items():
        if (run.get("activeBox") or {}).get("materialEvent"):
            yield run["activeBox"]["materialEvent"], order_key
        for box in run["boxes"]:
            for key in ("materialEvent", "productionEvent", "matchEvent", "exitEvent", "packingEvent"):
                if key in box:
                    yield box[key], order_key
