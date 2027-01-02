"""Job storage: one SQLite file, created on first use."""
import json
import sqlite3
import threading
from contextlib import contextmanager

import config
from experience import min_years
from nationality import nationals_only
from places import find_places

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    company TEXT,
    location TEXT,
    is_remote INTEGER NOT NULL DEFAULT 0,
    job_type TEXT,
    seniority TEXT,
    required_skills TEXT NOT NULL DEFAULT '[]',
    read_by TEXT CHECK (read_by IN ('keywords', 'ollama')),
    source TEXT NOT NULL,
    posted_at TEXT,
    min_years INTEGER,
    nationals TEXT,
    expires_at TEXT,
    status TEXT,
    status_at TEXT,
    closed_at TEXT,
    collected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS resume (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL,
    file_name TEXT NOT NULL,
    changed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS details (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS saved_answers (
    id INTEGER PRIMARY KEY,
    question TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resume_read (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resume_copies (
    job_id INTEGER PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
    data TEXT NOT NULL
);
"""
OWN_SITE = "Company sites"
FIELDS = ("url", "title", "description", "company", "location", "is_remote", "job_type", "seniority",
          "required_skills", "read_by", "source", "posted_at", "min_years", "nationals", "expires_at")

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
# What people can search. Jobs they saved or applied to are kept after closing, but only in their own list.
IS_OPEN = f"(closed_at IS NULL AND (expires_at IS NULL OR expires_at >= {_NOW}))"
STATUSES = ("saved", "applied")

_setup = threading.Lock()
_checked = set()


def _create():
    """Create the file and table. One thread at a time: switching to WAL fails if two connections try at once."""
    with _setup:
        exists = config.DB_PATH.exists() and config.DB_PATH.stat().st_size
        if exists and config.DB_PATH in _checked:
            return
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.DB_PATH, timeout=15)
        try:
            # WAL lets the app read while a search is writing. The file remembers it.
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            have = [c[1] for c in conn.execute("PRAGMA table_info(jobs)")]
            missing = [(name, kind) for name, kind in (("min_years", "INTEGER"), ("nationals", "TEXT"), ("expires_at", "TEXT"),
                                                     ("status", "TEXT"), ("status_at", "TEXT"), ("closed_at", "TEXT")) if name not in have]
            if missing:
                # A database from an earlier version.
                with conn:
                    for name, kind in missing:
                        conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {kind}")
                    rows = conn.execute("SELECT id, title, description FROM jobs").fetchall()
                    conn.executemany("UPDATE jobs SET min_years = ?, nationals = ? WHERE id = ?", [(min_years(text), nationals_only(title, text), i) for i, title, text in rows])
            _checked.add(config.DB_PATH)
        finally:
            conn.close()


@contextmanager
def connect():
    """A connection that commits on success, rolls back on error, and always closes."""
    _create()
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # Removing a job removes its resume copy.
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def save_job(conn, job):
    """Insert a job. Returns False if it is already stored.

    The same job is often on the company's own site and on a job board. Only the company's own link is kept.

    Employers often post one job once per country or city. Those become one row that lists every place.

    A closed job that the person is keeping stays as it is. If the role is posted again, that is a new job.
    """
    copy = job.get("company") and conn.execute(
        "SELECT id, source, status FROM jobs WHERE closed_at IS NULL AND url <> ? AND source <> ? AND lower(title) = lower(?) AND lower(company) = lower(?) AND ? IN (source, ?)",
        (job["url"], job["source"], job["title"], job["company"], OWN_SITE, job["source"])).fetchone()
    if copy:
        # An application stays linked to the posting it was made on.
        if job["source"] == OWN_SITE and copy["status"] != "applied" and not conn.execute("SELECT 1 FROM jobs WHERE url = ?", (job["url"],)).fetchone():
            conn.execute("UPDATE jobs SET url = ?, source = ?, location = ?, is_remote = ?, expires_at = NULL WHERE id = ?",
                         (job["url"], OWN_SITE, job.get("location"), int(bool(job.get("is_remote"))), copy["id"]))
        return False
    own = job["source"] == OWN_SITE
    twin = job.get("company") and (own or job.get("is_remote")) and conn.execute(
        "SELECT id, location FROM jobs WHERE closed_at IS NULL AND url <> ? AND source = ? AND is_remote = ? AND lower(title) = lower(?) AND lower(company) = lower(?)",
        (job["url"], job["source"], int(bool(job.get("is_remote"))), job["title"], job["company"])).fetchone()
    if twin:
        between = "; " if own else ", "
        places = dict.fromkeys(filter(None, between.join([twin["location"] or "", job.get("location") or ""]).split(between)))
        conn.execute("UPDATE jobs SET location = ?, expires_at = max(expires_at, ?) WHERE id = ?", (between.join(places) or None, job.get("expires_at"), twin["id"]))
        return False
    row = {**dict.fromkeys(FIELDS), "description": "", "is_remote": False, "required_skills": [], **job}
    row["min_years"] = min_years(row["description"])
    row["nationals"] = nationals_only(row["title"], row["description"])
    row["is_remote"] = int(bool(row["is_remote"]))
    row["required_skills"] = json.dumps(row["required_skills"], ensure_ascii=False)
    names = ", ".join(FIELDS)
    marks = ", ".join(f":{f}" for f in FIELDS)
    if conn.execute(f"INSERT INTO jobs ({names}) VALUES ({marks}) ON CONFLICT (url) DO NOTHING", row).rowcount:
        return True
    conn.execute("UPDATE jobs SET expires_at = ?, closed_at = NULL WHERE url = ?", (row["expires_at"], row["url"]))  # Sites extend closing dates and reopen jobs.
    return False


def get_resume(conn, job_id=None):
    """The main resume, or the copy made for a job. None if there isn't one."""
    row = conn.execute("SELECT data, file_name, changed FROM resume").fetchone()
    if row and job_id is not None:
        made = conn.execute("SELECT data FROM resume_copies WHERE job_id = ?", (job_id,)).fetchone()
        return {**json.loads(made["data"]), "file_name": row["file_name"]} if made else None
    return {**json.loads(row["data"]), "file_name": row["file_name"], "changed": bool(row["changed"])} if row else None


def save_resume(conn, resume, job_id=None, changed=True):
    data = json.dumps({k: v for k, v in resume.items() if k not in ("file_name", "changed")}, ensure_ascii=False)
    if job_id is not None:
        conn.execute("INSERT INTO resume_copies VALUES (?, ?) ON CONFLICT (job_id) DO UPDATE SET data = excluded.data", (job_id, data))
        return
    conn.execute("INSERT INTO resume VALUES (1, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data, file_name = excluded.file_name, changed = excluded.changed",
                 (data, resume["file_name"], int(changed)))


def get_details(conn):
    """What the person told the app about themselves for application forms. None before they saved anything."""
    row = conn.execute("SELECT data FROM details").fetchone()
    return json.loads(row["data"]) if row else None


def save_details(conn, details):
    conn.execute("INSERT INTO details VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data", (json.dumps(details, ensure_ascii=False),))


def save_answer(conn, question, label, value):
    conn.execute("INSERT INTO saved_answers (question, label, value) VALUES (?, ?, ?) ON CONFLICT (question) DO UPDATE SET label = excluded.label, value = excluded.value", (question, label, value))


def save_read(conn, read):
    """What was read from the resume: skills, job titles and months of work. Every browser starts from it."""
    conn.execute("INSERT INTO resume_read VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data", (json.dumps(read, ensure_ascii=False),))


def get_read(conn):
    row = conn.execute("SELECT data FROM resume_read").fetchone()
    return json.loads(row["data"]) if row else None


def delete_resume(conn):
    """Delete the resume, its copies, the person's details and answers, and wipe what they left behind in the file."""
    conn.execute("PRAGMA secure_delete = ON")
    conn.execute("DELETE FROM resume_copies")
    conn.execute("DELETE FROM resume")
    conn.execute("DELETE FROM resume_read")
    conn.execute("DELETE FROM details")
    conn.execute("DELETE FROM saved_answers")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # Recent changes also sit in a second file.


def remove_expired(conn):
    """Delete jobs whose closing date has passed, and mark the saved and applied ones as closed. Returns how many were deleted."""
    conn.execute(f"UPDATE jobs SET closed_at = {_NOW} WHERE status IS NOT NULL AND closed_at IS NULL AND NOT {IS_OPEN}")
    return conn.execute(f"DELETE FROM jobs WHERE status IS NULL AND NOT {IS_OPEN}").rowcount


def set_status(conn, job_id, status):
    """Record that the person saved this job or applied to it. None forgets it. Returns False if the job is gone."""
    if not conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone():
        return False
    conn.execute(f"UPDATE jobs SET status = ?, status_at = CASE WHEN ? IS NULL THEN NULL ELSE {_NOW} END WHERE id = ? AND status IS NOT ?", (status, status, job_id, status))
    return True


def remove_closed(conn, company, listed, country=None):
    """Delete stored jobs that the company's own page no longer lists. `listed` is that whole page, or only its jobs in `country`.

    Saved and applied jobs are marked as closed instead. Returns how many were deleted.
    """
    urls, closed = {j["url"] for j in listed}, 0
    for job in conn.execute("SELECT id, url, title, location, status, closed_at FROM jobs WHERE source = ? AND company = ?", (OWN_SITE, company)).fetchall():
        where = set(find_places(job["location"]))
        if job["url"] in urls:
            if job["closed_at"]:
                conn.execute("UPDATE jobs SET closed_at = NULL WHERE id = ?", (job["id"],))
            continue
        if job["closed_at"] and job["status"] or country and country not in where:
            continue
        # One role is often posted once per city. If another of those is still open, the job is too.
        other = job["status"] != "applied" and next((j for j in listed if j["title"].lower() == job["title"].lower() and where & set(find_places(j["location"]))
                      and not conn.execute("SELECT 1 FROM jobs WHERE url = ?", (j["url"],)).fetchone()), None)
        if other:
            conn.execute("UPDATE jobs SET url = ?, location = ? WHERE id = ?", (other["url"], other["location"], job["id"]))
        elif job["status"]:
            conn.execute(f"UPDATE jobs SET closed_at = {_NOW} WHERE id = ?", (job["id"],))
        else:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job["id"],))
            closed += 1
    return closed
