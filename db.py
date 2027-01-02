"""Job storage: one SQLite file, created on first use."""
import json
import sqlite3
import threading
from contextlib import contextmanager

import config
from experience import min_years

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
    collected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""
OWN_SITE = "Company sites"
FIELDS = ("url", "title", "description", "company", "location", "is_remote", "job_type", "seniority",
          "required_skills", "read_by", "source", "posted_at", "min_years")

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
            if exists and "min_years" not in [c[1] for c in conn.execute("PRAGMA table_info(jobs)")]:
                # A database from before jobs recorded the experience they ask for.
                with conn:
                    conn.execute("ALTER TABLE jobs ADD COLUMN min_years INTEGER")
                    rows = conn.execute("SELECT id, description FROM jobs").fetchall()
                    conn.executemany("UPDATE jobs SET min_years = ? WHERE id = ?", [(min_years(text), i) for i, text in rows])
            _checked.add(config.DB_PATH)
        finally:
            conn.close()


@contextmanager
def connect():
    """A connection that commits on success, rolls back on error, and always closes."""
    _create()
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def save_job(conn, job):
    """Insert a job. Returns False if it is already stored.

    The same job is often on the company's own site and on a job board. Only the company's own link is kept.

    Employers often post one job once per country or city. Those become one row that lists every place.
    """
    copy = job.get("company") and conn.execute(
        "SELECT id, source FROM jobs WHERE url <> ? AND source <> ? AND lower(title) = lower(?) AND lower(company) = lower(?) AND ? IN (source, ?)",
        (job["url"], job["source"], job["title"], job["company"], OWN_SITE, job["source"])).fetchone()
    if copy:
        if job["source"] == OWN_SITE and not conn.execute("SELECT 1 FROM jobs WHERE url = ?", (job["url"],)).fetchone():
            conn.execute("UPDATE jobs SET url = ?, source = ?, location = ?, is_remote = ? WHERE id = ?",
                         (job["url"], OWN_SITE, job.get("location"), int(bool(job.get("is_remote"))), copy["id"]))
        return False
    own = job["source"] == OWN_SITE
    twin = job.get("company") and (own or job.get("is_remote")) and conn.execute(
        "SELECT id, location FROM jobs WHERE url <> ? AND source = ? AND is_remote = ? AND lower(title) = lower(?) AND lower(company) = lower(?)",
        (job["url"], job["source"], int(bool(job.get("is_remote"))), job["title"], job["company"])).fetchone()
    if twin:
        between = "; " if own else ", "
        places = dict.fromkeys(filter(None, between.join([twin["location"] or "", job.get("location") or ""]).split(between)))
        conn.execute("UPDATE jobs SET location = ? WHERE id = ?", (between.join(places) or None, twin["id"]))
        return False
    row = {**dict.fromkeys(FIELDS), "description": "", "is_remote": False, "required_skills": [], **job}
    row["min_years"] = min_years(row["description"])
    row["is_remote"] = int(bool(row["is_remote"]))
    row["required_skills"] = json.dumps(row["required_skills"], ensure_ascii=False)
    names = ", ".join(FIELDS)
    marks = ", ".join(f":{f}" for f in FIELDS)
    return conn.execute(f"INSERT INTO jobs ({names}) VALUES ({marks}) ON CONFLICT (url) DO NOTHING", row).rowcount == 1
