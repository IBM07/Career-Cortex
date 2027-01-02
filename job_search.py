"""Collects jobs in the background. Run directly to search from a terminal."""
import argparse
import logging
import threading
import time

import config
import db
import extractor
import llm
from company_feeds import companies
from feeds import FEEDS
from places import COUNTRIES

log = logging.getLogger(__name__)


MAX_MISSES = 5
# Company sites go first: when a job is on several, the company's own page is the one to keep.
SOURCES = {db.OWN_SITE: companies, **FEEDS}


class Busy(Exception):
    pass


class JobSearch:
    """One search at a time: collect from every source, then let Ollama improve what it can."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None
        self._state = {"stage": "idle", "query": None, "source": None, "progress": None, "closed": 0, "found": 0, "added": 0, "read": 0, "to_read": 0, "ollama_stopped": False, "failed_sources": []}

    def status(self):
        with self._lock:
            return {**self._state, "failed_sources": list(self._state["failed_sources"]), "running": self._state["stage"] in ("collecting", "reading")}

    def _set(self, **changes):
        with self._lock:
            self._state.update(changes)

    def start(self, query=None, country=None, years=None):
        """Search for `query`, limited to jobs open to people in `country` with `years` of experience. With no query, only read jobs that are already stored."""
        with self._lock:
            if self._state["stage"] in ("collecting", "reading"):
                raise Busy
            self._cancel.clear()
            self._state = {"stage": "collecting" if query else "reading", "query": query, "source": None, "progress": None, "closed": 0,
                           "found": 0, "added": 0, "read": 0, "to_read": 0, "ollama_stopped": False, "failed_sources": []}
            self._thread = threading.Thread(target=self._run, args=(query, country, years), daemon=True)
        self._thread.start()

    def cancel(self):
        self._cancel.set()

    def wait(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    def _run(self, query, country, years):
        try:
            if query:
                self._collect(query, country, years)
            if not self._cancel.is_set():
                self._read()
            self._set(stage="cancelled" if self._cancel.is_set() else "done", source=None)
        except Exception:
            log.exception("Search failed")
            self._set(stage="failed", source=None)

    def _collect(self, query, country=None, years=None):
        found = added = 0
        with db.connect() as conn:
            closed = db.remove_expired(conn)
        self._set(closed=closed)
        for name, fetch in SOURCES.items():
            if self._cancel.is_set():
                return
            self._set(source=name, progress=None)
            try:
                for job in fetch(query, config.JOBS_PER_SOURCE, country, years):
                    if self._cancel.is_set():
                        return
                    if isinstance(job, str):
                        self._set(progress=job)
                        continue
                    if isinstance(job, int):
                        closed += job
                        self._set(closed=closed)
                        continue
                    found += 1
                    with db.connect() as conn:
                        added += db.save_job(conn, extractor.with_keywords({**job, "source": name}))
                    self._set(found=found, added=added)
            except db.sqlite3.Error:
                raise
            except Exception as err:  # One site being down must not lose the others.
                log.warning("%s failed: %s", name, err)
                with self._lock:
                    self._state["failed_sources"].append(name)
        if not found and len(self.status()["failed_sources"]) == len(SOURCES):
            raise RuntimeError("Every source failed")

    def _read(self):
        if not all(llm.status()):
            return
        ids = extractor.pending_ids()
        self._set(stage="reading", source=None, to_read=len(ids))
        read = misses = 0
        for job_id in ids:
            if self._cancel.is_set():
                return
            if extractor.read_job(job_id):
                read, misses = read + 1, 0
                self._set(read=read)
                continue
            # One odd posting is normal. Several in a row means Ollama is gone, and the rest would fail too.
            misses += 1
            if misses == MAX_MISSES:
                self._set(ollama_stopped=True)
                return


def main():
    parser = argparse.ArgumentParser(description="Collect jobs that match a search.")
    parser.add_argument("query", help='what to search for, such as "backend engineer"')
    parser.add_argument("--country", choices=COUNTRIES, metavar="NAME", help='where you can work from, such as "Germany"')
    parser.add_argument("--years", type=int, choices=range(11), metavar="N", help="your years of experience, 0 to 10")
    args = parser.parse_args()
    search = JobSearch()
    search.start(args.query, args.country, args.years)
    last = None
    while True:
        s = search.status()
        line = f"Reading {s['read']} of {s['to_read']}" if s["stage"] == "reading" else f"{s['found']} found, {s['added']} new"
        if line != last:
            print(line)
            last = line
        if not s["running"]:
            break
        time.sleep(0.5)
    if s["closed"]:
        print(f"Removed {s['closed']} that closed.")
    for name in s["failed_sources"]:
        print(f"{name} could not be reached.")
    if s["ollama_stopped"]:
        print("Ollama stopped giving usable answers. The remaining jobs keep their keyword results.")
    print({"done": "Done.", "failed": "The search failed."}.get(s["stage"], s["stage"]))


if __name__ == "__main__":
    main()
