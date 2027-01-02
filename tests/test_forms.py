"""Phone numbers, other languages, kept answers, and reports of forms."""
import json

import pytest

import answers
import api
import config
import db
import phones
from test_answers import ME, ask, field


@pytest.fixture
def client():
    with db.connect() as conn:
        db.save_details(conn, ME)
    return api.app.test_client()


@pytest.mark.parametrize("number, home, code, national, country", [
    ("+971 54 123 4567", "India", "971", "541234567", "United Arab Emirates"), ("00919876543210", None, "91", "9876543210", "India"),
    ("+1 (416) 555-2671", "Canada", "1", "4165552671", "Canada"), ("+44 (0)20 7946 0958", None, "44", "2079460958", "United Kingdom"), ("+39 06 1234567", None, "39", "061234567", "Italy"),
    ("0541234567", "United Arab Emirates", None, "0541234567", None)])
def test_phone_numbers_are_split(number, home, code, national, country):
    got = phones.split(number, home)
    assert (got["code"], got["national"], got["country"]) == (code, national, country)


@pytest.mark.parametrize("label, value", [
    ("Nombre completo", "Sam Sample"), ("País", "United Arab Emirates"), ("Número de teléfono", "+971501234567"), ("Prénom", "Sam"), ("Nachname", "Sample"),
    ("E-Mail-Adresse", "sam@example.com"), ("Cidade", "Dubai"), ("Kündigungsfrist", "1 month"), ("Achternaam", "Sample")])
def test_basics_in_other_languages(label, value):
    assert ask(label) == value


@pytest.mark.parametrize("label", ["Acepto la política de privacidad", "Ich stimme der Datenschutzerklärung zu", "J'accepte les conditions", "Género", "Date de naissance", "Staatsangehörigkeit", "¿Necesitas visado?", "Haben Sie eine Arbeitserlaubnis?"])
def test_consent_and_personal_questions_in_other_languages_are_left(label):
    got = answers.answer(field(label), ME, {}, {"location": "Dubai", "company": "Acme"})
    assert got["value"] is None and got["why"]


def test_time_zone_only_when_the_country_has_one():
    zones = ["Asia/Kolkata", "Asia/Dubai (GMT+4)", "America/New_York"]
    assert ask("Timezone", zones) == "Asia/Dubai (GMT+4)"
    assert ask("Timezone", zones, details={**ME, "country": "United States"}) is None


def test_details_win_over_a_kept_phone_number_and_unclear_names_are_ignored():
    saved = {"phone number|": "971501234567", "search|": "+971 AE"}
    assert ask("Phone number", saved=saved) == "+971501234567"
    assert ask("Search", saved=saved) is None


def test_kept_answers_go_where_they_belong(client):
    keep = [{**field("Current company"), "value": "Tide Works"}, {**field("Phone number"), "value": "1"}, {**field("Search"), "value": "x"}, {**field("Favourite tide?"), "value": "High"}]
    got = client.post("/apply/remember", json={"page": {"url": "https://jobs.test/1"}, "answers": keep}).get_json()
    assert (got["kept"], got["in_details"]) == (2, 1)
    page = client.get("/details").get_json()
    assert page["details"]["employer"] == "Tide Works" and [a["label"] for a in page["answers"]] == ["Favourite tide?"]


def test_a_field_the_person_pointed_at_comes_back_on_that_site_only(client):
    place = {"selector": "#odd", "label": "Tide", "value": "High"}
    client.post("/apply/remember", json={"page": {"url": "https://jobs.test/1"}, "answers": [], "place": place})
    def places(url):
        return client.post("/apply/answers", json={"page": {"url": url}, "fields": [field("First name")]}).get_json()["places"]
    assert places("https://jobs.test/2") == [place] and places("https://other.test/2") == []


def test_reports_hold_no_answers_and_go_with_the_details(client):
    report = {"host": "jobs.test", "status": "filled in", "fields": [{"label": "Hi Sam, your phone", "state": "filled", "why": 'The closest choice to "LinkedIn"', "html": "<b>+971 50 123 4567</b> sam@example.com My_CV (1)...pdfremove"}]}
    assert client.post("/apply/report", json={"id": "abcdef123456", "report": report}).status_code == 200
    assert client.post("/apply/report", json={"id": "abcdef123456", "report": report}).status_code == 200
    files = list((config.DB_PATH.parent / "forms").glob("*.json"))
    text = files[0].read_text(encoding="utf-8")
    assert len(files) == 1 and "your phone" in text
    assert not any(x in text for x in ("Sam", "sam@", "4567", "LinkedIn", "My_CV"))
    assert client.post("/apply/report", json={"id": "../../evil", "report": report}).status_code == 400
    client.delete("/resume")
    assert not list((config.DB_PATH.parent / "forms").glob("*.json"))


def test_what_the_resume_showed_is_kept_for_other_browsers(client):
    with db.connect() as conn:
        db.save_read(conn, {"skills": ["Python"], "job_titles": [], "months": 12, "stamp": "a"})
    assert client.get("/resume/read").get_json()["read"]["skills"] == ["Python"]
    client.delete("/resume")
    assert client.get("/resume/read").get_json()["read"] is None
