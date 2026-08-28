import pytest
from pathlib import Path
from gp_parser import GpParser

FIX = Path(__file__).parent / "fixtures" / "US10656857B2.html"


@pytest.fixture
def data():
    html = FIX.read_text(encoding="utf-8")
    return GpParser("US10656857B2").parse(html)


def test_title(data):
    assert data.title == "Storage system indexed using persistent metadata structures"


def test_inventors(data):
    assert "Renen Hallak" in data.inventors
    assert data.assignee == "Vast Data Ltd"


def test_application_number(data):
    assert data.application_number == "US16/002,804"


def test_dates(data):
    assert data.application_date == "2018-06-07"
    assert data.publication_date == "2020-05-19"


def test_grant_date(data):
    assert data.grant_date == "2020-05-19"


def test_abstract(data):
    assert data.abstract.startswith("A storage system")


def test_claims(data):
    assert len(data.claims) >= 12
    assert data.claims[0].lstrip().startswith("1.")


def test_description_sections(data):
    joined = " ".join(" ".join(sec["text"]) for sec in data.description_sections if sec.get("text"))
    all_headings = " ".join(s.get("heading", "") for s in data.description_sections)
    assert "TECHNICAL FIELD" in all_headings or "TECHNICAL FIELD" in joined
    assert "BACKGROUND" in all_headings or "BACKGROUND" in joined