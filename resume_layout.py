"""Reads a PDF resume into blocks that can be edited and printed again: name, contact, heading, entry, bullet, skills and text.

Text in a block may hold **bold** and [links](https://example.com). No word is ever rewritten here, only put in its place.
"""
import ctypes
import re
import threading
from collections import Counter
from statistics import median

import pypdfium2 as pdfium
import pypdfium2.raw as raw

PDFIUM = threading.Lock()  # The library reads one file at a time.
BULLET = re.compile(r"^\s*[•●▪■◦‣∙·○➢➤✓✔*–—\-\uf0b7\uf0a7]\s+|^\s*[•●▪■◦‣∙➢➤✓✔\uf0b7\uf0a7]")
SECTIONS = re.compile(r"""(?ix)^(?:my\s|key\s|core\s|professional\s|technical\s|work\s|relevant\s|career\s|personal\s|selected\s|academic\s|additional\s|other\s|it\s|side\s|open[- ]source\s)*
    (?:summary|profile|objective|about(?:\sme)?|experience|employment(?:\shistory)?|history|background|internships?|skills?|stack|technologies|tools|competenc(?:ies|e)|proficienc(?:ies|y)|expertise
    |projects?|contributions|education|qualifications|certifications?|certificates|licen[sc]es|courses|coursework|training|awards?|achievements?|honou?rs|publications?|languages?
    |interests|hobbies|volunteer(?:ing)?(?:\sexperience)?|activities|references|contact|links|details|information|strengths)
    (?:\s(?:&|and)\s[\w\s]+|\s/\s[\w\s]+)?:?$""")
SKILLS = re.compile(r"(?i)skill|stack|technolog|tools|competenc|proficienc|expertise")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATES = re.compile(rf"(?i)\b(?:{_MONTH}\s*,?\s*'?\d{{2,4}}|\d{{1,2}}[/.]\d{{4}}|(?:19|20)\d\d)\b(?:\s*(?:[-–—]|to)\s*(?:{_MONTH}\s*,?\s*'?\d{{2,4}}|\d{{1,2}}[/.]\d{{4}}|(?:19|20)\d\d|present|now|current|today|ongoing))?")
CONTACT = re.compile(r"(?i)@|\+?\d[\d\s().-]{7,}\d|linkedin|github|https?:|www\.|\b[\w-]+\.(?:com|dev|io|app|me|net|org)\b")
PAGE_NUMBER = re.compile(r"(?i)^(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?$")
MARKUP = re.compile(r"\*\*(?P<bold>.+?)\*\*|\[(?P<text>[^\]]+)\]\((?P<url>(?:https?|mailto|tel):[^)\s]+)\)")


def plain(text):
    """The text without its bold and link marks."""
    while (new := MARKUP.sub(lambda m: m["bold"] or m["text"], text)) != text:
        text = new
    return text


class Seg:
    """Characters that sit together on one line, with no wide gap between them."""

    def __init__(self, chars):
        self.chars = chars
        self.x0, self.x1 = chars[0][1], chars[-1][2]
        self.y = chars[0][3]
        self.size = Counter(round(c[4], 1) for c in chars).most_common(1)[0][0]
        self.text = "".join(c[0] for c in chars)
        self.bold = all(c[5] for c in chars if c[0].strip())

    def marked(self):
        out, run, state = [], "", (False, None)
        for c in [*self.chars, ("", 0, 0, 0, 0, None, None)]:
            now = state if c[0] == " " else (c[5], c[6])
            if now != state:
                out.append((run, *state))
                run, state = "", now
            run += c[0]
        text = ""
        for run, bold, url in out:
            core = run.strip()
            if not core:
                text += run
                continue
            piece = f"[{core}]({url.replace(')', '%29').replace(' ', '%20')})" if url and "]" not in core else core
            piece = f"**{piece}**" if bold else piece
            text += run[: len(run) - len(run.lstrip())] + piece + run[len(run.rstrip()):]
        return text.strip()


class Line:
    def __init__(self, segs, page):
        self.segs, self.page, self.left, self.right = segs, page, 0, 0
        self.x0, self.x1, self.y = segs[0].x0, segs[-1].x1, segs[0].y
        self.size = max(segs, key=lambda s: len(s.text)).size
        self.text = "  ".join(s.text.strip() for s in segs)

    def first_word(self):
        """How wide the first word is."""
        chars = self.segs[0].chars
        end = next((i for i, c in enumerate(chars) if c[0] == " " and i), len(chars))
        return chars[end - 1][2] - chars[0][1]


def _links(page):
    """[(rectangle, address)] for every web, mail or phone link."""
    found, at, link = [], ctypes.c_int(0), raw.FPDF_LINK()
    while raw.FPDFLink_Enumerate(page, at, link):
        action, rect = raw.FPDFLink_GetAction(link), raw.FS_RECTF()
        size = raw.FPDFAction_GetURIPath(page.pdf, action, None, 0) if action else 0
        if size > 1 and raw.FPDFLink_GetAnnotRect(link, rect):
            buffer = ctypes.create_string_buffer(size)
            raw.FPDFAction_GetURIPath(page.pdf, action, buffer, size)
            url = buffer.value.decode("utf-8", "replace").strip()
            if re.match(r"(?i)https?:|mailto:|tel:", url):
                found.append(((rect.left - 1, rect.bottom - 1, rect.right + 1, rect.top + 1), url))
    return found


def _chars(page):
    """(character, left, right, baseline, size, bold, link) in reading order of the file."""
    text, links, out = page.get_textpage(), _links(page), []
    name, flags, x, y, m = ctypes.create_string_buffer(128), ctypes.c_int(), ctypes.c_double(), ctypes.c_double(), raw.FS_MATRIX()
    for i in range(text.count_chars()):
        char = chr(raw.FPDFText_GetUnicode(text, i))
        char = {"\x02": "-", "\xa0": " ", "\t": " ", "\xad": "-", "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi"}.get(char, char)
        if char in "\r\n\0\ufffe\uffff\u200b":
            continue
        left, bottom, right, top = text.get_charbox(i, loose=True)
        raw.FPDFText_GetCharOrigin(text, i, x, y)
        size = raw.FPDFText_GetFontSize(text, i)
        if raw.FPDFText_GetMatrix(text, i, m):
            size *= (m.c ** 2 + m.d ** 2) ** 0.5
        raw.FPDFText_GetFontInfo(text, i, name, 128, flags)
        bold = raw.FPDFText_GetFontWeight(text, i) >= 600 or bool(re.search(rb"(?i)bold|black|heavy", name.value))
        cx, cy = (left + right) / 2, y.value + size * 0.25
        url = next((u for (a, b, c, d), u in links if a <= cx <= c and b <= cy <= d), None)
        out.append((char, left, right, y.value, size, bold, url))
    return out + _dots(page, out)


def _dots(page, chars):
    """Browsers draw bullets as small round shapes instead of letters."""
    dots, starts = [], [c for c in chars if c[0] != " "]
    for shape in page.get_objects(filter=(raw.FPDF_PAGEOBJ_PATH,)):
        left, bottom, right, top = shape.get_bounds()
        if not 1.5 < right - left < 7 or not 0.8 < (right - left) / max(top - bottom, 0.1) < 1.25:
            continue
        near = [c for c in starts if 0 < c[1] - right < 25 and c[3] < (top + bottom) / 2 < c[3] + c[4]]
        if near:
            c = min(near, key=lambda c: c[1])
            dots.append(("•", left, right, c[3], c[4], False, None))
    return dots


def _lines(chars, page):
    """Characters grouped by baseline, then split where there is a gap wider than a letter."""
    rows = []
    for c in sorted((c for c in chars if c[0] != " "), key=lambda c: -c[3]):
        if rows and abs(rows[-1][0][3] - c[3]) < 0.35 * max(c[4], rows[-1][0][4]):
            rows[-1].append(c)
        else:
            rows.append([c])
    spaces = [c for c in chars if c[0] == " "]
    lines = []
    for row in rows:
        row.sort(key=lambda c: c[1])
        segs, now = [], [row[0]]
        gaps = [c[1] - prev[2] for prev, c in zip(row, row[1:])]
        # Headings are sometimes set with space between all their letters.
        spread = median(gaps) if len(gaps) > 3 and median(gaps) > 0.05 * row[0][4] else 0
        for prev, c in zip(row, row[1:]):
            gap, size = c[1] - prev[2] - spread, max(c[4], prev[4])
            if gap > 1.0 * size:
                segs.append(Seg(now))
                now = [c]
                continue
            spaced = gap > 0.3 * size or gap > 0.08 * size and any(abs(s[3] - c[3]) < 0.35 * size and prev[2] - 0.1 * size < (s[1] + s[2]) / 2 < c[1] + 0.1 * size for s in spaces)
            now += [(" ", prev[2], c[1], c[3], size, c[5], c[6]), c] if spaced else [c]
        lines.append(Line([*segs, Seg(now)], page))
    return lines


def _is_heading(text, size, bold, body):
    text = text.strip()
    if not text or len(text) > 45 or BULLET.match(text) or not re.search(r"[^\W\d]", text):
        return False
    if SECTIONS.match(text):
        return bold or size > body * 1.05 or text.isupper()
    return size > body * 1.12 and len(text.split()) <= 5 and not DATES.search(text) and (bold or text.isupper() or size > body * 1.25)


def _columns(lines, body, width):
    """Splits a page into ("full", lines) and ("columns", gutter, left, right) parts, top to bottom."""
    best = None
    for gutter in sorted({round(s.x0) for line in lines for s in line.segs if width * 0.2 < s.x0 < width * 0.8}):
        run = []
        for line in [*lines, None]:
            if line and not any(s.x0 < gutter - 3 and s.x1 > gutter - 2 for s in line.segs):
                run.append(line)
                continue
            if len(run) >= 4 and _are_columns(run, gutter, body, width) and (not best or len(run) > len(best[1])):
                best = gutter, run
            run = []
    if not best:
        return [("full", lines)] if lines else []
    gutter, run = best
    start = lines.index(run[0])
    left = [Line([s for s in x.segs if s.x0 < gutter - 2], x.page) for x in run if x.segs[0].x0 < gutter - 2]
    right = [Line([s for s in x.segs if s.x0 >= gutter - 2], x.page) for x in run if x.segs[-1].x0 >= gutter - 2]
    return [*_columns(lines[:start], body, width), ("columns", gutter, left, right), *_columns(lines[start + len(run):], body, width)]


def _are_columns(run, gutter, body, width):
    left = [[s for s in x.segs if s.x0 < gutter - 2] for x in run]
    right = [[s for s in x.segs if s.x0 >= gutter - 2] for x in run]
    lefts, rights = [s for s in left if s], [s for s in right if s]
    if len(lefts) < 2 or len(rights) < 2 or sum(abs(s[0].x0 - gutter) < 4 for s in rights) < len(rights) * 0.4:
        return False
    def head(mine, other, x):
        """A heading that starts its column. A bold label beside a value only counts if it is also larger."""
        return any(a and len(a) == 1 and abs(a[0].x0 - x) < 4 and (not b or a[0].size > body * 1.05) and _is_heading(a[0].text, a[0].size, a[0].bold, body) for a, b in zip(mine, other))
    heads = [head(left, right, min(s[0].x0 for s in lefts)), head(right, left, gutter)]
    if all(heads):
        return True
    # A list set in two columns. A column of labels beside their values is narrower, and dates line up with what they belong to.
    wide = median(s[-1].x1 - s[0].x0 for s in lefts) > width * 0.2
    dated = sum(bool(DATES.search(s[0].text)) for s in rights) > len(rights) / 2
    listed = sum(bool(re.match(r"[^:]{2,25}:\s", s[0].text) or BULLET.match(s[0].text)) for s in rights)
    return not any(heads) and wide and not dated and listed > len(rights) * 0.6


def _in_order(pages, body):
    """One list of lines in reading order. A sidebar that runs over several pages is read to its end first."""
    parts = []
    for lines, width in pages:
        for i, part in enumerate(_columns(lines, body, width)):
            if part[0] == "columns" and i == 0 and parts and parts[-1][0] == "columns" and abs(parts[-1][1] - part[1]) < 15:
                parts[-1] = ("columns", part[1], parts[-1][2] + part[2], parts[-1][3] + part[3])
            elif i == 0 and parts and parts[-1][0] == "columns" and all(line.x1 < parts[-1][1] for line in part[1]):
                parts[-1][2].extend(part[1])  # The right column has ended, the left one goes on.
            else:
                parts.append(part)
    ordered = []
    for part in parts:
        for side in part[1:] if part[0] == "full" else part[2:]:
            start = min((line.x0 for line in side), default=0)
            edge = max((line.x1 for line in side), default=0)
            for line in side:
                line.left, line.right = start, edge
            ordered.append(side)
    return ordered


def _blocks(sides, body):
    # Headings with unusual names look like the ones with usual names.
    alone = [line.segs[0] for side in sides for line in side if len(line.segs) == 1]
    look = {(s.size, s.bold) for s in alone if s.size > body * 1.05 and SECTIONS.match(s.text.strip())}
    blocks, section, top = [], None, True
    for side in sides:
        left = min((line.x0 for line in side), default=0)
        prev = None
        for line in side:
            block = blocks[-1] if blocks else None
            first, text = line.segs[0], line.text
            styled = (first.size, first.bold) in look and len(text) < 60 and not BULLET.match(text)
            if len(line.segs) == 1 and (styled or _is_heading(text, line.size, first.bold, body) and not (top and not SECTIONS.match(text.strip()))):
                blocks.append({"kind": "heading", "text": text.strip().rstrip(":")})
                section, top, prev = text, False, None
                continue
            marker = BULLET.match(text)
            joined = prev and not marker and _continues(block, prev, line)
            if joined:
                more = line.segs[0].marked() if len(line.segs) == 1 else "  ".join(s.marked() for s in line.segs)
                glue = "" if re.search(r"\w-$", plain(block["text"])) else " "
                block["text"] = f"{block['text']}{glue}{more}".replace("** **", " ")
            elif top:
                blocks.append({"kind": "contact" if CONTACT.search(text) or len(line.segs) > 1 else "text", "text": " | ".join(s.marked() for s in line.segs), "size": line.size})
            elif section and SKILLS.search(section):
                rows = [line]
                if len(line.segs) > 1 and all(re.match(r"[^:,]{2,40}:\s", s.text) for s in line.segs):  # Two rows side by side.
                    rows = [Line([s], line.page) for s in line.segs]
                blocks += map(_skills, rows)
            elif marker or _hidden_bullet(line, left, blocks):
                whole = "  ".join(s.marked() for s in line.segs)
                blocks.append({"kind": "bullet", "text": BULLET.sub("", re.sub(r"^\*\*(\W)\*\*", r"\1", whole), count=1).strip() if marker else whole})
            else:
                blocks.append(_entry(line))
            block = blocks[-1]
            if not joined:
                block["_x"] = line.segs[-1].x0 if block["kind"] == "skills" and len(line.segs) > 1 else line.x0
                block["_marked"] = bool(marker)
            prev = line
    return blocks


def _hidden_bullet(line, left, blocks):
    """Some programs draw bullets as shapes, so only the indent is left."""
    return len(line.segs) == 1 and line.x0 > left + 8 and not line.segs[0].bold and blocks[-1]["kind"] in ("entry", "bullet", "text")


def _continues(block, prev, line):
    """True if this line is the rest of the block above it."""
    if block["kind"] in ("heading", "contact") or abs(line.size - prev.size) > 0.6:
        return False
    if line.page == prev.page and not 0 < prev.y - line.y < 1.9 * line.size:
        return False
    if block["kind"] == "skills" and (len(line.segs) > 1 or line.segs[0].chars[0][5]):
        return False
    if block["kind"] == "skills" and abs(line.x0 - block["_x"]) < 3 and not re.match(r"[^:,]{2,30}:\s", line.text):
        return prev.text.rstrip().endswith(",") or _was_full(prev, line)
    if len(line.segs) > 1 and line.segs[-1].x1 > line.right - 6:
        return False
    if block["_marked"] and block["kind"] == "bullet" and line.x0 > block["_x"] + 3:
        return True
    if CONTACT.search(line.text) and len(line.text) < 45 and not block["_marked"]:
        return False  # An address or a number on a line of its own.
    if block.get("right") or block["kind"] == "entry" and not line.segs[0].bold:
        return False
    return abs(line.x0 - prev.x0) < 3 and _was_full(prev, line)


def _was_full(prev, line):
    """True if the next word wouldn't have fitted on the line above."""
    return prev.x1 + line.first_word() + 0.25 * line.size > prev.right - 0.05 * (prev.right - prev.left)


def _skills(line):
    """A row such as "Backend: Python, Flask". Without a label, just the skills."""
    texts = [s.marked() for s in line.segs]
    whole = BULLET.sub("", "  ".join(texts), count=1).strip()
    if m := re.match(r"(?:\*\*)?([^:,*]{2,40}?)\s*:\s*(?:\*\*)?\s*:?\s*(.+)$", whole):
        return {"kind": "skills", "label": m[1].strip(), "text": m[2].strip()}
    if m := re.match(r"\*\*([^*,]{2,40})\*\*\s*[–—-]?\s*(.+)$", whole):
        return {"kind": "skills", "label": m[1].strip(), "text": m[2].strip()}
    return {"kind": "skills", "label": "", "text": ", ".join(BULLET.sub("", t).strip() for t in texts)}


def _entry(line):
    """A line such as a job or a degree, with its dates kept apart so they can sit on the right."""
    segs, right = line.segs, ""
    if len(segs) > 1 and not DATES.match(segs[0].text.strip()) and (segs[-1].x1 > line.right - 6 or DATES.search(segs[-1].text)):
        right, segs = plain(segs[-1].marked()), segs[:-1]
    elif len(segs) > 1 and DATES.match(segs[0].text.strip()) and len(segs[0].text) < 30:  # Dates in a column on the left.
        right, segs = plain(segs[0].marked()), segs[1:]
    text = " | ".join(s.marked() for s in segs)
    return {"kind": "entry" if segs[0].chars[0][5] or DATES.search(right) else "text", "text": text, **({"right": right} if right else {})}


def _top(blocks):
    """Finds the name in what comes before the first heading. It is nearly always the largest text."""
    head = []
    for b in blocks:
        if b["kind"] == "heading":
            break
        head.append(b)
    if head:
        name = max(head, key=lambda b: b["size"])
        if len(plain(name["text"]).split()) <= 6 and not re.search(r"@|\d{4}", name["text"]):
            name.update(kind="name", text=plain(name["text"]))
        for b in head:
            if b["kind"] == "text" and len(plain(b["text"])) < 70:
                b["kind"] = "headline"


def read_resume(file):
    """{"blocks": [...], "pages": 1, "paper": [width, height], "size": body text size, "left_out": [...]}. Raises ValueError if it isn't a readable PDF."""
    try:
        with PDFIUM, pdfium.PdfDocument(file) as pdf:
            pages = [(_chars(page), page.get_width(), page.get_height()) for page in pdf]
    except pdfium.PdfiumError as err:
        raise ValueError(f"Not a readable PDF: {err}") from err
    sizes = Counter(round(c[4], 1) for chars, _, _ in pages for c in chars if c[0].strip())
    body = sizes.most_common(1)[0][0] if sizes else 10
    left_out, ready = [], []
    for number, (chars, width, height) in enumerate(pages):
        # Private-use characters are icons, such as a small phone.
        lines = _lines([c for c in chars if not any("\ue000" <= x <= "\uf8ff" and x not in "\uf0b7\uf0a7" for x in c[0])], number)
        numbers = [line for line in lines if PAGE_NUMBER.match(line.text.strip()) and (line.y < height * 0.08 or line.y > height * 0.95)]
        left_out += [line.text for line in numbers]
        ready.append(([line for line in lines if line not in numbers], width))
    blocks = _blocks(_in_order(ready, body), body)
    _top(blocks)
    for i, block in enumerate(blocks, 1):
        block["id"] = i
        for key in ("_x", "_marked", "size"):
            block.pop(key, None)
    return {"blocks": blocks, "pages": len(pages), "paper": [round(pages[0][1]), round(pages[0][2])] if pages else [595, 842], "size": body, "left_out": left_out}


def as_text(blocks):
    """The resume as plain lines, for finding skills and dates."""
    lines = []
    for b in blocks:
        label = f"{b['label']}: " if b.get("label") else ""
        lines.append(f"{label}{plain(b['text'])}{'  ' + b['right'] if b.get('right') else ''}")
    return "\n".join(lines)
