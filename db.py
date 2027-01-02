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
    collected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""
OWN_SITE = "Company sites"
FIELDS = ("url", "title", "description", "company", "location", "is_remote", "job_type", "seniority",
          "required_skills", "read_by", "source", "posted_at", "min_years", "nationals", "expires_at")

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
            missing = [(name, kind) for name, kind in (("min_years", "INTEGER"), ("nationals", "TEXT"), ("expires_at", "TEXT")) if name not in have]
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
            conn.execute("UPDATE jobs SET url = ?, source = ?, location = ?, is_remote = ?, expires_at = NULL WHERE id = ?",
                         (job["url"], OWN_SITE, job.get("location"), int(bool(job.get("is_remote"))), copy["id"]))
        return False
    own = job["source"] == OWN_SITE
    twin = job.get("company") and (own or job.get("is_remote")) and conn.execute(
        "SELECT id, location FROM jobs WHERE url <> ? AND source = ? AND is_remote = ? AND lower(title) = lower(?) AND lower(company) = lower(?)",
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
    conn.execute("UPDATE jobs SET expires_at = ? WHERE url = ?", (row["expires_at"], row["url"]))  # Sites extend closing dates.
    return False


def remove_expired(conn):
    """Delete jobs whose closing date has passed. Returns how many."""
    return conn.execute("DELETE FROM jobs WHERE expires_at < strftime('%Y-%m-%dT%H:%M:%SZ', 'now')").rowcount


def remove_closed(conn, company, listed, country=None):
    """Delete stored jobs that the company's own page no longer lists. `listed` is that whole page, or only its jobs in `country`. Returns how many."""
    urls, closed = {j["url"] for j in listed}, 0
    for job in conn.execute("SELECT id, url, title, location FROM jobs WHERE source = ? AND company = ?", (OWN_SITE, company)).fetchall():
        where = set(find_places(job["location"]))
        if job["url"] in urls or country and country not in where:
            continue
        # One role is often posted once per city. If another of those is still open, the job is too.
        other = next((j for j in listed if j["title"].lower() == job["title"].lower() and where & set(find_places(j["location"]))
                      and not conn.execute("SELECT 1 FROM jobs WHERE url = ?", (j["url"],)).fetchone()), None)
        if other:
            conn.execute("UPDATE jobs SET url = ?, location = ? WHERE id = ?", (other["url"], other["location"], job["id"]))
        else:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job["id"],))
            closed += 1
    return closed
