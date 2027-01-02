"""How much experience a job asks for, how much a resume shows, and whether the two fit."""
import re
from datetime import date

LEVELS = ["entry", "mid", "senior", "lead"]
# A job may ask for this many years more than the person has before it is out of reach.
STRETCH = 2

_TITLES = (
    ("lead", r"staff|principal|distinguished|lead(?! gen)|head of|director|[se]?vp|vice president|chief|engineering manager"),
    ("entry", r"intern|internship|junior|jr|entry[- ]level|graduate|trainee|apprentice"),
    ("senior", r"senior|sr|snr"),
    ("mid", r"mid|mid[- ]level|intermediate"),
)
_LABELS = (("entry", "entry"), ("intern", "entry"), ("mid", "mid"), ("associate", "mid"), ("senior", "senior"), ("manager", "lead"), ("director", "lead"), ("executive", "lead"))
_NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_YEARS = re.compile(r"(?i)\b(\d{1,2}|" + "|".join(_NUMBERS) + r")\b(?:\s*\(\d{1,2}\))?\s*(\+|plus|or more|(?:-|–|—|to)\s*\d{1,2})?\s*\+?\s*(?:-|–|—)?\s*(?:\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b")
_ASKS = re.compile(r"(?i)experience|at least|minimum|in production|background|worked|working|hands[- ]on")
# "For over ten years we have...", "vests over four years", "every five years", "kept for two years".
_NOT_ASKING = re.compile(r"(?i)\b(?:we have|we've|we’ve|our|us|vest\w*|sabbatical|every|last|next|past|founded|keep|retain\w*|for over|in a row|years? old|of age|warranty|ago)\b")


def min_years(text):
    """The most years of experience the posting asks for, or None if it doesn't say."""
    found = []
    for line in (text or "").splitlines():
        for m in _YEARS.finditer(line):
            years = int(m[1]) if m[1].isdigit() else _NUMBERS[m[1].lower()]
            near = line[max(0, m.start() - 60): m.end() + 60]
            if years <= 15 and (m[2] or _ASKS.search(near)) and not _NOT_ASKING.search(line[max(0, m.start() - 40): m.end() + 12]):
                found.append(years)
    return max(found, default=None)


def level_for(years):
    return "entry" if years < 2 else "mid" if years < 5 else "senior" if years < 10 else "lead"


def job_level(title, label, years):
    """Where a job sits in LEVELS, or None. Job sites label many "5+ years" jobs as junior, so their label is the last resort."""
    named = next((name for name, words in _TITLES if re.search(rf"(?i)\b(?:{words})\b", title)), None)
    known = [x for x in (named, level_for(years) if years is not None else None) if x]
    if known:
        return max(known, key=LEVELS.index)
    return next((name for start, name in _LABELS if (label or "").lower().startswith(start)), None)


def fit(level, years, mine):
    """How well a job suits someone with `mine` years: 1 at their level, less one step away, 0 if it should be hidden."""
    if years is not None and years > mine + STRETCH:
        return 0
    if level is None:
        return 0.8
    steps = abs(LEVELS.index(level) - LEVELS.index(level_for(mine)))
    return {0: 1, 1: 0.6}.get(steps, 0)


_MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DATE = r"(?:(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?|(\d{1,2})\s*/)\s*,?\s*)?((?:19|20)\d\d)"
_RANGE = re.compile(rf"(?i)\b{_DATE}\s*(?:-|–|—|to|until)\s*(?:{_DATE}|(present|now|current|today|ongoing))")
_WORK = re.compile(r"(?im)^\W*(?:\w+\s+){0,2}(?:experience|employment|work history|career history)\W*$")
_OTHER = re.compile(r"(?im)^\W*(?:\w+\s+(?:&\s+)?){0,2}(?:education|projects?|skills|certifications?|awards|publications|languages|interests|volunteering|references)\W*$")


def months_worked(spans, today=None):
    """Months covered by (start, end) pairs of (year, month). Jobs held at the same time count once."""
    today = today or date.today()
    now = today.year * 12 + today.month - 1
    covered = set()
    for (y1, m1), (y2, m2) in spans:
        start, end = y1 * 12 + m1 - 1, min(y2 * 12 + m2 - 1, now)
        if 0 <= end - start < 60 * 12:
            covered.update(range(start, end + 1))
    return len(covered)


def resume_months(text, today=None):
    """Months of work in a resume's experience section, or None if it has no dates to go by."""
    today = today or date.today()
    head = _WORK.search(text)
    if not head:
        return None
    stop = _OTHER.search(text, head.end())
    spans = []
    for m in _RANGE.finditer(text[head.end(): stop.start() if stop else len(text)]):
        mon1, num1, year1, mon2, num2, year2, _present = m.groups()
        start = (int(year1), _MONTHS[mon1.lower()] if mon1 else int(num1 or 1))
        end = (int(year2), _MONTHS[mon2.lower()] if mon2 else int(num2 or 12)) if year2 else (today.year, today.month)
        if 1 <= start[1] <= 12 and 1 <= end[1] <= 12:
            spans.append((start, end))
    return months_worked(spans, today) or None
