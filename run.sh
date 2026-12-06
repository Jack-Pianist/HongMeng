#!/bin/bash
# 本地快速启动（macOS / Linux）
cd "$(dirname "$0")"
set -e
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  pip install -r requirements.txt
else
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
exec python run.py
