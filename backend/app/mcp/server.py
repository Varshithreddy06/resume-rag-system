"""
MCP server exposing resume RAG tools for Claude Desktop integration.

Run with:
  python -m backend.app.mcp.server

Configure in Claude Desktop's config.json:
  {
    "mcpServers": {
      "resume-rag": {
        "command": "python",
        "args": ["-m", "backend.app.mcp.server"],
        "cwd": "/path/to/resume-rag-system"
      }
    }
  }
"""
import sys
import os

# Allow running from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))

from mcp.server.fastmcp import FastMCP
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal, Base, engine
from ..models import Resume, JobDescription, AnalysisResult, ResumeVersion
from ..services.rag_service import (
    compare_resume_with_jd,
    generate_tailored_bullets,
    index_resume,
)
from ..services.docx_exporter import export_resume_to_docx

Base.metadata.create_all(bind=engine)

mcp = FastMCP("Resume RAG Matching System")


def _db() -> Session:
    return SessionLocal()


@mcp.tool()
def get_resume_sections(resume_id: str) -> dict:
    """
    Retrieve all parsed sections of a resume by its ID.

    Args:
        resume_id: The UUID of the resume stored in the system.

    Returns:
        A dict mapping section names (experience, education, skills, etc.)
        to their text content, plus 'filename' and 'created_at'.
    """
    db = _db()
    try:
        resume = db.get(Resume, resume_id)
        if not resume:
            return {"error": f"Resume '{resume_id}' not found."}
        return {
            "filename": resume.filename,
            "created_at": str(resume.created_at),
            "sections": resume.sections,
        }
    finally:
        db.close()


@mcp.tool()
def list_resumes() -> list[dict]:
    """
    List all resumes stored in the system.

    Returns:
        A list of resume summaries with id, filename, available sections, and created_at.
    """
    db = _db()
    try:
        resumes = db.query(Resume).order_by(Resume.created_at.desc()).all()
        return [
            {
                "id": r.id,
                "filename": r.filename,
                "sections": list(r.sections.keys()),
                "created_at": str(r.created_at),
            }
            for r in resumes
        ]
    finally:
        db.close()


@mcp.tool()
def compare_with_job_description(resume_id: str, job_id: str) -> dict:
    """
    Run a full RAG-based comparison between a resume and a job description.

    Retrieves the most relevant resume sections for each JD requirement,
    then uses an LLM to produce a match score, identify matching and missing
    skills, and generate improvement suggestions.

    Args:
        resume_id: UUID of the resume.
        job_id: UUID of the job description.

    Returns:
        dict with keys: match_score (0-100), matching_skills, missing_skills,
        relevant_sections, improvement_suggestions, analysis_id.
    """
    db = _db()
    try:
        resume = db.get(Resume, resume_id)
        job = db.get(JobDescription, job_id)
        if not resume:
            return {"error": f"Resume '{resume_id}' not found."}
        if not job:
            return {"error": f"Job '{job_id}' not found."}

        jd_requirements = {
            "required_skills": job.skills_required,
            "responsibilities": job.requirements,
        }

        result = compare_resume_with_jd(
            resume_id=resume.id,
            jd_text=job.raw_text,
            jd_requirements=jd_requirements,
        )

        analysis = AnalysisResult(
            resume_id=resume.id,
            job_id=job.id,
            match_score=result.get("match_score", 0),
            matching_skills=result.get("matching_skills", []),
            missing_skills=result.get("missing_skills", []),
            relevant_sections=result.get("relevant_sections", {}),
            improvement_suggestions=result.get("improvement_suggestions", []),
        )
        db.add(analysis)
        db.commit()
        db.refresh(analysis)

        return {
            "analysis_id": analysis.id,
            "match_score": analysis.match_score,
            "matching_skills": analysis.matching_skills,
            "missing_skills": analysis.missing_skills,
            "relevant_sections": analysis.relevant_sections,
            "improvement_suggestions": analysis.improvement_suggestions,
        }
    finally:
        db.close()


@mcp.tool()
def generate_tailored_bullets_tool(resume_id: str, job_id: str, section: str) -> dict:
    """
    Generate 5 ATS-optimized, tailored resume bullet points for a specific section.

    Uses the resume's existing section content combined with the job description
    to produce targeted, metric-driven bullet points that incorporate JD keywords.

    Args:
        resume_id: UUID of the resume.
        job_id: UUID of the job description.
        section: Name of the resume section to rewrite
                 (e.g. 'experience', 'projects', 'skills').

    Returns:
        dict with keys: section, bullets (list of 5 strings).
    """
    db = _db()
    try:
        resume = db.get(Resume, resume_id)
        job = db.get(JobDescription, job_id)
        if not resume:
            return {"error": f"Resume '{resume_id}' not found."}
        if not job:
            return {"error": f"Job '{job_id}' not found."}

        section_content = resume.sections.get(section, "")
        bullets = generate_tailored_bullets(
            section=section,
            section_content=section_content,
            jd_text=job.raw_text,
        )

        # Persist into latest analysis
        analysis = (
            db.query(AnalysisResult)
            .filter_by(resume_id=resume_id, job_id=job_id)
            .order_by(AnalysisResult.created_at.desc())
            .first()
        )
        if analysis:
            bullets_map = dict(analysis.tailored_bullets or {})
            bullets_map[section] = bullets
            analysis.tailored_bullets = bullets_map
            db.commit()

        return {"section": section, "bullets": bullets}
    finally:
        db.close()


@mcp.tool()
def save_resume_version(resume_id: str, label: str = "") -> dict:
    """
    Snapshot the current state of a resume as a named version.

    Useful for preserving a resume before making bulk edits, or after
    generating tailored bullets for a specific job application.

    Args:
        resume_id: UUID of the resume to snapshot.
        label: Optional descriptive label (e.g. 'Google SWE application').

    Returns:
        dict with version_id, version_number, and label.
    """
    db = _db()
    try:
        resume = db.get(Resume, resume_id)
        if not resume:
            return {"error": f"Resume '{resume_id}' not found."}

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
        return {
            "version_id": version.id,
            "version_number": version.version_number,
            "label": version.label,
            "created_at": str(version.created_at),
        }
    finally:
        db.close()


@mcp.tool()
def export_to_docx(resume_id: str, job_id: str | None = None, output_path: str = "") -> dict:
    """
    Export a resume to a DOCX file, optionally embedding tailored bullets.

    If job_id is provided, the most recent tailored bullets for that job are
    merged into the exported document. The file is saved to output_path or
    to ./data/exports/ by default.

    Args:
        resume_id: UUID of the resume.
        job_id: Optional UUID of a job to include tailored bullets for.
        output_path: Full path where the .docx file should be saved.
                     Defaults to ./data/exports/<resume_id>.docx

    Returns:
        dict with saved_path and file_size_bytes.
    """
    db = _db()
    try:
        resume = db.get(Resume, resume_id)
        if not resume:
            return {"error": f"Resume '{resume_id}' not found."}

        tailored_bullets: dict = {}
        if job_id:
            analysis = (
                db.query(AnalysisResult)
                .filter_by(resume_id=resume_id, job_id=job_id)
                .order_by(AnalysisResult.created_at.desc())
                .first()
            )
            if analysis:
                tailored_bullets = analysis.tailored_bullets or {}

        docx_bytes = export_resume_to_docx(resume.sections, tailored_bullets)

        if not output_path:
            export_dir = os.path.join(os.getcwd(), "data", "exports")
            os.makedirs(export_dir, exist_ok=True)
            suffix = f"_{job_id[:8]}" if job_id else ""
            output_path = os.path.join(export_dir, f"resume_{resume_id[:8]}{suffix}.docx")

        with open(output_path, "wb") as f:
            f.write(docx_bytes)

        return {
            "saved_path": output_path,
            "file_size_bytes": len(docx_bytes),
        }
    finally:
        db.close()


if __name__ == "__main__":
    mcp.run()
