"""The Career Cortex server: the web app and its JSON API, on this computer only."""
import io
import json
import logging
import math
import re
import sqlite3
import threading
import uuid

from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import answers
import config
import db
import form_rows
import llm
import reports
import resume_facts
import resume_pdf
import resume_update
from experience import fit, job_level, resume_months
from job_search import Busy, JobSearch
from places import COUNTRIES, open_to
from resume_layout import as_text, read_resume
from resume_parser import read_resume_with_ollama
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
    """Skills and job titles from an uploaded PDF. Its contents become the main resume, unless keep=1 asks to leave the stored one alone."""
    upload = request.files.get("resume")
    if not upload or not upload.filename:
        return error_response("no_file", "Choose a PDF to upload.", 400)
    if b"%PDF-" not in upload.stream.read(1024):
        return error_response("not_pdf", "That isn't a PDF. Export your resume as a PDF and try again.", 415)
    upload.stream.seek(0)
    try:
        resume = read_resume(upload.stream.read())
    except ValueError as err:
        app.logger.warning("%s", err)
        resume = {"blocks": []}
    text = as_text(resume["blocks"])
    if len(text) < 100:
        return error_response("no_text", "There's almost no readable text in that PDF. If it's a scan, export it from the original document instead.", 422)
    if request.form.get("keep") != "1":
        with db.connect() as conn:
            conn.execute("DELETE FROM resume_copies")  # They were made from the resume that this one replaces.
            db.save_resume(conn, {**resume, "file_name": upload.filename[:200]}, changed=False)
    result, method = read_resume_with_ollama(text), "ollama"
    if not result:
        result, method = {"skills": find_skills(text), "job_titles": []}, "keywords"
    if not result["skills"]:
        return error_response("no_skills", "No technical skills were found in that resume. You can type them in instead.", 422)
    read = {**result, "months": resume_months(text), "stamp": uuid.uuid4().hex}
    with db.connect() as conn:
        db.save_read(conn, read)
    return jsonify({**read, "method": method})


@app.get("/resume/read")
def last_read():
    """What the last resume showed, for a browser that hasn't seen it yet."""
    with db.connect() as conn:
        return jsonify({"read": db.get_read(conn)})


def sent_object():
    """The JSON object in the request. Requiring JSON keeps other websites out, as in start_search."""
    body = request.get_json(silent=True) if request.is_json else None
    return body if isinstance(body, dict) else {}


def show_resume(resume):
    _, pages = resume_pdf.make_pdf(resume)
    return {**resume, "printed_pages": pages, "missing_letters": resume_pdf.missing_letters(resume["blocks"])}


def no_resume():
    return error_response("no_resume", "There's no resume stored yet. Add your PDF on the Resume page first.", 404)


@app.get("/resume", defaults={"job_id": None})
@app.get("/jobs/<int:job_id>/resume")
def get_resume(job_id):
    with db.connect() as conn:
        resume = db.get_resume(conn, job_id)
    return jsonify({"resume": show_resume(resume) if resume else None})


@app.get("/resume.pdf", defaults={"job_id": None})
@app.get("/jobs/<int:job_id>/resume.pdf")
def download_resume(job_id):
    with db.connect() as conn:
        resume = db.get_resume(conn, job_id)
        job = conn.execute("SELECT company FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not resume:
        return no_resume()
    name = next((b["text"] for b in resume["blocks"] if b["kind"] == "name"), "Resume")
    words = re.findall(r"\w+", f"{name.title()} Resume {job['company'] or '' if job else ''}")
    return send_file(io.BytesIO(resume_pdf.make_pdf(resume)[0]), "application/pdf", as_attachment="download" in request.args, download_name=f"{'_'.join(words)[:80]}.pdf", max_age=0)


@app.get("/resume/page-<int:number>.png", defaults={"job_id": None})
@app.get("/jobs/<int:job_id>/resume/page-<int:number>.png")
def resume_page(job_id, number):
    with db.connect() as conn:
        resume = db.get_resume(conn, job_id)
    image = resume and resume_pdf.page_image(resume_pdf.make_pdf(resume)[0], number)
    return send_file(io.BytesIO(image), "image/png", max_age=0) if image else no_resume()


@app.put("/resume", defaults={"job_id": None})
@app.put("/jobs/<int:job_id>/resume")
def edit_resume(job_id):
    try:
        blocks = resume_update.clean_blocks(sent_object().get("blocks"))
    except ValueError as err:
        return error_response("bad_resume", str(err), 400)
    with db.connect() as conn:
        resume = db.get_resume(conn, job_id)
        if not resume:
            return no_resume()
        resume["blocks"] = blocks
        db.save_resume(conn, resume, job_id)
    return jsonify({"resume": show_resume(resume)})


@app.delete("/resume")
def delete_resume():
    with db.connect() as conn:
        db.delete_resume(conn)
    reports.delete_all()
    return jsonify({"resume": None})


def sent_list(body, key):
    items = body.get(key)
    return [x for x in items if isinstance(x, dict)][:30] if isinstance(items, list) else []


@app.post("/jobs/<int:job_id>/resume/suggest")
def suggest_changes(job_id):
    """Where each confirmed skill would go, and a line for the ones with a note. Changes nothing."""
    asked = [(" ".join(x["skill"].split())[:60], " ".join(str(x.get("note") or "").split())[:400]) for x in sent_list(sent_object(), "skills") if isinstance(x.get("skill"), str) and x["skill"].strip()]
    if not asked:
        return error_response("no_skills", "Choose at least one skill that you have.", 400)
    with db.connect() as conn:
        resume = db.get_resume(conn, job_id) or db.get_resume(conn)
    if not resume:
        return no_resume()
    blocks, items = resume["blocks"], []
    for skill, note in asked:
        taken = [x["line"]["id"] for x in items if x["line"] and x["line"]["action"] == "change"]
        items.append({"skill": skill, "row": resume_update.find_row(blocks, skill), "line": resume_update.suggest_line(blocks, skill, note, taken) if note else None})
    return jsonify({"items": items, "rows": [{"id": b["id"], "label": b.get("label") or b["text"][:40]} for b in blocks if b["kind"] == "skills"],
                    "entries": [{"id": e["id"], "text": e["text"]} for e in resume_update.entries(blocks)]})


@app.post("/jobs/<int:job_id>/resume/changes")
def accept_changes(job_id):
    """Stores what the person accepted: skills in the main resume, skills and lines in the copy for this job."""
    body = sent_object()
    skills = [(" ".join(x["skill"].split())[:60], x.get("row")) for x in sent_list(body, "skills") if isinstance(x.get("skill"), str) and x["skill"].strip()]
    lines = [(x["action"], x.get("id"), " ".join(x["text"].split())[:600]) for x in sent_list(body, "lines") if x.get("action") in ("change", "add") and isinstance(x.get("text"), str) and x["text"].strip()]
    with db.connect() as conn:
        job = conn.execute("SELECT required_skills, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        main = db.get_resume(conn)
        if not job:
            return error_response("not_found", "That job has closed or was removed.", 404)
        if not main:
            return no_resume()
        try:
            main, made = resume_update.apply(main, db.get_resume(conn, job_id), skills, lines, json.loads(job["required_skills"]))
        except ValueError as err:
            return error_response("bad_change", str(err), 409)
        db.save_resume(conn, main)
        db.save_resume(conn, made, job_id)
        if not job["status"]:
            db.set_status(conn, job_id, "saved")  # Otherwise the copy would go when the job closes.
    return jsonify({"resume": show_resume(made)})


@app.get("/details")
def get_details():
    with db.connect() as conn:
        details, resume = db.get_details(conn), db.get_resume(conn)
        saved = [dict(r) for r in conn.execute("SELECT id, label, value FROM saved_answers ORDER BY label")]
    return jsonify({"details": details, "suggested": answers.from_resume(resume["blocks"]) if resume else {}, "answers": saved})


@app.put("/details")
def save_details():
    try:
        details = answers.clean_details(sent_object().get("details"))
    except ValueError as err:
        return error_response("bad_details", str(err), 400)
    with db.connect() as conn:
        db.save_details(conn, details)
    return jsonify({"details": details})


@app.put("/answers/<int:answer_id>")
def edit_answer(answer_id):
    value = sent_object().get("value")
    if not isinstance(value, str) or not value.strip():
        return error_response("bad_answer", "Write an answer, or delete it.", 400)
    with db.connect() as conn:
        conn.execute("UPDATE saved_answers SET value = ? WHERE id = ?", (value.strip()[:3000], answer_id))
    return jsonify({"ok": True})


@app.delete("/answers/<int:answer_id>")
def delete_answer(answer_id):
    with db.connect() as conn:
        conn.execute("DELETE FROM saved_answers WHERE id = ?", (answer_id,))
    return jsonify({"ok": True})


thinking = {}  # Ticket: what the model has answered so far, for forms that are open now.
one_at_a_time = threading.Lock()


def page_host(body):
    page = body.get("page")
    found = re.match(r"https?://([\w.-]+)", str(page.get("url") or "")) if isinstance(page, dict) else None
    return found[1].lower() if found else ""


def find_job(conn, body):
    """The stored job that a form belongs to: by id, or by the address of the page."""
    job_id, url = body.get("job_id"), str((body.get("page") or {}).get("url") or "") if isinstance(body.get("page"), dict) else ""
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone() if type(job_id) is int else None
    if not row and url:
        row = conn.execute("SELECT * FROM jobs WHERE url IN (?, ?)", (url.split("?")[0], re.sub(r"/(?:apply|application)/?$", "", url.split("?")[0]))).fetchone()
    return dict(row) if row else None


@app.post("/apply/answers")
def form_answers():
    """What goes in each field of an application form. Answers that need the model come later, through the ticket."""
    body = sent_object()
    fields = answers.clean_fields(body.get("fields"))
    page = body.get("page") if isinstance(body.get("page"), dict) else {}
    page = {k: str(page.get(k) or "")[:20_000] for k in ("title", "text")}
    with db.connect() as conn:
        job, details = find_job(conn, body), db.get_details(conn)
        saved = {r["question"]: r["value"] for r in conn.execute("SELECT question, value FROM saved_answers")}
        main = db.get_resume(conn)
        made = db.get_resume(conn, job["id"]) if job else None
        host = page_host(body)
        places = [{"selector": r["question"].split("|", 2)[2], "label": r["label"], "value": r["value"]}
                  for r in conn.execute("SELECT question, label, value FROM saved_answers WHERE substr(question, 1, ?) = ?", (len(host) + 7, f"place|{host}|"))] if host else []
    if details is None:
        return error_response("no_details", "Save Your details on the Resume page of Career Cortex first.", 404)
    resume = made or main
    facts = resume_facts.read(resume["blocks"]) if resume else None
    seen = body.get("seen") if isinstance(body.get("seen"), dict) else {}
    done, rest, banned = answers.plan(fields, details, saved, job, page, facts, {k: [n for n in v if isinstance(n, str)] for k, v in seen.items() if isinstance(v, list)})
    if not resume:
        done = {k: answers.left("There's no resume in Career Cortex yet") if a["source"] == "resume" else a for k, a in done.items()}
    ticket = uuid.uuid4().hex
    if rest:
        state = thinking[ticket] = {"answers": {}, "finished": False}
        for old in list(thinking)[:-40]:
            thinking.pop(old, None)

        def work():
            try:
                with one_at_a_time:
                    for key, found in answers.think(rest, details, resume, job, page):
                        state["answers"][key] = found
            except Exception:
                app.logger.exception("Answering a form failed")
            finally:
                state["finished"] = True
        threading.Thread(target=work, daemon=True).start()
    return jsonify({"ticket": ticket if rest else None, "answers": done, "pending": [f["key"] for f in rest], "no_ai": banned, "places": places,
                    # For repeated parts of a form: which fields belong to one, and how many the resume can fill.
                    "rows": form_rows.parts(fields), "have": {k: min(len(facts[k]), form_rows.MOST) for k in ("jobs", "education")} if facts else {},
                    "job": {"id": job["id"], "title": job["title"], "company": job["company"]} if job else None,
                    "resume": {"url": f"/jobs/{job['id']}/resume.pdf" if made else "/resume.pdf", "made_for_job": bool(made)} if resume else None})


@app.get("/apply/answers/<ticket>")
def more_answers(ticket):
    state = thinking.get(ticket)
    if not state:
        return error_response("not_found", "Those answers are gone. Reload the form.", 404)
    finished = state["finished"]
    return jsonify({"answers": dict(state["answers"]), "finished": finished})


@app.post("/apply/remember")
def remember_answers():
    """Keeps answers that the person chose to keep: in their details if they belong there, or else with the question.

    Skipped: consent, contact details, unclear names, and answers that depend on a company or country the app doesn't know."""
    body, kept, moved, before = sent_object(), 0, 0, []
    with db.connect() as conn:
        def keep(question, label, value):
            old = conn.execute("SELECT label, value FROM saved_answers WHERE question = ?", (question,)).fetchone()
            before.append(("answer", question, tuple(old) if old else None, value))
            db.save_answer(conn, question, label, value)
        job, details = find_job(conn, body), db.get_details(conn) or {"work_countries": []}
        place, host = body.get("place"), page_host(body)
        if host and isinstance(place, dict) and all(isinstance(place.get(k), str) and place[k].strip() for k in ("selector", "label", "value")):
            if not answers.CONSENT.search(place["label"]):
                keep(f"place|{host}|{place['selector'][:1000]}", place["label"].strip()[:300], place["value"].strip()[:3000])
                kept += 1
        for item in sent_list(body, "answers"):
            fields, value = answers.clean_fields([item]), item.get("value")
            if not fields or not isinstance(value, str) or not value.strip() or answers.is_consent(fields[0]) or fields[0]["type"] == "file":
                continue
            name = answers.basic(fields[0])
            if name in answers.CONTACT or answers.UNCLEAR.search(fields[0]["label"]):
                continue
            if name in answers.DETAILS and name != "relocate" and not fields[0]["options"] and not details.get(name):
                details[name] = " ".join(value.split())[:300]
                before.append(("detail", name, None, details[name]))
                moved += 1
                kept += 1
                continue
            question = answers.question(fields[0], job)
            if not question.endswith("|?"):
                keep(question, fields[0]["label"][:300], value.strip()[:3000])
                kept += 1
        if moved:
            db.save_details(conn, details)
    token = uuid.uuid4().hex if before else None
    if token:
        undos[token] = before
        for old in list(undos)[:-200]:
            undos.pop(old, None)
    return jsonify({"kept": kept, "in_details": moved, "undo": token})


undos = {}  # Token: what was there before answers were kept, so that it can be put back.


@app.post("/apply/undo")
def undo_remember():
    """Puts back what was there before an answer was kept. Something changed again since then stays."""
    before = undos.pop(str(sent_object().get("token") or ""), None)
    if before is None:
        return error_response("not_found", "That's too long ago to undo here. You can delete it under Resume in Career Cortex.", 404)
    with db.connect() as conn:
        for kind, name, old, new in reversed(before):
            if kind == "detail":
                details = db.get_details(conn) or {"work_countries": []}
                if details.get(name) == new:
                    details.pop(name)
                    db.save_details(conn, details)
                continue
            now = conn.execute("SELECT value FROM saved_answers WHERE question = ?", (name,)).fetchone()
            if not now or now["value"] != new:
                continue
            if old is None:
                conn.execute("DELETE FROM saved_answers WHERE question = ?", (name,))
            else:
                db.save_answer(conn, name, *old)
    return jsonify({"ok": True})


@app.post("/apply/which")
def which_job():
    """Jobs in the person's list that a confirmation page could be about, best first."""
    body = sent_object()
    page = body.get("page") if isinstance(body.get("page"), dict) else {}
    text = f" {answers._same(str(page.get('title') or '')[:500] + ' ' + str(page.get('url') or '')[:500] + ' ' + str(page.get('text') or '')[:6000])} "
    with db.connect() as conn:
        rows = conn.execute("SELECT id, title, company, status FROM jobs ORDER BY COALESCE(status_at, collected_at) DESC").fetchall()
    found = []
    for r in rows:
        title, company = answers._same(r["title"]), answers._same(r["company"] or "")
        # A short title such as "Engineer" is inside many others.
        named, by = f" {title} " in text, bool(company) and f" {company} " in text
        if named and (by or r["status"]):
            found.append((by, bool(r["status"]), {"id": r["id"], "title": r["title"], "company": r["company"], "applied": r["status"] == "applied"}))
    found.sort(key=lambda x: (not x[0], not x[1]))
    return jsonify({"jobs": [x[2] for x in found[:3]]})


@app.post("/apply/report")
def form_report():
    """How a form was read and filled in, without the answers. It stays in the data folder."""
    body = sent_object()
    name, report = str(body.get("id") or ""), body.get("report")
    if not re.fullmatch(r"[a-z0-9]{8,40}", name) or not isinstance(report, dict):
        return error_response("bad_report", "That report can't be read.", 400)
    with db.connect() as conn:
        words = reports.private_words(db.get_details(conn), [r[0] for r in conn.execute("SELECT value FROM saved_answers")], db.get_resume(conn))
    reports.save(name, report, words)
    fields = [f for f in report.get("fields") or [] if isinstance(f, dict)]
    empty = [str(f.get("why"))[:80] for f in fields if f.get("type") == "long" and f.get("state") == "left"]
    if empty:
        app.logger.info("Written questions left empty: %s", reports.clean("; ".join(empty), words))
    app.logger.info("Form on %s: %s. %d fields, %d filled in, %d to check, %d left", reports.clean(str(report.get("host")), words)[:100], reports.clean(str(report.get("status")), words)[:80],
                    len(fields), *(sum(f.get("state") == s for f in fields) for s in ("filled", "check", "left")))
    return jsonify({"ok": True})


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


def tidy():
    """Forgets kept answers that could only do harm, such as an old phone number without its country code."""
    with db.connect() as conn:
        details = db.get_details(conn)
        for row in conn.execute("SELECT id, question, label FROM saved_answers").fetchall():
            if not row["question"].startswith("place|") and answers.unwanted(row["label"], details):
                conn.execute("DELETE FROM saved_answers WHERE id = ?", (row["id"],))


if __name__ == "__main__":
    tidy()
    app.logger.setLevel(logging.INFO)
    logging.getLogger("werkzeug").setLevel(logging.INFO)
    reports.write_log(app.logger, logging.getLogger("werkzeug"))
    print(f"Career Cortex is running at http://127.0.0.1:{config.PORT}")
    app.run(host="127.0.0.1", port=config.PORT)
