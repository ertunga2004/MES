from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import json
import os
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.config import AppConfig
from mes_web.erpnext import client, hooks, outbox, reporter, source
from mes_web.oee_state import OeeRuntimeStateManager
from mes_web.stations.routes import build_station_router
from mes_web.stations.table import STATIONS
from test_erpnext_hooks import _manager


CREATION = "2026-12-15 11:00:00.000000"
BASLANGIC = datetime(2026, 12, 15, 8, 0, 0, 250000, tzinfo=timezone.utc)
CARD, STOCK, SUBMIT = "/api/resource/Job Card", "/api/resource/Stock Entry", "/api/method/frappe.client.submit"
HEPSI = ["kesim", "bantlama", "konveyor", "paketleme"]


def _an(dakika: float) -> datetime:
    return BASLANGIC + timedelta(minutes=dakika)


def _yerel(dakika: float) -> str:
    return _an(dakika).astimezone().strftime("%Y-%m-%d %H:%M:%S")


class FakeErpNext:
    """Kart sırasını, kayıp miktarını ve süre çakışmasını canlı ERPNext gibi denetler."""

    def __init__(self, *names: str, qty: int = 3) -> None:
        self.orders = {name: {"name": name, "qty": float(qty), "creation": CREATION, "docstatus": 1,
                              "status": "Not Started"} for name in names}
        self.cards = [{"name": f"{name}-JC{st.order}", "work_order": name, "operation": st.erpnext_operation,
                       "workstation": st.erpnext_workstation, "docstatus": 0, "for_quantity": float(qty),
                       "mes_notification_id": None, "time_logs": []}
                      for name in names for st in STATIONS]
        self.stock: list[dict] = []
        self.writes: list[tuple[str, str]] = []
        self.lose: set[str] = set()  # yazım gerçekleşir, yanıt bir kez kaybolur
        self.fail: dict[str, int] = {}  # yol -> HTTP kodu; yazım gerçekleşmez

    def card(self, name: str, station: str) -> dict:
        operation = next(st.erpnext_operation for st in STATIONS if st.id == station)
        return next(c for c in self.cards if (c["work_order"], c["operation"]) == (name, operation))

    def _error(self, message: str, code: int = 417) -> httpx.Response:
        return httpx.Response(code, json={"exception": "gizli iz", "_server_messages": json.dumps(
            [json.dumps({"message": f"<b>{message}</b>"})])})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET":
            return httpx.Response(200, json={"data": self._read(path, request.url.params)})
        self.writes.append((request.method, path))
        if path in self.fail:
            return self._error("Kart kilitli", self.fail[path])
        response = self._write(path, json.loads(request.content))
        if path in self.lose:
            self.lose.discard(path)
            raise httpx.ReadTimeout("lost")
        return response

    def _read(self, path: str, params):
        if path == "/api/resource/Work Order":
            return []
        if path.startswith("/api/resource/Work Order/"):
            return self.orders[path.rsplit("/", 1)[-1]]
        if path.startswith(STOCK + "/"):
            return next(s for s in self.stock if s["name"] == path.rsplit("/", 1)[-1])
        filters = json.loads(params["filters"])
        if path == STOCK:
            return [s for s in self.stock if s["mes_notification_id"] == filters[0][2]]
        assert path == CARD
        if filters[0][0] == "work_order":
            return [c for c in self.cards if c["docstatus"] < 2
                    and (c["work_order"], c["operation"]) == (filters[0][2], filters[1][2])]
        return [log for c in self.cards if c["docstatus"] < 2 and c["workstation"] == filters[0][2]
                for log in c["time_logs"] if log["to_time"] > filters[2][3]]

    def _write(self, path: str, body: dict) -> httpx.Response:
        if path.startswith(CARD + "/"):
            card = next(c for c in self.cards if c["name"] == path.rsplit("/", 1)[-1])
            [log] = body["time_logs"]
            if card["docstatus"] != 0 or log["from_time"] >= log["to_time"]:
                return self._error("Kart uygun değil")
            if body["process_loss_qty"] != card["for_quantity"] - log["completed_qty"]:
                return self._error("Kayıp eksik")
            if any(other["workstation"] == card["workstation"] and dolu["from_time"] < log["to_time"]
                   and dolu["to_time"] > log["from_time"] for other in self.cards for dolu in other["time_logs"]):
                return self._error("Süre çakışıyor")
            onceki = [c for c in self.cards if c["work_order"] == card["work_order"]][:self._sira(card)]
            if any(c["docstatus"] != 1 for c in onceki):
                return self._error("Önceki operasyon bitmedi")
            card.update(body)
            return httpx.Response(200, json={"data": card})
        if path.endswith(".make_stock_entry"):
            return httpx.Response(200, json={"message": {
                "work_order": body["work_order_id"], "purpose": body["purpose"], "fg_completed_qty": body["qty"],
                "from_warehouse": "Stores - ATL", "to_warehouse": "Finished Goods - ATL"}})
        if path == STOCK:
            assert all(s["mes_notification_id"] != body["mes_notification_id"] for s in self.stock)
            self.stock.append({**body, "name": f"STOCK-{len(self.stock) + 1}"})
            return httpx.Response(200, json={"data": self.stock[-1]})
        if path == SUBMIT:
            entry = next(s for s in self.stock if s["name"] == body["doc"]["name"])
            entry["docstatus"] = 1
            self.orders[entry["work_order"]]["status"] = "Completed"
            return httpx.Response(200, json={"message": entry})
        if path.endswith(".close_work_order"):
            self.orders[body["work_order"]]["status"] = "Closed"
            return httpx.Response(200, json={"message": "Closed"})
        order = self.orders[path.rsplit("/", 1)[-1]]
        order.update(body)
        return httpx.Response(200, json={"data": order})

    def _sira(self, card: dict) -> int:
        return next(st.order for st in STATIONS if st.erpnext_operation == card["operation"]) - 1


class ReporterTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.dict(os.environ, {"MES_WEB_OEE_RUNTIME_STATE_PATH": str(self.root / "oee_runtime_state.json")}))
        self.config = replace(AppConfig.from_env(), erpnext_url="http://erpnext.invalid",
                              work_order_source="erpnext", kip="gercek")
        self.directory = outbox.folder(self.config.oee_runtime_state_path)
        self._setup("A")

    def _setup(self, *names: str) -> None:
        self.erp = FakeErpNext(*names)
        transport = httpx.MockTransport(self.erp)
        for module, cls in ((reporter, "ErpNextWriter"), (client, "ErpNextClient")):
            asil = getattr(module, cls)
            self.enterContext(patch.object(module, cls, partial(getattr(asil, "func", asil), transport=transport)))
        self.manager = _manager(str(self.root), [
            {"orderId": name, "productCode": "BOX-RED", "productColor": "red", "quantity": 3,
             "erpnext": {"name": name, "creation": CREATION}} for name in names])

    def _bitir(self, name: str = "A", istasyonlar: list[str] = HEPSI, *, saglam: int = 3, kayma: float = 0, **ek) -> None:
        """Her istasyon 10 dakika sürer. Kesim satırındaki adet bant sayısıdır."""
        rows: dict = {"akis": 2, **ek}
        for i, sid in enumerate(istasyonlar):
            rows[sid] = {"durum": "bitti", "adet": 7 if sid == "kesim" else 3 if sid == "bantlama" else saglam,
                         "basladi_at": _an(kayma + 10 * i).isoformat(), "bitti_at": _an(kayma + 10 * i + 10).isoformat()}
        if not saglam and "konveyor" in istasyonlar:
            rows["paketleme"] = {"durum": "bitti", "adet": 0, "bitti_at": _an(30).isoformat(), "atlandi": True}

        def yaz(state):
            state.setdefault("stations", {}).setdefault("orders", {})[name] = rows
            return None, True

        self.manager.edit_stations(yaz)

    def _poll(self) -> dict:
        self.assertFalse(hooks.poll(self.manager, self.config))
        return source.for_manager(self.manager).status()

    def test_finished_stations_submit_the_same_draft_cards_once_then_one_manufacture(self) -> None:
        self._bitir(istasyonlar=["kesim", "bantlama"])
        durum = self._poll()
        self.assertEqual([c["docstatus"] for c in self.erp.cards], [1, 1, 0, 0])
        self.assertEqual((durum["durum"], durum["bekleyen_is"], durum["reddedilenler"]), ("connected", 0, []))
        self._bitir()
        self.assertEqual(self._poll()["emirler"], {"A": {"gonderilen": 5, "bekleyen": 0, "reddedilen": 0}})
        yazilan = list(self.erp.writes)
        self._poll()
        self.assertEqual(self.erp.writes, yazilan)
        self.assertEqual([c["docstatus"] for c in self.erp.cards], [1, 1, 1, 1])
        kesim = self.erp.card("A", "kesim")
        self.assertEqual(kesim["time_logs"], [{"from_time": _yerel(0), "to_time": _yerel(10), "completed_qty": 3}])
        self.assertEqual(len({c["mes_notification_id"] for c in self.erp.cards}), 4)
        self.assertEqual([(s["fg_completed_qty"], s["docstatus"]) for s in self.erp.stock], [(3, 1)])
        self.assertEqual(self.erp.orders["A"]["status"], "Completed")

    def test_scrap_is_written_as_process_loss_and_manufacture_uses_order_quantity(self) -> None:
        self._bitir(saglam=2)
        self._poll()
        self.assertEqual([(c["time_logs"][0]["completed_qty"], c["process_loss_qty"]) for c in self.erp.cards],
                         [(3, 0), (3, 0), (2, 1), (2, 1)])
        self.assertEqual([s["fg_completed_qty"] for s in self.erp.stock], [3])

    def test_all_scrap_closes_order_without_packing_card_or_manufacture(self) -> None:
        self._bitir(istasyonlar=HEPSI[:3], saglam=0)
        self._poll()
        self.assertEqual([c["docstatus"] for c in self.erp.cards], [1, 1, 1, 0])
        self.assertEqual((self.erp.stock, self.erp.orders["A"]["status"]), ([], "Closed"))
        yazilan = list(self.erp.writes)
        self._poll()
        self.assertEqual(self.erp.writes, yazilan)

    def test_lost_replies_resume_without_duplicates_after_mes_restart(self) -> None:
        self._bitir()
        self.erp.lose = {f"{CARD}/A-JC1", f"{CARD}/A-JC4", STOCK, SUBMIT}
        for _ in range(4):
            self.assertEqual(self._poll()["durum"], "degraded")
            self.manager = OeeRuntimeStateManager(self.manager.path)  # MES yeniden açıldı
        self.assertEqual(self._poll()["durum"], "connected")
        sayi = Counter(self.erp.writes)
        self.assertEqual([sayi["PUT", f"{CARD}/A-JC{i}"] for i in range(1, 5)], [1, 1, 1, 1])
        self.assertEqual((sayi["POST", STOCK], sayi["POST", SUBMIT]), (1, 1))
        self.assertEqual(self.erp.orders["A"]["status"], "Completed")

    def test_lost_close_reply_is_reconciled(self) -> None:
        self._bitir(saglam=0)
        kapat = reporter._WORK_ORDER_METHOD + "close_work_order"
        self.erp.lose = {kapat}
        self._poll()
        self._poll()
        self.assertEqual(Counter(self.erp.writes)["POST", kapat], 1)
        self.assertEqual(source.for_manager(self.manager).status()["bekleyen_is"], 0)

    def test_jobs_are_derived_from_state_when_outbox_is_lost(self) -> None:
        self._bitir()
        self._poll()
        yazilan = list(self.erp.writes)
        for path in self.directory.glob("*.json"):
            path.unlink()
        self.assertEqual(self._poll()["emirler"]["A"]["gonderilen"], 5)
        self.assertEqual(self.erp.writes, yazilan)

    def test_offline_poll_still_persists_jobs(self) -> None:
        self._bitir()
        with patch.object(client.ErpNextClient.func, "list_open_work_orders", side_effect=client.ErpUnavailable("x")):
            durum = self._poll()
        self.assertEqual((durum["durum"], durum["bekleyen_is"], self.erp.writes), ("offline", 5, []))

    def test_cancelled_legacy_and_non_erp_orders_have_no_jobs(self) -> None:
        self._bitir(erp_iptal=True)
        self.assertEqual(reporter.isler(self.manager.read_state()), [])
        self._bitir(akis=1)
        self.assertEqual(reporter.isler(self.manager.read_state()), [])
        self._bitir()
        state = self.manager.read_state()
        state["workOrders"]["ordersById"]["A"]["erpnext"] = {}
        self.assertEqual(reporter.isler(state), [])
        self.assertEqual(reporter.isler({}), [])

    def test_order_cancelled_in_erpnext_before_sending_is_never_written(self) -> None:
        self._bitir()
        self.erp.orders["A"].update(docstatus=2, status="Cancelled")
        durum = self._poll()
        self.assertEqual(durum["reddedilenler"], [{"emir": "A", "is": "kesim", "sebep": "erpnext_iptal"}])
        self.assertEqual(self.erp.writes, [])

    def test_order_cancelled_after_manufacture_draft_is_never_submitted(self) -> None:
        self._bitir()
        self.erp.lose = {STOCK}
        self._poll()  # taslak açıldı, yanıt kayboldu
        self.erp.orders["A"].update(docstatus=2, status="Cancelled")
        self.assertEqual(self._poll()["reddedilenler"], [{"emir": "A", "is": "mamul_girisi", "sebep": "erpnext_iptal"}])
        self.assertEqual([s["docstatus"] for s in self.erp.stock], [0])

    def test_corrupt_job_file_is_rebuilt_from_state_without_a_second_write(self) -> None:
        self._bitir()
        self._poll()
        yazilan = list(self.erp.writes)
        for path in self.directory.glob("*.json"):
            path.write_text('{"status":', encoding="utf-8")
        self.assertEqual(self._poll()["emirler"]["A"]["gonderilen"], 5)
        self.assertEqual(self.erp.writes, yazilan)

    def test_rejected_job_blocks_only_its_own_order_and_can_be_retried(self) -> None:
        self._setup("A", "B")
        self._bitir("A")
        self._bitir("B", kayma=60)
        self.erp.fail = {f"{CARD}/A-JC2": 417}
        with self.assertLogs("mes_web.erpnext.outbox", level="ERROR") as logs:
            durum = self._poll()
        self.assertNotIn("gizli iz", str(logs.output))
        self.assertEqual(durum["reddedilenler"],
                         [{"emir": "A", "is": "bantlama", "sebep": "erpnext_http_417: Kart kilitli"}])
        self.assertEqual(durum["hatalar"], [{"neden": "bantlama: erpnext_http_417: Kart kilitli", "emir": "A"}])
        self.assertEqual(durum["emirler"], {"A": {"gonderilen": 1, "bekleyen": 3, "reddedilen": 1},
                                            "B": {"gonderilen": 5, "bekleyen": 0, "reddedilen": 0}})
        self._poll()
        self.assertEqual(Counter(self.erp.writes)["PUT", f"{CARD}/A-JC2"], 1)

        self.erp.fail = {}
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: None, lambda: "", self.root))
        with TestClient(app) as api:
            self.assertEqual(api.post("/api/v2/erpnext/yeniden-dene").json(), {"siraya_alinan": 1})
            self._poll()
            durum = api.get("/api/v2/erpnext").json()
        self.assertEqual((durum["reddedilenler"], durum["hatalar"], durum["bekleyen_is"]), ([], [], 0))
        self.assertEqual(self.erp.orders["A"]["status"], "Completed")

    def test_conflict_is_temporary_for_one_order_but_server_error_ends_the_turn(self) -> None:
        self._setup("A", "B")
        self._bitir("A")
        self._bitir("B", kayma=60)
        self.erp.fail = {f"{CARD}/A-JC1": 409}
        self.assertEqual(self._poll()["emirler"]["B"]["gonderilen"], 5)
        self.assertEqual(source.for_manager(self.manager).status()["durum"], "degraded")
        self.erp.fail = {f"{CARD}/A-JC1": 503}
        durum = self._poll()
        self.assertEqual((durum["durum"], durum["bekleyen_is"], durum["reddedilenler"]), ("degraded", 5, []))
        self.erp.fail = {}
        self.assertEqual(self._poll()["bekleyen_is"], 0)

    def test_card_approved_by_someone_else_is_rejected(self) -> None:
        self._bitir()
        self.erp.card("A", "kesim").update(docstatus=1, mes_notification_id="BASKA")
        self.assertEqual(self._poll()["reddedilenler"],
                         [{"emir": "A", "is": "kesim", "sebep": "kart_baska_kimlikle_onayli"}])
        self.assertEqual(self.erp.writes, [])

    def test_overlapping_cards_move_after_the_known_end(self) -> None:
        self._setup("A", "B")
        self._bitir("A")
        self._bitir("B", kayma=5)
        self.assertEqual(self._poll()["reddedilenler"], [])
        loglar = [sorted((c["time_logs"][0] for c in self.erp.cards if c["workstation"] == st.erpnext_workstation),
                         key=lambda log: log["from_time"]) for st in STATIONS]
        for ilk, ikinci in loglar:
            self.assertEqual(ikinci["from_time"], ilk["to_time"])

    def test_interval_shift_is_bounded_and_at_least_one_second(self) -> None:
        t = [datetime(2026, 12, 15, 11, 0, s) for s in range(10)]
        self.assertEqual(reporter.bos_aralik(t[1], t[1], []), (t[1], t[2]))
        self.assertEqual(reporter.bos_aralik(t[2], t[1], []), (t[2], t[3]))
        self.assertEqual(reporter.bos_aralik(t[0], t[2], [(t[2], t[4])]), (t[0], t[2]))
        self.assertEqual(reporter.bos_aralik(t[0], t[2], [(t[4], t[6]), (t[1], t[3]), (t[3], t[4])]), (t[6], t[7]))

    def test_old_format_and_corrupt_files_stay_on_disk_and_are_visible_once(self) -> None:
        eski = {"id": "MES-ESKI", "name": "ESKI", "creation": CREATION, "good_qty": 2, "qty": 3, "short": True,
                "status": "queued", "fg": "pending", "close": "pending"}
        outbox.write_job(self.directory / "00.json", eski)
        outbox.write_job(self.directory / "01.json", {**eski, "name": "ESKI-2", "status": "sent"})
        outbox.write_job(self.directory / "02.json", {"status": "queued"})
        self._bitir()
        with self.assertLogs("mes_web.erpnext.outbox", level="ERROR") as logs:
            self._poll()
            durum = self._poll()
        self.assertEqual(len(logs.output), 2)
        self.assertEqual(durum["hatalar"], [{"neden": "eski_bicim_bildirim_gonderilmedi", "emir": "ESKI"},
                                            {"neden": "outbox_kaydi_okunamadi", "emir": "02"}])
        self.assertEqual((durum["bekleyen_is"], list(durum["emirler"])), (0, ["A"]))
        self.assertEqual(json.loads((self.directory / "00.json").read_text(encoding="utf-8")), eski)

    def test_unwritable_outbox_is_visible_and_sim_writes_nothing(self) -> None:
        self._bitir()
        self.assertFalse(hooks.poll(self.manager, replace(self.config, kip="sim")))
        self.assertFalse(self.directory.exists())
        self.directory.write_text("occupied", encoding="utf-8")
        with self.assertLogs("mes_web.erpnext.outbox", level="ERROR"):
            durum = self._poll()
        self.assertEqual((durum["hatalar"], self.erp.writes), ([{"neden": "outbox_yazilamadi", "emir": "A"}], []))


if __name__ == "__main__":
    unittest.main()
