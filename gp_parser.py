from dataclasses import dataclass, field
import re

from bs4 import BeautifulSoup

from gp_errors import FieldMissingError, PatentNotFound

_SECTION_HEADINGS = {
    "TECHNICAL FIELD",
    "BACKGROUND",
    "SUMMARY",
    "BRIEF SUMMARY",
    "SUMMARY OF THE INVENTION",
    "BRIEF DESCRIPTION OF THE DRAWINGS",
    "DESCRIPTION OF THE RELATED ART",
    "DETAILED DESCRIPTION",
}

# matches "<ALL-CAPS HEADING> <rest...>" where the leading heading is one of the
# known section headings (used for nodes that bundle heading text with body text).
_HEADING_PREFIX_RE = re.compile(
    r"^\s*(" + "|".join(re.escape(h) for h in sorted(_SECTION_HEADINGS, key=len, reverse=True)) + r")\s+(.+)$"
)


@dataclass
class GPData:
    id: str
    title: str = ""
    inventors: list = field(default_factory=list)
    assignee: str = ""  # single assignee (str)
    application_number: str = ""
    application_date: str = ""
    publication_date: str = ""
    grant_date: str = ""
    priority_date: str = ""
    abstract: str = ""
    claims: list = field(default_factory=list)
    ipc_codes: list = field(default_factory=list)
    cpc_codes: list = field(default_factory=list)
    description_sections: list = field(default_factory=list)
    figures: list = field(default_factory=list)  # intentionally unfilled: forward-compat / optional per spec


class GpParser:
    def __init__(self, patent_id: str):
        self.patent_id = patent_id

    def parse(self, html: str) -> GPData:
        self.soup = BeautifulSoup(html, "lxml")
        self._assert_patent_page()

        ipc_codes, cpc_codes = self._extract_classifications()
        return GPData(
            id=self.patent_id,
            title=self._extract_title(),
            inventors=self._extract_inventors(),
            assignee=self._extract_assignee(),
            application_number=self._extract_application_number(),
            application_date=self._extract_time_field("filingDate"),
            publication_date=self._extract_time_field("publicationDate"),
            grant_date=self._extract_grant_date(),
            priority_date=self._extract_time_field("priorityDate"),
            abstract=self._extract_abstract(),
            claims=self._extract_claims(),
            ipc_codes=ipc_codes,
            cpc_codes=cpc_codes,
            description_sections=self._extract_description_sections(),
        )

    def _assert_patent_page(self) -> None:
        """识别"非专利页"(反爬拦截 / 无效 ID 返回的空壳 HTML)。

        若页面同时缺少标题元信息、摘要区与权利要求区,可判定并非正常专利页,
        按设计将其视为 PatentNotFound 而非缺失字段。
        """
        has_title = self.soup.select_one('meta[name="DC.title"]')
        has_abstract = self.soup.select_one("section[itemprop=abstract]")
        has_claims = self.soup.select_one("section[itemprop=claims]")
        if not has_title and not has_abstract and not has_claims:
            raise PatentNotFound(
                "no patent content found; likely blocked or invalid id"
            )

    def _extract_classifications(self) -> tuple:
        """抽取所有分类代码,按 IsCPC 区分 CPC 与 IPC,去重且保持顺序。

        遍历所有 li[itemprop=classifications],每个节点读 span[itemprop=Code],
        若同一 li 内含 meta[itemprop=IsCPC][content=true] 归入 cpc,否则归入 ipc。
        """
        cpc, ipc = [], []
        for li in self.soup.select("li[itemprop=classifications]"):
            code_el = li.select_one("span[itemprop=Code]")
            code = code_el.get_text(strip=True) if code_el else ""
            if not code:
                continue
            bucket = cpc if li.select_one(
                'meta[itemprop="IsCPC"][content="true"]'
            ) else ipc
            if code not in bucket:
                bucket.append(code)
        return ipc, cpc

    def _extract_title(self) -> str:
        meta = self.soup.select_one('meta[name="DC.title"]')
        if meta and meta.get("content"):
            return meta["content"].strip()
        h1 = self.soup.select_one("h1")
        if h1:
            return h1.get_text(" ", strip=True)
        raise FieldMissingError("title")

    def _extract_inventors(self) -> list:
        return [
            dd.get_text(" ", strip=True)
            for dd in self.soup.select("dd[itemprop=inventor]")
            if dd.get_text(" ", strip=True)
        ]

    def _extract_assignee(self) -> str:
        dd = self.soup.select_one("dd[itemprop=assigneeCurrent]")
        if dd:
            return dd.get_text(" ", strip=True)
        return ""

    def _extract_application_number(self) -> str:
        dd = self.soup.select_one("dd[itemprop=applicationNumber]")
        if dd:
            return dd.get_text(" ", strip=True)
        return self._extract_from_dl("application number")

    def _extract_time_field(self, itemprop: str) -> str:
        el = self.soup.select_one(f'time[itemprop="{itemprop}"]')
        if el is None:
            return ""
        if el.get("datetime"):
            return el["datetime"].strip()
        return el.get_text(" ", strip=True)

    def _extract_grant_date(self) -> str:
        el = self.soup.select_one('meta[itemprop="grantDate"]') or self.soup.select_one(
            '[itemprop="grantDate"]'
        )
        if el is not None:
            if el.get("datetime"):
                return el["datetime"].strip()
            if el.get("content"):
                return el["content"].strip()
            return el.get_text(" ", strip=True)
        # fallback: find the "granted" event and read its date
        for type_el in self.soup.select('[itemprop="type"]'):
            if type_el.get_text(" ", strip=True).lower() != "granted":
                continue
            container = type_el.find_parent("dd") or type_el.parent
            if container is None:
                continue
            time_el = container.select_one('time[itemprop="date"]')
            if time_el is not None:
                if time_el.get("datetime"):
                    return time_el["datetime"].strip()
                return time_el.get_text(" ", strip=True)
        return ""

    def _extract_from_dl(self, label: str) -> str:
        dl = self.soup.select_one("dl")
        if dl is None:
            return ""
        pairs = zip(dl.select("dt"), dl.select("dd"))
        for dt, dd in pairs:
            if dt.get_text(" ", strip=True).lower() == label.lower():
                return dd.get_text(" ", strip=True)
        return ""

    def _extract_abstract(self) -> str:
        section = self.soup.select_one("section[itemprop=abstract]")
        content = self.soup.select_one(
            "section[itemprop=abstract] > div[itemprop=content]"
        )
        if section is None or content is None:
            raise FieldMissingError("abstract")
        return content.get_text(" ", strip=True)

    def _extract_claims(self) -> list:
        section = self.soup.select_one("section[itemprop=claims]")
        if section is None:
            return []
        claims = []
        for el in section.select("div.claim"):
            claim_id = el.get("id", "")
            if not claim_id.startswith("CLM"):
                continue
            text = el.get_text(" ", strip=True)
            if text:
                claims.append(text)
        return claims

    def _iter_description_blocks(self, node, blocks):
        """Flatten the description container into document-ordered blocks.

        Emits ('para', num, text) for numbered paragraph divs and ('heading',
        text) for section headings / bundled heading+body. The description can be
        authored in two different shapes:
          * B2/granted: <div class="description-paragraph" num="0002">TEXT</div>
          * A1/application: <li><para-num num="[0002]"/><div class="description-line"
            num="0002">TEXT</div></li>  (li often nested under <ul>)
        Both keep the paragraph serial in the paragraph div's `num` attribute, so
        we descend through wrappers (li/ul/divs) and only emit the leaf content
        divs and headings, preserving document order between them.
        """
        if node is None:
            return
        name = getattr(node, "name", None)
        if name is None:
            return  # raw text / whitespace: skipped

        # Standalone section heading.
        if name == "heading":
            text = node.get_text(" ", strip=True).strip()
            if text:
                blocks.append(("heading", text))
            return

        # Known section heading bundled together with body text, e.g.
        # <description-of-drawings>BRIEF DESCRIPTION OF THE DRAWINGS The subject...</description-of-drawings>.
        if name == "description-of-drawings":
            text = node.get_text(" ", strip=True).strip()
            if not text:
                return
            heading, body = self._split_heading_and_body(text)
            if heading:
                blocks.append(("heading", heading))
                if body:
                    blocks.append(("para", None, body))
            else:
                blocks.append(("para", None, text))
            return

        # Leaf paragraph div (either layout's content container).
        if name == "div" and any(
            c in ("description-paragraph", "description-line")
            for c in node.get("class") or []
        ):
            text = node.get_text(" ", strip=True).strip()
            if text:
                num = node.get("num")
                blocks.append(("para", num, text))
            return

        # Wrapper element (li, ul, or a bare container div) — recurse into it.
        if node.get("class") is None or name in ("ul", "li"):
            for child in node.children:
                self._iter_description_blocks(child, blocks)

    def _extract_description_sections(self) -> list:
        content = self.soup.select_one(
            "section[itemprop=description] > div[itemprop=content]"
        )
        if content is None:
            return []
        container = content.select_one(".description") or content
        blocks = []
        for child in container.children:
            self._iter_description_blocks(child, blocks)

        sections = []
        current = None
        for kind, *rest in blocks:
            if kind == "heading":
                if current is not None and (current["text"] or current["heading"]):
                    sections.append(current)
                current = {"heading": rest[0], "text": []}
            else:
                num, text = rest
                if current is None:
                    current = {"heading": "", "text": []}
                current["text"].append({"num": num, "text": text} if num else text)
        if current is not None and (current["text"] or current["heading"]):
            sections.append(current)
        return sections

    def _split_heading_and_body(self, text: str):
        up = text.upper()
        if up in _SECTION_HEADINGS:
            return text, ""
        # Node bundles a known section heading followed by body text, e.g.
        # <description-of-drawings>BRIEF DESCRIPTION OF THE DRAWINGS The subject ...</description-of-drawings>.
        # Only headings in _SECTION_HEADINGS are recognized here; unknown ALL-CAPS
        # lines are NOT split (they fall through to the body text).
        match = _HEADING_PREFIX_RE.match(text)
        if match and match.group(1) in _SECTION_HEADINGS:
            return match.group(1), match.group(2)
        return "", ""