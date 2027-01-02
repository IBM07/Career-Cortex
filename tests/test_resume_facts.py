"""Jobs, education, skills and availability in application forms, taken from the resume."""
from datetime import date

import pytest

import answers
import api
import db
import form_rows
import resume_facts
from resume_update import unsupported


@pytest.fixture
def client():
    with db.connect() as conn:
        db.save_details(conn, ME)
    return api.app.test_client()


def blocks(*rows):
    return [{"id": i, "kind": kind, "text": text, **({"right": right[0]} if right else {})} for i, (kind, text, *right) in enumerate(rows, 1)]


RESUME = blocks(("name", "Sam Sample"), ("heading", "Work Experience"),
                ("entry", "**Tide Works** – Data Engineer – Dubai, UAE", "Mar 2024 – Present"), ("bullet", "Built REST APIs with FastAPI for 1,000+ harbours"), ("bullet", "Built a browser extension for pilots"),
                ("entry", "**Junior Developer, Orchard Mills**", "2019 - 2022"), ("bullet", "Wrote reports in SQL"),
                ("heading", "Skills"), ("skills", "Python, FastAPI, SQL, Docker"), ("skills", "English, Hindi"),
                ("heading", "Education"), ("entry", "**Example University**", "Jun 2019"), ("text", "B.E. Information Technology, Hyderabad"),
                ("heading", "Certifications"), ("entry", "[AI Agent Studio - Foundations Associate](https://catalog-education.oracle.com/x?id=1)"))
FACTS = resume_facts.read(RESUME, date(2026, 3, 15))
ME = {"first_name": "Sam", "last_name": "Sample", "phone": "+971501234567", "country": "United Arab Emirates", "notice": "1 month", "work_countries": []}


def field(label, options=(), kind=None, key="k", heads=(), **more):
    return {"key": key, "type": kind or ("choice" if options else "text"), "label": label, "required": True, "hint": "", "options": list(options), "heads": list(heads), "placeholder": "", "help": "", "tags": False, **more}


def test_facts_are_read_as_written():
    first, second = FACTS["jobs"]
    assert (first["title"], first["company"], first["start"], first["end"], first["now"]) == ("Data Engineer", "Tide Works", (2024, 3), None, True)
    assert (second["title"], second["company"], second["start"], second["end"]) == ("Junior Developer", "Orchard Mills", (2019, None), (2022, None))
    assert FACTS["education"] == [{"school": "Example University", "degree": "B.E. Information Technology", "subject": "Information Technology", "start": None, "end": (2019, 6), "now": False}]
    assert FACTS["certificates"] == [{"name": "AI Agent Studio - Foundations Associate", "issuer": "Oracle", "url": "https://catalog-education.oracle.com/x?id=1", "when": None}]
    assert FACTS["languages"] == ["English", "Hindi"] and FACTS["skills"] == ["Python", "FastAPI", "SQL", "Docker"]


def test_an_unclear_job_is_left_out():
    got = resume_facts.read(blocks(("heading", "Experience"), ("entry", "Engineering Manager, Developer Relations", "2020 - 2021"), ("bullet", "x"), ("entry", "Tide Works, Dubai", "2018 - 2019")))
    assert got["jobs"] == []


def work(row, *labels):
    heads = [f"Position {row}", "Work Experience"]
    return [field(name, options, kind, f"{name}{row}", heads) for name, options, kind in labels]


def test_each_position_gets_one_job():
    months, years = [*form_rows._MONTHS], [str(y) for y in range(2027, 1990, -1)]
    parts = [("Job Title", (), None), ("Company", (), None), ("Start Date Month", months, None), ("Start Date Year", years, None), ("End Date Year", years, None), ("I currently work here", (), "tick"), ("Description", (), "long")]
    done, rest, _ = answers.plan([f for row in (1, 2, 3) for f in work(row, *parts)], ME, {"job title|": "Kept by mistake"}, None, {}, FACTS)
    value = {k: a["value"] for k, a in done.items()}
    assert not rest
    assert [value[k] for k in ("Job Title1", "Company1", "Start Date Month1", "Start Date Year1", "End Date Year1", "I currently work here1")] == ["Data Engineer", "Tide Works", "March", "2024", None, "now"]
    assert "1,000+ harbours" in value["Description1"] and "SQL" not in value["Description1"]
    assert [value[k] for k in ("Job Title2", "Start Date Month2", "End Date Year2", "I currently work here2")] == ["Junior Developer", None, "2022", None]
    assert value["Job Title3"] is None and value["Company3"] is None


def test_a_company_question_outside_a_work_history_is_left_alone():
    assert form_rows.fill([field("Company", heads=["Your details"])], FACTS, {}) == {}
    assert form_rows.fill([field("Company", heads=["Work Experience"])], FACTS, {}) == {}


def test_education_without_labels():
    heads = ["Education"]
    done, _, _ = answers.plan([field("Degree", key="d", heads=heads), field("Institution", key="i", heads=heads), field("Graduation year", ["2018", "2019"], key="y", heads=heads)], ME, {}, None, {}, FACTS)
    assert [done[k]["value"] for k in "diy"] == ["B.E. Information Technology", "Example University", "2019"]
    assert form_rows._degree("B.E. Information Technology", ["High School", "Bachelor's Degree", "Master's Degree"]) == "Bachelor's Degree"


def ask(f, details=ME, saved=None):
    return (answers.answer(f, details, saved or {}, None, FACTS) or {}).get("value")


def test_skills_come_from_the_resume_and_not_from_a_kept_answer():
    got = answers.answer(field("Technical Skills", tags=True), ME, {"technical skills|": "AWS"}, None, FACTS)
    assert got["values"] == ["Python", "FastAPI", "SQL", "Docker"]
    got = answers.answer(field("Which technologies have you worked with?", ["Python", "Ruby", "Docker"], "many"), ME, {}, None, FACTS)
    assert got["values"] == ["Python", "Docker"] and got["source"] == "worked"
    assert ask(field("Which skills do you want to learn?")) is None


def test_years_are_rounded_as_the_form_asks():
    f = {**FACTS, "months": 15}
    assert answers.answer(field("Years of Experience"), ME, {}, None, f)["value"] == "1"
    assert answers.answer(field("Years of Experience", help="Whole years, round 1.3 up to 2"), ME, {}, None, f)["value"] == "2"
    assert answers.answer(field("Years of experience with Kubernetes"), ME, {}, None, f) is None


@pytest.mark.parametrize("notice, day", [("1 month", date(2026, 2, 28)), ("2 weeks", date(2026, 2, 14)), ("Immediately", date(2026, 1, 31)), ("1 to 2 months", None), ("depends", None), ("", None)])
def test_start_date_follows_the_notice_period(notice, day):
    assert answers.start_date(notice, date(2026, 1, 31)) == day


def test_availability_is_only_what_the_person_set():
    days, hours = field("Weekly Availability", ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], "many"), field("Weekly Hours Available", ["10 hours/week", "40+ hours/week"])
    times = field("Daily Schedule Preference", ["Flexible schedule", "Morning hours", "Afternoon hours"], "many")
    assert ask(days) is ask(hours) is ask(times) is None
    me = answers.clean_details({**ME, "hours": "45", "days": ["Friday", "Monday", "Someday"], "times": ["Morning"]})
    assert answers.answer(days, me, {}, None, FACTS)["values"] == ["Mon", "Fri"] and ask(hours, me) == "40+ hours/week" and answers.answer(times, me, {}, None, FACTS)["values"] == ["Morning hours"]


TRUE = ["Have you built REST APIs?", "Have you built a browser extension?", "Have you used Docker?", "Do you have experience with Python?", "Have you worked with FastAPI?", "Do you have hands-on experience with SQL?",
        "Have you ever built browser extensions?", "Are you familiar with Docker?", "Did you use FastAPI?", "Do you have professional experience using Python?", "Have you built APIs with FastAPI?", "Are you experienced with SQL?",
        "Have you written reports in SQL?", "Do you have any knowledge of Docker?", "Have you worked on harbours?"]
FALSE = ["Have you used Kubernetes?", "Have you built mobile games?", "Do you have experience with Python and Ruby?", "Do you have 5 years of experience with Python?", "Have you never used Docker?", "Do you have expert knowledge of SQL?",
         "Would you like to use Python?", "Have you built anything without Python?", "Have you led a team of engineers?", "Do you have experience managing budgets?", "Are you comfortable with Python?", "Have you deployed machine learning models?",
         "Have you worked with Docker or Podman?", "Did you build a compiler?", "Have you been dismissed from a job involving SQL?"]


@pytest.mark.parametrize("question", TRUE)
def test_yes_shows_its_proof(question):
    got = answers.prove(field(question, ["Yes", "No"]), {"blocks": RESUME})
    assert got["value"] == "Yes" and got["why"].startswith("Your resume says: ")


@pytest.mark.parametrize("question", FALSE)
def test_no_proof_means_no_answer(question):
    assert answers.prove(field(question, ["Yes", "No"]), {"blocks": RESUME}) is None


def test_numbers_with_commas_are_the_same_number():
    assert unsupported("Handled 1,000 calls", ["Platform handling 1,000+ calls, handled well"]) == []
    assert unsupported("Handled 10,000 calls", ["handled 1,000+ calls"]) == ["10000"]


def test_keeping_an_answer_can_be_undone(client):
    page = {"url": "https://jobs.test/1"}
    def keep(value, label="Favourite tide?"):
        return client.post("/apply/remember", json={"page": page, "answers": [{**field(label), "value": value}]}).get_json()["undo"]
    def kept():
        return {a["label"]: a["value"] for a in client.get("/details").get_json()["answers"]}
    first, second = keep("High"), keep("Low")
    assert client.post("/apply/undo", json={"token": second}).status_code == 200 and kept() == {"Favourite tide?": "High"}
    assert client.post("/apply/undo", json={"token": second}).status_code == 404
    client.post("/apply/undo", json={"token": first})
    assert kept() == {}
    token = keep("Tide Works", "Current company")
    client.post("/apply/undo", json={"token": token})
    assert "employer" not in client.get("/details").get_json()["details"]


def test_harmful_kept_answers_are_forgotten(client):
    with db.connect() as conn:
        db.save_details(conn, ME)
        for label in ("Search", "Phone number", "Pronouns"):
            db.save_answer(conn, f"{label.lower()}|", label, "x")
        db.save_answer(conn, "place|jobs.test|#a", "Search", "x")
    api.tidy()
    with db.connect() as conn:
        assert sorted(r["question"] for r in conn.execute("SELECT question FROM saved_answers")) == ["place|jobs.test|#a", "pronouns|"]


def test_a_confirmation_page_suggests_the_job(client):
    with db.connect() as conn:
        for url, title, company, status in (("https://a.test/1", "AI Engineer", "Outpost", "saved"), ("https://a.test/2", "AI Engineer", "Elsewhere", None), ("https://a.test/3", "Chef", "Outpost", "saved")):
            db.save_job(conn, {"url": url, "title": title, "company": company, "source": "Test"})
            conn.execute("UPDATE jobs SET status = ? WHERE url = ?", (status, url))
    got = client.post("/apply/which", json={"page": {"url": "https://ats.test/x", "title": "Confirmation", "text": "You have successfully applied to AI Engineer"}}).get_json()["jobs"]
    assert [(j["title"], j["company"]) for j in got] == [("AI Engineer", "Outpost")]
