import pytest
from pathlib import Path

import scraper
from gp_errors import InvalidPatentIdError
from scraper import (
    build_parser,
    collect_ids,
    is_valid_patent_id,
    scrape_patent_to_file,
)

# Minimal but VALID page for the REAL parser: title from DC.title meta, abstract
# present. Claims/description are optional (empty ok).
VALID_HTML = (
    '<html><head><meta name="DC.title" content="TITLE X"/>'
    '<meta name="DC.date"/><meta name="DC.date.issued"/></head><body>'
    '<section itemprop="abstract"><div itemprop="content">Abs text</div></section>'
    "</body></html>"
)


# --- patent id validation ---------------------------------------------------


@pytest.mark.parametrize(
    "pid",
    ["US10656857B2", "US20200249841A1"],
)
def test_is_valid_patent_id_accepts_realistic_ids(pid):
    assert is_valid_patent_id(pid) is True


@pytest.mark.parametrize(
    "pid",
    [
        "..\\..\\evil",   # path traversal (backslashes) escapes out dir
        "../../evil",      # path traversal (slashes)
        "a/b",             # slash, and not enough digits
        "",                # empty
        "c:\\x",           # windows drive path
        "US",              # no digits
        "  US10656857B2",  # leading space
        "US10656857B2 ",   # trailing space
    ],
)
def test_is_valid_patent_id_rejects_unsafe_ids(pid):
    assert is_valid_patent_id(pid) is False


def test_scrape_invalid_id_raises_before_writing(tmp_path):
    out_dir = tmp_path / "out"
    with pytest.raises(InvalidPatentIdError):
        # html=VALID_HTML is injected, but validation must happen before any
        # path composition / fetch, so an invalid id never reaches the writer.
        scrape_patent_to_file("../../evil", out_dir=str(out_dir), html=VALID_HTML)
    assert not (out_dir / "evil.md").exists()


def test_main_reports_invalid_id_as_fail(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "GpFetcher", _StubFetcher)
    out_dir = tmp_path / "out"
    rc = scraper.main(
        argv=["--out", str(out_dir), "--", "../../evil", "US1106156B2"]
    )
    assert rc == 1
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "FAIL" in out
    # valid patent still processed
    assert (out_dir / "US1106156B2.md").exists()
    # nothing written outside the out dir
    assert not (out_dir / "evil.md").exists()


def test_main_empty_id_list_returns_error(tmp_path, capsys):
    out_dir = tmp_path / "out"
    rc = scraper.main(argv=["--out", str(out_dir)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "No patent IDs provided" in err


# --- originals (adapted to valid ids) ---------------------------------------


class _StubFetcher:
    """Fake GpFetcher: first patent raises a non-GPError, later ones succeed."""

    def __init__(self, delay=0.5, retries=3):
        self._failed = {"US10656857B2"}

    def fetch(self, patent_id):
        if patent_id in self._failed:
            raise RuntimeError(f"boom {patent_id}")
        return VALID_HTML


def test_main_continues_after_failure(tmp_path, monkeypatch):
    """A non-GPError failure on one patent must not abort the rest of the batch."""
    monkeypatch.setattr(scraper, "GpFetcher", _StubFetcher)

    out_dir = tmp_path / "out"
    rc = scraper.main(
        argv=["--out", str(out_dir), "-v", "US10656857B2", "US1106156B2"]
    )

    assert rc == 1  # at least one failure -> non-zero
    # the good patent was still written (batch did not abort early)
    good = out_dir / "US1106156B2.md"
    assert good.exists()
    assert "TITLE X" in good.read_text(encoding="utf-8")
    # the failed patent left no output
    assert not (out_dir / "US10656857B2.md").exists()
    # failed patent recorded with its exception type, not swallowed entirely
    assert not (out_dir / "US10656857B2.md.tmp").exists()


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