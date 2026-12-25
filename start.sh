#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[CineForge AI] 프론트엔드 빌드 확인..."
if [ ! -d "$ROOT_DIR/frontend/dist" ]; then
  npm --prefix "$ROOT_DIR/frontend" install
  npm --prefix "$ROOT_DIR/frontend" run build
fi

echo "[CineForge AI] 백엔드 + 웹 스튜디오 서버 시작 (http://0.0.0.0:8000)..."
exec "$ROOT_DIR/backend/.venv/bin/uvicorn" app.main:app \
  --app-dir "$ROOT_DIR/backend" \
  --host 0.0.0.0 \
  --port "${PORT:-8000}"
