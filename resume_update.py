"""Puts skills the person confirmed into their resume. Nothing is claimed that they didn't say themselves."""
import copy
import re

import llm
from resume_layout import SKILLS, plain
from skills import VOCABULARY, canonical, find_skills, score

KINDS = ("name", "headline", "contact", "heading", "entry", "bullet", "skills", "text")

# Skills listed on one line of VOCABULARY belong together. These are the labels people give such a group.
_LABELS = ["language|programming|backend|back-end", "backend|back-end|server|framework", "front|web|ui|framework", "backend|back-end|api", "data", "cloud|devops|infra|platform",
           "devops|tool|cloud|infra", "test|qa|tool", r"\bai\b|\bml\b|llm|machine|learning|intelligence", "data|analytic|visuali", "tool|method|other"]
_GROUPS = [({canonical(n) for n in line.split(",") if n.strip()}, re.compile(f"(?i){label}"))
           for line, label in zip([x for x in VOCABULARY.splitlines() if x.strip()], _LABELS)]
_AI = re.compile(r"(?i)\b(?:ai|ml|llms?|rag|agents?|agentic|prompt\w*|vector|embeddings?|fine-?tuning|lang\w+|crewai|autogen|openai|claude|gpt|model\w*|inference)\b")
_SPOKEN = re.compile(r"(?i)\b(?:english|arabic|hindi|urdu|french|german|spanish|portuguese|mandarin|dutch|italian|russian|native|fluent)\b")


def _rows(blocks):
    return [b for b in blocks if b["kind"] == "skills" and not _SPOKEN.search(b["text"])]


def _items(text):
    """The skills in a row. Commas inside brackets don't separate."""
    return [x.strip() for x in re.split(r",(?![^()]*\))", text) if x.strip()]


def find_row(blocks, skill):
    """The id of the row this skill fits best, or None if there are no skill rows."""
    rows, key = _rows(blocks), canonical(skill)
    if not rows:
        return None
    members, label = next(((m, p) for m, p in _GROUPS if key in m), (set(), _GROUPS[8][1] if _AI.search(skill) else None))

    def fits(row):
        alike = sum(canonical(plain(x)) in members for x in _items(row["text"]))
        return alike + (3 if label and label.search(row.get("label", "")) else 0), len(_items(row["text"]))
    return max(rows, key=fits)["id"]


def _next_id(blocks):
    return max((b["id"] for b in blocks), default=0) + 1


def add_skill(blocks, skill, row_id=None):
    """Adds a skill to a row, unless the row already has it. Starts a skills section if the resume has none."""
    rows = _rows(blocks)
    row = next((b for b in rows if b["id"] == row_id), None) or next((b for b in rows if b["id"] == find_row(blocks, skill)), None)
    if not row:
        heading = next((i for i, b in enumerate(blocks) if b["kind"] == "heading" and SKILLS.search(b["text"])), None)
        if heading is None:
            heading = next((i for i, b in enumerate(blocks) if b["kind"] == "heading" and re.search(r"(?i)education|certif|language|interest|reference|award", b["text"])), len(blocks))
            blocks.insert(heading, {"kind": "heading", "text": "Skills", "id": _next_id(blocks)})
        blocks.insert(heading + 1, {"kind": "skills", "label": "", "text": skill, "id": _next_id(blocks)})
        return
    if any(canonical(plain(x)) == canonical(skill) for b in rows for x in _items(b["text"])):
        return
    if len(rows) > 1 and not any(b.get("label") or "," in b["text"] for b in rows):  # One skill on each line.
        blocks.insert(blocks.index(rows[-1]) + 1, {"kind": "skills", "label": "", "text": skill, "id": _next_id(blocks)})
        return
    between = next((s for s in (" | ", " • ", " · ", "; ") if row["text"].count(s) > row["text"].count(",")), ", ")
    row["text"] = f"{row['text'].rstrip(' .,;')}{between}{skill}" if row["text"] else skill


def put_first(blocks, wanted):
    """Moves the skills a job asks for to the front of their rows."""
    for row in _rows(blocks):
        items = _items(row["text"])
        if len(items) > 1:
            row["text"] = ", ".join(sorted(items, key=lambda x: not score([plain(x)], wanted)[1]))


def entries(blocks):
    """Jobs and projects that have bullet points: [{"id", "text", "lines": [blocks]}]."""
    found, now = [], None
    for b in blocks:
        if b["kind"] in ("entry", "heading"):
            now = {"id": b["id"], "text": plain(b["text"]), "lines": []} if b["kind"] == "entry" else None
            if now:
                found.append(now)
        elif now and b["kind"] == "bullet":
            now["lines"].append(b)
    return [e for e in found if e["lines"]]


PROMPT = """
You edit one line of a resume. The person tells you where they used a skill. Work it into their resume.

Choose one:
- "change": the note is about the same work as an existing bullet. Return that bullet's number and the bullet with the skill worked in. Keep everything else the bullet says.
- "add": no bullet is about that work. Return the number of the job or project it belongs to, and one new bullet.

RULES:
1. Use only facts from the note and the chosen bullet. Never add results, numbers, reasons, scale, praise or other tools.
2. Reuse the person's own words. Plain and short, at most 30 words. Start with a past-tense verb such as Built, Used or Wrote.
3. Name the skill exactly as given.

Return JSON only: {"action": "change" or "add", "number": 12, "text": "..."}
"""
SCHEMA = {"type": "object", "properties": {"action": {"type": "string", "enum": ["change", "add"]}, "number": {"type": "integer"}, "text": {"type": "string"}},
          "required": ["action", "number", "text"]}
# Words that claim nothing by themselves.
_NEUTRAL = set("""used using built build building wrote written created developed implemented integrated worked set added made ran running deployed with which that from into onto across through
    including such also their these those this where when while between both for and the our other more than as well via over within during after before its them they have has had was were
    been being each all any project projects application app work team based""".split())


def _stem(word):
    word = re.sub(r"(?:'s|ing|ies|ied|ed|es|s|e|y)$", "", word) if len(word) > 4 else word
    return word[:6]


def unsupported(text, sources):
    """Words in `text` that come from none of the sources. An empty list means every claim is the person's own."""
    def words(t):
        t = re.sub(r"(?<=\d)[,\u202f\u00a0 ](?=\d{3}\b)", "", plain(t).replace("’", "'").lower())  # 1,000 is one number.
        return [re.sub(r"(?<=\d)\++$", "", w) for w in re.findall(r"[^\W_]+(?:[.+#'’][^\W_]+|[+#]+)*", t)]
    own = {w for s in sources for w in words(s)}
    stems = {_stem(w) for w in own}
    bad = []
    for w in words(text):
        if w in own or w in _NEUTRAL or not re.search(r"\d", w) and (len(w) < 3 or _stem(w) in stems):
            continue
        bad.append(w)
    known = {canonical(s) for src in sources for s in find_skills(src)} | {canonical(s) for s in sources}
    return bad + [s for s in find_skills(text) if canonical(s) not in known]


def _keeps(old, new):
    """True if the changed line still says what the old one did."""
    return not unsupported(old, [new])


def _about(note, job):
    """How strongly a note points at a job or project: words it shares with the title count most."""
    def words(t):
        return {_stem(w) for w in re.findall(r"[^\W_]{3,}", plain(t).lower()) if w not in _NEUTRAL}
    said = words(note)
    return 4 * len(said & words(job["text"])) + len(said & words(" ".join(b["text"] for b in job["lines"])))


def suggest_line(blocks, skill, note, taken=()):
    """{"action", "id", "old", "text", "by"}: a line that mentions the skill. Falls back to the person's own words."""
    jobs = entries(blocks)
    if not jobs:
        return None
    lines = {b["id"]: b for job in jobs for b in job["lines"]}
    owner = {b["id"]: job["id"] for job in jobs for b in job["lines"]}
    listing = "\n".join(f"[{job['id']}] {job['text']}\n" + "\n".join(f"  [{b['id']}] - {plain(b['text'])}" for b in job["lines"]) for job in jobs)
    titles = {job["id"]: job["text"] for job in jobs}
    likely = max(jobs, key=lambda job: _about(note, job))
    avoid, tries = "", 3 if all(llm.status()) else 0
    for attempt in range(tries):
        if attempt == tries - 1:
            avoid += f'\n\nUse "add" with number {likely["id"]}, and write one short new bullet from the note alone.'
        answer = llm.ask(PROMPT, f"RESUME:\n{listing}\n\nSKILL: {skill}\nNOTE: {note}{avoid}", SCHEMA)
        if not answer:
            break
        number, text = answer.get("number"), " ".join(str(answer.get("text") or "").split()).lstrip("-• ")
        change = answer.get("action") == "change" and number in lines and number not in taken
        target = number if change else owner.get(number, number)
        if not change:
            near = next((job for job in jobs if job["id"] == target), None)
            target = near["id"] if near and _about(note, near) >= _about(note, likely) else likely["id"]
        old = plain(lines[number]["text"]) if change else ""
        bad = unsupported(text, [note, skill, old] if change else [note, skill, titles[target]])
        if canonical(skill) not in {canonical(s) for s in find_skills(text)} and skill.lower() not in text.lower():
            avoid = f'\n\nYour last answer left out "{skill}".'
        elif bad:
            avoid = f"\n\nYour last answer used words the person never said: {', '.join(bad)}. Leave them out."
        elif change and not _keeps(old, text):
            avoid = "\n\nYour last answer dropped part of the bullet. Keep all of it."
        elif len(text) < 320:
            return {"action": "change" if change else "add", "id": target, "old": old, "text": text, "by": "ollama"}
    text = note[:1].upper() + note[1:] if skill.lower() in note.lower() else f"{skill}: {note}"
    return {"action": "add", "id": likely["id"], "old": "", "text": text if text.endswith((".", "!")) else f"{text}.", "by": "you"}


def change_line(blocks, action, block_id, text):
    """Replaces a bullet, or adds one under a job. Returns False if that place is gone."""
    at = next((i for i, b in enumerate(blocks) if b["id"] == block_id), None)
    if at is None or action == "change" and blocks[at]["kind"] != "bullet":
        return False
    if action == "change":
        links = re.findall(r"\[[^\]]+\]\([^)\s]+\)", blocks[at]["text"])
        for link in links:  # The suggestion is plain text, so give links back to the words that had them.
            words = re.match(r"\[([^\]]+)\]", link)[1]
            text = text.replace(words, link, 1) if words in text else f"{text} {link}"
        blocks[at]["text"] = text
        return True
    while at + 1 < len(blocks) and blocks[at + 1]["kind"] in ("bullet", "text"):
        at += 1
    blocks.insert(at + 1, {"kind": "bullet", "text": text, "id": _next_id(blocks)})
    return True


def clean_blocks(value):
    """Blocks sent by the editor, checked. Raises ValueError if they aren't usable."""
    if not isinstance(value, list) or not 0 < len(value) <= 600:
        raise ValueError("A resume needs at least one line.")
    blocks, used = [], set()
    for b in value:
        if not isinstance(b, dict) or b.get("kind") not in KINDS or not isinstance(b.get("text"), str):
            raise ValueError("One of the lines can't be read.")
        now = {"kind": b["kind"], "text": " ".join(b["text"].split())[:3000]}
        for key in ("right", "label"):
            if isinstance(b.get(key), str) and (b[key].strip() or key == "label"):
                now[key] = " ".join(b[key].split())[:200]
        if now["text"] or now.get("right"):
            now["id"] = b["id"] if type(b.get("id")) is int and b["id"] > 0 and b["id"] not in used else None
            used.add(now["id"])
            blocks.append(now)
    if not blocks:
        raise ValueError("A resume needs at least one line.")
    for b in blocks:
        if b["id"] is None:
            b["id"] = max((x["id"] or 0 for x in blocks), default=0) + 1
    return blocks


def apply(main, current, skills, lines, wanted):
    """(main resume, copy for the job). Skills go into both, changed lines only into the copy, where the job's skills also come first."""
    main, current = copy.deepcopy(main), copy.deepcopy(current or main)
    for resume in (main, current):
        for skill, row in skills:
            add_skill(resume["blocks"], skill, row)
    for action, block_id, text in lines:
        if not change_line(current["blocks"], action, block_id, text):
            raise ValueError("That line is no longer in the resume.")
    put_first(current["blocks"], wanted)
    return main, current
