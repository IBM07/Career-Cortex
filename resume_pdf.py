"""Prints a resume as a one-column PDF with real text, which people and hiring software can both read."""
import io
import re
from xml.sax.saxutils import escape, quoteattr

import pypdfium2 as pdfium
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table

import config
from resume_layout import MARKUP, PDFIUM, plain

pdfmetrics.registerFont(TTFont("Lora", config.ROOT / "fonts" / "Lora-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Lora-Bold", config.ROOT / "fonts" / "Lora-Bold.ttf"))
pdfmetrics.registerFontFamily("Lora", normal="Lora", bold="Lora-Bold", italic="Lora", boldItalic="Lora-Bold")
GLYPHS = pdfmetrics.getFont("Lora").face.charToGlyph
# Signs the font lacks, and the closest one it has.
SWAPS = {"●": "•", "▪": "•", "■": "•", "◦": "•", "‣": "•", "→": "->", "←": "<-", "✓": "•", "✔": "•", "‑": "-", "‐": "-", "\u2009": " ", "\u202f": " ", "−": "–", "★": "*"}
LINE = "#1f1f1f"
SMALLEST = 9


def _swap(text):
    return "".join(c if ord(c) in GLYPHS else SWAPS.get(c, c) for c in text)


def missing_letters(blocks):
    """Characters that can't be printed, such as Arabic letters."""
    text = "".join(_swap(b["text"] + b.get("right", "") + b.get("label", "")) for b in blocks)
    return sorted({c for c in text if not c.isspace() and ord(c) not in GLYPHS})


def _markup(text):
    """Bold and links in the form that ReportLab reads."""
    out, at = "", 0
    for m in MARKUP.finditer(text):
        out += escape(_swap(text[at: m.start()]))
        if m["bold"]:
            out += f"<b>{_markup(m['bold'])}</b>"
        else:
            # An address already looks like a link. Other words need a line under them.
            bare = re.search(r"@|\w\.\w|^\+?[\d\s()-]+$", m["text"])
            inner = escape(_swap(m["text"]))
            out += f"<a href={quoteattr(_address(m['url']))}>{inner if bare else f'<u>{inner}</u>'}</a>"
        at = m.end()
    return out + escape(_swap(text[at:]))


def _address(url):
    """A web address that works outside this PDF."""
    if re.match(r"(?i)(?:https?|mailto|tel):", url):
        return url
    return f"mailto:{url}" if "@" in url else "https://" + re.sub(r"^(?:\w+:)?/*", "", url)


def page_image(pdf, number):
    """One page as a PNG, or None if there's no such page."""
    with PDFIUM, pdfium.PdfDocument(pdf) as doc:
        if not 1 <= number <= len(doc):
            return None
        out = io.BytesIO()
        doc[number - 1].render(scale=2).to_pil().save(out, "PNG")
    return out.getvalue()


class _Heading(Flowable):
    """A centred title with a line on each side."""

    def __init__(self, text, size):
        super().__init__()
        self.text, self.size = _swap(text), size
        self.keepWithNext = True

    def wrap(self, width, _height):
        self.width = width
        return width, self.size * 1.3

    def draw(self):
        c, y = self.canv, self.size * 0.3
        half = pdfmetrics.stringWidth(self.text, "Lora-Bold", self.size) / 2
        c.setFont("Lora-Bold", self.size)
        c.drawCentredString(self.width / 2, y, self.text)
        c.setStrokeColor(LINE)
        c.setLineWidth(0.7)
        for a, b in ((0, self.width / 2 - half - 7), (self.width / 2 + half + 7, self.width)):
            if b > a:
                c.line(a, y + self.size * 0.32, b, y + self.size * 0.32)


def _story(blocks, width, size, room):
    """`room` scales the space between lines and blocks."""
    lead = size * (1 + 0.25 * room)
    body = ParagraphStyle("body", fontName="Lora", fontSize=size, leading=lead, textColor=LINE, splitLongWords=1)
    centre = ParagraphStyle("centre", parent=body, alignment=TA_CENTER)
    right = ParagraphStyle("right", parent=body, alignment=TA_RIGHT)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=size * 1.25, bulletIndent=0, allowWidows=0, allowOrphans=0)
    flat = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    labels = [b["label"] for b in blocks if b["kind"] == "skills" and b.get("label")]
    label_width = min(width * 0.3, max((pdfmetrics.stringWidth(_swap(x), "Lora-Bold", size) for x in labels), default=0) + size * 2)

    def pair(left, end, style, keep):
        end_width = pdfmetrics.stringWidth(_swap(end), "Lora", size) + 2
        table = Table([[Paragraph(left, style), Paragraph(escape(_swap(end)), right)]], colWidths=[width - end_width - 8, end_width + 8], style=flat)
        table.keepWithNext = keep
        return table

    story = []
    for i, b in enumerate(blocks):
        kind, text, before = b["kind"], b["text"], blocks[i - 1]["kind"] if i else None
        follows = i + 1 < len(blocks) and blocks[i + 1]["kind"] in ("bullet", "text")
        if kind == "name":
            story += [Paragraph(_markup(f"**{text}**"), ParagraphStyle("name", parent=centre, fontSize=size * 1.9, leading=size * 2.4))]
        elif kind in ("headline", "contact"):
            # Separate details sit apart, as in most resumes.
            parts = [_markup(p) for p in text.split(" | ")]
            style = ParagraphStyle("headline", parent=centre, fontSize=size * 1.1, leading=size * 1.4) if kind == "headline" else centre
            story.append(Paragraph("&nbsp;&nbsp;&nbsp;&nbsp; ".join(parts), style))
        elif kind == "heading":
            story += [Spacer(1, size * 0.85 * room), _Heading(text, size * 1.15), Spacer(1, size * 0.3 * room)]
            story[-1].keepWithNext = True
        elif kind == "bullet":
            story.append(Paragraph(_markup(text), bullet, bulletText="•"))
        elif kind == "skills" and b.get("label"):
            story.append(Table([[Paragraph(f"<b>{escape(_swap(b['label']))}</b>", body), Paragraph(_markup(text), body)]], colWidths=[label_width, width - label_width], style=flat))
        else:
            if kind == "entry" and before != "heading":
                story.append(Spacer(1, size * 0.3 * room))
            if b.get("right"):
                story.append(pair(_markup(text), b["right"], body, follows and kind == "entry"))
            else:
                story.append(Paragraph(_markup(text), ParagraphStyle("entry", parent=body, keepWithNext=1) if kind == "entry" and follows else body))
    return story


def make_pdf(resume):
    """(PDF bytes, pages). Aims for the page count of the original by tightening the spacing, then the letters, but never below 9 points."""
    blocks, (width, height) = resume["blocks"], resume["paper"]
    size = min(11, max(SMALLEST, resume["size"]))
    name = next((plain(b["text"]) for b in blocks if b["kind"] == "name"), "Resume")
    tries = [(size, 1), (size, 0.8), (size, 0.6), *((s / 10, 0.6) for s in range(int(size * 10) - 2, SMALLEST * 10 - 1, -2)), (size, 1)]
    for points, room in tries:
        out, edge = io.BytesIO(), 36 if room < 1 else 40
        doc = SimpleDocTemplate(out, pagesize=(width, height), leftMargin=edge, rightMargin=edge, topMargin=edge - 6, bottomMargin=edge - 6, title=name, author=name)
        # The page frame adds 6 points of padding on every side.
        doc.build(_story(blocks, width - 2 * edge - 12, points, room))
        if doc.page <= resume["pages"]:
            break
    return out.getvalue(), doc.page
