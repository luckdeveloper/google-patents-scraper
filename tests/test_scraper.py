from pathlib import Path

from scraper import build_parser, collect_ids, scrape_patent_to_file

# Minimal but VALID page for the REAL parser: title from DC.title meta, abstract
# present. Claims/description are optional (empty ok).
VALID_HTML = (
    '<html><head><meta name="DC.title" content="TITLE X"/>'
    '<meta name="DC.date"/><meta name="DC.date.issued"/></head><body>'
    '<section itemprop="abstract"><div itemprop="content">Abs text</div></section>'
    "</body></html>"
)


def test_collect_ids_from_list_file(tmp_path):
    f = tmp_path / "ids.txt"
    f.write_text("# comment\n\nUS10656857B2\nUS11061569B2\n", encoding="utf-8")
    assert collect_ids([], str(f)) == ["US10656857B2", "US11061569B2"]


def test_collect_ids_positional_plus_file(tmp_path):
    f = tmp_path / "ids.txt"
    f.write_text("US3\n", encoding="utf-8")
    assert collect_ids(["US1", "US2"], str(f)) == ["US1", "US2", "US3"]


def test_scrape_writes_markdown_atomically(tmp_path):
    out_dir = tmp_path / "out"
    result = scrape_patent_to_file(
        "US10656857B2",
        out_dir=str(out_dir),
        html=VALID_HTML,  # inject fixed html, bypass network
    )
    target = out_dir / "US10656857B2.md"
    assert result == target
    assert target.exists()
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# US10656857B2")
    assert "TITLE X" in text
    # no leftover temp file
    assert not (out_dir / "US10656857B2.md.tmp").exists()


def test_build_parser_defaults():
    parser = build_parser()
    ns = parser.parse_args(["--out", "somewhere"])
    assert ns.out == "somewhere"
    assert ns.delay == 0.5
    assert ns.retries == 3
    assert ns.verbose is False
    assert ns.list_file is None
    assert ns.ids == []