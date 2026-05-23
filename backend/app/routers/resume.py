import os
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Resume, ResumeVersion
from ..services.resume_parser import parse_resume
from ..services.rag_service import index_resume
from ..services.docx_exporter import export_resume_to_docx

router = APIRouter(prefix="/resumes", tags=["resumes"])

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


@router.post("/upload")
def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db)):
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type: {ext}. Use PDF, DOCX, or TXT.")

    if file.size and file.size > settings.MAX_FILE_SIZE:
        raise HTTPException(413, "File too large (max 10 MB).")

    file_id = str(uuid.uuid4())
    dest = os.path.join(settings.UPLOAD_DIR, f"{file_id}{ext}")
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)

    sections = parse_resume(dest)
    raw_text = sections.get("full_text", "")

    resume = Resume(
        id=file_id,
        filename=file.filename,
        file_path=dest,
        raw_text=raw_text,
        sections={k: v for k, v in sections.items() if k != "full_text"},
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)

    # Indexing requires OpenAI — skip gracefully if key not set yet.
    # Analysis will fall back to full-text mode until the index is built.
    indexed = False
    try:
        index_resume(file_id, sections)
        indexed = True
    except ValueError:
        pass  # No API key — index will be created on first analysis call

    return {
        "id": resume.id,
        "filename": resume.filename,
        "sections": list(resume.sections.keys()),
        "indexed": indexed,
        "created_at": resume.created_at,
    }


@router.get("/")
def list_resumes(db: Session = Depends(get_db)):
    resumes = db.query(Resume).order_by(Resume.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "filename": r.filename,
            "sections": list(r.sections.keys()),
            "created_at": r.created_at,
        }
        for r in resumes
    ]


@router.get("/{resume_id}")
def get_resume(resume_id: str, db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")
    return {
        "id": resume.id,
        "filename": resume.filename,
        "sections": resume.sections,
        "created_at": resume.created_at,
    }


@router.get("/{resume_id}/sections")
def get_resume_sections(resume_id: str, db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")
    return resume.sections


@router.post("/{resume_id}/save-version")
def save_version(resume_id: str, label: str = "", db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")

    count = db.query(ResumeVersion).filter_by(resume_id=resume_id).count()
    version = ResumeVersion(
        resume_id=resume_id,
        version_number=count + 1,
        content=resume.sections,
        label=label,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return {"id": version.id, "version_number": version.version_number, "label": version.label}


@router.get("/{resume_id}/versions")
def list_versions(resume_id: str, db: Session = Depends(get_db)):
    versions = (
        db.query(ResumeVersion)
        .filter_by(resume_id=resume_id)
        .order_by(ResumeVersion.version_number.desc())
        .all()
    )
    return [
        {"id": v.id, "version_number": v.version_number, "label": v.label, "created_at": v.created_at}
        for v in versions
    ]


@router.get("/{resume_id}/export")
def export_resume(resume_id: str, db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "Resume not found.")

    docx_bytes = export_resume_to_docx(resume.sections)
    filename = Path(resume.filename).stem + "_export.docx"
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
