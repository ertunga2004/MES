"""B1.3 / T4: altin tekrar oynatma (D5, D8, D9).

Gercek bir saha gununun (fixture basligindaki kaynak) Mega satirlari
`MqttIngestClient._on_message` ile oynatilir; gercek `DashboardStore` ve
`OeeRuntimeStateManager` gecici bir durum dosyasiyla calisir, Excel yazici
sahtedir. Her satirin zamani fixture'daki `logged_at`'tir
(`mes_web.mqtt_runtime.utc_now_text` yamalanir), bu yuzden sonuc belirleyicidir.

Dondurulanlar: ayristirici olay turleri, durum degistiren satirlar, `counts`,
`station1` (transferCount dahil), `queueOrder` ve her degisimdeki izi, `recentItemIds`, urunlerin
renk/durum alanlari, dashboard sayaclari ve Excel yaziciya giden cagri sayilari.
Beklenen dosya elle degistirilmez: `tools/golden_fixture_olustur.py beklenen`
ile, gerekceli ayri commit'te yenilenir (yalniz Atolye).
"""
from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import collections
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from mes_web.config import AppConfig
from mes_web.mqtt_runtime import MqttIngestClient
from mes_web.oee_state import OeeRuntimeStateManager
from mes_web.parsers import parse_mega_event_from_log
from mes_web.store import DashboardStore

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
FIXTURE_PATH = FIXTURE_DIR / "mega_golden.jsonl"
EXPECTED_PATH = FIXTURE_DIR / "golden_expected.json"

ITEM_ALANLARI = (
    "item_id",
    "measure_id",
    "sensor_color",
    "final_color",
    "color",
    "decision_source",
    "sensor_decision_source",
    "finalization_reason",
    "review_required",
    "queue_status",
    "pick_started",
    "pick_trigger_source",
    "count_in_oee",
    "mismatch_flag",
)


class _KayitciExcelSink:
    """Excel yaziciyi taklit eder: yalniz cagri adini ve argumanlari tutar."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        def _kaydet(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args))

        return _kaydet


def fixture_oku() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    satirlar = [json.loads(line) for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    return satirlar[0]["meta"], satirlar[1:]


def golden_replay() -> dict[str, Any]:
    _meta, kayitlar = fixture_oku()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
        state_path = Path(temp_dir) / "oee_runtime_state.json"
        with patch.dict(os.environ, {"MES_WEB_OEE_RUNTIME_STATE_PATH": str(state_path)}, clear=False):
            config = AppConfig.from_env()
            store = DashboardStore(config)
            oee = OeeRuntimeStateManager(state_path)
            sink = _KayitciExcelSink()
            client = MqttIngestClient(config, store, excel_sink=sink, oee_state_manager=oee)

            degisen: list[int] = []
            kuyruk_izi: list[list[Any]] = []
            asil_apply = oee.apply_mega_log
            olay_turleri: collections.Counter[str] = collections.Counter()
            for kayit in kayitlar:
                parsed = parse_mega_event_from_log(kayit["payload"])
                olay_turleri[parsed["event_type"] if parsed else "-"] += 1

                def _izle(line: str, received_at: str, _seq: int = kayit["seq"]) -> bool:
                    sonuc = asil_apply(line, received_at)
                    if sonuc:
                        degisen.append(_seq)
                        kuyruk_izi.append([_seq, list(oee.read_state()["queueOrder"])])
                    return sonuc

                with patch("mes_web.mqtt_runtime.utc_now_text", return_value=kayit["logged_at"]), patch.object(
                    oee, "apply_mega_log", side_effect=_izle
                ):
                    client._on_message(None, None, SimpleNamespace(topic=kayit["topic"], payload=kayit["payload"].encode("utf-8")))

            state = oee.read_state()
            son_zaman = datetime.fromisoformat(kayitlar[-1]["logged_at"])
            snapshot = store.get_dashboard_snapshot(config.module_id, now=son_zaman)

    mega_log_cagrilari = [args for name, args in sink.calls if name == "record_mega_log"]
    return {
        "satir_sayisi": len(kayitlar),
        "olay_turleri": dict(sorted(olay_turleri.items())),
        "durum_degistiren_satirlar": degisen,
        "counts": state["counts"],
        "station1": state["station1"],
        "station2_ozet": {
            "status": state["station2"]["status"],
            "qualityCounts": state["station2"]["qualityCounts"],
            "cycle_sayisi": len(state["station2"]["cyclesById"]),
        },
        "queueOrder": state["queueOrder"],
        "queueOrder_izi": kuyruk_izi,
        "recentItemIds": state["recentItemIds"],
        "itemsById": {
            anahtar: {alan: item.get(alan) for alan in ITEM_ALANLARI}
            for anahtar, item in sorted(state["itemsById"].items())
        },
        "dashboard": {
            "counts": snapshot["counts"],
            "system_status": snapshot["system_status"],
            "vision_compare_mega": snapshot["vision_ingest"]["compare"]["mega"],
        },
        "excel": {
            "cagri_sayilari": dict(sorted(collections.Counter(name for name, _ in sink.calls).items())),
            "mega_log_birebir": mega_log_cagrilari == [(k["payload"], k["logged_at"]) for k in kayitlar],
        },
    }


class GoldenReplayTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.meta, cls.kayitlar = fixture_oku()
        cls.beklenen = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
        cls.birinci = golden_replay()
        cls.ikinci = golden_replay()

    def test_fixture_yalniz_mega_hat_satirlari(self) -> None:
        self.assertEqual(self.meta["satir_sayisi"], len(self.kayitlar))
        self.assertGreaterEqual(len(self.kayitlar), 300)
        self.assertLessEqual(len(self.kayitlar), 500)
        for kayit in self.kayitlar:
            self.assertEqual(kayit["topic"], "sau/iot/mega/konveyor/logs")
            self.assertTrue(kayit["payload"].startswith(("MEGA|", "ESP32|")), kayit["payload"])

    def test_iki_ardisik_kosu_ayni(self) -> None:
        self.assertEqual(self.birinci, self.ikinci)

    def test_ciktilar_donmus_degerle_ayni(self) -> None:
        for anahtar in self.beklenen:
            with self.subTest(alan=anahtar):
                self.assertEqual(self.birinci[anahtar], self.beklenen[anahtar])
        self.assertEqual(sorted(self.birinci), sorted(self.beklenen))

    def test_ana_sayaclar(self) -> None:
        # Okunabilir ozet; ayrinti golden_expected.json'da.
        self.assertEqual(self.birinci["station1"]["transferCount"], self.beklenen["station1"]["transferCount"])
        self.assertEqual(self.birinci["dashboard"]["counts"]["total"], self.beklenen["dashboard"]["counts"]["total"])
        self.assertEqual(self.birinci["queueOrder"], self.beklenen["queueOrder"])
        self.assertTrue(self.birinci["excel"]["mega_log_birebir"])


if __name__ == "__main__":
    unittest.main()
