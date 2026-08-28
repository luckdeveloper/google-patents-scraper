from gp_markdown import render_markdown, _escape_cell
from gp_parser import GPData


def sample_patent():
    return GPData(
        id="US10656857B2",
        title="Storage system indexed using persistent metadata",
        inventors=["Renen Hallak"],
        assignee="Vast Data Ltd",
        application_number="US16/002,804",
        application_date="2018-06-07",
        publication_date="2020-05-19",
        grant_date="2020-05-19",
        abstract="A storage system.",
        claims=["1. A storage system, comprising:",
                "2. The system of claim 1, further comprising means."],
        description_sections=[{"heading": "DETAILED DESCRIPTION",
                               "text": ["Para one.", "Para two."]}],
    )


def test_header():
    md = render_markdown(sample_patent())
    assert md.startswith("# US10656857B2 - Storage system indexed")
    assert "## Patent Bibliographic Information" in md
    assert "## Abstract" in md
    assert "## Claims" in md
    assert "## Detailed Description" in md


def test_description_renders_paragraph_numbers():
    """Section text dict items render as a [NNNN] line followed by the body."""
    p = GPData(
        id="x", title="", abstract="", claims=[],
        description_sections=[{
            "heading": "BACKGROUND",
            "text": [{"num": "0002", "text": "In storage systems, there is a need."},
                     {"num": "0003", "text": "As an example, to move file."}],
        }],
    )
    md = render_markdown(p)
    assert "[0002]" in md
    assert "In storage systems, there is a need." in md
    assert "[0003]" in md
    assert "As an example, to move file." in md
    # number precedes its body
    assert md.index("[0002]") < md.index("In storage systems,")
    assert md.index("[0003]") < md.index("As an example,")


def test_table_escapes_pipes():
    assert _escape_cell("a|b") == "a\\|b"
    assert _escape_cell("a\nb") == "a b"


def test_claims_and_description():
    md = render_markdown(sample_patent())
    assert "1. A storage system" in md
    assert "### DETAILED DESCRIPTION" in md
    assert "Para one." in md
    assert "Para two." in md


def test_optional_rows_conditional():
    p = GPData(id="x", title="t", publication_date="d", abstract="a",
               claims=[], description_sections=[])
    md = render_markdown(p)
    assert "| Grant date |" not in md      # no grant_date -> row omitted
    assert "| Priority date |" not in md   # no priority_date -> row omitted
    assert "| IPC / CPC |" not in md       # no codes -> row omitted


def test_ipc_cpc_row_when_codes_exist():
    p = GPData(id="x", title="t", publication_date="d", abstract="a",
               ipc_codes=["G06F", "H04L"], cpc_codes=["G06F3/06", "G06F"],
               claims=[], description_sections=[])
    md = render_markdown(p)
    # combined set is sorted: {"C06F","G06F3/06","G06F","H04L"} -> sorted
    values = ", ".join(sorted(set(p.ipc_codes) | set(p.cpc_codes)))
    assert f"| IPC / CPC | {values} |" in md


def test_empty_fallback_text():
    p = GPData(id="x", title="", abstract="", claims=[], description_sections=[])
    md = render_markdown(p)
    assert "_No abstract._" in md
    assert "(No claims.)" in md
    assert "(No description.)" in md


def test_table_cells_escaped_in_output():
    p = GPData(id="x", title="t", publication_date="d", abstract="a",
               inventors=["A|B"], assignee="X\ny")
    md = render_markdown(p)
    assert r"| A\|B |" in md
    assert "| X y |" in md