"""The Career Cortex server: the web app and its JSON API, on this computer only."""
import json
import math
import re
import sqlite3

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import config
import db
import llm
from experience import fit, job_level, resume_months
from job_search import Busy, JobSearch
from places import COUNTRIES, open_to
from resume_parser import extract_text_from_pdf, read_resume_with_ollama
from skills import find_skills, score

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024 + 64 * 1024  # 10 MB resume plus form overhead
# Refuse other host names, so a website can't reach this server by pointing its own domain at 127.0.0.1.
app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
search = JobSearch()


def error_response(code, message, status):
    return jsonify({"error": code, "message": message}), status


@app.errorhandler(sqlite3.Error)
def handle_database_error(err):
    app.logger.error("Database error: %s", err)
    return error_response("database", "The job database couldn't be opened.", 503)


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(_err):
    return error_response("too_large", "That file is over 10 MB. Try a smaller export.", 413)


@app.get("/")
def frontend():
    return send_from_directory(app.static_folder, "app/index.html", max_age=0)


def user_skills():
    return [s.strip() for s in request.args.get("skills", "").split(",") if s.strip()]


def present(job, skills):
    required = json.loads(job["required_skills"])
    value, matched, missing = score(required, skills)
    return {
        "id": job["id"], "title": job["title"], "company": job["company"], "location": job["location"],
        "is_remote": bool(job["is_remote"]), "job_type": job["job_type"], "seniority": job["seniority"],
        "level": job_level(job["title"], job["seniority"], job["min_years"]), "min_years": job["min_years"], "nationals": job["nationals"],
        "match_score_int": value, "required_skills": required, "skills_matched": matched, "skills_missing": missing,
        "apply_url": job["url"], "source": job["source"], "posted_date": job["posted_at"], "collected_date": job["collected_at"],
        "status": job["status"], "status_date": job["status_at"], "closed": not job["open"],
    }


def like(value):
    escaped = value.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
    return f"%{escaped}%"


@app.get("/jobs")
def list_jobs():
    args = request.args
    # Someone's own list shows every job in it, closed or not, whatever the search settings are now.
    mine = args.get("status") if args.get("status") in db.STATUSES else None
    where, params = (["status = ?"], [mine]) if mine else ([db.IS_OPEN], [])
    if text := args.get("search"):
        where.append(r"(title LIKE ? ESCAPE '\' OR company LIKE ? ESCAPE '\')")
        params += [like(text)] * 2
    if place := args.get("location"):
        where.append(r"location LIKE ? ESCAPE '\'")
        params.append(like(place))
    if args.get("remote_only") == "true":
        where.append("is_remote = 1")
    if kind := args.get("job_type"):
        where.append("job_type = ?")
        params.append(kind)
    with db.connect() as conn:
        # Everything but the long description: scoring needs every row, and a page shows only a few.
        rows = conn.execute(
            f"""SELECT id, title, company, location, is_remote, job_type, seniority, required_skills, url, source, posted_at, collected_at, min_years, nationals,
                       status, status_at, {db.IS_OPEN} AS open
                FROM jobs WHERE {' AND '.join(where)}""", params).fetchall()

        counts = dict(conn.execute("SELECT status, count(*) FROM jobs WHERE status IS NOT NULL GROUP BY status").fetchall())

    if not mine and (country := args.get("country")) in COUNTRIES:
        rows = [r for r in rows if open_to(r["location"], country)]
    fits, too_far = {}, 0
    if not mine and (years := args.get("years", type=int)) is not None:
        fits = {r["id"]: fit(job_level(r["title"], r["seniority"], r["min_years"]), r["min_years"], years) for r in rows}
        reachable = [r for r in rows if fits[r["id"]]]
        too_far, rows = len(rows) - len(reachable), reachable

    skills = user_skills()
    jobs = [present(r, skills) for r in rows]
    if (least := args.get("min_score", 0, type=int)) > 0:
        jobs = [j for j in jobs if j["match_score_int"] >= least]

    jobs.sort(key=lambda j: j["posted_date"] or j["collected_date"], reverse=True)
    sort = args.get("sort", "recent" if mine else "match_desc")
    if sort == "recent":
        jobs.sort(key=lambda j: j["status_date"] or "", reverse=True)
    elif sort == "company":
        jobs.sort(key=lambda j: (j["company"] or "\uffff").lower())
    elif sort == "match_desc":
        # Experience comes first: a job one level away needs far more matching skills to rank above one at your level.
        # A posting with one or two known skills says little, so it ranks as if it listed three: 1 of 1 sits at a third, not at 100%.
        jobs.sort(key=lambda j: (len(j["skills_matched"]) / max(len(j["required_skills"]), 3) * fits.get(j["id"], 1), fits.get(j["id"], 1), len(j["skills_matched"])), reverse=True)

    size = max(1, min(args.get("per_page", DEFAULT_PAGE_SIZE, type=int), MAX_PAGE_SIZE))
    page = max(1, args.get("page", 1, type=int))
    pages = max(1, math.ceil(len(jobs) / size))
    return jsonify({
        "hidden_by_experience": too_far,
        "tracked": {s: counts.get(s, 0) for s in db.STATUSES},
        "jobs": jobs[(page - 1) * size: page * size],
        "pagination": {"current_page": page, "per_page": size, "total_jobs": len(jobs), "total_pages": pages,
                       "has_next": page < pages, "has_prev": page > 1},
    })


@app.get("/jobs/<int:job_id>")
def get_job(job_id):
    with db.connect() as conn:
        job = conn.execute(f"SELECT *, {db.IS_OPEN} AS open FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        return error_response("not_found", "That job has closed or was removed.", 404)
    return jsonify({**present(job, user_skills()), "description": job["description"]})


@app.put("/jobs/<int:job_id>/status")
def set_status(job_id):
    """Save a job, mark it as applied, or forget it with null. Requiring JSON keeps other websites out, as in start_search."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or body.get("status", "") not in (*db.STATUSES, None):
        return error_response("bad_status", "A job can be saved, applied or neither.", 400)
    with db.connect() as conn:
        found = db.set_status(conn, job_id, body["status"])
    return jsonify({"status": body["status"]}) if found else error_response("not_found", "That job has closed or was removed.", 404)


@app.get("/filters/options")
def filter_options():
    with db.connect() as conn:
        def distinct(column):
            return [r[0] for r in conn.execute(f"SELECT DISTINCT {column} FROM jobs WHERE {column} IS NOT NULL ORDER BY {column}")]
        places = {p for text in distinct("location") for p in re.split(r"[,;] | \((?:hybrid|on site)\)", text) if p}
        return jsonify({"locations": sorted(places), "job_types": distinct("job_type"), "countries": COUNTRIES})


@app.post("/resume/parse")
def parse_resume():
    """Skills and job titles from an uploaded PDF. Nothing is stored."""
    upload = request.files.get("resume")
    if not upload or not upload.filename:
        return error_response("no_file", "Choose a PDF to upload.", 400)
    if b"%PDF-" not in upload.stream.read(1024):
        return error_response("not_pdf", "That isn't a PDF. Export your resume as a PDF and try again.", 415)
    upload.stream.seek(0)
    text = extract_text_from_pdf(upload.stream)
    if len(text) < 100:
        return error_response("no_text", "There's almost no readable text in that PDF. If it's a scan, export it from the original document instead.", 422)
    result = read_resume_with_ollama(text)
    if result:
        return jsonify({**result, "method": "ollama", "months": resume_months(text)})
    skills = find_skills(text)
    if not skills:
        return error_response("no_skills", "No technical skills were found in that resume. You can type them in instead.", 422)
    return jsonify({"skills": skills, "job_titles": [], "method": "keywords", "months": resume_months(text)})


@app.get("/search")
def search_status():
    return jsonify(search.status())


@app.post("/search")
def start_search():
    # Requiring JSON makes browsers ask permission first, so other websites can't start a search.
    if not request.is_json:
        return error_response("bad_request", "Send JSON.", 415)
    body = request.get_json(silent=True)
    query = " ".join(str(body.get("query") or "").split())[:100] if isinstance(body, dict) else ""
    if not query and not (isinstance(body, dict) and body.get("read_only") is True):
        return error_response("no_query", "Enter a job title to search for.", 400)
    country = body.get("country") or None
    if country and country not in COUNTRIES:
        return error_response("bad_country", "Choose a country from the list.", 400)
    years = body.get("years")
    if years is not None and (type(years) is not int or not 0 <= years <= 10):
        return error_response("bad_years", "Experience must be 0 to 10 years.", 400)
    try:
        search.start(query or None, country, years)
    except Busy:
        return error_response("busy", "A search is already running.", 409)
    return jsonify(search.status()), 202


@app.post("/search/cancel")
def cancel_search():
    if not request.is_json:
        return error_response("bad_request", "Send JSON.", 415)
    search.cancel()
    return jsonify(search.status())


@app.get("/health")
def health():
    database = {"ok": False, "jobs": 0, "keyword_only": 0}
    try:
        with db.connect() as conn:
            jobs, keyword_only = conn.execute("SELECT COUNT(*), COALESCE(SUM(read_by IS NOT 'ollama'), 0) FROM jobs").fetchone()
        database = {"ok": True, "jobs": jobs, "keyword_only": keyword_only}
    except sqlite3.Error as err:
        app.logger.warning("Health check: database unavailable: %s", err)
    running, installed = llm.status()
    return jsonify({"database": database, "ollama": {"ok": running, "model": config.OLLAMA_MODEL, "model_ready": installed}})


if __name__ == "__main__":
    print(f"Career Cortex is running at http://127.0.0.1:{config.PORT}")
    app.run(host="127.0.0.1", port=config.PORT)
