from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AnalysisResult, JobDescription, Resume
from ..services.rag_service import compare_resume_with_jd, generate_tailored_bullets
from ..services.docx_exporter import export_resume_to_docx

router = APIRouter(prefix="/analysis", tags=["analysis"])


class CompareRequest(BaseModel):
    resume_id: str
    job_id: str


class BulletsRequest(BaseModel):
    resume_id: str
    job_id: str
    section: str


class ExportRequest(BaseModel):
    resume_id: str
    job_id: str | None = None
    include_tailored_bullets: bool = True


@router.post("/compare")
def compare(payload: CompareRequest, db: Session = Depends(get_db)):
    resume = db.get(Resume, payload.resume_id)
    job = db.get(JobDescription, payload.job_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")
    if not job:
        raise HTTPException(404, "Job description not found.")

    jd_requirements = {
        "required_skills": job.skills_required,
        "responsibilities": job.requirements,
    }

    try:
        result = compare_resume_with_jd(
            resume_id=resume.id,
            jd_text=job.raw_text,
            jd_requirements=jd_requirements,
            fallback_text=resume.raw_text,
        )
    except ValueError as e:
        raise HTTPException(503, detail=str(e))
    except Exception as e:
        raise HTTPException(500, detail=f"Analysis failed: {e}")

    analysis = AnalysisResult(
        resume_id=resume.id,
        job_id=job.id,
        match_score=result.get("match_score", 0),
        matching_skills=result.get("matching_skills", []),
        missing_skills=result.get("missing_skills", []),
        relevant_sections=result.get("relevant_sections", {}),
        improvement_suggestions=result.get("improvement_suggestions", []),
        tailored_bullets={},
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    return {
        "id": analysis.id,
        "match_score": analysis.match_score,
        "matching_skills": analysis.matching_skills,
        "missing_skills": analysis.missing_skills,
        "relevant_sections": analysis.relevant_sections,
        "improvement_suggestions": analysis.improvement_suggestions,
        "created_at": analysis.created_at,
    }


@router.post("/generate-bullets")
def bullets(payload: BulletsRequest, db: Session = Depends(get_db)):
    resume = db.get(Resume, payload.resume_id)
    job = db.get(JobDescription, payload.job_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")
    if not job:
        raise HTTPException(404, "Job description not found.")

    try:
        result = generate_tailored_bullets(
            section=payload.section,
            section_content=resume.sections.get(payload.section, ""),
            jd_text=job.raw_text,
        )
    except ValueError as e:
        raise HTTPException(503, detail=str(e))
    except Exception as e:
        raise HTTPException(500, detail=f"Bullet generation failed: {e}")

    analysis = (
        db.query(AnalysisResult)
        .filter_by(resume_id=payload.resume_id, job_id=payload.job_id)
        .order_by(AnalysisResult.created_at.desc())
        .first()
    )
    if analysis:
        bullets_map = dict(analysis.tailored_bullets or {})
        bullets_map[payload.section] = result
        analysis.tailored_bullets = bullets_map
        db.commit()

    return {"section": payload.section, "bullets": result}


@router.get("/{analysis_id}")
def get_analysis(analysis_id: str, db: Session = Depends(get_db)):
    analysis = db.get(AnalysisResult, analysis_id)
    if not analysis:
        raise HTTPException(404, "Analysis not found.")
    return {
        "id": analysis.id,
        "resume_id": analysis.resume_id,
        "job_id": analysis.job_id,
        "match_score": analysis.match_score,
        "matching_skills": analysis.matching_skills,
        "missing_skills": analysis.missing_skills,
        "relevant_sections": analysis.relevant_sections,
        "tailored_bullets": analysis.tailored_bullets,
        "improvement_suggestions": analysis.improvement_suggestions,
        "created_at": analysis.created_at,
    }


@router.post("/export-tailored")
def export_tailored(payload: ExportRequest, db: Session = Depends(get_db)):
    resume = db.get(Resume, payload.resume_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")

    tailored_bullets = {}
    if payload.include_tailored_bullets and payload.job_id:
        analysis = (
            db.query(AnalysisResult)
            .filter_by(resume_id=payload.resume_id, job_id=payload.job_id)
            .order_by(AnalysisResult.created_at.desc())
            .first()
        )
        if analysis:
            tailored_bullets = analysis.tailored_bullets or {}

    docx_bytes = export_resume_to_docx(resume.sections, tailored_bullets)
    filename = f"tailored_resume_{payload.resume_id[:8]}.docx"
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
