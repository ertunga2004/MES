#!/usr/bin/env bash
# MES Web tek baslatici (macOS). Windows karsiligi: "MES Web.cmd".
#   "MES Web.command"            gunluk kullanim (0.0.0.0:8080, tarayiciyi acar)
#   "MES Web.command" demo       yerel test brokeri, read_only, yayin kapali
#   "MES Web.command" izle       gercek hat brokeri, yalniz dinler
#   "MES Web.command" fiziksel   gercek hat brokeri, komutlar donanimi hareket ettirir
#   "MES Web.command" sim        ayrik SIM broker konulari ve kayitlar (127.0.0.1:8090)
#   "MES Web.command" demo erp   is emirlerini yerel ERPNext'ten ceker
# Sunucu bu pencerede on planda calisir; pencere kapaninca kapanir. Port 8080, SIM kipi 8090.
# Ajan kullanimi: "Baslaticilar/MES Web.command" demo
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_PY="$REPO_ROOT/.venv/bin/python"
PORT=8080
KIP="$(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]')"
ERP=0
case "${2:-}" in
  [eE][rR][pP]) ERP=1 ;;
esac

fail() {
  echo
  echo "MES Web launcher failed: $1"
  echo "Gecerli kipler: demo, izle, fiziksel, sim (bos = gunluk kullanim)."
  exit 1
}

print_links() {
  echo "Dashboard : http://127.0.0.1:${PORT}/"
  echo "Kiosk     : http://127.0.0.1:${PORT}/kiosk/kiosk-test-1"
  echo "Teknisyen : http://127.0.0.1:${PORT}/technician/tech-1"
}

open_browser_when_ready() {
  (
    for _ in $(seq 1 90); do
      if curl -s -o /dev/null --max-time 2 "http://127.0.0.1:${PORT}/health"; then
        open "http://127.0.0.1:${PORT}"
        open "http://127.0.0.1:${PORT}/kiosk/kiosk-test-1"
        open "http://127.0.0.1:${PORT}/technician/tech-1"
        exit 0
      fi
      sleep 1
    done
  ) &
}

cd "$REPO_ROOT"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

unset MES_WEB_GIYOTIN_IZIN
if [ -z "$KIP" ]; then
  if [ "$ERP" -eq 1 ]; then
    fail "erp argumanindan once demo, izle veya fiziksel kipi gerekli."
  fi
  if [ -x "$VENV_PY" ]; then
    PY="$VENV_PY"
  elif command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
  else
    fail "Python bulunamadi. Kurulum icin docs/KURULUM.md dosyasina bakin."
  fi
  export MES_WEB_HOST=0.0.0.0
  export MES_WEB_PORT="$PORT"
  echo "Baslatiliyor: MES Web"
  echo "Calisma klasoru: $REPO_ROOT"
  print_links
  echo "Ag erisimi: http://<BU_BILGISAYAR_IP>:${PORT}/kiosk/kiosk-test-1"
  echo "Tarayici: server hazir olunca panel, kiosk ve teknisyen ekranlari otomatik acilacak."
  echo
  open_browser_when_ready
  exec "$PY" -m mes_web
fi

case "$KIP" in
  demo) MODE=Demo ;;
  izle) MODE=Observe ;;
  fiziksel) MODE=Physical ;;
  sim)
    if [ "$ERP" -eq 1 ]; then
      fail "SIM kipi erp argumani ile baslatilamaz."
    fi
    MODE=Sim
    ;;
  *) fail "Bilinmeyen kip: $KIP" ;;
esac

if [ ! -x "$VENV_PY" ]; then
  fail "Proje Python ortami bulunamadi: .venv/bin/python. Kurulum icin docs/KURULUM.md dosyasina bakin."
fi

# Disaridan gelen MES_WEB_* ayarlarini yok say; kip ayarlari asagida eksiksiz kurulur.
for name in $(compgen -e | grep '^MES_WEB_' || true); do
  unset "$name"
done
if [ "$ERP" -eq 1 ]; then
  export MES_WEB_WORK_ORDER_SOURCE=erpnext
  if ! curl --noproxy '*' --fail --silent --max-time 2 --output /dev/null \
    http://127.0.0.1:8081/api/method/ping; then
    echo "ERPNext kapalı" >&2
  fi
fi
case "$MODE" in Demo|Physical) export MES_WEB_GIYOTIN_IZIN=acik ;; esac
export MES_WEB_HOST=127.0.0.1
export MES_WEB_PORT="$PORT"
export MES_WEB_TOPIC_ROOT=sau/iot/mega/konveyor
export MES_WEB_MQTT_HOST=127.0.0.1
export MES_WEB_MQTT_PORT=18883
export MES_WEB_COMMAND_MODE=read_only
export MES_WEB_PUBLISH_ENABLED=false
export MES_WEB_MANUAL_COMMAND_ENABLED=false
export MES_WEB_VISION_INGEST_ENABLED=false
export MES_WEB_VISION_UI_VISIBLE=false
export MES_WEB_EXCEL_ENABLED=true
export MES_WEB_OEE_RUNTIME_STATE_PATH="$REPO_ROOT/logs/oee_runtime_state.json"
export MES_WEB_EXCEL_TEMPLATE_PATH="$REPO_ROOT/MES_Konveyor_Veritabani_Sablonu.xlsx"
export MES_WEB_FERP_IMPORT_DIR="$REPO_ROOT/mes_web/ferp_import"
export MES_WEB_WORK_ORDERS_DIR="$MES_WEB_FERP_IMPORT_DIR"
export MES_WEB_FERP_EXPORT_PENDING_DIR="$REPO_ROOT/logs/ferp_exports/pending"
export MES_WEB_FERP_EXPORT_EXAMPLES_DIR="$REPO_ROOT/logs/ferp_exports/examples/ferp_xls_seeded"
export MES_WORKBOOK_SCHEMA_VALIDATION_ENABLED=false
export MES_MASTERDATA_VALIDATION_ENABLED=false

# demo gercek veriye dokunmaz: durum dosyasi, Excel ve FERP ciktisi logs/demo altinda.
if [ "$MODE" = "Demo" ]; then
  DEMO_DIR="$REPO_ROOT/logs/demo"
  mkdir -p "$DEMO_DIR/ferp_exports/pending"
  export MES_WEB_OEE_RUNTIME_STATE_PATH="$DEMO_DIR/oee_runtime_state.json"
  export MES_WEB_EXCEL_WORKBOOK_PATH="$DEMO_DIR/MES_Konveyor_Veritabani_demo.xlsx"
  export MES_WEB_FERP_EXPORT_PENDING_DIR="$DEMO_DIR/ferp_exports/pending"
  export MES_WEB_FERP_EXPORT_EXAMPLES_DIR="$DEMO_DIR/ferp_exports/examples/ferp_xls_seeded"
  echo "Demo verisi: $DEMO_DIR (gercek veriye dokunulmaz)"
fi

if [ "$MODE" = "Sim" ]; then
  PORT=8090
  export MES_WEB_KIP=sim
  export MES_WEB_PORT="$PORT"
  export MES_WEB_HOST=127.0.0.1
  export MES_WEB_TOPIC_ROOT=sau/iot/sim/mega/konveyor
  export MES_WEB_GIYOTIN_KOK=sau/iot/sim/giyotin
  export MES_WEB_GIYOTIN_IZIN=acik
  export MES_WEB_MQTT_HOST=broker.emqx.io
  export MES_WEB_MQTT_PORT=1883
  export MES_WEB_COMMAND_MODE=read_only
  export MES_WEB_PUBLISH_ENABLED=false
  export MES_WEB_WORK_ORDER_SOURCE=file

  SIM_DIR="$REPO_ROOT/logs/sim"
  mkdir -p "$SIM_DIR/ferp_exports/pending"
  export MES_WEB_OEE_RUNTIME_STATE_PATH="$SIM_DIR/oee_runtime_state.json"
  export MES_WEB_EXCEL_WORKBOOK_PATH="$SIM_DIR/MES_SIM.xlsx"
  export MES_WEB_FERP_EXPORT_PENDING_DIR="$SIM_DIR/ferp_exports/pending"
  export MES_WEB_FERP_EXPORT_EXAMPLES_DIR="$SIM_DIR/ferp_exports/examples/ferp_xls_seeded"
  echo "SIM verisi: $SIM_DIR"
fi

if [ "$MODE" = "Observe" ] || [ "$MODE" = "Physical" ]; then
  export MES_WEB_MQTT_HOST=broker.emqx.io
  export MES_WEB_MQTT_PORT=1883
fi
if [ "$MODE" = "Physical" ]; then
  export MES_WEB_COMMAND_MODE=full_live
  export MES_WEB_PUBLISH_ENABLED=true
  export MES_WEB_MANUAL_COMMAND_ENABLED=true
fi

echo "MES Web - Kip: $KIP ($MODE)"
print_links
echo "MQTT      : ${MES_WEB_MQTT_HOST}:${MES_WEB_MQTT_PORT}"
echo "Raspberry Pi gerekli degil. Durdurmak icin Ctrl+C veya pencereyi kapatin."
case "$MODE" in
  Demo) echo "Yerel test brokeri acik degilse Broker Offline normaldir; web ekranlari calisir." ;;
  Observe) echo "Fiziksel hat dinlenir; MQTT komut gonderimi kapali." ;;
  Physical) echo "FIZIKSEL KONTROL: Ekrandaki komutlar ESP32/Mega uzerinden donanimi hareket ettirebilir." ;;
esac

exec "$VENV_PY" -m mes_web
