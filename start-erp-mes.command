#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ -x ERP/.venv/bin/python ]; then
    exec ERP/.venv/bin/python local_erp_mes.py "$@"
fi
exec python3 local_erp_mes.py "$@"
