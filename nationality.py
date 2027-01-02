"""Spots jobs that only citizens of one country can get, such as Emiratisation roles."""
import re

_NAMES = {"uae": "UAE", "emirati": "UAE", "united arab emirates": "UAE", "saudi": "Saudi", "ksa": "Saudi", "qatari": "Qatari", "kuwaiti": "Kuwaiti", "bahraini": "Bahraini",
          "omani": "Omani", "jordanian": "Jordanian", "egyptian": "Egyptian", "italian": "Italian", "indonesian": "Indonesian", "british": "British", "uk": "British",
          "us": "US", "u.s.": "US", "american": "US", "united states": "US", "canadian": "Canadian", "australian": "Australian", "singaporean": "Singaporean",
          "singapore": "Singaporean", "indian": "Indian"}
_X = r"(?P<who>" + "|".join(re.escape(n) for n in sorted(_NAMES, key=len, reverse=True)) + r")(?!\w)"
_PEOPLE = r"\s+(?:nationals?|nationality|citizens?)\b"
_TITLE = re.compile(rf"(?i)(?<!\w){_X}{_PEOPLE}(?=\W*$|\W*only\b|\s*[)\]|])|\b(?P<who2>emirati)s?\b|\b(?P<who3>saudi)s only\b")
_ARABIC = (("إمارات", "UAE"), ("اماراتي", "UAE"), ("سعودي", "Saudi"))
_TEXT = [re.compile(p) for p in (
    rf"(?i)(?<!\w){_X}{_PEOPLE}\W{{0,3}}only\b",
    rf"(?i)\b(?:only|exclusively|restricted|reserved|limited)\b[^.\n]{{0,40}}?(?<!\w){_X}{_PEOPLE}",
    rf"(?i)\b(?:must be|be|hire|hiring|seeking|looking for)\s+(?:an?\s+)?{_X}{_PEOPLE}",
    rf"(?i)(?<!\w){_X}\s+citizenship(?:\s+is|:)?\s+(?:required|mandatory)\b",
    rf"(?im)^\W*have\s+{_X}\s+citizenship\W*$",
    # A line of its own in the list of requirements.
    rf"(?im)^\W*(?:sole\s+)?{_X}{_PEOPLE}(?=\W*$|\s*\(|\s+(?:with|requirement|required|holding)\b|,)",
    r"(?i)\b(?P<who>emirati)\s+(?:talents?|candidates?|students?)\s+(?:is\s+|are\s+)?(?:required|only)\b",
)]
# "US citizens or permanent residents" is open to more people, and a preference isn't a rule.
_OPEN = re.compile(r"(?i)prefer|priorit|encourag|permanent resident|green card|\bor\b|\bplus\b|residents|visa|persons|not (?:required|limited|restricted)|\bnon-")


def nationals_only(title, text):
    """"UAE" if the job is only for UAE nationals, and so on. None if anyone may apply, or the posting doesn't say."""
    for word, who in _ARABIC:
        if word in title:
            return who
    if m := _TITLE.search(title):
        return _NAMES[(m["who"] or m["who2"] or m["who3"]).lower()]
    for pattern in _TEXT:
        for m in pattern.finditer(text or ""):
            start = max(text.rfind("\n", 0, m.start("who")), text.rfind(". ", 0, m.start("who"))) + 1
            end = min((i for i in (text.find("\n", m.end()), text.find(". ", m.end())) if i >= 0), default=len(text))
            if not _OPEN.search(text[start:end]):
                return _NAMES[m["who"].lower()]
    return None
