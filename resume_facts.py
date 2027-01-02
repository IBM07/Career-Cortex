"""Jobs, education, certificates, languages and skills as separate facts, read from a stored resume by fixed rules.

Form fields such as "Job title" and "Start date" are filled in from these. Whatever isn't clear is left out."""
import re
from datetime import date

from experience import _MONTHS, _RANGE, resume_months
from places import COUNTRIES, find_places
from resume_layout import MARKUP, as_text, plain
from skills import canonical

WORK = re.compile(r"(?i)\b(?:experience|employment|work history|career history)\b")
EDUCATION = re.compile(r"(?i)\b(?:education|academic|qualifications)\b")
CERTIFICATES = re.compile(r"(?i)\b(?:certif\w*|licen[sc]es?|credentials)\b")
LANGUAGES = re.compile(r"(?i)^(?:spoken |foreign )?languages?(?: skills)?$")
NOT_WORK = re.compile(r"(?i)volunt|summary|project|profile")

TITLE = re.compile(r"(?i)\b(?:engineer|developer|programmer|architect|designer|analyst|scientist|researcher|manager|director|head|lead|leader|intern|trainee|apprentice|assistant|associate|consultant|specialist|coordinator|administrator|officer|executive|representative|technician|operator|supervisor|advisor|adviser|accountant|auditor|teacher|lecturer|tutor|professor|instructor|nurse|doctor|pharmacist|writer|editor|journalist|recruiter|strategist|marketer|founder|co-?founder|ceo|cto|cfo|coo|president|freelancer|contractor|tester|sales(?:man|woman|person)|cashier|driver|chef|waiter|waitress|barista|clerk|receptionist|secretary|partner|owner|fellow|agent|buyer|planner|producer|photographer|translator|lawyer|attorney|paralegal|devops|sre)\b")
SCHOOL = re.compile(r"(?i)\b(?:universit\w+|college|institute|school|academy|polytechnic|hochschule|[ée]cole|universidad\w*|faculty|iit|nit|mit|bootcamp)\b")
DEGREE = re.compile(r"(?i)^(?:b\.?\s?(?:e|tech|sc|a|com|eng|s|ed|arch|b\.?a)|m\.?\s?(?:e|tech|sc|a|com|eng|s|ed|phil|b\.?a|c\.?a)|ph\.?\s?d|llb|llm|md|mbbs|bca|bba|bachelors?|masters?|doctorate|diploma|associate'?s?(?: degree)?|a[- ]levels?|high school|certificate|hnd)\b\.?")
_SINGLE = re.compile(r"(?i)\b(?:(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?|(\d{1,2})\s*/)\s*,?\s*)?((?:19|20)\d\d)\b")
_SPLIT = re.compile(r"\s+[–—|·•]\s+|\s+-\s+|\s*\|\s*|,\s+|\s+(?:at|@)\s+(?=[A-Z])")
_SUFFIX = re.compile(r"(?i)^(?:inc|ltd|llc|l\.l\.c|gmbh|corp|co|plc|limited|pvt|pvt ltd|private limited|s\.?a|b\.?v|ag|fze?|fz-llc)\.?$")
_AWAY = re.compile(r"(?i)^(?:fully )?(?:remote|hybrid|on-?site|full[- ]time|part[- ]time|contract|freelance|internship|temporary)$")
SPOKEN = {n.lower(): n for n in """English Arabic Hindi Urdu French German Spanish Portuguese Italian Dutch Russian Mandarin Cantonese Chinese Japanese Korean Turkish Persian Farsi Bengali Punjabi Tamil Telugu
Malayalam Kannada Marathi Gujarati Nepali Sinhala Pashto Polish Ukrainian Czech Slovak Hungarian Romanian Bulgarian Serbian Croatian Bosnian Slovenian Greek Albanian Swedish Norwegian Danish Finnish Icelandic Estonian
Latvian Lithuanian Hebrew Amharic Swahili Somali Hausa Yoruba Igbo Zulu Afrikaans Tagalog Filipino Malay Indonesian Vietnamese Thai Burmese Khmer Lao Mongolian Kazakh Uzbek Azerbaijani Armenian Georgian Catalan Irish Welsh Kurdish Odia Assamese""".split()}
ISSUERS = {"oracle.com": "Oracle", "microsoft.com": "Microsoft", "aws.amazon.com": "Amazon Web Services", "cloud.google.com": "Google", "coursera.org": "Coursera", "udemy.com": "Udemy", "edx.org": "edX",
           "hubspot.com": "HubSpot", "salesforce.com": "Salesforce", "cisco.com": "Cisco", "ibm.com": "IBM", "freecodecamp.org": "freeCodeCamp", "hackerrank.com": "HackerRank", "deeplearning.ai": "DeepLearning.AI", "nvidia.com": "NVIDIA",
           "mongodb.com": "MongoDB", "databricks.com": "Databricks", "datacamp.com": "DataCamp", "kaggle.com": "Kaggle"}


def _month(name, number):
    found = _MONTHS[name[:3].lower()] if name else int(number) if number else None
    return found if found is None or 1 <= found <= 12 else None


def _dates(text):
    """(start, end, now, the text without them). A date is (year, month or None). One date alone is the end."""
    if m := _RANGE.search(text):
        m1, n1, y1, m2, n2, y2, now = m.groups()
        return (int(y1), _month(m1, n1)), (int(y2), _month(m2, n2)) if y2 else None, bool(now), text[:m.start()] + text[m.end():]
    if m := _SINGLE.search(text):
        return None, (int(m[3]), _month(m[1], m[2])), False, text[:m.start()] + text[m.end():]
    return None, None, False, text


def _is_place(part):
    if _AWAY.match(part):
        return True
    words = set(re.findall(r"[a-z]+", part.lower()))
    found = find_places(part)
    # A company can have a place in its name, such as "Dubai Holding".
    return bool(found) and len(words) <= 3 and not re.search(r"(?i)\b(?:group|holding|bank|university|company|airways|media|labs?|tech\w*|solutions|services|systems|ltd|inc|llc)\b", part)


def _parts(text):
    parts = []
    for p in _SPLIT.split(text):
        p = p.strip(" ,;:()|–—-")
        if not p:
            continue
        if parts and _SUFFIX.match(p):
            parts[-1] += f", {p}"
        else:
            parts.append(p)
    return parts


def _sections(blocks):
    """Yields (heading, its blocks)."""
    name, held = "", []
    for b in blocks:
        if b["kind"] == "heading":
            yield name, held
            name, held = plain(b["text"]), []
        else:
            held.append(b)
    yield name, held


def _groups(blocks, splits):
    """Splits a section into (header lines, lines below them). `splits(group, line)` says whether a header line starts a new one."""
    found = []
    for b in blocks:
        text = plain(b["text"])
        line = " | ".join(x for x in (text, plain(b.get("right") or "")) if x)
        head = b["kind"] == "entry" or b["kind"] in ("text", "contact") and len(text) < 90 and not text.endswith(".")
        if head and (not found or found[-1][1] or splits(found[-1][0], line)):
            found.append(([line], []))
        elif head:
            found[-1][0].append(line)
        elif found and b["kind"] in ("bullet", "text"):
            found[-1][1].append(text)
    return found


def _job(head, lines):
    start = end = None
    now, parts = False, []
    for line in head:
        s, e, n, rest = _dates(line)
        if s and not start:
            start, end, now = s, e, n
        parts += _parts(rest)
    titles, others = [p for p in parts if TITLE.search(p)], []
    for p in parts:
        if p not in titles and not _is_place(p):
            others.append(p)
    place = ", ".join(p for p in parts if _is_place(p) and not _AWAY.match(p))
    if len(titles) != 1 or not start:
        return None  # Which part is the job and which the company would be a guess.
    return {"title": titles[0], "company": others[0] if others else None, "place": place or None, "start": start, "end": end, "now": now, "text": "\n".join(f"• {t}" for t in lines)}


def _school(head):
    start = end = None
    now, parts = False, []
    for line in head:
        s, e, n, rest = _dates(line)
        if (s or e) and not (start or end):
            start, end, now = s, e, n
        parts += _parts(rest)
    schools, degrees = [p for p in parts if SCHOOL.search(p) and not DEGREE.match(p)], [p for p in parts if DEGREE.match(p)]
    if len(schools) != 1 and len(degrees) != 1:
        return None
    degree = degrees[0] if len(degrees) == 1 else None
    subject = re.sub(r"(?i)^(?:degree )?(?:of|in)\s+", "", DEGREE.sub("", degree).strip(" .,")) if degree else ""
    subject = re.sub(r"(?i)^(?:science|arts|engineering|technology|commerce|business administration) in ", "", subject)
    return {"school": schools[0] if len(schools) == 1 else None, "degree": degree, "subject": subject or None, "start": start, "end": end, "now": now}


def _certificate(block):
    link = next((m["url"] for m in MARKUP.finditer(block["text"]) if m["url"]), None) or next(iter(re.findall(r"\]\((https?://[^)\s]+)\)", block["text"])), None)
    _, when, _, rest = _dates(" | ".join(x for x in (plain(block["text"]), plain(block.get("right") or "")) if x))
    host = re.sub(r"^https?://([^/]+).*", r"\1", link or "")
    issuer = next((name for end, name in ISSUERS.items() if host == end or host.endswith(f".{end}")), None)
    # With a known issuer, a dash can only be part of the name.
    parts = [p.strip(" ,()") for p in (re.split(r"\s+\|\s+", rest) if issuer else re.split(r"\s+[–—|]\s+", rest)) if p.strip(" ,()|")]
    if not parts or len(parts[0]) > 140:
        return None
    return {"name": parts[0], "issuer": issuer or (parts[1] if len(parts) == 2 and len(parts[1]) < 60 else None), "url": link, "when": when}


def _spoken(text):
    return [SPOKEN[w.lower()] for w in re.findall(r"[A-Za-z]+", text) if w.lower() in SPOKEN]


def read(blocks, today=None):
    """{"jobs", "education", "certificates", "languages", "skills", "months"}, newest first as in the resume."""
    today = today or date.today()
    jobs, education, certificates, languages, skills = [], [], [], [], []
    for name, held in _sections(blocks):
        if LANGUAGES.match(name):
            languages += [x for b in held for x in _spoken(plain(b["text"]))]
            continue
        for b in held:
            if b["kind"] == "skills":
                spoken, items = _spoken(b["text"]), [x.strip() for x in re.split(r"[,;|•·](?![^()]*\))", plain(b["text"])) if x.strip()]
                if spoken and len(spoken) >= len(items):
                    languages += spoken
                else:
                    skills += [x.rstrip(".") for x in items if len(x) <= 40]
        if EDUCATION.search(name):
            education += [s for head, _ in _groups(held, lambda g, line: any(SCHOOL.search(x) for x in g) and bool(SCHOOL.search(line)) or any(DEGREE.match(p) for x in g for p in _parts(x)) and any(DEGREE.match(p) for p in _parts(line))) if (s := _school(head))]
        elif CERTIFICATES.search(name):
            certificates += [c for b in held if b["kind"] in ("entry", "text", "bullet", "skills") and (c := _certificate(b))]
        elif WORK.search(name) and not NOT_WORK.search(name):
            jobs += [j for head, lines in _groups(held, lambda g, line: any(_dates(x)[0] for x in g) and bool(_dates(line)[0])) if (j := _job(head, lines))]
    once = {}
    for s in skills:
        once.setdefault(canonical(s), s)
    return {"jobs": jobs, "education": education, "certificates": certificates, "languages": list(dict.fromkeys(languages)), "skills": list(once.values()), "months": resume_months(as_text(blocks), today)}


def in_country(place):
    return next((p for p in find_places(place or "") if p in COUNTRIES), None)
