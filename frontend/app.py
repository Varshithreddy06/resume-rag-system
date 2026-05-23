"""Streamlit UI for the Resume RAG Matching System."""
import os
import requests
import streamlit as st
from requests.exceptions import ConnectionError, Timeout

API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000/api")

st.set_page_config(
    page_title="Resume RAG Matcher",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ── API helpers ───────────────────────────────────────────────────────────────

def _handle_error(r: requests.Response) -> None:
    """Raise a Streamlit-visible error for non-2xx responses."""
    try:
        detail = r.json().get("detail", r.text)
    except Exception:
        detail = r.text
    if r.status_code == 503:
        st.error(
            "**OpenAI API key not configured.**\n\n"
            f"{detail}\n\n"
            "Set `OPENAI_API_KEY` in your environment variables and restart the server."
        )
    elif r.status_code == 404:
        st.warning(f"Not found: {detail}")
    elif r.status_code == 413:
        st.error("File too large (max 10 MB).")
    else:
        st.error(f"Error {r.status_code}: {detail}")


def _get(path: str, **kwargs):
    try:
        r = requests.get(f"{API_BASE}{path}", timeout=60, **kwargs)
        if not r.ok:
            _handle_error(r)
            return None
        return r.json()
    except ConnectionError:
        st.error("Cannot reach the backend. Make sure the API server is running.")
        return None
    except Timeout:
        st.error("Request timed out.")
        return None


def _post(path: str, **kwargs):
    try:
        r = requests.post(f"{API_BASE}{path}", timeout=120, **kwargs)
        if not r.ok:
            _handle_error(r)
            return None
        return r.json()
    except ConnectionError:
        st.error("Cannot reach the backend. Make sure the API server is running.")
        return None
    except Timeout:
        st.error("Request timed out — the AI call may still be processing.")
        return None


def _post_bytes(path: str, **kwargs):
    try:
        r = requests.post(f"{API_BASE}{path}", timeout=60, **kwargs)
        if not r.ok:
            _handle_error(r)
            return None
        return r.content
    except ConnectionError:
        st.error("Cannot reach the backend.")
        return None


def _get_status() -> dict:
    try:
        r = requests.get(f"{API_BASE}/status", timeout=5)
        return r.json() if r.ok else {}
    except Exception:
        return {}


# ── Sidebar ───────────────────────────────────────────────────────────────────

with st.sidebar:
    st.title("Resume RAG Matcher")
    st.caption("AI-powered resume ↔ job description analysis")
    st.divider()

    status = _get_status()
    if not status:
        st.error("Backend offline")
    elif status.get("openai_configured"):
        st.success(f"OpenAI ready ({status.get('model', '')})")
    else:
        st.warning(
            "OpenAI not configured.\n\n"
            "Set `OPENAI_API_KEY` env var to enable AI features.\n\n"
            "You can still upload resumes and add job descriptions."
        )

    st.divider()
    page = st.radio(
        "Navigate",
        ["Upload Resume", "Add Job Description", "Analyze Match", "Resume Builder", "History"],
    )


# ── Shared helpers ────────────────────────────────────────────────────────────

def score_color(score: int) -> str:
    if score >= 75:
        return "green"
    if score >= 50:
        return "orange"
    return "red"


def _openai_required():
    if not status.get("openai_configured"):
        st.warning(
            "This feature requires OpenAI. Set `OPENAI_API_KEY` and restart the server.",
            icon="🔑",
        )
        st.stop()


# ══════════════════════════════════════════════════════════════════════════════
#  Page: Upload Resume
# ══════════════════════════════════════════════════════════════════════════════
if page == "Upload Resume":
    st.title("Upload Your Resume")
    st.markdown(
        "Upload a **PDF, DOCX, or TXT** resume. The system parses it into sections "
        "and — when an OpenAI key is configured — indexes it for RAG retrieval."
    )

    uploaded = st.file_uploader("Choose file", type=["pdf", "docx", "txt"])

    if uploaded and st.button("Upload & Parse", type="primary"):
        with st.spinner("Parsing resume…"):
            resp = requests.post(
                f"{API_BASE}/resumes/upload",
                files={"file": (uploaded.name, uploaded.getvalue(), uploaded.type)},
                timeout=60,
            )
        if resp.ok:
            data = resp.json()
            st.success(f"Resume uploaded! ID: `{data['id']}`")
            if not data.get("indexed"):
                st.info(
                    "Resume saved but **not yet indexed** (OpenAI key missing). "
                    "Set the key and re-upload, or analysis will use full-text fallback mode."
                )
            st.session_state["resume_id"] = data["id"]
            st.subheader("Detected Sections")
            cols = st.columns(3)
            for i, s in enumerate(data["sections"]):
                cols[i % 3].markdown(f"- **{s.title()}**")
        else:
            _handle_error(resp)

    st.divider()
    st.subheader("Existing Resumes")
    resumes = _get("/resumes/") or []
    if resumes:
        for r in resumes:
            col1, col2, col3 = st.columns([3, 3, 1])
            col1.markdown(f"**{r['filename']}**")
            col2.caption(", ".join(r["sections"]))
            if col3.button("Select", key=f"sel_{r['id']}"):
                st.session_state["resume_id"] = r["id"]
                st.success(f"Selected: {r['filename']}")
    else:
        st.info("No resumes uploaded yet.")


# ══════════════════════════════════════════════════════════════════════════════
#  Page: Add Job Description
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Add Job Description":
    st.title("Add Job Description")
    st.markdown(
        "Paste a job description. The system uses AI to extract required skills, "
        "responsibilities, and ATS keywords automatically."
    )

    _openai_required()

    with st.form("jd_form"):
        title = st.text_input("Job Title *", placeholder="Software Engineer")
        company = st.text_input("Company", placeholder="Acme Corp")
        jd_text = st.text_area("Paste Job Description *", height=300)
        submitted = st.form_submit_button("Analyze & Save", type="primary")

    if submitted:
        if not title or not jd_text:
            st.warning("Job title and description are required.")
        else:
            with st.spinner("Analyzing job description with AI…"):
                data = _post("/jobs/", json={"title": title, "company": company, "raw_text": jd_text})
            if data:
                st.success(f"Job saved! ID: `{data['id']}`")
                st.session_state["job_id"] = data["id"]
                col1, col2 = st.columns(2)
                with col1:
                    st.subheader("Required Skills")
                    for s in data.get("skills_required", []):
                        st.markdown(f"- {s}")
                with col2:
                    st.subheader("ATS Keywords")
                    for k in data.get("keywords", []):
                        st.markdown(f"- {k}")

    st.divider()
    st.subheader("Saved Job Descriptions")
    jobs = _get("/jobs/") or []
    if jobs:
        for j in jobs:
            col1, col2, col3 = st.columns([3, 3, 1])
            col1.markdown(f"**{j['title']}** @ {j.get('company') or '—'}")
            col2.caption(", ".join((j.get("skills_required") or [])[:5]))
            if col3.button("Select", key=f"jsel_{j['id']}"):
                st.session_state["job_id"] = j["id"]
                st.success(f"Selected: {j['title']}")
    else:
        st.info("No job descriptions saved yet.")


# ══════════════════════════════════════════════════════════════════════════════
#  Page: Analyze Match
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Analyze Match":
    st.title("Analyze Resume Match")
    _openai_required()

    resumes = _get("/resumes/") or []
    jobs = _get("/jobs/") or []

    if not resumes:
        st.warning("Upload a resume first.")
        st.stop()
    if not jobs:
        st.warning("Add a job description first.")
        st.stop()

    col1, col2 = st.columns(2)
    with col1:
        resume_opts = {r["filename"]: r["id"] for r in resumes}
        sel_resume = st.selectbox("Resume", list(resume_opts))
        resume_id = resume_opts[sel_resume]
    with col2:
        job_opts = {f"{j['title']} @ {j.get('company') or '?'}": j["id"] for j in jobs}
        sel_job = st.selectbox("Job Description", list(job_opts))
        job_id = job_opts[sel_job]

    if st.button("Run Analysis", type="primary"):
        with st.spinner("Running RAG comparison… this may take 15-30 seconds"):
            data = _post("/analysis/compare", json={"resume_id": resume_id, "job_id": job_id})
        if data:
            st.session_state["analysis"] = data
            st.session_state["analysis_resume_id"] = resume_id
            st.session_state["analysis_job_id"] = job_id

    analysis = st.session_state.get("analysis")
    if not analysis:
        st.info("Select a resume and job description, then click **Run Analysis**.")
        st.stop()

    # ── Match Score ──────────────────────────────────────────────────────────
    score = analysis["match_score"]
    color = score_color(score)
    st.markdown(f"## Match Score: :{color}[{score}%]")
    st.progress(score / 100)
    st.divider()

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Matching Skills")
        for s in analysis.get("matching_skills") or []:
            st.markdown(f"✅ {s}")
        if not analysis.get("matching_skills"):
            st.caption("None detected.")
    with col2:
        st.subheader("Missing Skills")
        for s in analysis.get("missing_skills") or []:
            st.markdown(f"❌ {s}")
        if not analysis.get("missing_skills"):
            st.caption("None — great fit!")

    st.divider()
    st.subheader("Improvement Suggestions")
    for i, sug in enumerate(analysis.get("improvement_suggestions") or [], 1):
        st.markdown(f"{i}. {sug}")

    rel = analysis.get("relevant_sections") or {}
    if rel:
        st.divider()
        st.subheader("Section Relevance")
        for sec, val in sorted(rel.items(), key=lambda x: x[1], reverse=True):
            st.markdown(f"**{sec.title()}** — {val}/10")
            st.progress(int(val) / 10)

    st.divider()
    if st.button("Export Tailored Resume (DOCX)"):
        with st.spinner("Building DOCX…"):
            docx_bytes = _post_bytes(
                "/analysis/export-tailored",
                json={
                    "resume_id": st.session_state.get("analysis_resume_id"),
                    "job_id": st.session_state.get("analysis_job_id"),
                    "include_tailored_bullets": True,
                },
            )
        if docx_bytes:
            st.download_button(
                "Download tailored_resume.docx",
                data=docx_bytes,
                file_name="tailored_resume.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )


# ══════════════════════════════════════════════════════════════════════════════
#  Page: Resume Builder
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Resume Builder":
    st.title("Resume Builder")
    st.markdown("Generate tailored bullet points for each resume section targeted at a specific job.")
    _openai_required()

    resumes = _get("/resumes/") or []
    jobs = _get("/jobs/") or []

    if not resumes or not jobs:
        st.warning("You need at least one resume and one job description.")
        st.stop()

    col1, col2 = st.columns(2)
    with col1:
        resume_opts = {r["filename"]: r["id"] for r in resumes}
        sel_resume = st.selectbox("Select Resume", list(resume_opts))
        resume_id = resume_opts[sel_resume]
    with col2:
        job_opts = {f"{j['title']} @ {j.get('company') or '?'}": j["id"] for j in jobs}
        sel_job = st.selectbox("Target Job", list(job_opts))
        job_id = job_opts[sel_job]

    sections_data = _get(f"/resumes/{resume_id}/sections") or {}
    available_sections = [k for k in sections_data if k != "full_text" and sections_data[k].strip()]

    if not available_sections:
        st.warning("No sections detected in this resume.")
        st.stop()

    section = st.selectbox("Section to Rewrite", available_sections)
    current = sections_data.get(section, "")
    st.text_area("Current Content (read-only)", current, height=130, disabled=True)

    if st.button("Generate Tailored Bullets", type="primary"):
        with st.spinner("Generating with GPT…"):
            data = _post(
                "/analysis/generate-bullets",
                json={"resume_id": resume_id, "job_id": job_id, "section": section},
            )
        if data:
            st.session_state["bullets"] = data
            st.session_state["bullets_resume_id"] = resume_id
            st.session_state["bullets_job_id"] = job_id

    bullets_data = st.session_state.get("bullets")
    if bullets_data:
        st.subheader(f"Tailored Bullets — {bullets_data['section'].title()}")
        for b in bullets_data.get("bullets") or []:
            st.markdown(f"• {b}")

        col1, col2 = st.columns(2)
        with col1:
            if st.button("Save This Version"):
                label = f"{sel_job[:40]} — {section}"
                result = _post(f"/resumes/{resume_id}/save-version", params={"label": label})
                if result:
                    st.success(f"Saved as version #{result['version_number']}")
        with col2:
            with st.spinner("Building DOCX…"):
                pass
            if st.button("Download DOCX"):
                docx_bytes = _post_bytes(
                    "/analysis/export-tailored",
                    json={
                        "resume_id": st.session_state.get("bullets_resume_id"),
                        "job_id": st.session_state.get("bullets_job_id"),
                        "include_tailored_bullets": True,
                    },
                )
                if docx_bytes:
                    st.download_button(
                        "Download",
                        data=docx_bytes,
                        file_name=f"tailored_{sel_resume.replace(' ', '_')}.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )


# ══════════════════════════════════════════════════════════════════════════════
#  Page: History
# ══════════════════════════════════════════════════════════════════════════════
elif page == "History":
    st.title("History")

    tab1, tab2, tab3 = st.tabs(["Resumes", "Job Descriptions", "Versions"])

    with tab1:
        resumes = _get("/resumes/") or []
        if resumes:
            for r in resumes:
                with st.expander(f"{r['filename']}  ·  {r['created_at'][:10]}"):
                    st.markdown(f"**ID:** `{r['id']}`")
                    sections = _get(f"/resumes/{r['id']}/sections") or {}
                    for sname, scontent in sections.items():
                        if scontent:
                            st.markdown(f"**{sname.title()}**")
                            st.caption(scontent[:300] + ("…" if len(scontent) > 300 else ""))
        else:
            st.info("No resumes yet.")

    with tab2:
        jobs = _get("/jobs/") or []
        if jobs:
            for j in jobs:
                with st.expander(f"{j['title']} @ {j.get('company') or '—'}  ·  {j['created_at'][:10]}"):
                    st.markdown(f"**ID:** `{j['id']}`")
                    detail = _get(f"/jobs/{j['id']}") or {}
                    col1, col2 = st.columns(2)
                    with col1:
                        st.markdown("**Skills Required:**")
                        for s in (detail.get("skills_required") or []):
                            st.markdown(f"- {s}")
                    with col2:
                        st.markdown("**Key Requirements:**")
                        for req in (detail.get("requirements") or [])[:5]:
                            st.markdown(f"- {req}")
        else:
            st.info("No job descriptions yet.")

    with tab3:
        resumes = _get("/resumes/") or []
        if resumes:
            resume_opts = {r["filename"]: r["id"] for r in resumes}
            sel = st.selectbox("Select Resume", list(resume_opts), key="hist_sel")
            rid = resume_opts[sel]
            versions = _get(f"/resumes/{rid}/versions") or []
            if versions:
                for v in versions:
                    label = v.get("label") or f"Version {v['version_number']}"
                    st.markdown(f"**v{v['version_number']}** — {label}  ·  {v['created_at'][:10]}")
            else:
                st.info("No saved versions for this resume.")
        else:
            st.info("No resumes yet.")
