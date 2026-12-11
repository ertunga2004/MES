"""T0 test izolasyonu (docs/BILINEN-SORUNLAR.md S1).

Test paketi gercek `logs/` klasorune yazmamali. `mes_web.app` iceri aktarilinca
modul duzeyinde `AppConfig.from_env()` ile tekiller kurulur ve varsayilan yollar
`<repo>/logs/` altini gosterir. Bu modul, herhangi bir `mes_web` iceri aktarimindan
ONCE, yazilabilir butun yollari surec basina tek bir gecici klasore, MQTT brokerini ve
ERPNext adresini 127.0.0.1'de kapali bir porta yonlendirir (F1.8).

Kural: `tests/test_*.py` icinde `mes_web` kullanan her dosya, ilk `mes_web`
iceri aktarimindan once `import ortam_izolasyonu` satirini tasir.
`tests/test_ortam_izolasyonu.py` bunu denetler.

Calistirma: `python -m unittest discover -s tests` (tests/ sys.path'e eklenir).
Bir testin kendi `patch.dict(os.environ, ...)` ayari bunlarin ustune yazar ve
cikista buraya geri doner.
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

# Ortam degiskeni -> gecici kok altindaki goreli yol.
YONLENDIRILEN_YOLLAR: dict[str, str] = {
    "MES_WEB_OEE_RUNTIME_STATE_PATH": "logs/oee_runtime_state.json",
    "MES_WEB_FERP_EXPORT_PENDING_DIR": "logs/ferp_exports/pending",
    "MES_WEB_FERP_EXPORT_EXAMPLES_DIR": "logs/ferp_exports/examples/ferp_xls_seeded",
    "MES_WEB_EXCEL_WORKBOOK_PATH": "logs/MES_Konveyor_Veritabani_test.xlsx",
}

# F1.8: ag yalitimi. Stub'suz bir test (or. startup calisan TestClient) gercek hat brokerina
# (`broker.emqx.io`) ya da gercek ERPNext'e gitmesin: ikisi de 127.0.0.1'de kapali porta.
KAPALI_PORT = "1"
AG_YONLENDIRMELERI: dict[str, str] = {
    "MES_WEB_MQTT_HOST": "127.0.0.1",
    "MES_WEB_MQTT_PORT": KAPALI_PORT,
    "MES_WEB_ERPNEXT_URL": f"http://127.0.0.1:{KAPALI_PORT}",
}

_KOK_ANAHTARI = "MES_TEST_GECICI_KOK"


def _kur() -> Path:
    mevcut = os.environ.get(_KOK_ANAHTARI)
    if mevcut:
        return Path(mevcut)
    kok = Path(tempfile.mkdtemp(prefix="mes-test-"))
    os.environ[_KOK_ANAHTARI] = str(kok)
    for anahtar, goreli in YONLENDIRILEN_YOLLAR.items():
        os.environ[anahtar] = str(kok / goreli)
    os.environ.update(AG_YONLENDIRMELERI)
    atexit.register(shutil.rmtree, kok, True)
    return kok


GECICI_KOK = _kur()
