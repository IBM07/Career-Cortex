"""Public feeds of two remote job sites. Both allow programs to read them, and ask to be credited with a link to the original posting."""
import re
import time
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from experience import fit, job_level, level_for, min_years
from places import open_to, place
from skills import find_skills

TIMEOUT = 25
MAX_PAGES = 5
BLOCKS = ("p", "div", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "tr")


def html_to_text(html):
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for tag in soup(BLOCKS):
        tag.insert_before("\n")
        tag.append("\n")
    lines = (" ".join(line.split()) for line in soup.get_text().splitlines())
    return "\n".join(line for line in lines if line)


def _get(url, params):
    for wait in (5, 15, None):
        res = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": "career-cortex"})
        if res.status_code != 429 or wait is None:
            break
        asked = res.headers.get("Retry-After", "")
        time.sleep(min(int(asked), 30) if asked.isdigit() else wait)
    res.raise_for_status()
    return res.json()


def _get_for_country(url, params, key, country):
    """Jobs for one country. A site that doesn't know the country answers 400: then take all its jobs, and let the caller check each location."""
    if country:
        try:
            return _get(url, {**params, key: country}).get("jobs") or []
        except requests.HTTPError as err:
            if err.response.status_code != 400:
                raise
    return _get(url, params).get("jobs") or []


def _first(value):
    return value[0] if isinstance(value, list) and value else value if isinstance(value, str) else None


def _type(value):
    text = _first(value)
    if text and text.lower() in ("intern", "internship"):
        return "Internship"
    return text.replace("_", " ").replace("-", " ").capitalize().replace("Full time", "Full-time").replace("Part time", "Part-time").replace("Contractor", "Contract") if text else None


def _time(value):
    """Any feed's timestamp as UTC, in one format so dates sort correctly."""
    if not value:
        return None
    try:
        when = datetime.fromtimestamp(value, timezone.utc) if isinstance(value, (int, float)) else datetime.fromisoformat(value)
    except (ValueError, OverflowError, OSError):
        return None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Which labels to ask for, best first. The labels are loose, so neighbours are included and each job is checked afterwards.
LABELS = {"entry": ["Entry-level", "Mid-level"], "mid": ["Mid-level", "Entry-level,Senior"],
          "senior": ["Senior", "Mid-level,Manager,Director"], "lead": ["Manager,Director,Executive", "Senior"]}


def suits(title, label, text, years):
    """True if someone with this many years of experience could apply. None means they didn't say."""
    asks = min_years(text)
    return years is None or fit(job_level(title, label, asks), asks, years) > 0


def himalayas(query, limit, country=None, years=None):
    found = {}
    for label in LABELS[level_for(years)] if years is not None else [None]:
        for job in _himalayas(query, limit - len(found), country, years, label):
            if job["url"] not in found:
                found[job["url"]] = job
                yield job
        if len(found) >= limit:
            return


def _himalayas(query, limit, country, years, label):
    kept = 0
    extra = {"seniority": label} if label else {}
    for page in range(1, MAX_PAGES + 1):
        jobs = _get_for_country("https://himalayas.app/jobs/api/search", {"q": query, "page": page, **extra}, "country", country)
        # Best matches come first, so a page with none means the rest only drift further away.
        jobs = [j for j in jobs if is_relevant(query, j["title"], html_to_text(j.get("description")))]
        if not jobs:
            return
        jobs = [j for j in jobs if not country or open_to(", ".join(map(place, j.get("locationRestrictions") or [])), country)]
        jobs = [j for j in jobs if suits(j["title"], _first(j.get("seniority")), html_to_text(j.get("description")), years)]
        for j in jobs[: limit - kept]:
            yield {
                "url": j["guid"], "title": j["title"], "company": j.get("companyName"),
                "location": ", ".join(dict.fromkeys(map(place, j.get("locationRestrictions") or []))) or "Anywhere", "is_remote": True,
                "job_type": _type(j.get("employmentType")), "seniority": _first(j.get("seniority")),
                "description": html_to_text(j.get("description")),
                "posted_at": _time(j.get("pubDate")), "expires_at": _time(j.get("expiryDate")),
            }
        kept += len(jobs)
        if kept >= limit:
            return


SAME_ROLE = {"developer": "engineer", "dev": "engineer", "engineers": "engineer", "developers": "engineer", "engineering": "engineer"}


def _words(text):
    text = re.sub(r"(?i)\b(full|front|back)[\s-]?(stack|end)\b", r"\1\2", text).lower()
    text = re.sub(r"\bbusiness develop(er|ment)\b", "businessdevelopment", text)  # Sales, not engineering.
    text = re.sub(r"\bproduct marketing\b", "productmarketing marketing", text)  # Not product management.
    return {SAME_ROLE.get(w, w) for w in re.findall(r"[\w+#]+(?:\.\w+)*", text)}


# The same work under other names. Companies use these for jobs that a search for the first title should find.
RELATED = {
    "ai engineer": ["machine learning engineer", "ml engineer", "llm engineer", "forward deployed engineer", "applied ai", "mlops engineer"],
    "machine learning engineer": ["ml engineer", "ai engineer", "mlops engineer"],
    "full stack engineer": ["software engineer", "web engineer", "backend engineer", "frontend engineer"],
    "backend engineer": ["software engineer", "full stack engineer", "api engineer"],
    "frontend engineer": ["web engineer", "full stack engineer", "ui engineer"],
    "web engineer": ["full stack engineer", "frontend engineer"],
    "software engineer": ["full stack engineer", "backend engineer", "frontend engineer", "web engineer"],
    "data engineer": ["analytics engineer", "etl engineer"],
    "data scientist": ["machine learning scientist", "applied scientist", "ai scientist"],
    "data analyst": ["analytics analyst", "business intelligence analyst", "bi analyst"],
    "devops engineer": ["site reliability engineer", "platform engineer", "cloud engineer", "infrastructure engineer"],
}


def is_related(query, title):
    """True if the title is another common name for the role asked for."""
    asked, has = _words(query), _words(title)
    return any(_words(name) <= has for role, names in RELATED.items() if _words(role) <= asked for name in names)


def title_fits(query, title):
    """True if the title has every word asked for, apart from known skills such as Python, which the text may name instead."""
    return _words(query) - _words(title) <= _words(" ".join(find_skills(query)))


def is_relevant(query, title, text):
    return title_fits(query, title) and _words(query) - _words(title) <= _words(text)


JOBICY_NAMES = {"United States": "usa", "United Kingdom": "uk", "United Arab Emirates": "uae"}


def jobicy(query, limit, country=None, years=None):
    # Jobicy also matches parts of words ("ai" in "maintain"), so ask for its maximum and keep what fits.
    kept = 0
    slug = country and JOBICY_NAMES.get(country, country.lower().replace(" ", "-"))
    for j in _get_for_country("https://jobicy.com/api/jobs", {"tag": query, "count": 100}, "geo", slug):
        text = html_to_text(j.get("jobDescription"))
        if kept == limit:
            return
        if not is_relevant(query, html_to_text(j["jobTitle"]), text):
            continue
        location = ", ".join(p.strip() for p in (j.get("jobGeo") or "").split(",") if p.strip()) or "Anywhere"
        label = level if (level := _first(j.get("jobLevel"))) != "Any" else None
        if country and not open_to(location, country) or not suits(html_to_text(j["jobTitle"]), label, text, years):
            continue
        kept += 1
        yield {
            "url": j["url"], "title": html_to_text(j["jobTitle"]), "company": html_to_text(j.get("companyName")) or None,
            "location": location, "is_remote": True, "job_type": _type(j.get("jobType")), "seniority": label,
            "description": text, "posted_at": _time(j.get("pubDate")), "expires_at": _time(j.get("expiryDate")),
        }


FEEDS = {"Himalayas": himalayas, "Jobicy": jobicy}
