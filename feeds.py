"""Public job feeds. Both allow programs to read them, and ask to be credited with a link to the original posting."""
import re
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

TIMEOUT = 25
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
    res = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": "career-cortex"})
    res.raise_for_status()
    return res.json()


def _first(value):
    return value[0] if isinstance(value, list) and value else value if isinstance(value, str) else None


def _type(value):
    text = _first(value)
    return text.replace("_", " ").replace("-", " ").capitalize().replace("Full time", "Full-time").replace("Part time", "Part-time") if text else None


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


def himalayas(query, limit):
    seen, page = 0, 1
    while seen < limit:
        jobs = _get("https://himalayas.app/jobs/api/search", {"q": query, "page": page}).get("jobs") or []
        if not jobs:
            return
        for j in jobs[: limit - seen]:
            yield {
                "url": j["guid"], "title": j["title"], "company": j.get("companyName"),
                "location": ", ".join(j.get("locationRestrictions") or []) or "Anywhere", "is_remote": True,
                "job_type": _type(j.get("employmentType")), "seniority": _first(j.get("seniority")),
                "description": html_to_text(j.get("description")),
                "posted_at": _time(j.get("pubDate")),
            }
        seen += len(jobs)
        page += 1


def jobicy(query, limit):
    # Jobicy's search is loose, so keep only postings that mention every word asked for.
    words = [w for w in re.findall(r"[\w+#.]+", query.lower()) if len(w) > 1]
    data = _get("https://jobicy.com/api/jobs", {"tag": query, "count": min(limit, 100)})
    for j in data.get("jobs") or []:
        text = html_to_text(j.get("jobDescription"))
        haystack = f"{j['jobTitle']} {text}".lower()
        if not all(w in haystack for w in words):
            continue
        yield {
            "url": j["url"], "title": html_to_text(j["jobTitle"]), "company": html_to_text(j.get("companyName")) or None,
            "location": ", ".join(p.strip() for p in (j.get("jobGeo") or "").split(",") if p.strip()) or "Anywhere",
            "is_remote": True, "job_type": _type(j.get("jobType")), "seniority": level if (level := _first(j.get("jobLevel"))) != "Any" else None,
            "description": text, "posted_at": _time(j.get("pubDate")),
        }


SOURCES = {"Himalayas": himalayas, "Jobicy": jobicy}
