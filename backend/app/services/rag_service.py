"""Core RAG pipeline: embed resume sections, retrieve relevant chunks, run LLM analysis."""
import json
import os
import re
from pathlib import Path

from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate

from ..config import settings

_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)


def _require_key() -> str:
    if not settings.OPENAI_API_KEY:
        raise ValueError(
            "OPENAI_API_KEY is not configured. "
            "Set it as an environment variable (or in your .env file) to enable AI features."
        )
    return settings.OPENAI_API_KEY


def _embeddings() -> OpenAIEmbeddings:
    return OpenAIEmbeddings(model=settings.EMBEDDING_MODEL, api_key=_require_key())


def _llm() -> ChatOpenAI:
    return ChatOpenAI(model=settings.OPENAI_MODEL, api_key=_require_key(), temperature=0.3)


def _index_path(resume_id: str) -> str:
    return os.path.join(settings.FAISS_INDEX_PATH, resume_id)


def index_resume(resume_id: str, sections: dict[str, str]) -> None:
    """Create and persist a FAISS index. Raises ValueError if API key missing."""
    emb = _embeddings()
    docs: list[Document] = []
    for section_name, content in sections.items():
        if section_name == "full_text" or not content.strip():
            continue
        for chunk in _splitter.split_text(content):
            docs.append(Document(
                page_content=chunk,
                metadata={"section": section_name, "resume_id": resume_id},
            ))

    if not docs:
        docs = [Document(
            page_content=sections.get("full_text", ""),
            metadata={"section": "full_text", "resume_id": resume_id},
        )]

    store = FAISS.from_documents(docs, emb)
    store.save_local(_index_path(resume_id))


def _load_store(resume_id: str) -> FAISS:
    path = _index_path(resume_id)
    if not Path(path).exists():
        raise FileNotFoundError(f"FAISS index not found for resume {resume_id}.")
    return FAISS.load_local(path, _embeddings(), allow_dangerous_deserialization=True)


def _retrieve_or_fallback(resume_id: str, query: str, fallback_text: str, k: int = 8) -> str:
    """Return RAG-retrieved chunks, falling back to first 3000 chars of full text."""
    try:
        docs = _load_store(resume_id).similarity_search(query, k=k)
        return "\n\n".join(d.page_content for d in docs)
    except FileNotFoundError:
        return fallback_text[:3000]


_COMPARE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert resume coach and technical recruiter."),
    ("human", """Compare the candidate's resume against the job description and return a JSON object.

Resume Content:
{resume_text}

Job Description:
{jd_text}

JD Requirements (extracted):
{jd_requirements}

Return a JSON object with these exact keys:
- "match_score": integer 0-100 representing overall fit percentage
- "matching_skills": list of skills/experiences the candidate has that the JD requires
- "missing_skills": list of skills/requirements from JD not found in resume
- "relevant_sections": object mapping section names to relevance scores (0-10)
- "improvement_suggestions": list of specific, actionable suggestions to improve the resume

Return ONLY valid JSON, no markdown fences."""),
])

_BULLETS_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert resume writer. Write powerful, ATS-optimized bullet points."),
    ("human", """Generate 5 tailored resume bullet points for the '{section}' section.

Existing content from this section:
{section_content}

Target Job Description:
{jd_text}

Requirements:
- Start each bullet with a strong action verb
- Include quantifiable metrics where possible (invent realistic ones if needed)
- Incorporate keywords from the JD naturally
- Focus on impact and relevance to this specific role

Return a JSON object with key "bullets" containing a list of 5 strings.
Return ONLY valid JSON, no markdown fences."""),
])


def _parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group())
        raise ValueError(f"LLM returned non-JSON response: {text[:200]}")


def compare_resume_with_jd(
    resume_id: str,
    jd_text: str,
    jd_requirements: dict,
    fallback_text: str = "",
) -> dict:
    queries = (
        jd_requirements.get("required_skills", [])
        + jd_requirements.get("responsibilities", [])
    )
    query_text = " ".join(queries[:10]) if queries else jd_text[:500]
    resume_text = _retrieve_or_fallback(resume_id, query_text, fallback_text)

    chain = _COMPARE_PROMPT | _llm()
    response = chain.invoke({
        "resume_text": resume_text,
        "jd_text": jd_text[:2000],
        "jd_requirements": json.dumps(jd_requirements, indent=2),
    })

    try:
        return _parse_json(response.content)
    except Exception:
        return {
            "match_score": 0,
            "matching_skills": [],
            "missing_skills": [],
            "relevant_sections": {},
            "improvement_suggestions": [],
        }


def generate_tailored_bullets(section: str, section_content: str, jd_text: str) -> list[str]:
    chain = _BULLETS_PROMPT | _llm()
    response = chain.invoke({
        "section": section,
        "section_content": section_content or "No existing content.",
        "jd_text": jd_text[:2000],
    })

    try:
        data = _parse_json(response.content)
        return data.get("bullets", [])
    except Exception:
        return []
