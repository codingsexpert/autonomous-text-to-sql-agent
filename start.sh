#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example — add your GROQ_API_KEY before querying."
fi

echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
.venv/bin/uvicorn api:app --host 127.0.0.1 --port 8000 &
API_PID=$!

trap "kill $API_PID 2>/dev/null || true" EXIT

echo "Starting Next.js frontend on http://127.0.0.1:3000 ..."
cd "$ROOT_DIR/frontend"
npm run dev -- -H 127.0.0.1 -p 3000
