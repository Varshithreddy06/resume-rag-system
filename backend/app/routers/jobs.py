from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import JobDescription
from ..services.jd_analyzer import analyze_jd

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobCreate(BaseModel):
    title: str
    company: str = ""
    raw_text: str


@router.post("/")
def create_job(payload: JobCreate, db: Session = Depends(get_db)):
    try:
        parsed = analyze_jd(payload.raw_text)
    except ValueError as e:
        raise HTTPException(503, detail=str(e))
    except Exception as e:
        raise HTTPException(500, detail=f"JD analysis failed: {e}")

    job = JobDescription(
        title=payload.title,
        company=payload.company,
        raw_text=payload.raw_text,
        requirements=parsed.get("responsibilities", []) + parsed.get("qualifications", []),
        skills_required=parsed.get("required_skills", []) + parsed.get("preferred_skills", []),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "requirements": job.requirements,
        "skills_required": job.skills_required,
        "keywords": parsed.get("keywords", []),
        "created_at": job.created_at,
    }


@router.get("/")
def list_jobs(db: Session = Depends(get_db)):
    jobs = db.query(JobDescription).order_by(JobDescription.created_at.desc()).all()
    return [
        {
            "id": j.id,
            "title": j.title,
            "company": j.company,
            "skills_required": j.skills_required,
            "created_at": j.created_at,
        }
        for j in jobs
    ]


@router.get("/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(JobDescription, job_id)
    if not job:
        raise HTTPException(404, "Job description not found.")
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "raw_text": job.raw_text,
        "requirements": job.requirements,
        "skills_required": job.skills_required,
        "created_at": job.created_at,
    }


@router.delete("/{job_id}")
def delete_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(JobDescription, job_id)
    if not job:
        raise HTTPException(404, "Job description not found.")
    db.delete(job)
    db.commit()
    return {"deleted": job_id}
