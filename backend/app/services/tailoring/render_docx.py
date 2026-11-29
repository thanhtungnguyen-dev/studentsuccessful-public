"""Deterministic, minimal WordprocessingML (.docx) renderer for ``ResumeDocument``.

The package contains only ``[Content_Types].xml``, ``_rels/.rels``,
``word/_rels/document.xml.rels``, ``word/styles.xml`` and ``word/document.xml``.
Entries use a fixed ZIP timestamp so identical documents hash identically.
Bullets are plain text paragraphs prefixed with "• " (no numbering part), which
keeps the text layer identical to the PDF for parsers.
"""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from backend.app.services.tailoring.documents import (
    ResumeDocument,
    entry_meta_line,
    entry_title_line,
    shown_bullets,
    skill_lines,
)

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/></Relationships>'
)
_DOCUMENT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
    'Target="styles.xml"/></Relationships>'
)
_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:styles xmlns:w="{_W}"><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="19"/>'
    "</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after=\"0\" w:line=\"240\" "
    'w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    "</w:styles>"
)


def _paragraph(
    text: str,
    *,
    bold: bool = False,
    size_half_points: int | None = None,
    before: int = 0,
    indent: int = 0,
    hanging: int = 0,
    rule: bool = False,
) -> str:
    ppr = []
    if before:
        ppr.append(f'<w:spacing w:before="{before}" w:after="0"/>')
    if indent or hanging:
        ppr.append(f'<w:ind w:left="{indent}" w:hanging="{hanging}"/>')
    if rule:
        ppr.append('<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="000000"/></w:pBdr>')
    rpr = []
    if bold:
        rpr.append("<w:b/>")
    if size_half_points:
        rpr.append(f'<w:sz w:val="{size_half_points}"/>')
    ppr_xml = f"<w:pPr>{''.join(ppr)}</w:pPr>" if ppr else ""
    rpr_xml = f"<w:rPr>{''.join(rpr)}</w:rPr>" if rpr else ""
    return f'<w:p>{ppr_xml}<w:r>{rpr_xml}<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def render_docx(document: ResumeDocument) -> bytes:
    body: list[str] = [_paragraph(document.name, bold=True, size_half_points=32)]
    if document.contacts:
        body.append(_paragraph(" | ".join(contact.text for contact in document.contacts), size_half_points=18))
    for section in document.sections:
        body.append(_paragraph(section.heading, bold=True, size_half_points=21, before=140, rule=True))
        for entry in section.entries:
            body.append(_paragraph(entry_title_line(entry), bold=True, size_half_points=20, before=60))
            meta = entry_meta_line(entry)
            if meta:
                body.append(_paragraph(meta, size_half_points=18))
            for bullet in shown_bullets(entry):
                body.append(_paragraph(f"• {bullet.text}", indent=240, hanging=240))
        for line in skill_lines(section.skills):
            body.append(_paragraph(line))
    return write_docx(body)


def paragraph_xml(text: str, **kwargs) -> str:
    return _paragraph(text, **kwargs)


def write_docx(body: list[str]) -> bytes:
    section_properties = (
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="800" w:right="800" w:bottom="800" w:left="800" '
        'w:header="0" w:footer="0" w:gutter="0"/></w:sectPr>'
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W}"><w:body>{"".join(body)}{section_properties}</w:body></w:document>'
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, content in (
            ("[Content_Types].xml", _CONTENT_TYPES),
            ("_rels/.rels", _RELS),
            ("word/_rels/document.xml.rels", _DOCUMENT_RELS),
            ("word/styles.xml", _STYLES),
            ("word/document.xml", document_xml),
        ):
            info = ZipInfo(name, date_time=_FIXED_TIME)
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, content.encode("utf-8"))
    return buffer.getvalue()
