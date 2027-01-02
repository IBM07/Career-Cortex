"""Reads a resume's text: which skills it shows and which job titles fit."""
import llm
from skills import find_skills, specific_skills, unique_skills

RESUME_PROMPT = """
You are an expert resume analyzer. Extract ALL technical skills from the resume text provided, and suggest job titles to search for.

EXTRACTION RULES:
1. Focus on technical skills: programming languages, frameworks, tools, platforms, databases, cloud services, methodologies
2. Normalize skill names (e.g., "React.js" → "React", "Amazon Web Services" → "AWS")
3. If the resume has a skills section, include every technical item in it, even broad ones (e.g., "AI agents", "Prompt engineering"), then add what the experience and projects show
4. Exclude soft skills (communication, leadership, etc.)
5. Return only unique skills
6. Suggest 1 to 3 short, common job titles this person is qualified for now, best fit first (e.g., "Backend Engineer")

OUTPUT FORMAT (JSON only, no explanations):
{
    "skills": ["skill1", "skill2", "skill3"],
    "job_titles": ["title1", "title2"]
}
"""


RESUME_SCHEMA = {
    "type": "object",
    "properties": {"skills": {"type": "array", "items": {"type": "string"}}, "job_titles": {"type": "array", "items": {"type": "string"}}},
    "required": ["skills", "job_titles"],
}


def read_resume_with_ollama(text):
    """{"skills": [...], "job_titles": [...]}, or None if Ollama can't answer."""
    data = llm.ask(RESUME_PROMPT, text, RESUME_SCHEMA) if all(llm.status()) else None
    if not data:
        return None
    skills = specific_skills(data.get("skills"))
    if not skills:
        return None
    # Models skip a few skills in a long resume. Any known skill named in a resume is the person's, so add those back.
    skills = unique_skills(skills + find_skills(text))
    titles = data.get("job_titles")
    titles = [t.strip() for t in titles if isinstance(t, str) and t.strip()] if isinstance(titles, list) else []
    return {"skills": skills, "job_titles": titles[:3]}
