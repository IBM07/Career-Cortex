"""Jobs from companies' own career pages, through the public feeds of the systems those pages run on.

companies.json lists the companies. To add one, find its name in its career page's address, such as job-boards.greenhouse.io/NAME,
jobs.lever.co/NAME, jobs.ashbyhq.com/NAME or jobs.smartrecruiters.com/NAME. Run this file to check that every listed feed still works.
"""
import gzip
import json
import logging
import re
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

import config
import db
from experience import fit, job_level
from feeds import _first, _get, _time, _type, html_to_text, is_related, is_relevant, suits, title_fits
from places import COUNTRY_CODES, find_places, open_to, says_nothing

log = logging.getLogger(__name__)

BOARDS = json.loads((config.ROOT / "companies.json").read_text(encoding="utf-8"))
CACHE_HOURS = 6
WORKERS = 8
MAX_DETAILS = 150
MAX_PAGES = 5
MAX_RELATED = 5  # Jobs from one company whose title is related to the search, not the same.
_NAMES = {code: name for name, code in COUNTRY_CODES.items()}
_REMOTE = re.compile(r"(?i)\bremote\b|home[- ]based|\bdistributed\b|work from home|anywhere|worldwide")


def _job(company, url, title, location, mode, **rest):
    """One posting in the shape the rest of the app uses, plus `detail`: where to get the description if the list leaves it out."""
    mode = mode or ("remote" if _REMOTE.search(location) else None)
    if mode in ("hybrid", "on site") and location and mode not in location.lower():
        location = f"{location} ({mode})"
    return {"company": company, "url": url, "title": " ".join(title.split()), "location": location or None, "is_remote": mode == "remote",
            "seniority": None, "job_type": None, "description": None, "detail": None, **rest}


def _mode(text):
    return {"remote": "remote", "hybrid": "hybrid", "onsite": "on site"}.get(re.sub(r"[^a-z]", "", (text or "").lower()))


def _greenhouse(slug, company, _country):
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    for j in _get(url, {})["jobs"]:
        yield _job(company, j["absolute_url"], j["title"], (j.get("location") or {}).get("name") or "", None,
                   posted_at=_time(j.get("first_published") or j.get("updated_at")), detail=f"{url}/{j['id']}")


def _lever(slug, company, _country):
    for j in _get(f"https://api.lever.co/v0/postings/{slug}", {"mode": "json"}):
        about = j.get("categories") or {}
        location = "; ".join(about.get("allLocations") or [about.get("location") or ""])
        named = _NAMES.get(j.get("country"))
        if named and not find_places(location):
            location = f"{location}, {named}".strip(", ")
        lists = "".join(f"<p>{x.get('text', '')}</p>{x.get('content', '')}" for x in j.get("lists") or [])
        yield _job(company, j["hostedUrl"], j["text"], location, _mode(j.get("workplaceType")), job_type=_type(about.get("commitment")),
                   posted_at=_time((j.get("createdAt") or 0) / 1000), description=f"{j.get('description') or ''}{lists}{j.get('additional') or ''}")


def _ashby(slug, company, _country):
    for j in _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", {})["jobs"]:
        if j.get("isListed") is False:
            continue
        places = [j.get("location") or "", *(p.get("location") or "" for p in j.get("secondaryLocations") or [])]
        address = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry")
        location = "; ".join(filter(None, places))
        if address and not find_places(location):
            location = f"{location}, {address}".strip(", ")
        yield _job(company, j["jobUrl"], j["title"], location, _mode(j.get("workplaceType")) or ("remote" if j.get("isRemote") else None),
                   job_type=_type(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", j.get("employmentType") or "")), posted_at=_time(j.get("publishedAt")), description=j.get("descriptionHtml"))


def _smartrecruiters(slug, company, country):
    # These employers list thousands of jobs, so this asks for one country at a time.
    url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    for page in range(MAX_PAGES):
        jobs = _get(url, {"country": COUNTRY_CODES[country].lower(), "limit": 100, "offset": page * 100})["content"]
        for j in jobs:
            where = j.get("location") or {}
            yield _job(company, f"https://jobs.smartrecruiters.com/{slug}/{j['id']}", j["name"], ", ".join(filter(None, [where.get("city"), country])),
                       "remote" if where.get("remote") else "hybrid" if where.get("hybrid") else "on site", posted_at=_time(j.get("releasedDate")),
                       job_type=_type((j.get("typeOfEmployment") or {}).get("label")), seniority=(j.get("experienceLevel") or {}).get("label"), detail=f"{url}/{j['id']}")
        if len(jobs) < 100:
            return


READERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "smartrecruiters": _smartrecruiters}


def _board(system, slug, company, country):
    """Every posting of one company. Kept for a few hours, so another search doesn't download it again."""
    suffix = f"_{country}" if system == "smartrecruiters" else ""
    path = config.DB_PATH.parent / "cache" / f"{system}_{slug}{suffix}.json.gz"
    try:
        if time.time() - path.stat().st_mtime < CACHE_HOURS * 3600:
            return json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, EOFError, ValueError, zlib.error):
        pass  # Not there, or cut short. Download it.
    jobs = list(READERS[system](slug, company, country))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(jobs).encode(), 3))
    return jobs


def _fill_in(job):
    """Adds the full description and, where the list only said "Remote", the offices the job belongs to."""
    job = dict(job)
    if url := job.pop("detail"):
        more = _get(url, {})
        if "jobAd" in more:
            sections = more["jobAd"].get("sections") or {}
            job["description"] = "".join(f"<p>{s.get('title', '')}</p>{s.get('text', '')}" for s in sections.values() if isinstance(s, dict))
        else:
            # Greenhouse escapes its HTML once more.
            job["description"] = html_to_text(more.get("content"))
            if says_nothing(job["location"]):
                offices = [o.get("location") or o.get("name") or "" for o in more.get("offices") or []]
                offices = [o for o in offices if find_places(o)]
                job["location"] = "; ".join(dict.fromkeys(offices)) or job["location"]
            for field in more.get("metadata") or []:
                if field.get("name") == "Employment Type":
                    job["job_type"] = _type(_first(field.get("value")))
    job["description"] = html_to_text(job["description"])
    return job


def _reachable(job, country):
    """Without a country, only remote jobs: otherwise office jobs in every city would flood the list."""
    if not country:
        return job["is_remote"]
    # A bare "Remote" on a company's page often means its own country, so the place has to be named.
    return bool(find_places(job["location"])) and open_to(job["location"], country)


def companies(query, limit, country=None, years=None):
    """Matching jobs, best fit for the person's experience first. Between jobs it yields progress as text, such as "12 of 120".

    Stored jobs that their company no longer lists are removed on the way, and it yields how many as a number."""
    boards = [(system, slug, name) for system, names in BOARDS.items() for slug, name in names.items()
              if system != "smartrecruiters" or country in COUNTRY_CODES]
    found, failed = [], 0
    pool = ThreadPoolExecutor(WORKERS)
    try:
        waiting = {pool.submit(_board, *b, country): b for b in boards}
        for done, future in enumerate(as_completed(waiting), 1):
            system, _slug, name = waiting[future]
            try:
                jobs = future.result()
                if system != "smartrecruiters" or len(jobs) < MAX_PAGES * 100:  # A longer list was cut short, so a missing job may still be open.
                    with db.connect() as conn:
                        closed = db.remove_closed(conn, name, jobs, country if system == "smartrecruiters" else None)
                    if closed:
                        yield closed
                found += [j for j in jobs if (title_fits(query, j["title"]) or is_related(query, j["title"]))
                          and (_reachable(j, country) or j["detail"] and says_nothing(j["location"])) and suits(j["title"], j["seniority"], "", years)]
            except (requests.RequestException, KeyError, TypeError, ValueError) as err:
                failed += 1
                log.warning("Skipped %s (%s): %s", name, system, err)
            yield f"{done} of {len(boards)}"
        if boards and failed == len(boards):
            raise RuntimeError("No company site could be reached")

        found.sort(key=lambda j: j["posted_at"] or "", reverse=True)
        # One role is often posted once per city. Show it once, with every city.
        roles = {}
        for job in found:
            first = roles.setdefault((job["company"], job["title"].lower(), job["is_remote"]), job)
            if first is not job and job["location"]:
                first["location"] = "; ".join(dict.fromkeys([*(first["location"] or "").split("; "), *job["location"].split("; ")])).strip("; ")
        found = list(roles.values())
        # The title asked for comes before related ones. Within each, companies take turns, so a big one can't fill the list.
        turn, order = Counter(), {}
        for job in found:
            key = (not title_fits(query, job["title"]), -(fit(job_level(job["title"], job["seniority"], None), None, years) if years is not None else 0))
            turn[(job["company"], *key)] += 1
            order[job["url"]] = (*key, turn[(job["company"], *key)])
        found.sort(key=lambda j: order[j["url"]])
        kept, related = 0, Counter()
        for start in range(0, min(len(found), MAX_DETAILS), WORKERS):
            for future in [pool.submit(_fill_in, j) for j in found[start: start + WORKERS]]:
                try:
                    job = future.result()
                except (requests.RequestException, KeyError, TypeError, ValueError) as err:
                    log.warning("Skipped a posting: %s", err)
                    continue
                if _reachable(job, country) and (is_related(query, job["title"]) or is_relevant(query, job["title"], job["description"])) and suits(job["title"], job["seniority"], job["description"], years):
                    if not title_fits(query, job["title"]):
                        related[job["company"]] += 1
                        if related[job["company"]] > MAX_RELATED:
                            continue
                    yield job
                    kept += 1
                    if kept == limit:
                        return
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def main():
    def check(board):
        system, slug, name = board
        try:
            return len(list(READERS[system](slug, name, "United Arab Emirates"))), board
        except (requests.RequestException, KeyError, TypeError, ValueError) as err:
            return str(err), board
    boards = [(system, slug, name) for system, names in BOARDS.items() for slug, name in names.items()]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(check, boards))
    for result, (system, slug, name) in results:
        if not isinstance(result, int):
            print(f"{name} ({system}/{slug}) doesn't work: {result}")
        elif not result and system != "smartrecruiters":
            print(f"{name} ({system}/{slug}) lists no jobs right now.")
    print(f"{sum(isinstance(r, int) for r, _ in results)} of {len(boards)} feeds work.")


if __name__ == "__main__":
    main()
