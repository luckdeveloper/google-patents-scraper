from gp_parser import GPData


def _escape_cell(text: str) -> str:
    """Escape a table cell: pipes, newlines, and carriage returns."""
    return (text or "").replace("|", "\\|").replace("\n", " ").replace("\r", "")


def _render_claims(claims: list) -> str:
    if not claims:
        return "(No claims.)"
    return "\n\n".join(claims)


def _render_biblio(data: GPData) -> str:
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

    codes = ", ".join(sorted(set(data.ipc_codes) | set(data.cpc_codes)))
    if codes:
        rows.append(("IPC / CPC", codes))

    lines = ["| Field | Value |", "|---|---|"]
    for label, value in rows:
        lines.append(f"| {_escape_cell(label)} | {_escape_cell(value)} |")
    return "\n".join(lines)


def _render_paragraph(item) -> str:
    """Render one description paragraph item.

    dict items carry a patent paragraph serial in `num` (e.g. "0002"); render it
    as a [0002] line followed by the body. Plain strings (un-numbered, e.g. a
    heading-bundled body) are passed through unchanged.
    """
    if isinstance(item, dict):
        num = item.get("num")
        body = item.get("text", "")
        return f"[{num}]\n{body}" if num else body
    return item


def _render_description(data: GPData) -> str:
    if not data.description_sections:
        return "(No description.)"
    parts = []
    for section in data.description_sections:
        heading = section.get("heading", "")
        text = section.get("text", [])
        if heading:
            parts.append(f"### {heading}")
        parts.extend(_render_paragraph(item) for item in text)
    return "\n".join(parts)


def render_markdown(data: GPData) -> str:
    sections = [
        f"# {data.id} - {data.title}",
        "## Patent Bibliographic Information",
        _render_biblio(data),
        "## Abstract",
        data.abstract.strip() if data.abstract.strip() else "_No abstract._",
        "## Claims",
        _render_claims(data.claims),
        "## Detailed Description",
        _render_description(data),
    ]
    return "\n\n".join(sections) + "\n"