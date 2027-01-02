"""Fills in repeated parts of a form, such as "Position 1" and "Position 2", each from one job or degree in the resume."""
import re

MOST = 5
_MONTHS = "January February March April May June July August September October November December".split()

SECTIONS = {
    "jobs": re.compile(r"(?i)\b(?:work|professional|job|career|relevant)\s+(?:experience|history)\b|\bemployment(?: history)?\b|^(?:experience|experiences|work)\b|^(?:position|job|role|experience) ?#?\d+\b"),
    "education": re.compile(r"(?i)\b(?:education|academic)\b|^(?:degree|school) ?#?\d+\b"),
    "certificates": re.compile(r"(?i)\b(?:certificat\w*|certifications?|licen[sc]es?|credentials?)\b"),
}
_DATE = r"(?:month|year|date|mm/yyyy|\(.*\)|\s)*$"
PARTS = {
    "jobs": [
        ("title", r"^(?:job |your |position |role )?(?:title|role|position)(?: title| held)?$|^designation$"),
        ("company", r"^(?:the )?(?:company|employer|organi[sz]ation)(?:'s)?(?: name)?$|^name of (?:the )?(?:company|employer)$"),
        ("place", r"^(?:job |work |company |office )?location$|^city$|^city,? (?:and |/ ?)?country$"),
        ("start", rf"^(?:start(?:ed|ing)?|from|begin\w*)(?: date)?\s*{_DATE}"),
        ("end", rf"^(?:end(?:ed|ing)?|to|until|finish\w*)(?: date)?\s*{_DATE}"),
        ("now", r"\b(?:currently|still|present\w*|current)\b.{0,30}$"),
        ("text", r"^(?:job |role |work |position |brief |short )*(?:description|responsibilities|duties|summary|achievements|key responsibilities|what (?:did|do) you do\??|description of (?:duties|responsibilities|role))(?: (?:and|&) \w+)?$|^responsibilities|^tell us (?:about|what you did in) this (?:role|job|position)"),
    ],
    "education": [
        ("school", r"^(?:name of )?(?:the )?(?:school|university|college|institution|institute)(?:\s*(?:/|or|,)\s*\w+)*(?: name| attended)?$"),
        ("subject", r"^(?:field|area|course) of study$|^(?:major|discipline|subject|speciali[sz]ation|course|program(?:me)?|concentration)$|^field$"),
        ("degree", r"^(?:your |highest )?(?:degree|qualification|level of (?:study|education)|education level)(?:\s*(?:/|or|,|&|and)\s*\w+(?: \w+)*)?(?: (?:type|name|earned|obtained|title))?$"),
        ("start", rf"^(?:start(?:ed|ing)?|from|begin\w*)(?: date)?\s*{_DATE}"),
        ("end", rf"^(?:(?:expected )?(?:end|graduat\w+|completion|finish\w*|to|until)(?:ed|ing)?|year of (?:graduation|completion|passing)|passing year)(?: date)?\s*{_DATE}"),
        ("now", r"\b(?:currently|still|present\w*|current)\b.{0,30}$"),
    ],
    "certificates": [
        ("name", r"^(?:certificat\w+|credential|licen[sc]e)(?:\s*(?:/|or)\s*\w+)*(?: (?:name|title))?$|^(?:name|title)(?: of (?:the )?(?:certificat\w+|credential|licen[sc]e))?$"),
        ("issuer", r"^(?:issu\w+|granting|certifying)(?: (?:organi[sz]ation|authority|body|by|institution|company))*$|^(?:organi[sz]ation|provider|authority|issuer)(?: name)?$"),
        ("url", r"^(?:credential|certificat\w+|verification|licen[sc]e)?\s*(?:url|link|web ?address)$"),
        ("when", rf"^(?:issue[d]?|date|completion|earned|obtained)(?: (?:date|on|issued|earned|obtained))*\s*{_DATE}"),
    ],
}
PARTS = {kind: [(part, re.compile(f"(?i){p}")) for part, p in parts] for kind, parts in PARTS.items()}
# A section needs at least one of these to be sure what it is.
CORE = {"jobs": {"title", "company"}, "education": {"school", "degree"}, "certificates": {"name"}}


def left(why):
    return {"value": None, "source": "left", "why": why}


def section(field):
    """Which repeated part of a form a field is in, by the headings above it."""
    for head in field.get("heads") or []:
        for kind, pattern in SECTIONS.items():
            if pattern.search(head) and len(head) < 60:
                return kind
    return None


def part(kind, field):
    label = re.sub(r"\s*\([^)]*\)\s*$", "", field["label"]).strip(" *:")
    return next((name for name, pattern in PARTS[kind] if pattern.search(label)), None)


def _row(field):
    """Which copy of its section a field is in, from 0. By the number in its heading, or else by how often its label came before."""
    for head in field["heads"][:2]:
        if m := re.search(r"(?i)\b(?:position|job|role|experience|education|degree|school|certificat\w+|credential|entry|employer)\s*#?\s*(\d{1,2})\b", head):
            return int(m[1]) - 1
    m = re.search(r"\|#(\d+)$", field["key"])
    return int(m[1]) - 1 if m else 0


def _when(when, field):
    """A date such as (2026, 11) in the form this field wants. None if the resume doesn't say enough."""
    year, month = when
    label, options = f"{field['label']} {field['placeholder']}", field["options"]
    if options:
        if any(re.fullmatch(r"(?:19|20)\d\d", o) for o in options):
            return str(year) if str(year) in options else None
        names = {_MONTHS[month - 1].lower(), _MONTHS[month - 1][:3].lower(), f"{month:02}", str(month)} if month else set()
        return next((o for o in options if o.lower() in names or o.lower().split(" ")[0] in names), None)
    hint = f" {field['hint']} "
    if " month " in hint:
        return f"{year}-{month:02}" if month else None
    if re.search(r" date ", hint):
        return None  # It wants a day, which a resume doesn't have.
    if " number " in hint or re.search(r"(?i)\byear\b|^\s*yyyy\s*$", field["label"]):
        return str(year) if not re.search(r"(?i)\bmonth\b", field["label"]) else None
    if re.search(r"(?i)\bmonth\b", field["label"]):
        return _MONTHS[month - 1] if month else None
    if re.search(r"(?i)\bdd\b|\bday\b", label):
        return None
    if not month:
        return str(year)
    return f"{month:02}/{year}" if re.search(r"(?i)mm\s*/", label) else f"{month:02}-{year}" if re.search(r"(?i)mm\s*-", label) else f"{_MONTHS[month - 1][:3]} {year}"


def _degree(degree, options):
    """The choice that names the same level of degree, or None."""
    levels = [(r"^ph\.?\s?d|doctor", r"ph\.?\s?d|doctor"), (r"^m\.?\s?b\.?\s?a\b", r"\bm\.?b\.?a\b|master"), (r"^m(?:\.|\s|sc|a\b|s\b|tech|eng|com|phil|ed|ca|aster)", r"master"), (r"^b(?:\.|\s|sc|a\b|s\b|e\b|tech|eng|com|ed|ca|ba|achelor)", r"bachelor"),
              (r"^associate", r"associate"), (r"^diploma|^hnd", r"diploma"), (r"^high school|^a[- ]level", r"high school|secondary")]
    exact = [o for o in options if o.lower() == degree.lower()]
    for mine, theirs in levels:
        if re.search(f"(?i){mine}", degree):
            hits = exact or [o for o in options if re.search(f"(?i){theirs}", o)]
            return hits[0] if len(hits) == 1 else None
    return None


def _value(kind, name, item, field):
    found = item.get(name)
    if name == "now":
        if field["type"] != "tick":
            return None
        return {"value": "now", "source": "resume facts"} if item["now"] else left("Your resume gives an end date for this one")
    if name in ("start", "end", "when"):
        if name == "end" and item.get("now"):
            return left("Your resume says you're still there")
        value = _when(found, field) if found else None
        return {"value": value, "source": "resume facts"} if value else left("Your resume doesn't give this date" if not found else "Your resume doesn't say this exactly")
    if not found:
        return left("Your resume doesn't say this")
    if field["options"]:
        same = [o for o in field["options"] if o.lower() == found.lower()]
        value = same[0] if same else _degree(found, field["options"]) if name == "degree" else None
        return {"value": value, "source": "resume facts"} if value else left("None of the choices matched your resume")
    if name == "text" and field["type"] != "long":
        found = found.split("\n")[0].removeprefix("• ")
    return {"value": found, "source": "resume facts"}


def fill(fields, facts, seen):
    """{key: answer} for the fields that belong to a job, degree or certificate.

    `seen` maps a section to the parts that the form already showed, for sections that appear a piece at a time."""
    placed = [(f, kind, name) for f in fields if f["type"] != "file" and (kind := section(f)) and (name := part(kind, f))]
    shown = {kind: {n for _, k, n in placed if k == kind} | set(seen.get(kind, [])) for kind in SECTIONS}
    found = {}
    for field, kind, name in placed:
        # One field such as "Current company" alone is an ordinary question.
        if len(shown[kind]) < 2 or not shown[kind] & CORE[kind]:
            continue
        row, items = _row(field), facts[kind]
        found[field["key"]] = _value(kind, name, items[row], field) if row < len(items) else left("Your resume has no more of these")
        found[field["key"]] = found[field["key"]] or left("Yours to answer")
    return found


def parts(fields):
    """{key: [section, part]} for fields in a repeated section, so the extension can tell them apart from ordinary questions."""
    return {f["key"]: [kind, name] for f in fields if f["type"] != "file" and (kind := section(f)) and (name := part(kind, f))}
