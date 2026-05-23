from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import Base, engine
from .routers import analysis, jobs, resume

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Resume RAG Matching System",
    description="Upload your resume and job descriptions. Get AI-powered match analysis, missing skills, and tailored bullet points.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(resume.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/status")
def api_status():
    return {
        "status": "ok",
        "openai_configured": bool(settings.OPENAI_API_KEY),
        "model": settings.OPENAI_MODEL,
    }
