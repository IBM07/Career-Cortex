from concurrent.futures import ThreadPoolExecutor

import pytest

import db
import feeds
from skills import find_skills, score


@pytest.mark.parametrize("text, expected", [
    ("Searched on Google with JavaScript", ["JavaScript"]),
    ("Python, Go, Rust", ["Python", "Go", "Rust"]),
    ("Go above and beyond, ready to go to market", []),
    ("Go to our site and react quickly to the rest", []),
    ("Built with ReactJS and Node.js on Amazon Web Services", ["React", "Node.js", "AWS"]),
    ("C++ and C# (not C)", ["C++", "C#"]),
    ("postgres, k8s and CI/CD.", ["PostgreSQL", "Kubernetes", "CI/CD"]),
    ("GitHub", []),
])
def test_find_skills(text, expected):
    assert find_skills(text) == expected


def test_score_rounds_down_and_ignores_repeats():
    assert score(["React", "react.js", "Go", "SQL"], ["ReactJS", "sql"]) == (66, ["React", "SQL"], ["Go"])
    assert score([], ["SQL"]) == (0, [], [])


def test_same_job_in_many_countries_is_one_row():
    base = dict(title="Dev", company="Acme", is_remote=True, source="S")
    with db.connect() as conn:
        assert db.save_job(conn, {**base, "url": "a", "location": "Spain"})
        assert not db.save_job(conn, {**base, "url": "b", "location": "Peru, Spain"})
        assert db.save_job(conn, {**base, "url": "c", "company": "Other", "location": "Peru"})
        assert [r[0] for r in conn.execute("SELECT location FROM jobs ORDER BY id")] == ["Spain, Peru", "Peru"]


def test_himalayas_pages_until_the_limit(monkeypatch):
    calls = []

    def get(url, params):
        calls.append(params["page"])
        return {"jobs": [{"guid": f"u{params['page']}-{i}", "title": "T", "companyName": "C", "pubDate": 1767312000,
                          "locationRestrictions": ["Spain", "Peru"], "employmentType": "Full Time", "seniority": ["Senior"],
                          "description": "<p>One</p><script>x</script><ul><li>Two</li></ul>"} for i in range(20)]}
    monkeypatch.setattr(feeds, "_get", get)
    jobs = list(feeds.himalayas("dev", 30))
    assert len(jobs) == 30 and calls == [1, 2]
    assert {k: jobs[0][k] for k in ("location", "job_type", "seniority", "description", "posted_at")} == {
        "location": "Spain, Peru", "job_type": "Full-time", "seniority": "Senior", "description": "One\nTwo", "posted_at": "2026-01-02T00:00:00Z"}


def test_jobicy_drops_unrelated_results(monkeypatch):
    def job(title, text):
        return {"url": title, "jobTitle": title, "companyName": "R&amp;D", "jobGeo": "Canada,  USA", "jobType": ["Contract"],
                "jobLevel": "Any", "jobDescription": text, "pubDate": "2026-01-02T02:00:00+02:00"}
    monkeypatch.setattr(feeds, "_get", lambda *_: {"jobs": [job("Python Dev", "x"), job("Dev", "uses Python"), job("Chef", "cooks")]})
    jobs = list(feeds.jobicy("python dev", 10))
    assert [j["title"] for j in jobs] == ["Python Dev", "Dev"]
    assert (jobs[0]["company"], jobs[0]["location"], jobs[0]["posted_at"]) == ("R&D", "Canada, USA", "2026-01-02T00:00:00Z")


def test_first_use_from_many_threads():
    def count(_):
        with db.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    with ThreadPoolExecutor(12) as pool:
        assert list(pool.map(count, range(48))) == [0] * 48
