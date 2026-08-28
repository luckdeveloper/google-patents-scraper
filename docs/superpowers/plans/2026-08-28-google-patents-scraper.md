# Google Patents 专利抓取工具 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 从 Google Patents 提取专利全文为**英文原文 markdown**，支持命令行传入单/多专利 ID。

**Architecture:** 三层结构——`gp_fetcher`(网络层,requests+重试+限速)、`gp_parser`(解析层,BeautifulSoup 抽取为 `GPData` dataclass)、`gp_markdown`(渲染层,结构化数据→markdown)。`scraper.py` 负责 CLI 参数解析与批次编排，`gp_errors.py` 提供统一异常层级。输出用「临时文件+rename」保证原子写入。

**Tech Stack:** Python 3, `requests`, `beautifulsoup4`, `lxml`, `pytest`

**已验证的页面结构** (基于 `https://patents.google.com/patent/US10656857B2/en` 实测):
- 标题: `<meta name="DC.title" content="...">`
- 摘要: `<section itemprop="abstract"><div itemprop="content">text</div>`
- 公开号/申请号/日期: `<dl><dt>Label</dt><dd itemprop="...">value</dd></dl>`
- 公开日期: `<time itemprop="publicationDate" datetime="YYYY-MM-DD">`
- 申请日期: `<time itemprop="filingDate" datetime="YYYY-MM-DD">`
- 发明人: 多个 `dd[itemprop="inventor"]`
- 申请人: 单个 `dd[itemprop="assigneeCurrent"]`
- 权利要求: 12 个 `<div id="CLM-xxxxx" num="xxxxx" class="claim">`
- 说明书: `<section itemprop="description"><div itemprop="content">` 下的多个 `p.description-paragraph`，段落内以全大写短句(如 `TECHNICAL FIELD`)标注分节
- 专利 ID: 由调用方传入并用于构造 URL `/patent/{id}/en`，不依赖页面

---

### Task 1: 初始化项目结构与配置

**Files:**
- Create: `requirements.txt`
- Create: `pytest.ini`
- Create: `.gitignore`

- [ ] **Step 1: 创建配置文件**

```txt
# requirements.txt
requests==2.32.*
beautifulsoup4>=4.12
lxml>=5.0
pytest>=8.0
```

```ini
# pytest.ini
[pytest]
testpaths = tests
addopts = -q
```

```
# .gitignore
__pycache__/
*.pyc
.env
sample.html
```

- [ ] **Step 2: 提交**

```bash
git add requirements.txt pytest.ini .gitignore
git commit -m "chore: bootstrap project structure"
```

---

### Task 2: 异常层级 `gp_errors.py`

**Files:**
- Create: `gp_errors.py`
- Test: `tests/test_errors.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_errors.py
from gp_errors import (
    GPError,
    FetchError,
    HTTPStatusError,
    NetworkRequestError,
    RetryExhaustedError,
    ParseError,
    PatentNotFound,
    FieldMissingError,
)


def test_exception_hierarchy():
    assert issubclass(HTTPStatusError, FetchError)
    assert issubclass(NetworkRequestError, FetchError)
    assert issubclass(RetryExhaustedError, FetchError)
    assert issubclass(PatentNotFound, ParseError)
    assert issubclass(FieldMissingError, ParseError)
    assert issubclass(FetchError, GPError)
    assert issubclass(ParseError, GPError)
    assert issubclass(GPError, Exception)


def test_http_error_holds_status_and_url():
    e = HTTPStatusError("too many requests", 429, "http://x")
    assert e.status_code == 429
    assert e.url == "http://x"


def test_field_missing_holds_field_name():
    e = FieldMissingError("abstract")
    assert e.field == "abstract"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `python -m pytest tests/test_errors.py -v`
Expected: `ModuleNotFoundError: No module named 'gp_errors'`

- [ ] **Step 3: 实现异常层级**

```python
# gp_errors.py
class GPError(Exception):
    """工具内所有自定义异常的基类。"""


class FetchError(GPError):
    """网络层失败。"""


class HTTPStatusError(FetchError):
    """页面返回非 200 状态码。"""

    def __init__(self, message: str, status_code: int, url: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class NetworkRequestError(FetchError):
    """连接级失败(超时、DNS、SSL 等)。非重试性结构错误，供上层识别。"""


class RetryExhaustedError(FetchError):
    """重试耗尽后仍失败。"""


class ParseError(GPError):
    """解析层失败。"""


class PatentNotFound(ParseError):
    """请求页有效但未找到对应专利内容(可能被反爬拦截)。"""


class FieldMissingError(ParseError):
    """关键字段在页面中缺失。"""

    def __init__(self, field: str, message: str = ""):
        super().__init__(message or f"Missing required field: {field}")
        self.field = field


class RenderError(GPError):
    """markdown 渲染层失败。"""
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `python -m pytest tests/test_errors.py -v`
Expected: PASS，3 passed

- [ ] **Step 5: 提交**

```bash
git add gp_errors.py tests/test_errors.py
git commit -m "feat: add custom exception hierarchy"
```

---

### Task 3: 网络层 `gp_fetcher.py`

**Files:**
- Create: `gp_fetcher.py`
- Test: `tests/test_fetcher.py`

**说明:** 从专利 ID 构造 URL，携带真实 UA，`delay` 秒限速(每次请求前 sleep)，失败按 `retries` 次指数退避重试。可重试状态码 `{429, 403, 500, 502, 503, 504}`；连接异常重试。404 等其余状态直接抛 `HTTPStatusError`。重试耗尽抛 `RetryExhaustedError`。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_fetcher.py
import time
from unittest import mock

import pytest
import requests

from gp_fetcher import GpFetcher
from gp_errors import HTTPStatusError, RetryExhaustedError


def make_resp(status=200, text="<html>ok</html>"):
    r = requests.Response()
    r.status_code = status
    r._content = text.encode("utf-8")
    r.url = "http://patents.google.com/patent/X/en"
    return r


def test_url_built_from_id():
    f = GpFetcher()
    assert f.build_url("US10656857B2") == \
        "https://patents.google.com/patent/US10656857B2/en"


def test_retries_on_429_then_succeeds():
    f = GpFetcher(retries=3, delay=0.0)
    responses = [make_resp(429), make_resp(429), make_resp(200, "<html>yes</html>")]
    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        return responses.pop(0)

    with mock.patch.object(f.session, "get", side_effect=fake_get):
        html = f.fetch("US10656857B2")

    assert html == "<html>yes</html>"
    assert len(calls) == 3


def test_raises_after_retries_exhausted_on_connection_error():
    f = GpFetcher(retries=2, delay=0.0)
    with mock.patch.object(
        f.session, "get", side_effect=requests.ConnectionError("boom")
    ):
        with pytest.raises(RetryExhaustedError):
            f.fetch("US10656857B2")


def test_non_retryable_404_raises_http_status():
    f = GpFetcher(retries=3, delay=0.0)
    with mock.patch.object(f.session, "get", return_value=make_resp(404, "")):
        with pytest.raises(HTTPStatusError) as exc_info:
            f.fetch("US1111111A")
    assert exc_info.value.status_code == 404


def test_rate_limit_enforces_minimum_delay():
    f = GpFetcher(delay=0.15)
    start = time.monotonic()
    f._sleep_before_request()
    assert time.monotonic() - start >= 0.14
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `python -m pytest tests/test_fetcher.py -v`
Expected: `ModuleNotFoundError: No module named 'gp.gp_fetcher'`（因测试用 `from gp.gp_fetcher import ...`）

> 关于包结构：`tests` 需要能 import 顶层模块。可在项目根建 `gp/__init__.py` 将 fetcher/parser/markdown 放入 `gp/` 包，或直接放置顶层模块。为简洁，本计划将源码放**项目根目录**（`gp_fetcher.py` 顶层）。对应将测试中的导入改为 `from gp_fetcher import GpFetcher`。实施者保持导入与文件位置一致即可。

- [ ] **Step 3: 实现 `gp_fetcher.py`**

```python
# gp_fetcher.py
import time

import requests

from gp_errors import RetryExhaustedError, HTTPStatusError

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
BASE_URL = "https://patents.google.com/patent/{id}/en"
RETRYABLE_STATUSES = {429, 403, 500, 502, 503, 504}


class GpFetcher:
    """对 Google Patents 发起 HTTP 请求，带限速与重试。"""

    def __init__(self, delay: float = 0.5, retries: int = 3,
                 user_agent: str = DEFAULT_UA):
        self.delay = delay
        self.retries = retries
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent})

    def build_url(self, patent_id: str) -> str:
        return BASE_URL.format(id=patent_id)

    def _sleep_before_request(self):
        time.sleep(self.delay)

    def fetch(self, patent_id: str) -> str:
        url = self.build_url(patent_id)
        for attempt in range(self.retries + 1):
            self._sleep_before_request()
            try:
                resp = self.session.get(url, timeout=30)
            except requests.RequestException as exc:
                if attempt == self.retries:
                    raise RetryExhaustedError(
                        f"network failure after {self.retries} retries: {exc}"
                    ) from exc
                time.sleep(self.delay * (2 ** attempt))
                continue

            if resp.status_code == 200:
                return resp.text

            if resp.status_code in RETRYABLE_STATUSES and attempt < self.retries:
                time.sleep(self.delay * (2 ** attempt))
                continue

            raise HTTPStatusError(
                f"HTTP {resp.status_code} for {url}",
                resp.status_code, url,
            )

        raise RetryExhaustedError(f"unexpected exit for {url}")
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `python -m pytest tests/test_fetcher.py -v`
Expected: 全部通过（实现用 `from gp_fetcher import GpFetcher`，测试同步）。若测试仍引用 `gp.gp_fetcher`，实施者统一改为顶层导入。

- [ ] **Step 5: 真实专利冒烟测试**

```bash
python -c "
from gp_fetcher import GpFetcher
html = GpFetcher(delay=0.5).fetch('US10656857B2')
assert 'itemprop=\"abstract\"' in html
print('SMOKE OK', len(html))
"
```
Expected: `SMOKE OK <数字>`

- [ ] **Step 6: 提交**

```bash
git add gp_fetcher.py tests/test_fetcher.py
git commit -m "feat: add network fetcher with retry and rate limit"
```

---

### Task 4: 解析层 `gp_parser.py`

**Files:**
- Create: `gp_parser.py`
- Create: `tests/fixtures/US10656857B2.html`
- Test: `tests/test_parser.py`

- [ ] **Step 1: 放入 fixture**

```bash
mkdir -p tests/fixtures
cp sample.html tests/fixtures/US10656857B2.html
```

- [ ] **Step 2: 写失败测试**

```python
# tests/test_parser.py
from pathlib import Path

import pytest

from gp_parser import GPData, GpParser

FIX = Path(__file__).parent / "fixtures" / "US10656857B2.html"


@pytest.fixture
def data():
    html = FIX.read_text(encoding="utf-8")
    return GpParser("US10656857B2").parse(html)


def test_title(data):
    assert data.title == "Storage system indexed using persistent metadata structures"


def test_inventors(data):
    assert "Renen Hallak" in data.inventors
    assert "Vast Data Ltd" in data.assignee


def test_application_number(data):
    assert data.application_number == "US16/002,804"


def test_dates(data):
    assert data.application_date == "2018-06-07"
    assert data.publication_date == "2020-05-19"


def test_abstract(data):
    assert data.abstract.startswith("A storage system")


def test_claims(data):
    assert len(data.claims) == 12
    assert data.claims[0].lstrip().startswith("1.")


def test_description_sections(data):
    joined = "\n".join(s["text"] for s in data.description_sections if s.get("text"))
    assert "TECHNICAL FIELD" in joined
    assert "BACKGROUND" in joined
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `python -m pytest tests/test_parser.py -v`
Expected: `ModuleNotFoundError: No module named 'gp_parser'`

- [ ] **Step 4: 实现 `gp_parser.py`**

```python
# gp_parser.py
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from gp_errors import FieldMissingError

# 说明书内联分节标题关键词(全大写短句)
SECTION_HEADINGS = {
    "TECHNICAL FIELD", "BACKGROUND", "SUMMARY", "BRIEF SUMMARY",
    "SUMMARY OF THE INVENTION", "BRIEF DESCRIPTION OF THE DRAWINGS",
    "DESCRIPTION OF THE RELATED ART", "DETAILED DESCRIPTION",
}


@dataclass
class GPData:
    id: str
    title: str = ""
    inventors: list = field(default_factory=list)
    assignee: str = ""
    application_number: str = ""
    application_date: str = ""
    publication_date: str = ""
    grant_date: str = ""
    priority_date: str = ""
    abstract: str = ""
    claims: list = field(default_factory=list)
    description_sections: list = field(default_factory=list)
    figures: list = field(default_factory=list)


class GpParser:
    """从 Google Patents HTML 抽取结构化字段。"""

    def __init__(self, patent_id: str):
        self.patent_id = patent_id

    def parse(self, html: str) -> GPData:
        soup = BeautifulSoup(html, "lxml")
        data = GPData(id=self.patent_id)
        data.title = self._title(soup)
        data.inventors = self._inventors(soup)
        data.assignee = self._assignee(soup)
        data.application_number = self._meta_dd("Application number", soup)
        data.application_date = self._time_value("filingDate", soup)
        data.publication_date = self._time_value("publicationDate", soup)
        data.priority_date = self._meta_dd("Priority date", soup)
        data.grant_date = self._grant_date(soup)
        data.abstract = self._abstract(soup)
        data.claims = self._claims(soup)
        data.description_sections = self._description(soup)
        return data

    # ---- 基础取值 ----

    def _title(self, soup):
        m = soup.find("meta", attrs={"name": "DC.title"})
        if m and m.get("content"):
            return m["content"].strip()
        h = soup.find("h1")
        if h:
            return h.get_text(strip=True)
        raise FieldMissingError("title")

    def _inventors(self, soup):
        return [dd.get_text(" ", strip=True)
                for dd in soup.select("dd[itemprop=inventor]")]

    def _assignee(self, soup):
        dd = soup.select_one("dd[itemprop=assigneeCurrent]")
        return dd.get_text(" ", strip=True) if dd else ""

    def _time_value(self, prop, soup):
        el = soup.find("time", attrs={"itemprop": prop})
        if el:
            return el.get("datetime") or el.get_text(strip=True) or ""
        return ""

    def _meta_dd(self, label, soup):
        for dl in soup.find_all("dl"):
            for dt, dd in zip(dl.find_all("dt", recursive=False),
                              dl.find_all("dd", recursive=False)):
                if dt.get_text(" ", strip=True).strip().lower() == label.strip().lower():
                    return dd.get_text(" ", strip=True).strip()
        return ""

    def _grant_date(self, soup):
        # 已授权专利(如 B 类)在目录区含 grant date 徽标；未匹配则返回空
        g = soup.find(attrs={"itemprop": "grantDate"})
        return (g.get("datetime") or g.get_text(strip=True) or "") if g else ""

    # ---- 摘要 ----

    def _abstract(self, soup):
        sec = soup.find("section", attrs={"itemprop": "abstract"})
        if not sec:
            raise FieldMissingError("abstract")
        content = sec.find("div", attrs={"itemprop": "content"})
        if not content:
            raise FieldMissingError("abstract")
        return content.get_text(" ", strip=True)

    # ---- 权利要求 ----

    def _claims(self, soup):
        sec = soup.find("section", attrs={"itemprop": "claims"})
        if not sec:
            return []
        claims = []
        for div in sec.find_all("div", class_="claim"):
            if not (div.get("id") or "").startswith("CLM"):
                continue
            text = div.get_text(" ", strip=True)
            if text:
                claims.append(text)
        return claims

    # ---- 说明书：按内联标题分节 ----

    def _description(self, soup):
        sec = soup.find("section", attrs={"itemprop": "description"})
        if not sec:
            return []
        content = sec.find("div", attrs={"itemprop": "content"})
        if not content:
            return []
        sections = []
        current = {"heading": "", "text": []}
        for p in content.find_all("p"):
            t = p.get_text(" ", strip=True)
            if not t:
                continue
            key = t.upper()
            if key in SECTION_HEADINGS:
                if current["text"]:
                    sections.append(current)
                current = {"heading": t, "text": []}
            elif len(key) < 60 and key.isupper() and " " in key.strip():
                # 未知但形如分节标题
                if current["text"]:
                    sections.append(current)
                current = {"heading": t, "text": []}
            else:
                current["text"].append(t)
        if current["heading"] or current["text"]:
            sections.append(current)
        return sections


def _looks_like_heading(text):  # 供单测可选使用
    key = text.strip().upper()
    return key in SECTION_HEADINGS or (
        len(key) < 60 and key.isupper() and " " in key
    )
```

- [ ] **Step 5: 运行测试并修复**

Run: `python -m pytest tests/test_parser.py -v`
Expected: PASS
若个别断言与实际 fixture 略有出入（如 section 标题粒度），调整测试期望值，但**不得弱化**字段抽取要求（含权利要求数与标题）。

- [ ] **Step 6: 提交**

```bash
git add gp_parser.py tests/test_parser.py tests/fixtures/
git commit -m "feat: add html parser producing structured patent data"
```

---

### Task 5: 渲染层 `gp_markdown.py`

**Files:**
- Create: `gp_markdown.py`
- Test: `tests/test_markdown.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_markdown.py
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
        abstract="A storage system.",
        claims=["1. A storage system, comprising:",
                "2. The system of claim 1, further comprising means."],
        description_sections=[{"heading": "DETAILED DESCRIPTION", "text": ["Para."]}],
    )


def test_header():
    md = render_markdown(sample_patent())
    assert md.startswith("# US10656857B2 - Storage system indexed")
    assert "## Abstract" in md
    assert "## Claims" in md
    assert "## Detailed Description" in md


def test_table_escapes_pipes():
    assert _escape_cell("a|b") == "a\\|b"
    assert _escape_cell("a\nb") == "a b"


def test_claims_and_description_render():
    md = render_markdown(sample_patent())
    assert "1. A storage system" in md
    assert "Para." in md
    assert "### DETAILED DESCRIPTION" in md


def test_no_crash_on_empty_fields():
    p = GPData(id="X", title="", abstract="", claims=[], description_sections=[])
    md = render_markdown(p)
    assert "X - " in md
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `python -m pytest tests/test_markdown.py -v`
Expected: `ModuleNotFoundError: No module named 'gp_markdown'`

- [ ] **Step 3: 实现 `gp_markdown.py`**

```python
# gp_markdown.py
from gp_parser import GPData


def _escape_cell(text: str) -> str:
    """转义 markdown 表格单元格里的 | 和换行。"""
    return (text or "").replace("|", "\\|").replace("\n", " ").replace("\r", "")


def _bibliography(data: GPData) -> list:
    rows = [
        ("Inventors", ", ".join(data.inventors)),
        ("Assignee", data.assignee),
        ("Application #", data.application_number),
        ("Filed", data.application_date),
        ("Publication date", data.publication_date),
    ]
    if data.grant_date:
        rows.append(("Grant date", data.grant_date))
    if data.priority_date:
        rows.append(("Priority date", data.priority_date))
    return rows


def _render_claims(claims) -> str:
    return "\n\n".join(c for c in claims)


def render_markdown(data: GPData) -> str:
    lines = []
    lines.append(f"# {data.id} - {data.title}")
    lines.append("")

    lines.append("## Patent Bibliographic Information")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    for field, value in _bibliography(data):
        lines.append(f"| {_escape_cell(field)} | {_escape_cell(value)} |")
    lines.append("")

    lines.append("## Abstract")
    lines.append(data.abstract if data.abstract else "_No abstract._")
    lines.append("")

    lines.append("## Claims")
    lines.append(_render_claims(data.claims) if data.claims else "(No claims.)")
    lines.append("")

    lines.append("## Detailed Description")
    if not data.description_sections:
        lines.append("(No description.)")
    else:
        for sec in data.description_sections:
            heading = sec.get("heading") or ""
            if heading:
                lines.append(f"### {heading}")
            for para in sec.get("text") or []:
                lines.append(para)
    return "\n".join(lines)
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `python -m pytest tests/test_markdown.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add gp_markdown.py tests/test_markdown.py
git commit -m "feat: add markdown renderer"
```

---

### Task 6: CLI 编排 `scraper.py`

**Files:**
- Create: `scraper.py`
- Test: `tests/test_scraper.py`

**说明:** 支持两类 ID 输入（位置参数多 ID / `--list` 文件）、`--out`（必填）、`--delay`、`--retries`、`-v`。逐专利处理，单条失败不中断，结束打印 Summary，返回码 `0` 全成功 / `1` 有失败。写入用「临时文件 + `os.replace`」原子替换。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_scraper.py
import os
from pathlib import Path

from scraper import collect_ids, scrape_patent_to_file


def test_collect_ids_from_list_file(tmp_path):
    f = tmp_path / "ids.txt"
    f.write_text("# comment\n\nUS10656857B2\nUS11061569B2\n", encoding="utf-8")
    assert collect_ids([], str(f)) == ["US10656857B2", "US11061569B2"]


def test_scrape_writes_markdown_atomically(tmp_path):
    out_dir = tmp_path / "out"
    scrape_patent_to_file(
        "US10656857B2",
        out_dir=str(out_dir),
        html="<html/>",   # 注入固定 html，绕过网络
    )
    target = out_dir / "US10656857B2.md"
    assert target.exists()
    assert target.read_text(encoding="utf-8").startswith("# US10656857B2")
    # 不存在遗留临时文件
    assert not (out_dir / "US10656857B2.md.tmp").exists()
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `python -m pytest tests/test_scraper.py -v`
Expected: `ModuleNotFoundError: No module named 'scraper'`

- [ ] **Step 3: 实现 `scraper.py`**

```python
# scraper.py
import argparse
import os
from pathlib import Path

from gp_errors import GPError
from gp_fetcher import GpFetcher
from gp_markdown import render_markdown
from gp_parser import GpParser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="scraper.py",
        description="从 Google Patents 提取专利为英文 markdown",
    )
    p.add_argument("ids", nargs="*", help="一个或多个专利 ID，如 US10656857B2")
    p.add_argument("--list", dest="list_file",
                   help="批量 ID 文件（每行一个，# 开头为注释）")
    p.add_argument("--out", required=True, help="输出目录（自动创建）")
    p.add_argument("--delay", type=float, default=0.5, help="请求间隔秒")
    p.add_argument("--retries", type=int, default=3, help="最大重试次数")
    p.add_argument("-v", "--verbose", action="store_true", help="详细日志")
    return p


def collect_ids(ids, list_file=None) -> list:
    result = list(ids)
    if list_file:
        for line in Path(list_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                result.append(line)
    return result


def scrape_patent_to_file(patent_id, out_dir, *,
                          html=None, fetcher=None, parser=None) -> Path:
    """抓取单专利并原子写入 <patent_id>.md。返回最终文件路径。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if html is None:
        fetcher = fetcher or GpFetcher()
        html = fetcher.fetch(patent_id)

    parser = parser or GpParser(patent_id)
    data = parser.parse(html)
    md = render_markdown(data)

    final = out_dir / f"{patent_id}.md"
    tmp = out_dir / f"{patent_id}.md.tmp"
    tmp.write_text(md, encoding="utf-8")
    os.replace(tmp, final)  # 原子替换
    return final


def main(argv=None):
    args = build_parser().parse_args(argv)
    ids = collect_ids(args.ids, args.list_file)
    fetcher = GpFetcher(delay=args.delay, retries=args.retries)
    ok = 0
    fails = []
    for pid in ids:
        try:
            scrape_patent_to_file(pid, args.out, fetcher=fetcher)
            ok += 1
            if args.verbose:
                print(f"OK {pid}")
        except GPError as e:
            fails.append((pid, str(e)))
            print(f"FAIL {pid}: {e}")
    print(f"\nSummary: {ok} succeeded, {len(fails)} failed")

    # 兼容测试中 collect_ids 的无 list_file 调用
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

> 说明：`scrape_patent_to_file` 的 `html` 参数用于测试注入，绕过网络。实施时保持签名 `(patent_id, out_dir, *, html=None, fetcher=None, parser=None)` 与测试一致。

- [ ] **Step 4: 运行测试并修复**

Run: `python -m pytest tests/test_scraper.py -v`
Expected: PASS
测试若调用 `collect_ids` 时漏了 `list_file`，请保持测试与签名一致（测试 Step1 用 `collect_ids([], str(f))`）。

- [ ] **Step 5: 真实端到端测试**

```bash
python scraper.py --out ./out US10656857B2 -v
```
Expected: 打印 `OK US10656857B2`，生成 `out/US10656857B2.md`

- [ ] **Step 6: 提交**

```bash
git add scraper.py tests/test_scraper.py
git commit -m "feat: add CLI orchestrator with atomic writes"
```

---

### Task 7: 集成验证与收尾

**Files:** None（验证与 commit）

- [ ] **Step 1: 批量端到端验证**

```bash
# 多 ID 一行
python scraper.py --out /tmp/mdtest US10656857B2 US11061569B2

# 批量列表文件
printf 'US10656857B2\nUS11061569B2\n' > /tmp/ids.txt
python scraper.py --out /tmp/mdtest --list /tmp/ids.txt
```
Expected: 两类命令都把对应专利写成 `<ID>.md`，结束打印 Summary。

- [ ] **Step 2: 全量测试通过**

Run: `python -m pytest -v`
Expected: 所有测试 PASS

- [ ] **Step 3: 清理并提交**

```bash
rm -f sample.html
git add -A
git commit -m "chore: final cleanup after implementation"
git status
```
Expected: status 干净