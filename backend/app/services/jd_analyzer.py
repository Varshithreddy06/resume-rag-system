import json
import re

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

from ..config import settings

_EXTRACT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert HR analyst. Extract structured data from job descriptions."),
    ("human", """Analyze this job description and return a JSON object with these exact keys:
- "required_skills": list of specific technical skills required
- "preferred_skills": list of nice-to-have skills
- "responsibilities": list of key responsibilities (max 10)
- "qualifications": list of education/experience requirements
- "keywords": list of important ATS keywords

Job Description:
{jd_text}

Return ONLY valid JSON, no markdown fences."""),
])


def _llm() -> ChatOpenAI:
    if not settings.OPENAI_API_KEY:
        raise ValueError("OPENAI_API_KEY is not set. Add it to your .env file.")
    return ChatOpenAI(model=settings.OPENAI_MODEL, api_key=settings.OPENAI_API_KEY, temperature=0)


def analyze_jd(jd_text: str) -> dict:
    chain = _EXTRACT_PROMPT | _llm()
    response = chain.invoke({"jd_text": jd_text})
    try:
        return json.loads(response.content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", response.content, re.DOTALL)
        if m:
            return json.loads(m.group())
        return {
            "required_skills": [],
            "preferred_skills": [],
            "responsibilities": [],
            "qualifications": [],
            "keywords": [],
        }
