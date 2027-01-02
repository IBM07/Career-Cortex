import io
import json
import threading

import pytest

import api
import config
import db
import extractor
import job_search
import llm

JOBS = [
    dict(url="https://x.test/1", title="Backend Engineer", company="Acme", location="Spain, Italy", is_remote=True, job_type="Full-time",
         required_skills=["Python", "Go", "SQL"], posted_at="2026-01-02T00:00:00Z", description="Text"),
    dict(url="https://x.test/2", title="100% Remote_Dev", company="Beta", location="Leeds, UK", required_skills=["Python"], job_type="Contract",
         posted_at="2026-01-03T00:00:00Z"),
    dict(url="https://x.test/3", title="Chef", company=None, required_skills=[]),
]


@pytest.fixture
def client():
    with db.connect() as conn:
        for job in JOBS:
            db.save_job(conn, {**job, "source": "Test", "read_by": "keywords"})
    return api.app.test_client()


def listed(client, query=""):
    return [j["id"] for j in client.get(f"/jobs?{query}").get_json()["jobs"]]


def make_pdf(text):
    """Smallest PDF with one line of text and a correct xref table."""
    stream = f"BT /F1 12 Tf 20 700 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref


def upload(client, data):
    return client.post("/resume/parse", data={"resume": (io.BytesIO(data), "cv.pdf")})


LONG = "I build services with Python and Docker. " * 5


def test_scores_and_order(client):
    jobs = client.get("/jobs?skills=python, SQL").get_json()["jobs"]
    assert [(j["id"], j["match_score_int"]) for j in jobs] == [(1, 66), (2, 100), (3, 0)]  # Job 2 is 1 of 1: full score, thin evidence.
    assert jobs[0]["skills_matched"] == ["Python", "SQL"] and jobs[0]["skills_missing"] == ["Go"]


def test_aliases_count_as_the_same_skill(client):
    assert client.get("/jobs/1?skills=golang").get_json()["skills_matched"] == ["Go"]


def test_filters(client):
    assert listed(client, "search=ACME") == [1]
    assert listed(client, "location=italy") == [1]
    assert listed(client, "remote_only=true") == [1]
    assert listed(client, "job_type=Contract") == [2]
    assert listed(client, "skills=python&min_score=50") == [2]
    # Wildcards in the search box are plain characters.
    assert listed(client, "search=100%25") == [2] and listed(client, "search=%25Eng") == []


def test_country_and_experience(client, monkeypatch):
    assert sorted(listed(client, "country=Italy")) == [1, 3]  # Job 3 has no location, so it isn't ruled out.
    assert sorted(listed(client, "country=United Kingdom")) == [2, 3]
    assert "Italy" in client.get("/filters/options").get_json()["countries"]
    asked = []
    monkeypatch.setattr(job_search, "SOURCES", {"S": lambda q, n, country, years: asked.append((country, years)) or iter([dict(url="u", title="Staff Engineer", company="C", location="Anywhere")])})
    monkeypatch.setattr(api, "search", job_search.JobSearch())
    assert client.post("/search", json={"query": "x", "country": "Narnia"}).status_code == 400
    client.post("/search", json={"query": "x", "country": "Italy", "years": 0})
    api.search.wait(5)
    assert client.post("/search", json={"query": "x", "years": 99}).status_code == 400
    assert asked == [("Italy", 0)] and 4 in listed(client) and 4 not in listed(client, "years=0") and 4 in listed(client, "years=10")
    assert client.get("/jobs?years=0").get_json()["hidden_by_experience"] == 1


def test_sorting(client):
    assert listed(client, "sort=company") == [1, 2, 3]
    assert listed(client, "sort=date")[1:] == [2, 1]


def test_paging(client):
    page = client.get("/jobs?per_page=2&page=2").get_json()
    assert len(page["jobs"]) == 1 and page["pagination"]["total_pages"] == 2 and not page["pagination"]["has_next"]
    assert client.get("/jobs?page=x&per_page=0").status_code == 200


def test_filter_options_split_places(client):
    assert client.get("/filters/options").get_json().items() >= {"locations": ["Italy", "Leeds", "Spain", "UK"], "job_types": ["Contract", "Full-time"]}.items()


def test_job_detail(client):
    assert client.get("/jobs/1").get_json()["description"] == "Text"
    assert client.get("/jobs/99").status_code == 404


def test_health_and_database_failure(client, monkeypatch, tmp_path):
    body = client.get("/health").get_json()
    assert body["database"] == {"ok": True, "jobs": 3, "keyword_only": 3} and body["ollama"]["ok"] is False
    monkeypatch.setattr(config, "DB_PATH", tmp_path)  # A folder can't be opened as a database.
    assert client.get("/health").get_json()["database"]["ok"] is False
    assert client.get("/jobs").get_json()["error"] == "database"


def test_other_host_names_are_refused(client):
    assert client.get("/jobs", headers={"Host": "evil.test"}).status_code == 400


def test_resume_with_ollama(client, model):
    model.answer = json.dumps({"skills": ["Python", "python", 3], "job_titles": ["Backend Engineer"]})
    got = upload(client, make_pdf(LONG)).get_json()
    assert got.pop("stamp") and got == {"skills": ["Python", "Docker"], "job_titles": ["Backend Engineer"], "method": "ollama", "months": None}


@pytest.mark.parametrize("answer", ["not json", "[]", '{"skills": null}', '{"skills": "Python"}', '{"skills": [], "job_titles": 5}'])
def test_resume_falls_back_when_the_model_is_no_use(client, model, answer):
    model.answer = answer
    got = upload(client, make_pdf(LONG)).get_json()
    assert got.pop("stamp") and got == {"skills": ["Python", "Docker"], "job_titles": [], "method": "keywords", "months": None}


def test_bad_uploads(client):
    assert client.post("/resume/parse").status_code == 400
    assert upload(client, b"hello").status_code == 415
    assert upload(client, b"%PDF-1.4 broken").status_code == 422
    assert upload(client, make_pdf("Too short")).status_code == 422
    assert upload(client, b"%PDF-" + b"0" * (11 * 1024 * 1024)).status_code == 413


def feed(*jobs):
    return lambda query, limit, country=None, years=None: iter(jobs)


def broken(query, limit, country=None, years=None):
    raise ConnectionError("down")
    yield


POSTING = dict(url="https://x.test/9", title="Dev", company="New", is_remote=True, location="Peru", description="We use Python and Docker.")


def run_search(client, monkeypatch, sources, body):
    monkeypatch.setattr(job_search, "SOURCES", sources)
    monkeypatch.setattr(api, "search", job_search.JobSearch())
    res = client.post("/search", json=body)
    api.search.wait(5)
    return res, client.get("/search").get_json()


def test_search_without_ollama(client, monkeypatch):
    res, state = run_search(client, monkeypatch, {"Good": feed(POSTING, POSTING), "Bad": broken}, {"query": " dev "})
    assert res.status_code == 202
    assert state["stage"] == "done" and (state["found"], state["added"]) == (2, 1) and state["failed_sources"] == ["Bad"]
    assert client.get("/jobs/4?skills=python").get_json()["match_score_int"] == 50


def test_search_fails_only_when_every_source_does(client, monkeypatch):
    assert run_search(client, monkeypatch, {"Bad": broken}, {"query": "dev"})[1]["stage"] == "failed"


def test_ollama_improves_jobs_but_keeps_source_details(client, monkeypatch, model):
    model.answer = json.dumps({"company": "Wrong", "seniority": "Senior", "required_skills": ["Zig", "Rust"]})  # The posting names neither, but only Rust is a known skill.
    _, state = run_search(client, monkeypatch, {"Good": feed(POSTING)}, {"query": "dev"})
    assert state["read"] == state["to_read"] == 4
    job = client.get("/jobs/4").get_json()
    assert (job["company"], job["seniority"], job["required_skills"]) == ("New", "Senior", ["Zig"])


def test_a_useless_model_answer_changes_nothing(client, model):
    for model.answer in ("", "null", '{"required_skills": null}'):
        assert extractor.read_job(1) is False
    assert client.get("/jobs/1").get_json()["required_skills"] == ["Python", "Go", "SQL"]


def test_one_search_at_a_time_and_cancel(client, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow(query, limit, country=None, years=None):
        yield POSTING
        started.set()
        release.wait(5)
        yield {**POSTING, "url": "https://x.test/10", "title": "Never saved"}
    monkeypatch.setattr(job_search, "SOURCES", {"Slow": slow})
    monkeypatch.setattr(api, "search", job_search.JobSearch())
    client.post("/search", json={"query": "dev"})
    assert started.wait(5)
    assert client.post("/search", json={"query": "dev"}).status_code == 409
    client.post("/search/cancel", json={})
    release.set()
    api.search.wait(5)
    state = client.get("/search").get_json()
    assert state["stage"] == "cancelled" and state["added"] == 1


def test_search_needs_json_and_a_title(client):
    assert client.post("/search", data={"query": "dev"}).status_code == 415
    assert client.post("/search", json={"query": "  "}).status_code == 400
    assert client.post("/search", json=[]).status_code == 400


def test_search_stops_reading_when_ollama_dies(client, monkeypatch, model):
    model.answer = "garbage"
    monkeypatch.setattr(job_search, "MAX_MISSES", 2)
    _, state = run_search(client, monkeypatch, {}, {"read_only": True})
    assert state["stage"] == "done" and state["ollama_stopped"] and state["read"] == 0 and len(model.calls) == 2


def test_requests_fit_the_context_and_skip_thinking(client, model):
    llm.ask("prompt", "x" * 50_000, extractor.EXTRACTION_SCHEMA)
    sent = model.calls[0]
    assert len(sent["messages"][1]["content"]) == llm.MAX_CHARS and sent["options"]["num_ctx"] == llm.CONTEXT_TOKENS
    assert sent["think"] is False and sent["format"]["required"]


def test_experience_outranks_skills(client):
    with db.connect() as conn:
        for n, (title, text) in enumerate([("Developer", "3+ years of experience"), ("Junior Developer", ""), ("Developer", "1 year of experience")], 20):
            db.save_job(conn, dict(url=f"e{n}", title=title, company=str(n), description=text, source="T", read_by="keywords",
                                   required_skills=["Python", "Go", "SQL"] if n == 20 else ["Python", "Go", "Rust"]))
    jobs = [j for j in client.get("/jobs?skills=Python,Go,SQL&years=1").get_json()["jobs"] if j["title"].endswith("eveloper")]
    assert [(j["level"], j["match_score_int"]) for j in jobs] == [("entry", 66), ("entry", 66), ("mid", 100)]
    assert "mid" not in [j["level"] for j in client.get("/jobs?years=0").get_json()["jobs"]]


def test_an_older_database_is_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old = db.sqlite3.connect(path)
    old.executescript(db.SCHEMA.replace("    min_years INTEGER,\n    nationals TEXT,\n    expires_at TEXT,\n    status TEXT,\n    status_at TEXT,\n    closed_at TEXT,\n", ""))
    old.execute("INSERT INTO jobs (url, title, description, source) VALUES ('u', 'T (UAE National)', '5+ years of experience', 'S')")
    old.commit()
    old.close()
    monkeypatch.setattr(config, "DB_PATH", path)
    with db.connect() as conn:
        assert tuple(conn.execute("SELECT min_years, nationals, expires_at FROM jobs").fetchone()) == (5, "UAE", None)


def test_expired_jobs_go_and_nationals_only_jobs_are_marked(client, monkeypatch):
    job = dict(company="C", location="Anywhere", source="S")
    with db.connect() as conn:
        db.save_job(conn, {**job, "url": "old", "title": "Old", "expires_at": "2020-01-01T00:00:00Z"})
        db.save_job(conn, {**job, "url": "open", "title": "Open (Saudi National)", "expires_at": "2999-01-01T00:00:00Z"})
        db.save_job(conn, {**job, "url": "none", "title": "Undated"})
    assert {j["title"]: j["nationals"] for j in client.get("/jobs").get_json()["jobs"] if j["company"] == "C"} == {"Open (Saudi National)": "Saudi", "Undated": None}
    monkeypatch.setattr(job_search, "SOURCES", {"S": lambda *_: iter([2])})
    search = job_search.JobSearch()
    search._collect("x")
    assert search.status()["closed"] == 3
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM jobs WHERE url IN ('open', 'old', 'none')").fetchone()[0] == 2


def test_saved_and_applied_jobs(client):
    first, second, third = listed(client, "sort=date")[:3]
    put = lambda i, **kw: client.put(f"/jobs/{i}/status", **kw).status_code
    assert [put(first, json={"status": "saved"}), put(second, json={"status": "applied"})] == [200, 200]
    assert [put(first, json={"status": "hired"}), put(first, json={}), put(first, data="status=saved"), put(999, json={"status": "saved"})] == [400, 400, 400, 404]
    # The list ignores search settings, so a saved job can't go missing from it.
    page = client.get("/jobs?status=saved&country=Japan&years=0").get_json()
    assert [j["id"] for j in page["jobs"]] == [first] and page["tracked"] == {"saved": 1, "applied": 1}
    assert listed(client, "status=applied") == [second] and {first, second, third} <= set(listed(client))
    assert client.get(f"/jobs/{second}").get_json()["status"] == "applied"
    put(first, json={"status": None})
    assert listed(client, "status=saved") == []


def test_saved_jobs_stay_after_closing():
    with db.connect() as conn:
        job = dict(company="Acme", location="Dubai", source=db.OWN_SITE)
        for url in ("keep", "applied", "drop"):
            db.save_job(conn, {**job, "url": url, "title": url})
        db.save_job(conn, {**job, "url": "dated", "title": "dated", "source": "Jobicy", "expires_at": "2020-01-01T00:00:00Z"})
        ids = {r["url"]: r["id"] for r in conn.execute("SELECT id, url FROM jobs")}
        for url, status in (("keep", "saved"), ("dated", "saved"), ("applied", "applied")):
            db.set_status(conn, ids[url], status)
        reposted = [{"url": "new", "title": "applied", "location": "Dubai"}]
        assert (db.remove_expired(conn), db.remove_closed(conn, "Acme", reposted)) == (0, 1)
        closed = lambda: {r["url"] for r in conn.execute("SELECT url FROM jobs WHERE closed_at IS NOT NULL")}
        # The application keeps the link it was made on, and the new opening is a job of its own.
        assert closed() == {"keep", "applied", "dated"}
        assert db.save_job(conn, {**job, "url": "new", "title": "applied"})
        db.remove_closed(conn, "Acme", [{"url": "keep", "title": "keep", "location": "Dubai"}, *reposted])
        assert closed() == {"applied", "dated"}
        db.set_status(conn, ids["dated"], None)
        assert db.remove_expired(conn) == 1
