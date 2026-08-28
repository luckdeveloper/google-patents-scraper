# Google Patents Scraper

Command-line tool that extracts patent documents from [Google Patents](https://patents.google.com) and converts them into English Markdown files. Supports single patents or batch fetching from a list file.

## Features

- **Original English text** — downloads each patent's full document (bibliographic info, abstract, claims, and numbered description) as readable Markdown
- **Preserves paragraph serials** — each description paragraph keeps its `[0002]`‑style number
- **Single or batch** — pass patent IDs as arguments or load them from a file
- **Resilient fetching** — per-request delay, rate-limit handling, retries with exponential backoff, and a 30 s timeout
- **Batch-safe** — one failed patent never aborts the run; success/failure is summarized at the end
- **Atomic writes** — output is written to a temp file then renamed, so a crash never leaves a half-written `.md`
- **Validated patent IDs** — IDs are strictly validated before any path is built, blocking path traversal
- **Clean pure-text output** — no rendered HTML, figure markup, or empty tags; just the document text

## Example output

```markdown
# US10656857B2 - Storage system indexed using persistent metadata structures

## Patent Bibliographic Information

| Field | Value |
|---|---|
| Inventors | Renen Hallak |
| Assignee | Vast Data Ltd |
| Application # | US16/002,804 |
| Filed | 2018-06-07 |
| Publication date | 2020-05-19 |
| Grant date | 2020-05-19 |
| IPC / CPC | G06F, G06F3/06, ... |

## Abstract

A storage system. The storage system includes: a data store including a plurality of data blocks; ...

## Claims

1. A storage system, comprising: ...
2. The system of claim 1, ...

## Detailed Description

### BACKGROUND

[0002]
Distributed file systems store data on remote servers that are accessible to users via networks. ...
[0003]
Distributed file systems can store large amounts of data across different storage systems. ...
```

## Installation

Requires **Python 3.9+**.

```bash
pip install -r requirements.txt
```

## Usage

Fetch one or more patents by ID into an output directory:

```bash
python scraper.py US10656857B2 US20230118947A1 --out ./output
```

Fetch a whole batch from a file (**one patent ID per line**; lines starting with `#` are comments, blank lines are ignored):

```bash
python scraper.py --list patents.txt --out ./output
```

`patents.txt`:

```
# batch from the Q3 report
US10656857B2
US20230118947A1
US12189482B1
```

### Options

| Option | Description | Default |
|---|---|---|
| `ids ...` | One or more patent IDs (e.g. `US10656857B2`) | — |
| `--list FILE` | Batch file path (one ID per line) | — |
| `--out DIR` | Output directory (created if missing) | **required** |
| `--delay DELAY` | Seconds between requests (polite rate limiting) | `0.5` |
| `--retries RETRIES` | Retries per request | `3` |
| `-v, --verbose` | Print per-patent progress and failure details | off |

## How it works

The tool is split into layered, independently testable modules:

| Module | Responsibility |
|---|---|
| [gp_fetcher.py](gp_fetcher.py) | HTTP layer — rate limiting, retries, timeouts, forced UTF‑8 decoding |
| [gp_parser.py](gp_parser.py) | HTML parsing into a structured `GPData` object (BeautifulSoup/lxml) |
| [gp_markdown.py](gp_markdown.py) | Renders `GPData` into Markdown |
| [scraper.py](scraper.py) | CLI orchestrator — argument handling, batch loop, atomic file writes |
| [gp_errors.py](gp_errors.py) | Exception hierarchy |

## Error handling

All expected failures raise a typed exception under a common `GPError` base, so callers can distinguish recoverable from fatal errors:

- `FetchError` — `HTTPStatusError`, `RetryExhaustedError`, network failures
- `ParseError` — `PatentNotFound` (blocked pages / invalid IDs), `FieldMissingError`
- `InvalidPatentIdError` — malformed ID rejected before any network or filesystem access

In batch mode each patent is isolated: a 404, a rate limit that exhausts retries, or an unexpected `OSError` reports that single patent as failed and the rest of the batch continues. An exit code of `1` is returned if any patent failed.

## Development

Run the test suite with pytest:

```bash
python -m pytest
```

All tests are unit tests and run offline against a stored fixture HTML ([tests/fixtures/US10656857B2.html](tests/fixtures/US10656857B2.html)) — no network access needed.