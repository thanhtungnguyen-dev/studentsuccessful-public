"""Deterministic single-column PDF renderer for ``ResumeDocument``.

Design choices for parseability (local proxy, not an employer guarantee):

* one column, top-to-bottom content stream order, one text object per line;
* standard Type 1 Helvetica / Helvetica-Bold with WinAnsiEncoding (real text layer,
  no images, no tables, no text boxes, no header/footer content);
* section headings use the exact StudentSuccessful parser vocabulary;
* byte-for-byte deterministic output (no timestamps; the trailer /ID is a hash of
  the content), so identical inputs produce an identical SHA-256.

Glyph widths come from the Adobe Core 14 AFM metrics shipped with the pinned
``pypdf`` dependency (``pypdf._codecs.core_font_metrics``).
"""

from __future__ import annotations

import hashlib
import unicodedata
import zlib
from dataclasses import dataclass, field

from backend.app.services.tailoring.documents import (
    ResumeDocument,
    entry_meta_line,
    entry_title_line,
    shown_bullets,
    skill_lines,
)

PAGE_WIDTH = 612.0  # US Letter
PAGE_HEIGHT = 792.0
MARGIN_X = 40.0
MARGIN_TOP = 40.0
MARGIN_BOTTOM = 40.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X
BULLET = "•"
BULLET_INDENT = 12.0

_FALLBACK_WIDTH = 556


def _metrics() -> dict[str, dict[str, int]]:
    try:
        from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS

        return {
            name: dict(CORE_FONT_METRICS[name].character_widths)
            for name in ("Helvetica", "Helvetica-Bold")
        }
    except Exception:  # pragma: no cover - defensive; pypdf is pinned
        return {"Helvetica": {}, "Helvetica-Bold": {}}


_WIDTHS = _metrics()


@dataclass(frozen=True)
class Style:
    font: str  # "Helvetica" | "Helvetica-Bold"
    size: float
    leading: float
    space_before: float = 0.0


NAME = Style("Helvetica-Bold", 16, 19, 0)
CONTACT = Style("Helvetica", 9, 12, 0)
HEADING = Style("Helvetica-Bold", 10.5, 13, 7)
ENTRY_TITLE = Style("Helvetica-Bold", 10, 12.5, 3)
META = Style("Helvetica", 9, 11.5, 0)
BODY = Style("Helvetica", 9.5, 11.8, 0)


@dataclass
class PlacedLine:
    text: str
    style: Style
    x: float
    y: float
    rule_below: bool = False


@dataclass
class Layout:
    pages: list[list[PlacedLine]] = field(default_factory=list)
    substitutions: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)


def to_winansi(text: str, substitutions: list[str]) -> str:
    """Keep characters representable in WinAnsi; transliterate others traceably."""

    out = []
    for character in text:
        try:
            character.encode("cp1252")
            out.append(character)
            continue
        except UnicodeEncodeError:
            pass
        ascii_form = (
            unicodedata.normalize("NFKD", character).encode("ascii", "ignore").decode("ascii")
        )
        substitutions.append(character)
        out.append(ascii_form or "?")
    return "".join(out)


def text_width(text: str, style: Style) -> float:
    widths = _WIDTHS.get(style.font, {})
    default = widths.get("default", _FALLBACK_WIDTH)
    return sum(widths.get(character, default) for character in text) * style.size / 1000.0


def wrap(text: str, style: Style, width: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}" if current else word
        if text_width(candidate, style) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def layout(document: ResumeDocument) -> Layout:
    result = Layout()
    page: list[PlacedLine] = []
    y = PAGE_HEIGHT - MARGIN_TOP

    def new_page():
        nonlocal page, y
        result.pages.append(page)
        page = []
        y = PAGE_HEIGHT - MARGIN_TOP

    def place(text: str, style: Style, *, x: float = MARGIN_X, rule: bool = False, first: bool = True):
        nonlocal y
        drop = style.leading + (style.space_before if first else 0.0)
        if y - drop < MARGIN_BOTTOM:
            new_page()
        y -= drop
        page.append(PlacedLine(to_winansi(text, result.substitutions), style, x, y, rule))

    def paragraph(text: str, style: Style, *, indent: float = 0.0, bullet: bool = False):
        width = CONTENT_WIDTH - indent - (BULLET_INDENT if bullet else 0.0)
        for index, line in enumerate(wrap(text, style, width)):
            if bullet:
                prefix = f"{BULLET} " if index == 0 else ""
                x = MARGIN_X + indent + (0.0 if index == 0 else BULLET_INDENT)
                place(prefix + line, style, x=x, first=index == 0)
            else:
                place(line, style, x=MARGIN_X + indent, first=index == 0)

    paragraph(document.name, NAME)
    if document.contacts:
        paragraph(" | ".join(contact.text for contact in document.contacts), CONTACT)
    for section in document.sections:
        place(section.heading, HEADING, rule=True)
        for entry in section.entries:
            paragraph(entry_title_line(entry), ENTRY_TITLE)
            meta = entry_meta_line(entry)
            if meta:
                paragraph(meta, META)
            for bullet in shown_bullets(entry):
                paragraph(bullet.text, BODY, bullet=True)
        for line in skill_lines(section.skills):
            paragraph(line, BODY)
    result.pages.append(page)
    return result


def _pdf_string(text: str) -> bytes:
    raw = text.encode("cp1252", "replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _content_stream(lines: list[PlacedLine]) -> bytes:
    fonts = {"Helvetica": b"F1", "Helvetica-Bold": b"F2"}
    ops: list[bytes] = []
    for line in lines:
        ops.append(
            b"BT /%s %s Tf %s %s Td %s Tj ET"
            % (
                fonts[line.style.font],
                _num(line.style.size),
                _num(line.x),
                _num(line.y),
                _pdf_string(line.text),
            )
        )
        if line.rule_below:
            rule_y = line.y - 2.5
            ops.append(
                b"0.6 w %s %s m %s %s l S" % (_num(MARGIN_X), _num(rule_y), _num(PAGE_WIDTH - MARGIN_X), _num(rule_y))
            )
    return b"\n".join(ops)


def _num(value: float) -> bytes:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text.encode("ascii")


def render_pdf(document: ResumeDocument, title: str = "Resume") -> tuple[bytes, Layout]:
    placed = layout(document)
    return write_pdf(placed, title), placed


def layout_paragraphs(blocks: list[tuple[str, Style]]) -> Layout:
    """Lay out plain paragraphs (for letters); same fonts, margins and wrapping as resumes."""

    result = Layout()
    page: list[PlacedLine] = []
    y = PAGE_HEIGHT - MARGIN_TOP
    for text, style in blocks:
        for index, line in enumerate(wrap(text, style, CONTENT_WIDTH)):
            drop = style.leading + (style.space_before if index == 0 else 0.0)
            if y - drop < MARGIN_BOTTOM:
                result.pages.append(page)
                page, y = [], PAGE_HEIGHT - MARGIN_TOP
            y -= drop
            page.append(PlacedLine(to_winansi(line, result.substitutions), style, MARGIN_X, y))
    result.pages.append(page)
    return result


def write_pdf(placed: Layout, title: str) -> bytes:
    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)

    catalog_id = add(b"")  # placeholder, filled after pages are known
    pages_id = add(b"")
    font_regular = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font_bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    info_id = add(
        b"<< /Title %s /Producer (StudentSuccessful tailored resume renderer) >>"
        % _pdf_string(to_winansi(title, []))
    )
    page_ids = []
    for page_lines in placed.pages:
        stream = zlib.compress(_content_stream(page_lines), 9)
        content_id = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(stream), stream))
        page_ids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
                % (pages_id, font_regular, font_bold, content_id)
            )
        )
    objects[catalog_id - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id
    objects[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % page_id for page_id in page_ids),
        len(page_ids),
    )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref_at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    digest = hashlib.md5(bytes(out), usedforsecurity=False).hexdigest().encode("ascii")
    out += (
        b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, catalog_id, info_id, digest, digest, xref_at)
    )
    return bytes(out)
