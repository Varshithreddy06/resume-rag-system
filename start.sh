#!/usr/bin/env bash
# Quick local dev startup (no Docker required)
set -e

echo "==> Installing dependencies…"
pip install -r requirements.txt

echo "==> Starting PostgreSQL via Docker…"
docker run -d --name resume_rag_pg \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=resume_rag \
  -p 5432:5432 \
  postgres:16-alpine 2>/dev/null || echo "(Postgres container already running)"

sleep 3

echo "==> Applying DB schema…"
python -c "from backend.app.database import Base, engine; from backend.app import models; Base.metadata.create_all(engine); print('Tables created')"

echo "==> Starting FastAPI backend (port 8000)…"
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!

echo "==> Starting Streamlit frontend (port 8501)…"
streamlit run frontend/app.py --server.port 8501 &
FRONTEND_PID=$!

echo ""
echo "==================================="
echo "  Backend:  http://localhost:8000"
echo "  API Docs: http://localhost:8000/docs"
echo "  Frontend: http://localhost:8501"
echo "==================================="
echo "Press Ctrl+C to stop."

wait $BACKEND_PID $FRONTEND_PID
