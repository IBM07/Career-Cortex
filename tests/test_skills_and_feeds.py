import datetime
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

import company_feeds
import db
import experience
import feeds
import nationality
import places
import skills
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
        return {"jobs": [{"guid": f"u{params['page']}-{i}", "title": "Dev", "companyName": "C", "pubDate": 1767312000,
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


@pytest.mark.parametrize("query, title, text, fits", [
    ("AI Engineer", "Senior AI/ML Engineer", "", True),
    ("AI Engineer", "Quality Assurance Engineer", "Maintain our AI tools", False),
    ("Backend Developer", "Back-end Engineer", "", True),
    ("Full Stack Engineer", "Fullstack Developer", "", True),
    ("Python Engineer", "Software Engineer", "We use Python.", True),
    ("Python Engineer", "Account Executive", "We use Python.", False),
    ("Product Manager", "Product Marketing Manager", "", False), ("Marketing Manager", "Product Marketing Manager", "", True),
    ("Engineer", "Business Developer", "", False),
])
def test_relevance(query, title, text, fits):
    assert feeds.is_relevant(query, title, text) is fits


@pytest.mark.parametrize("query, title, related", [
    ("AI Engineer", "Forward Deployed Engineer - UAE", True), ("Full Stack Developer", "Software Engineer I - Backend", True), ("Backend Developer", "Frontend Engineer", False),
    ("Accountant", "Software Engineer", False), ("AI Engineer", "Civil Engineer", False),
])
def test_is_related(query, title, related):
    assert feeds.is_related(query, title) is related


def test_first_use_from_many_threads():
    def count(_):
        with db.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    with ThreadPoolExecutor(12) as pool:
        assert list(pool.map(count, range(48))) == [0] * 48


def test_broad_areas_are_not_skills():
    assert skills.specific_skills(["Backend", "Full-stack", "APIs", "Databases", "Python", "REST API"]) == ["Python", "REST API"]


def test_known_skills_the_posting_never_names_are_dropped():
    text = "We use Postgres, Google Cloud and Apache Kafka."
    assert not any(skills.is_invented(s, text) for s in ("PostgreSQL", "GCP", "Kafka", "Some New Tool"))
    assert skills.is_invented("BigQuery", text)


def test_vendor_names_match_the_plain_name():
    assert skills.score(["Kafka", "DynamoDB", "LLM"], ["Apache Kafka", "AWS DynamoDB", "LLMs"])[0] == 100


def test_model_gets_keyword_hints_and_long_postings_keep_them(monkeypatch):
    import extractor
    import llm
    seen = {}

    def ask(prompt, text, schema):
        seen["text"] = text
        return {"company": None, "location": None, "job_type": None, "seniority": None, "required_skills": ["Docker", "Backend", "BigQuery"]}

    monkeypatch.setattr(llm, "ask", ask)
    assert extractor.read_with_ollama("Needs Docker. " + "x " * llm.MAX_CHARS)["required_skills"] == ["Docker"]
    assert len(seen["text"]) <= llm.MAX_CHARS and seen["text"].endswith("Docker")


def test_resume_skills_the_model_skipped_are_added(monkeypatch):
    import llm
    import resume_parser
    monkeypatch.setattr(llm, "status", lambda: (True, True))
    monkeypatch.setattr(llm, "ask", lambda *a: {"skills": ["Golang", "Apache Kafka"], "job_titles": ["Backend Engineer"]})
    assert resume_parser.read_resume_with_ollama("Go, Kafka and gRPC services")["skills"] == ["Golang", "Apache Kafka", "gRPC"]


@pytest.mark.parametrize("location, country, fits", [
    ("EMEA", "United Arab Emirates", True), ("UAE", "United Arab Emirates", True), ("Anywhere", "Peru", True), (None, "Peru", True),
    ("Europe", "United Arab Emirates", False), ("USA", "United Arab Emirates", False), ("Canada, UK, USA", "United Kingdom", True),
    ("APAC", "India", True), ("LATAM", "Mexico", True), ("San Francisco, CA, US / Remote (US)", "United States", True),
    ("Seattle, WA", "United States", True), ("Seattle, WA", "Canada", False), ("Remote", "India", True), ("Guinea-Bissau", "Guinea", False),
])
def test_open_to(location, country, fits):
    assert places.open_to(location, country) is fits


@pytest.mark.parametrize("title, label, years, expected", [
    ("Principal AI Engineer", "Mid-level", None, "lead"), ("Sr. Developer", None, 2, "senior"), ("Software Engineer", "Entry-Level, Junior", 5, "senior"),
    ("AI Engineer", "Mid-level", None, "mid"), ("AI Engineer", None, None, None), ("Junior Developer", "Senior", 1, "entry"), ("Product Manager", "Mid-level", None, "mid"),
    ("International Sales", None, None, None), ("Lead Generation Specialist", "Entry-level", None, "entry"),
])
def test_job_level(title, label, years, expected):
    assert experience.job_level(title, label, years) == expected


@pytest.mark.parametrize("text, years", [
    ("5+ years of backend experience", 5), ("2+ years with LLMs\n5+ years in engineering", 5), ("3\u20136+ years in a customer-facing role", 3),
    ("At least one year of experience", 1), ("5 or more years in sales", 5), ("8 plus years of AI", 8), ("Experience\n3+ years", 3), ("10+ years of product experience", 10),
    ("For over ten years we have had great experience", None), ("Equity vests over four years", None), ("Every five years, a paid sabbatical", None),
    ("shaped the internet over the last 25 years", None), ("15\u201320 days per year", None), ("No dates here", None),
])
def test_min_years(text, years):
    assert experience.min_years(text) == years


def test_resume_months():
    today = datetime.date(2027, 1, 2)
    text = """Jo\nProfessional Experience\nIntern Nov 2026 \u2013 Dec 2026\nDev Jul 2026 - Oct 2026\nOther 08/2026 - 09/2026\nJunior Dec 2025 \u2013 Feb 2026
Technical Skills\nPython\nProjects\nThing Jan 2020 - Jan 2024\nEducation\nUni 2016 - 2020"""
    assert experience.resume_months(text, today) == 9
    assert experience.resume_months("WORK EXPERIENCE\nDev, Acme, 2023 - Present", today) == 49
    assert experience.resume_months("Skills\nPython", today) is None


def test_fit_hides_what_is_out_of_reach():
    assert experience.fit("lead", None, 0) == experience.fit("senior", None, 1) == experience.fit("mid", 3, 0) == 0
    assert experience.fit("entry", 1, 0) == 1 > experience.fit("mid", 2, 0) > 0
    assert experience.fit("lead", None, 7) and not experience.fit("entry", None, 7)


def test_known_skills_bring_others():
    assert skills.score(["SQL", "JavaScript", "React"], ["Postgres", "Next.js"])[0] == 100
    assert skills.score(["PostgreSQL"], ["SQL"])[0] == 0


class Reply:
    def __init__(self, status, jobs=()):
        self.status_code, self.headers, self.jobs = status, {"Retry-After": "2"}, list(jobs)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise feeds.requests.HTTPError(response=self)

    def json(self):
        return {"jobs": self.jobs}


def test_busy_sites_are_retried_and_unknown_countries_still_work(monkeypatch):
    def job(title, *places):
        return {"guid": title, "title": title, "locationRestrictions": list(places), "seniority": ["Mid-level"], "description": "x"}
    jobs = [job("Dev A", "Congo, The Democratic Republic of the"), job("Dev B", "Spain"), job("Dev C"), job("Staff Dev", "DR Congo")]
    waits, replies = [], [Reply(429), Reply(400), Reply(200, jobs)]
    monkeypatch.setattr(feeds.time, "sleep", waits.append)
    monkeypatch.setattr(feeds.requests, "get", lambda *a, **k: replies.pop(0) if replies else Reply(200))
    found = list(feeds.himalayas("dev", 10, "DR Congo", 0))
    assert [j["title"] for j in found] == ["Dev A", "Dev C"] and waits == [2]


@pytest.mark.parametrize("location, found", [
    ("Dubai", ["United Arab Emirates"]), ("SF; NYC", ["United States"]), ("US-Chicago", ["United States"]), ("Remote in the US", ["United States"]),
    ("Home based - EMEA", ["EMEA"]), ("Anywhere in France, Belgium", ["France", "Belgium"]), ("Remote, Global", ["Anywhere"]), ("Atlanta, Georgia", ["United States"]),
    ("Tbilisi, Georgia", ["Georgia"]), ("Hong Kong SAR; Kuala Lumpur, Malaysia", ["Hong Kong", "Malaysia"]), ("Work with us", []), ("Hybrid", []),
])
def test_find_places(location, found):
    assert places.find_places(location) == found


def test_every_country_has_a_code():
    assert set(places.COUNTRY_CODES) == set(places.COUNTRIES)


@pytest.mark.parametrize("location, nothing", [("Remote", True), ("In-Office", True), ("N/A", True), ("", True), ("Atlantis", False), ("Dubai", False)])
def test_says_nothing(location, nothing):
    assert places.says_nothing(location) is nothing


def _green(i, title, where, day="2026-01-02"):
    return {"id": i, "absolute_url": f"g{i}", "title": title, "location": {"name": where}, "first_published": f"{day}T00:00:00Z"}


BOARD_REPLIES = {
    "greenhouse.io/v1/boards/acme/jobs": {"jobs": [
        _green(1, "Software Engineer", "Dubai"), _green(2, "Junior Software Engineer", "Abu Dhabi", "2025-01-02"), _green(3, "Staff Software Engineer", "Dubai"),
        _green(4, "Software Engineer", "Paris"), _green(5, "Accountant", "Dubai"), _green(6, "Software Engineer", "Sharjah"), _green(7, "Platform Engineer", "Hybrid"),
        _green(8, "Data Engineer", "Dubai")]},
    "acme/jobs/1": {"content": "&lt;p&gt;Use Python&lt;/p&gt;", "metadata": [{"name": "Employment Type", "value": "Full-time"}]},
    "acme/jobs/2": {"content": ""}, "acme/jobs/7": {"content": "", "offices": [{"name": "HQ", "location": "Dubai, United Arab Emirates"}]},
    "acme/jobs/8": {"content": "You have 9+ years of experience"},
    "lever.co/v0/postings/lev": [{"hostedUrl": "l1", "text": "QA Engineer", "country": "AE", "workplaceType": "onsite", "createdAt": 1767312000000, "description": "<p>A</p>",
                                  "categories": {"location": "HQ", "commitment": "Internship"}, "lists": [{"text": "Need", "content": "<li>SQL</li>"}]}],
    "ashbyhq.com/posting-api/job-board/ash": {"jobs": [
        {"jobUrl": "a1", "title": "AI Engineer", "location": "Remote", "isRemote": True, "secondaryLocations": [{"location": "UAE"}], "employmentType": "FullTime", "descriptionHtml": "<p>B</p>"},
        {"jobUrl": "a2", "title": "AI Engineer", "location": "Dubai", "isListed": False}]},
    "smartrecruiters.com/v1/companies/Smart/postings": {"content": [
        {"id": "9", "name": "Site Engineer", "location": {"city": "Dubai", "hybrid": True}, "typeOfEmployment": {"label": "Full-time"}, "experienceLevel": {"label": "Entry Level"}}]},
    "Smart/postings/9": {"jobAd": {"sections": {"jobDescription": {"title": "Job", "text": "<p>C</p>"}, "videos": {"urls": []}}}},
}


@pytest.fixture
def boards(monkeypatch):
    asked = []

    def get(url, params):
        asked.append((url, params))
        for end, reply in BOARD_REPLIES.items():
            if url.endswith(end):
                return reply
        raise requests.ConnectionError(url)
    monkeypatch.setattr(company_feeds, "_get", get)
    monkeypatch.setattr(company_feeds, "BOARDS", {"greenhouse": {"acme": "Acme", "gone": "Gone"}, "lever": {"lev": "Lev"}, "ashby": {"ash": "Ash"}, "smartrecruiters": {"Smart": "Smart"}})
    return asked


def _jobs(*args):
    return [j for j in company_feeds.companies(*args) if isinstance(j, dict)]


def test_company_feeds_read_every_system(boards):
    found = {j["url"]: j for j in _jobs("engineer", 60, "United Arab Emirates", 0)}
    # Left out: a staff role, one in Paris, one that isn't engineering, one asking for 9 years, an unlisted one, and a second city of the same role.
    assert set(found) == {"g1", "g2", "g7", "l1", "a1", "https://jobs.smartrecruiters.com/Smart/9"}
    assert (found["g1"]["location"], found["g1"]["description"], found["g1"]["job_type"]) == ("Dubai; Sharjah", "Use Python", "Full-time")
    assert found["g7"]["location"] == "Dubai, United Arab Emirates"
    assert (found["l1"]["location"], found["l1"]["posted_at"], found["l1"]["job_type"]) == ("HQ, United Arab Emirates (on site)", "2026-01-02T00:00:00Z", "Internship")
    assert "SQL" in found["l1"]["description"]
    assert (found["a1"]["location"], found["a1"]["is_remote"], found["a1"]["job_type"]) == ("Remote; UAE", True, "Full-time")
    smart = found["https://jobs.smartrecruiters.com/Smart/9"]
    assert (smart["location"], smart["seniority"], smart["is_remote"]) == ("Dubai, United Arab Emirates (hybrid)", "Entry Level", False)
    assert [p["country"] for u, p in boards if u.endswith("Smart/postings")] == ["ae"]


def test_company_feeds_put_the_best_fit_first_and_ask_once(boards):
    assert _jobs("software engineer", 1, "United Arab Emirates", 0)[0]["url"] == "g2"
    lists = [u for u, _ in boards if u.endswith("acme/jobs")]
    _jobs("software engineer", 1, "United Arab Emirates", 0)
    assert len(lists) == 1 == len([u for u, _ in boards if u.endswith("acme/jobs")])


def test_company_feeds_without_a_country_are_remote_only(boards):
    assert [j["url"] for j in _jobs("engineer", 60)] == ["a1"]
    assert not [u for u, _ in boards if "smartrecruiters" in u]


def test_company_feeds_fail_only_if_every_company_fails(boards, monkeypatch):
    monkeypatch.setattr(company_feeds, "BOARDS", {"greenhouse": {"gone": "Gone"}})
    with pytest.raises(RuntimeError):
        _jobs("engineer", 60)


def test_company_link_wins_over_job_boards():
    job = dict(title="Dev", company="Acme", location="Dubai")
    with db.connect() as conn:
        assert db.save_job(conn, {**job, "url": "board", "source": "Jobicy"})
        assert not db.save_job(conn, {**job, "url": "own", "source": db.OWN_SITE})
        assert not db.save_job(conn, {**job, "url": "other", "source": "Himalayas"})
        assert not db.save_job(conn, {**job, "url": "own2", "location": "Abu Dhabi, UAE", "source": db.OWN_SITE})
        assert [tuple(r) for r in conn.execute("SELECT url, source, location FROM jobs")] == [("own", db.OWN_SITE, "Dubai; Abu Dhabi, UAE")]


def test_company_feeds_limit_related_titles_per_company(boards, monkeypatch):
    jobs = [{"jobUrl": f"r{i}", "title": f"{'Backend' if i else 'Full Stack'} Engineer {i}", "location": "Dubai", "descriptionHtml": ""} for i in range(9)]
    monkeypatch.setitem(BOARD_REPLIES, "ashbyhq.com/posting-api/job-board/ash", {"jobs": jobs[::-1]})
    monkeypatch.setattr(company_feeds, "BOARDS", {"ashby": {"ash": "Ash"}})
    found = _jobs("Full Stack Developer", 60, "United Arab Emirates")
    assert len(found) == 6 and found[0]["url"] == "r0"


@pytest.mark.parametrize("title, text, who", [
    ("Receptionist (UAE National)", "", "UAE"), ("Engineer - Civil إماراتيين (خلاصة القيد)", "", "UAE"), ("Front Desk - Saudis Only", "", "Saudi"),
    ("Clerk", "This role is open to Saudi nationals only.", "Saudi"), ("Clerk", "Skills\n- UAE National with a valid Family Book", "UAE"),
    ("Engineer", "U.S. Citizenship: Required due to federal law", "US"), ("Engineer", "Must be a U.S. citizen.", "US"),
    ("Chef", "Preference will be given to Saudi nationals", None), ("Engineer", "Must be a US citizen or green card holder", None),
    ("US National Sales Manager", "Work with U.S. national security agencies", None), ("Engineer", "This role is not limited to UAE nationals", None),
])
def test_nationals_only(title, text, who):
    assert nationality.nationals_only(title, text) == who


def test_closed_company_jobs_are_removed(boards):
    def save(url, title, where, company="Acme", source=db.OWN_SITE):
        with db.connect() as conn:
            assert db.save_job(conn, dict(url=url, title=title, company=company, location=where, source=source))
    save("g1", "Software Engineer", "Dubai")
    save("gone", "Old Role", "Dubai")
    save("moved", "Accountant", "Sharjah")
    save("s1", "Closed Here", "Dubai, United Arab Emirates", "Smart")
    save("s2", "Not Checked", "Berlin, Germany", "Smart")
    save("down", "Engineer", "Dubai", "Gone")
    save("board", "Another", "Dubai", source="Jobicy")
    assert sum(j for j in company_feeds.companies("nurse", 60, "United Arab Emirates") if isinstance(j, int)) == 2
    with db.connect() as conn:
        # "moved" now points at the opening that is still listed. A company that can't be reached loses nothing.
        assert {r[0] for r in conn.execute("SELECT url FROM jobs")} == {"g1", "g5", "s2", "down", "board"}
