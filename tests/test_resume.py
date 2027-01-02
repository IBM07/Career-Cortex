"""The stored resume: reading, updating, printing and deleting it. Ollama is replaced, so nothing here needs it."""
import io
import json

import pytest

import api
import config
import db
import llm
import resume_pdf
import resume_update as update
from resume_layout import as_text, plain, read_resume
from skills import find_skills

LINES = [("name", "Zoë Example"), ("contact", "zoe@example.com | [example.com/zoe](https://example.com/zoe)"), ("heading", "Skills"),
         ("skills", "Python, SQL", {"label": "Backend"}), ("skills", "RAG, prompt engineering", {"label": "AI"}), ("skills", "English, Arabic", {"label": "Languages"}),
         ("heading", "Experience"), ("entry", "**Engineer**, Harbour Ltd", {"right": "Jan 2022 – Present"}),
         ("bullet", "Moved [the ledger](https://example.com/ledger) to PostgreSQL and cut costs by 20%"), ("entry", "Intern, Tide Co", {"right": "2021"}), ("bullet", "Wrote reports")]
BLOCKS = [{"id": i, "kind": kind, "text": text, **(more[0] if more else {})} for i, (kind, text, *more) in enumerate(LINES, 1)]
RESUME = {"blocks": BLOCKS, "pages": 1, "paper": [595, 842], "size": 10, "left_out": []}


@pytest.fixture
def client():
    with db.connect() as conn:
        db.save_job(conn, dict(url="https://x.test/1", title="Engineer", company="Acme", required_skills=["SQL", "Go", "Kubernetes"], source="Test", read_by="keywords"))
        db.save_resume(conn, {**RESUME, "file_name": "cv.pdf"}, changed=False)
    return api.app.test_client()


@pytest.fixture
def answers(monkeypatch):
    """Ollama's answers, in order."""
    queue = []
    monkeypatch.setattr(llm, "status", lambda: (True, True))
    monkeypatch.setattr(llm, "ask", lambda *_: queue.pop(0) if queue else None)
    return queue


def texts(client, url="/resume"):
    return {b["id"]: b["text"] for b in client.get(url).get_json()["resume"]["blocks"]}


def test_printed_resume_reads_back_the_same():
    pdf, pages = resume_pdf.make_pdf(RESUME)
    again = read_resume(pdf)["blocks"]
    assert pages == 1 and [(b["kind"], plain(b["text"])) for b in again] == [(b["kind"], plain(b["text"])) for b in BLOCKS]
    assert "(https://example.com/ledger)" in as_text([{**b} for b in again]) or any("(https://example.com/ledger)" in b["text"] for b in again)


def test_links_without_a_scheme_still_print():
    blocks = [{"id": 1, "kind": "text", "text": "[site](www.example.com) [mail](a@example.com) [odd](javascript:alert(1)"}]
    assert resume_pdf.make_pdf({**RESUME, "blocks": blocks})[1] == 1


@pytest.mark.parametrize("skill,row", [("Go", 4), ("LangChain", 5), ("Kubernetes", 4)])
def test_skill_goes_to_the_row_it_fits(skill, row):
    assert update.find_row(BLOCKS, skill) == row


def test_add_skill():
    blocks = [dict(b) for b in BLOCKS]
    update.add_skill(blocks, "Go", 4)
    update.add_skill(blocks, "golang", 5)  # Already there under another name.
    assert blocks[3]["text"] == "Python, SQL, Go" and blocks[4]["text"] == "RAG, prompt engineering"
    bare = [b for b in map(dict, BLOCKS) if b["kind"] not in ("skills",) and b["text"] != "Skills"]
    update.add_skill(bare, "Go")
    assert [b["text"] for b in bare[-2:]] == ["Skills", "Go"] and len({b["id"] for b in bare}) == len(bare)


@pytest.mark.parametrize("text,bad", [
    ("Moved the ledger to PostgreSQL using Go", False), ("Moved the ledger to PostgreSQL using Go and Kafka", True),
    ("Moved the ledger to PostgreSQL using Go for 50 clients", True), ("Moved the scalable ledger to PostgreSQL using Go", True)])
def test_unsupported_claims_are_found(text, bad):
    assert bool(update.unsupported(text, ["Moved the ledger to PostgreSQL", "Go", "rewrote the ledger in it"])) is bad


def test_suggestion_is_retried_then_falls_back_to_the_note(answers):
    answers += [{"action": "add", "number": 8, "text": "Built a scalable Go service for 99 clients"}, {"action": "add", "number": 8, "text": "Built the importer in Go"}]
    line = update.suggest_line(BLOCKS, "Go", "the importer at Harbour")
    assert (line["text"], line["id"], line["by"]) == ("Built the importer in Go", 8, "ollama")
    answers += [{"action": "add", "number": 8, "text": "Led 12 engineers in Go"}] * 3
    line = update.suggest_line(BLOCKS, "Go", "the importer at Tide", ())
    assert (line["text"], line["id"], line["by"]) == ("Go: the importer at Tide.", 10, "you")


def test_changed_line_may_not_drop_facts(answers):
    answers += [{"action": "change", "number": 9, "text": "Moved the ledger to PostgreSQL with Go"}]
    assert update.suggest_line(BLOCKS, "Go", "rewrote the ledger in it")["by"] == "you"


def test_suggest_changes_nothing(client, answers):
    answers += [{"action": "change", "number": 9, "text": "Moved the ledger to PostgreSQL with Go and cut costs by 20%"}]
    before = texts(client)
    got = client.post("/jobs/1/resume/suggest", json={"skills": [{"skill": "Go", "note": "rewrote the ledger in it"}, {"skill": "Kubernetes"}]}).get_json()
    assert got["items"][0]["line"]["action"] == "change" and got["items"][1] == {"skill": "Kubernetes", "row": 4, "line": None}
    assert texts(client) == before and client.get("/jobs/1/resume").get_json()["resume"] is None


def test_accepting_makes_a_copy_and_saves_the_job(client):
    got = client.post("/jobs/1/resume/changes", json={"skills": [{"skill": "Go", "row": 4}], "lines": [{"action": "change", "id": 9, "text": "Moved the ledger to PostgreSQL with Go and cut costs by 20%"}]})
    copy, main = texts(client, "/jobs/1/resume"), texts(client)
    assert got.status_code == 200 and copy[4] == "SQL, Go, Python" and main[4] == "Python, SQL, Go"
    assert copy[9] == "Moved [the ledger](https://example.com/ledger) to PostgreSQL with Go and cut costs by 20%" and main[9] == BLOCKS[8]["text"]
    assert client.get("/jobs/1").get_json()["status"] == "saved" and client.get("/resume").get_json()["resume"]["changed"]
    pdf = client.get("/jobs/1/resume.pdf?download")
    assert "Zoë_Example_Resume_Acme.pdf" in pdf.headers["Content-Disposition"] or "Resume_Acme.pdf" in pdf.headers["Content-Disposition"]
    assert "Go" in " ".join(find_skills(as_text(read_resume(pdf.data)["blocks"]))) or "Golang" in find_skills(as_text(read_resume(pdf.data)["blocks"]))
    assert client.get("/jobs/1/resume/page-1.png").data[:4] == b"\x89PNG" and client.get("/jobs/1/resume/page-9.png").status_code == 404


def test_a_line_that_is_gone_saves_nothing(client):
    got = client.post("/jobs/1/resume/changes", json={"skills": [{"skill": "Go", "row": 4}], "lines": [{"action": "change", "id": 99, "text": "x"}]})
    assert got.status_code == 409 and texts(client)[4] == "Python, SQL" and client.get("/jobs/1").get_json()["status"] is None


def test_edit(client):
    assert client.put("/resume", json={"blocks": [*BLOCKS, {"kind": "text", "text": " New  line "}, {"kind": "text", "text": ""}]}).status_code == 200
    assert texts(client)[12] == "New line" and len(texts(client)) == 12
    for bad in ({}, {"blocks": []}, {"blocks": [{"kind": "script", "text": "x"}]}, {"blocks": ["x"]}):
        assert client.put("/resume", json=bad).status_code == 400
    assert client.put("/resume", data=json.dumps({"blocks": BLOCKS}), content_type="text/plain").status_code == 400


def test_delete_leaves_nothing_behind(client):
    client.post("/jobs/1/resume/changes", json={"skills": [{"skill": "Go", "row": 4}], "lines": []})
    assert client.delete("/resume").status_code == 200
    assert client.get("/resume").get_json()["resume"] is None and client.get("/jobs/1/resume").get_json()["resume"] is None
    assert client.get("/resume.pdf").status_code == client.get("/resume/page-1.png").status_code == 404
    folder = config.DB_PATH.parent if hasattr(config.DB_PATH, "parent") else __import__("pathlib").Path(config.DB_PATH).parent
    assert not [f for f in folder.glob(f"{__import__('pathlib').Path(config.DB_PATH).name}*") if b"Harbour Ltd" in f.read_bytes()]


def test_upload_replaces_or_keeps(client, monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *_: None)
    client.post("/jobs/1/resume/changes", json={"skills": [{"skill": "Go", "row": 4}], "lines": []})
    blocks = [*BLOCKS, {"id": 12, "kind": "text", "text": "A second version of this resume."}]
    pdf = resume_pdf.make_pdf({**RESUME, "blocks": blocks})[0]
    assert client.post("/resume/parse", data={"keep": "1", "resume": (io.BytesIO(pdf), "b.pdf")}).status_code == 200
    assert client.get("/resume").get_json()["resume"]["file_name"] == "cv.pdf"
    assert client.post("/resume/parse", data={"resume": (io.BytesIO(pdf), "b.pdf")}).status_code == 200
    now = client.get("/resume").get_json()["resume"]
    assert (now["file_name"], now["changed"]) == ("b.pdf", False) and client.get("/jobs/1/resume").get_json()["resume"] is None


def test_other_host_names_are_refused(client):
    assert client.get("/resume", headers={"Host": "evil.test"}).status_code == 400


def test_copy_goes_with_its_job(client):
    client.post("/jobs/1/resume/changes", json={"skills": [{"skill": "Go", "row": 4}], "lines": []})
    with db.connect() as conn:
        conn.execute("DELETE FROM jobs")
        assert not conn.execute("SELECT COUNT(*) FROM resume_copies").fetchone()[0]
