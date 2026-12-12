#!/usr/bin/env bash
# Menjalankan SIGAP Desa di macOS / Linux.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
$PY -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || { echo "Butuh Python 3.10+"; exit 1; }
[ -x .venv/bin/python ] || $PY -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
.venv/bin/python scripts/siapkan_env.py
echo "SIGAP Desa berjalan di http://localhost:8000/admin/login  (Ctrl+C untuk berhenti)"
( sleep 4; (command -v xdg-open >/dev/null && xdg-open http://localhost:8000/admin/login) || (command -v open >/dev/null && open http://localhost:8000/admin/login) || true ) >/dev/null 2>&1 &
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
