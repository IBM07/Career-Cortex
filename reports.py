"""Keeps a report of each application form on this computer, to find out why one wasn't filled in well. Answers are never in it."""
import json
import re
import time
from logging import Formatter
from logging.handlers import RotatingFileHandler

import config

MOST = 100
FILES = re.compile(r"[^\s/\\\"'<>|]+(?: ?\(\d+\))?\.{1,4}(?:pdf|docx?|rtf|odt)", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
NUMBER = re.compile(r"\+?\d[\d\s().-]{6,}\d")
_log = None


def folder():
    return config.DB_PATH.parent / "forms"


def write_log(*loggers):
    """Also writes these logs to data/app.log. The oldest lines go when it reaches 2 MB."""
    global _log
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _log = RotatingFileHandler(config.DB_PATH.parent / "app.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    _log.setFormatter(Formatter("%(asctime)s %(levelname)s %(message)s"))
    for logger in loggers:
        logger.addHandler(_log)


def private_words(details, saved, resume):
    """Everything that could show who the person is or what they answered."""
    details, words = details or {}, set()
    for key, value in details.items():
        if key == "work_countries" or not isinstance(value, str) or key == "relocate":
            continue
        words |= {value, *(value.split() if key in ("first_name", "last_name", "preferred_name") else [])}
    words |= set(saved)
    for block in (resume or {}).get("blocks", [])[:3]:
        if block["kind"] == "name":
            words |= {block["text"], *block["text"].split()}
    words |= {re.sub(r"\D", "", details.get("phone") or "")}
    return sorted((w for w in words if len(w) > 2), key=len, reverse=True)


def clean(value, words, depth=0):
    """The same value with anything personal blanked out."""
    if isinstance(value, str):
        text = NUMBER.sub("[number]", EMAIL.sub("[email]", FILES.sub("[file]", value[:4000])))
        for word in words:
            text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "[yours]", text, flags=re.I)
        return text
    if depth > 8:
        return None
    if isinstance(value, list):
        return [clean(v, words, depth + 1) for v in value[:200]]
    if isinstance(value, dict):
        return {str(k)[:60]: clean(v, words, depth + 1) for k, v in list(value.items())[:60]}
    return value if isinstance(value, (int, float, bool)) else None


def save(name, report, words):
    """Writes one form's report. Sending it again under the same name replaces it."""
    place = folder()
    place.mkdir(parents=True, exist_ok=True)
    old = next(place.glob(f"*-{name}.json"), None)
    path = old or place / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}.json"
    path.write_text(json.dumps({"saved": time.strftime("%Y-%m-%d %H:%M:%S"), **clean(report, words)}, ensure_ascii=False, indent=1), encoding="utf-8")
    for extra in sorted(place.glob("*.json"))[:-MOST]:
        extra.unlink(missing_ok=True)


def delete_all():
    for path in folder().glob("*.json") if folder().exists() else []:
        path.unlink(missing_ok=True)
    if _log:
        _log.acquire()
        try:
            _log.stream.seek(0)
            _log.stream.truncate(0)
        finally:
            _log.release()
    (config.DB_PATH.parent / "app.log.1").unlink(missing_ok=True)
