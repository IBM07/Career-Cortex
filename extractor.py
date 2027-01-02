"""Works out which skills each posting asks for. Run directly to have Ollama re-read stored jobs."""
import json
import sys

import config
import db
import llm
from skills import find_skills, is_invented, specific_skills

EXTRACTION_PROMPT = """
You are an expert job data extraction agent. Extract ONLY these fields from the job posting and return a valid JSON object.

OUTPUT FORMAT (minified JSON, no extra text):
{
    "company": "string or null",
    "location": "string or null",
    "job_type": "string or null",
    "seniority": "string or null",
    "required_skills": ["array", "of", "strings"]
}

RULES:
- Use null when the posting does not say. Never guess a company or a location.
- location: the place named in the posting, or "Remote". For several, use "Location1 + Location2".
- job_type: for example "Full-time", "Part-time" or "Contract".
- seniority: "Entry-level" (0-2 years), "Mid-level" (3-5 years) or "Senior" (5+ years), from the title and requirements.
- required_skills: every language, framework, database, cloud service, tool and named technical practice (such as "CI/CD" or "Microservices") that the person will use or should know. Go through the whole posting, including lists of preferred and nice-to-have skills, and leave none out. [] if there are none.
- required_skills must be specific names. Never list a role or a broad area, such as "Backend", "Frontend", "Full stack", "APIs", "Databases" or "Cloud infrastructure".
- The input may end with a line of terms spotted by a keyword search. Check each one against the posting: include it if the person would use it or should know it, even as one option of several or as a bonus. Also include skills the search didn't spot.
- Leave out technologies mentioned only as customers, as the company's own product, as a colleague's past work, or in notices about how applications are screened.
- Normalize skills: "Python programming" → "Python", "React.js" → "React", "Amazon Web Services" → "AWS".

EXAMPLE
Input: "Join TechCorp as Senior Python Developer working remotely from anywhere. Must know AWS, Docker."
Output: {"company":"TechCorp","location":"Remote","job_type":null,"seniority":"Senior","required_skills":["Python","AWS","Docker"]}
"""


TEXT_OR_NULL = {"type": ["string", "null"]}
EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {"company": TEXT_OR_NULL, "location": TEXT_OR_NULL, "job_type": TEXT_OR_NULL, "seniority": TEXT_OR_NULL,
                   "required_skills": {"type": "array", "items": {"type": "string"}}},
    "required": ["company", "location", "job_type", "seniority", "required_skills"],
}


def read_with_ollama(text):
    """The posting's fields, or None if the model gave nothing usable."""
    # Small models skim long postings. Listing what a keyword search spotted makes them consider each one.
    spotted = find_skills(text)
    hint = f"\n\nSPOTTED BY KEYWORD SEARCH: {', '.join(spotted)}" if spotted else ""
    data = llm.ask(EXTRACTION_PROMPT, text[:llm.MAX_CHARS - len(hint)] + hint, EXTRACTION_SCHEMA)
    if not data or not isinstance(data.get("required_skills"), list):
        return None
    fields = {k: v.strip() for k in ("company", "location", "job_type", "seniority")
              if isinstance(v := data.get(k), str) and v.strip() and v.strip().lower() not in ("null", "unknown", "not specified")}
    return {**fields, "required_skills": [s for s in specific_skills(data["required_skills"]) if not is_invented(s, text)]}


def with_keywords(job):
    """A job with skills filled in by keyword matching."""
    return {**job, "required_skills": find_skills(f"{job['title']}\n{job.get('description') or ''}"), "read_by": "keywords"}


def pending_ids():
    with db.connect() as conn:
        return [r["id"] for r in conn.execute("SELECT id FROM jobs WHERE read_by IS NOT 'ollama' ORDER BY id DESC")]


def read_job(job_id):
    """Read one stored job with Ollama. Details the source already gave are kept."""
    with db.connect() as conn:
        job = conn.execute("SELECT title, description FROM jobs WHERE id = ?", (job_id,)).fetchone()
    data = job and read_with_ollama(f"{job['title']}\n\n{job['description']}")
    if not data:
        return False
    with db.connect() as conn:
        conn.execute(
            """UPDATE jobs SET company = COALESCE(company, :company), location = COALESCE(location, :location),
               job_type = COALESCE(job_type, :job_type), seniority = COALESCE(seniority, :seniority),
               required_skills = :skills, read_by = 'ollama' WHERE id = :id""",
            {**dict.fromkeys(("company", "location", "job_type", "seniority")), **data,
             "skills": json.dumps(data["required_skills"], ensure_ascii=False), "id": job_id},
        )
    return True


def main():
    running, installed = llm.status()
    if not running:
        sys.exit("Ollama isn't running. Start it with: ollama serve")
    if not installed:
        sys.exit(f"The model isn't installed. Get it with: ollama pull {config.OLLAMA_MODEL}")
    ids = pending_ids()
    print(f"{len(ids)} jobs to read.")
    failed = 0
    for n, job_id in enumerate(ids, 1):
        ok = read_job(job_id)
        failed += not ok
        print(f"{n}/{len(ids)} {'read' if ok else 'could not be read'}")
    print(f"Done. {len(ids) - failed} read, {failed} left as they were.")


if __name__ == "__main__":
    main()
