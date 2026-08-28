import pytest
from pathlib import Path
from gp_errors import PatentNotFound
from gp_parser import GpParser

FIX = Path(__file__).parent / "fixtures" / "US10656857B2.html"

# Unique CPC codes seen in the fixture's Classifications section, first-seen order.
EXPECTED_CPC_CODES = [
    "G", "G06", "G06F", "G06F3/00", "G06F3/06", "G06F3/0601", "G06F3/0628",
    "G06F3/0638", "G06F3/064", "G06F11/00", "G06F11/07", "G06F11/14",
    "G06F11/1402", "G06F11/1415", "G06F11/1435", "G06F16/00", "G06F16/10",
    "G06F16/13", "G06F16/137", "G06F16/90", "G06F16/901", "G06F16/9014",
    "G06F16/9027", "G06F16/907", "G06F3/0602", "G06F3/061", "G06F3/0614",
    "G06F3/0619", "G06F3/0646", "G06F3/065", "G06F3/0668", "G06F3/067",
    "G06N", "G06N7/00", "G06N7/08", "G06F11/1446", "G06F11/1456",
    "G06F16/18", "G06F16/182", "G06F2201/00", "G06F2201/835", "G06F2201/84",
]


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


def _description_texts(sec):
    """Flatten a section's text list (mixed dict/str items) into plain strings."""
    return [
        item["text"] if isinstance(item, dict) else item
        for item in sec.get("text", [])
    ]


def test_description_sections(data):
    joined = " ".join(
        " ".join(_description_texts(sec))
        for sec in data.description_sections if sec.get("text")
    )
    all_headings = " ".join(s.get("heading", "") for s in data.description_sections)
    assert "TECHNICAL FIELD" in all_headings or "TECHNICAL FIELD" in joined
    assert "BACKGROUND" in all_headings or "BACKGROUND" in joined


def test_description_paragraphs_preserve_numbers(data):
    """Each numbered description paragraph must carry its serial in `num`."""
    nums = []
    for sec in data.description_sections:
        for item in sec.get("text", []):
            if isinstance(item, dict) and item.get("num"):
                nums.append(item["num"])
    assert "0001" in nums            # TECHNICAL FIELD's first paragraph (p-0002)
    assert "0002" in nums            # BACKGROUND's first paragraph (p-0003)
    assert "0027" in nums            # last description paragraph (p-0028)


def test_description_paragraphs_bundled_in_li_preserve_numbers():
    """A1-application layout (paragraphs wrapped in <li><para-num/>...<div
    class=description-line>) must still preserve the num attribute."""
    html = (
        '<html><head><meta charset="utf-8"></head><body>'
        '<meta name="DC.title" content="T"><section itemprop="abstract">'
        '<div itemprop="content">x</div></section>'
        '<section itemprop="description"><div itemprop="content">'
        '<div class="description">'
        "<heading>BACKGROUND</heading>"
        "<li><para-num num=\"[0002]\"></para-num>"
        '<div class="description-line" id="p-0003" num="0002">Scalability is valuable.</div></li>'
        "<li><para-num num=\"[0003]\"></para-num>"
        '<div class="description-line" id="p-0004" num="0003">Scale-out storage grows.</div></li>'
        '</div></div></section></body></html>'
    )
    d = GpParser("US20230118947A1").parse(html)
    secs = [s for s in d.description_sections if s.get("heading") == "BACKGROUND"]
    assert secs
    texts = [it for it in secs[0]["text"] if isinstance(it, dict)]
    nums = [it["num"] for it in texts]
    bodies = [it["text"] for it in texts]
    assert nums == ["0002", "0003"]
    assert "In storage" not in " ".join(bodies)  # none lost


def test_cpc_codes_from_fixture(data):
    assert data.cpc_codes == EXPECTED_CPC_CODES


def test_ipc_codes_empty_for_fixture(data):
    # The fixture only carries CPC classifications; no IPC leaves (IsCPC absent)
    # are present, so ipc_codes is expected to be empty.
    assert data.ipc_codes == []


def test_blocked_page_raises_patent_not_found():
    html = (
        '<html><head><meta charset="utf-8"></head>'
        "<body>captcha</body></html>"
    )
    with pytest.raises(PatentNotFound):
        GpParser("US10656857B2").parse(html)