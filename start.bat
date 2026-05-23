@echo off
echo Installing dependencies...
pip install -r requirements.txt

echo Starting PostgreSQL via Docker...
docker run -d --name resume_rag_pg ^
  -e POSTGRES_USER=postgres ^
  -e POSTGRES_PASSWORD=postgres ^
  -e POSTGRES_DB=resume_rag ^
  -p 5432:5432 ^
  postgres:16-alpine 2>nul || echo (Postgres container may already be running)

timeout /t 3 >nul

echo Applying DB schema...
python -c "from backend.app.database import Base, engine; from backend.app import models; Base.metadata.create_all(engine); print('Tables created')"

echo Starting backend on port 8000...
start "Backend" cmd /k "uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000"

echo Starting frontend on port 8501...
start "Frontend" cmd /k "streamlit run frontend/app.py --server.port 8501"

echo.
echo ===================================
echo   Backend:  http://localhost:8000
echo   API Docs: http://localhost:8000/docs
echo   Frontend: http://localhost:8501
echo ===================================
