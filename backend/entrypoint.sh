#!/bin/sh
set -e

echo "[OEW] Running Alembic migrations..."
alembic upgrade head

echo "[OEW] Running idempotent dataset seed (if track2_earthwatch.zip is present)..."
python -m app.ingestion.seed

echo "[OEW] Starting FastAPI server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
