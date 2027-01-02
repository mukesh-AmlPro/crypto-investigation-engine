"""The look of AMLPro's screening reports: fonts, colours, page frame, charts and tables. It knows nothing about wallets; the report modules fill it.

Text is real text in embedded fonts, charts are vector drawings, and nothing is fetched while a report is made. Every colour has a word or a number
beside it, so a report printed in grey says the same. Sources can hold any characters; what the fonts cannot draw becomes a question mark here and stays
complete in the JSON report.
"""
import functools
import html
import io
import math
from pathlib import Path

from reportlab.graphics.shapes import Circle, Drawing, Path as Shape, Rect, String, Wedge
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, CondPageBreak, Frame, KeepTogether, PageTemplate, Paragraph, Spacer, Table, TableStyle

FONTS = Path(__file__).resolve().parents[1] / "fonts"
REGULAR, SEMI, BOLD, MONO = "Inter", "Inter-SemiBold", "Inter-Bold", "JetBrainsMono"
NAVY, NAVY2, BLUE, TEAL = HexColor("#0B1F3A"), HexColor("#15365B"), HexColor("#2563EB"), HexColor("#0F766E")
TEXT, MUTED, SURFACE, BORDER = HexColor("#172033"), HexColor("#526174"), HexColor("#F4F7FA"), HexColor("#DCE3EC")
BANDS = {"Low": HexColor("#15803D"), "Medium": HexColor("#B7791F"), "High": HexColor("#C2410C"), "Critical": HexColor("#B91C1C")}
NO_BAND = HexColor("#64748B")
LEVELS = {"high": HexColor("#B91C1C"), "medium": HexColor("#B7791F"), "service": HexColor("#2563EB"), "named": HexColor("#0F766E"), "contract": HexColor("#7B8CA3"), "unknown": HexColor("#C3CCD8")}
LEVEL_WORDS = {"high": "High risk", "medium": "Attention", "service": "Service", "named": "Named", "contract": "Contract", "unknown": "No label"}
MARGIN, TOP, BOTTOM = 18 * mm, 27 * mm, 20 * mm
WIDTH = A4[0] - 2 * MARGIN


@functools.lru_cache(maxsize=1)
def _glyphs() -> frozenset:
    """Registers the fonts once and returns the characters that both the text and the address font can draw."""
    for name, file in ((REGULAR, "Inter-Regular"), (SEMI, "Inter-SemiBold"), (BOLD, "Inter-Bold"), (MONO, "JetBrainsMono-Regular")):
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{file}.ttf")))
    pdfmetrics.registerFontFamily(REGULAR, normal=REGULAR, bold=SEMI, italic=REGULAR, boldItalic=SEMI)
    return frozenset(map(chr, set(pdfmetrics.getFont(REGULAR).face.charToGlyph) & set(pdfmetrics.getFont(MONO).face.charToGlyph)))


def plain(value) -> str:
    """Text that the fonts can draw, on one line. Control characters and direction marks of a source never reach the page."""
    known = _glyphs()
    return "".join(c if c in known else " " if c.isspace() else "?" for c in str("" if value is None else value) if c.isspace() or c.isprintable())


def _style(name, size, leading, font=REGULAR, color=TEXT, **more) -> ParagraphStyle:
    _glyphs()
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading, textColor=color, **more)


@functools.lru_cache(maxsize=1)
def styles() -> dict:
    return {"title": _style("title", 20, 25, BOLD, NAVY), "h1": _style("h1", 14, 18, BOLD, NAVY, spaceBefore=4, spaceAfter=7, keepWithNext=1), "h2": _style("h2", 10.5, 14, SEMI, NAVY2, spaceBefore=6, spaceAfter=4, keepWithNext=1),
            "body": _style("body", 9.5, 14), "strong": _style("strong", 9.5, 14, SEMI), "lead": _style("lead", 11.5, 16.5), "small": _style("small", 8.2, 11.6, color=MUTED), "label": _style("label", 8.2, 11.6, color=MUTED),
            "cell": _style("cell", 8.6, 12), "cellstrong": _style("cellstrong", 8.6, 12, SEMI), "cellright": _style("cellright", 8.6, 12, alignment=TA_RIGHT), "head": _style("head", 8, 11, SEMI, MUTED), "headright": _style("headright", 8, 11, SEMI, MUTED, alignment=TA_RIGHT),
            "mono": _style("mono", 8.4, 12, MONO, wordWrap="CJK"), "monosmall": _style("monosmall", 7.4, 10.4, MONO, wordWrap="CJK"), "figure": _style("figure", 17, 21, BOLD, NAVY)}


def p(text, style="body", bold=False) -> Paragraph:
    """A paragraph of plain text. Nothing in it is read as markup, whatever a source put there."""
    safe = html.escape(plain(text), quote=False)
    return Paragraph(f"<b>{safe}</b>" if bold else safe, styles()[style])


def rich(parts: list[tuple[str, str]], style="body") -> Paragraph:
    """A paragraph of several pieces: (text, kind) with kind "", "b", "mono" or "muted"."""
    tags = {"": "{}", "b": "<b>{}</b>", "mono": f'<font name="{MONO}">{{}}</font>', "muted": '<font color="#526174">{}</font>'}
    return Paragraph("".join(tags[kind].format(html.escape(plain(text), quote=False)) for text, kind in parts), styles()[style])


# ------------------------------------------------------------------ the page
class _Pages(Canvas):
    """Writes "Page 2 of 3" when the number of pages is known."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._kept = []

    def showPage(self):
        self._kept.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for state in self._kept:
            self.__dict__.update(state)
            self.setFont(REGULAR, 7.6)
            self.setFillColor(MUTED)
            self.drawRightString(A4[0] - MARGIN, 11 * mm, f"Page {self._pageNumber} of {len(self._kept)}")
            super().showPage()
        super().save()


def mark(canvas, x: float, y: float, size: float = 8.5 * mm, ink=NAVY) -> None:
    """The AMLPro mark: the letter A in a tile, drawn and not placed as a picture."""
    canvas.setFillColor(ink)
    canvas.roundRect(x, y, size, size, size * 0.24, stroke=0, fill=1)
    canvas.setFillColor(white)
    canvas.setFont(BOLD, size * 0.62)
    canvas.drawCentredString(x + size / 2, y + size * 0.28, "A")


def document(story: list, *, title: str, reference: str, made_at: str, confidentiality: str, cover=None) -> bytes:
    """A4 pages with the running header and footer. ``cover``: draws the first page instead of the header."""
    _glyphs()
    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=TOP, bottomMargin=BOTTOM, title=plain(f"{title} {reference}"), author="AMLPro", subject=plain(title), creator="AMLPro")

    def frame(canvas, _doc):
        canvas.saveState()
        if cover and canvas.getPageNumber() == 1:
            cover(canvas)
        else:
            top = A4[1] - 18 * mm
            mark(canvas, MARGIN, top, 7.5 * mm)
            canvas.setFillColor(NAVY)
            canvas.setFont(BOLD, 11)
            canvas.drawString(MARGIN + 10 * mm, top + 2.4 * mm, "AMLPro")
            canvas.setFont(SEMI, 8.6)
            canvas.drawRightString(A4[0] - MARGIN, top + 4 * mm, plain(title))
            canvas.setFont(MONO, 7.4)
            canvas.setFillColor(MUTED)
            canvas.drawRightString(A4[0] - MARGIN, top + 0.4 * mm, plain(reference))
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.6)
        if not (cover and canvas.getPageNumber() == 1):
            canvas.line(MARGIN, A4[1] - 21 * mm, A4[0] - MARGIN, A4[1] - 21 * mm)
        canvas.line(MARGIN, 15.5 * mm, A4[0] - MARGIN, 15.5 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(REGULAR, 7.6)
        canvas.drawString(MARGIN, 11 * mm, plain(f"{confidentiality}. Made {made_at}."))
        canvas.restoreState()
    frames = [Frame(MARGIN, BOTTOM, WIDTH, A4[1] - TOP - BOTTOM, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)]
    doc.addPageTemplates([PageTemplate(id="page", frames=frames, onPage=frame)])
    doc.build(story, canvasmaker=_Pages)
    return buf.getvalue()


# ------------------------------------------------------------------ charts
def gauge(score: float | None, band: str, width: float = 52 * mm) -> Drawing:
    """A half circle from 0 to 100 with the four bands as thin marks. Without a score the arc stays grey and the word says why."""
    r, h = width / 2, width / 2 + 9 * mm
    d, cx, cy, colour = Drawing(width, h), width / 2, 9 * mm, BANDS.get(band, NO_BAND)
    d.add(Wedge(cx, cy, r, 0, 180, radius1=r * 0.76, fillColor=BORDER, strokeColor=None))
    if score:
        d.add(Wedge(cx, cy, r, 180 - 180 * min(100, score) / 100, 180, radius1=r * 0.76, fillColor=colour, strokeColor=None))
    for limit in (25, 60, 90):                                            # where Medium, High and Critical begin
        a = math.radians(180 - 1.8 * limit)
        d.add(Shape(points=[cx + r * 0.72 * math.cos(a), cy + r * 0.72 * math.sin(a), cx + r * 1.0 * math.cos(a), cy + r * 1.0 * math.sin(a)], operators=[0, 1], strokeColor=white, strokeWidth=1.4, fillColor=None))
    d.add(String(cx, cy + r * 0.16, "–" if score is None else f"{score:g}", textAnchor="middle", fontName=BOLD, fontSize=r * 0.42, fillColor=colour if score is not None else NO_BAND))
    d.add(String(cx, cy - 2, "no score" if score is None else "of 100", textAnchor="middle", fontName=REGULAR, fontSize=8, fillColor=MUTED))
    d.add(String(0, cy - 9, "0", fontName=REGULAR, fontSize=7, fillColor=MUTED))
    d.add(String(width, cy - 9, "100", textAnchor="end", fontName=REGULAR, fontSize=7, fillColor=MUTED))
    return d


def donut(rows: list[dict], size: float = 46 * mm) -> Drawing:
    """Parts of one whole. Each part carries the number of its row in the table beside it, so the colour is not needed to read it."""
    d, c, r, at = Drawing(size, size), size / 2, size / 2, 90.0
    whole = sum(x["share_pct"] or 0 for x in rows)
    if not whole:
        d.add(Circle(c, c, r * 0.8, fillColor=None, strokeColor=BORDER, strokeWidth=r * 0.38))
        return d
    marks = []
    for i, x in enumerate(rows, 1):
        turn = 360 * (x["share_pct"] or 0) / whole
        if turn <= 0:
            continue
        colour = LEVELS[x["level"]]
        if turn >= 359.99:
            d.add(Wedge(c, c, r, 0, 360, radius1=r * 0.58, fillColor=colour, strokeColor=None))
        else:
            d.add(Wedge(c, c, r, at - turn, at, radius1=r * 0.58, fillColor=colour, strokeColor=white, strokeWidth=1.2))
        if turn >= 14:
            a = math.radians(at - turn / 2)
            marks.append((c + r * 0.79 * math.cos(a), c + r * 0.79 * math.sin(a) - 3, str(i), NAVY if x["level"] == "unknown" else white))
        at -= turn
    for x, y, text, ink in marks:
        d.add(String(x, y, text, textAnchor="middle", fontName=SEMI, fontSize=8.5, fillColor=ink))
    return d


def bar(rows: list[dict], width: float = WIDTH, height: float = 15) -> Drawing:
    """One bar of parts that add up to all of it; a part that is wide enough carries its percentage."""
    d, x = Drawing(width, height), 0.0
    d.add(Rect(0, 0, width, height, fillColor=SURFACE, strokeColor=BORDER, strokeWidth=0.5))
    for r in rows:
        w = width * (r["share_pct"] or 0) / 100
        if w <= 0:
            continue
        w = min(max(w, 1.2), width - x)
        d.add(Rect(x, 0, w, height, fillColor=LEVELS[r["level"]], strokeColor=white, strokeWidth=0.8))
        if w > 30:
            d.add(String(x + w / 2, height / 2 - 2.8, percent(r["share_pct"]), textAnchor="middle", fontName=SEMI, fontSize=7.8, fillColor=NAVY if r["level"] == "unknown" else white))
        x += w
    return d


def measure(share: float | None, colour=BLUE, width: float = 30 * mm, height: float = 5) -> Drawing:
    """A thin bar behind one figure. An unknown figure has no bar at all."""
    d = Drawing(width, height)
    if share is not None:
        d.add(Rect(0, 0, width, height, rx=2, ry=2, fillColor=BORDER, strokeColor=None))
        if share > 0:
            d.add(Rect(0, 0, max(2, width * min(share, 100) / 100), height, rx=2, ry=2, fillColor=colour, strokeColor=None))
    return d


def dot(level: str) -> Drawing:
    d = Drawing(8, 9)
    d.add(Rect(0, 1, 7, 7, rx=1.6, ry=1.6, fillColor=LEVELS[level], strokeColor=None))
    return d


# ------------------------------------------------------------------ figures and tables
def percent(value: float | None) -> str:
    return "no price" if value is None else "0%" if value == 0 else "< 0.01%" if value < 0.01 else f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def usd(value: float | None) -> str:
    return "–" if value is None else f"${value:,.2f}" if abs(value) < 1000 else f"${value:,.0f}"


def count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def moment(value: str | None) -> str:
    """ISO time as people write it, always in UTC."""
    text = str(value or "")
    return f"{text[:10]} {text[11:16]} UTC" if len(text) >= 16 and text[10] in "T " else text or "not known"


PLAIN = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]


def grid(rows: list[list], widths: list[float], *more) -> Table:
    """Places things beside each other without lines."""
    return Table(rows, colWidths=widths, style=TableStyle([*PLAIN, *more]))


def table(head: list[str], rows: list[list], widths: list[float], right: tuple = ()) -> Table:
    """A table with thin rules whose head comes back on the next page. Cells: text or a ready flowable."""
    cell = lambda v, i, kind: v if not isinstance(v, (str, int, float, type(None))) else p(v, kind + ("right" if i in right else ""))  # noqa: E731
    data = [[cell(h, i, "head") for i, h in enumerate(head)], *[[cell(v, i, "cell") for i, v in enumerate(r)] for r in rows]]
    return Table(data, colWidths=widths, repeatRows=1, style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 3.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.8),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, NAVY2), ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDER)]))


def facts(rows: list[tuple], width: float = WIDTH, label: float = 42 * mm) -> Table:
    """Name and value in two columns."""
    return Table([[p(k, "label"), v if not isinstance(v, (str, int, float, type(None))) else p(v, "cell")] for k, v in rows], colWidths=[label, width - label], style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2), ("LINEBELOW", (0, 0), (-1, -2), 0.4, BORDER)]))


def facts2(rows: list[tuple], width: float = WIDTH, label: float = 30 * mm, gap: float = 8 * mm) -> Table:
    """Name and value in two blocks beside each other, read down the left one first. Long values stand below, over the whole width."""
    short, long = [r for r in rows if len(plain(r[1])) <= 52], [r for r in rows if len(plain(r[1])) > 52]
    half, w = -(-len(short) // 2), (width - gap) / 2
    pair = grid([[facts(short[:half], w, label), "", facts(short[half:], w, label) if short[half:] else ""]], [w, gap, w]) if short else None
    return grid([[x] for x in (pair, facts(long, width, label) if long else None) if x is not None], [width])


def contributions(rows: list[tuple], width: float = WIDTH, name: float = 54 * mm) -> Drawing:
    """How many points each part adds: (name, points, colour or None). A part that could not be judged says so and has no bar."""
    line, most = 13.5, max([r[1] or 0 for r in rows] + [1])
    d, room = Drawing(width, line * len(rows)), width - name - 62 * mm
    for i, (title, points, note) in enumerate(rows):
        y = line * (len(rows) - 1 - i)
        d.add(String(0, y + 4, plain(title), fontName=REGULAR, fontSize=8.6, fillColor=TEXT))
        d.add(Rect(name, y + 3, room, 7, rx=2, ry=2, fillColor=SURFACE, strokeColor=BORDER, strokeWidth=0.4))
        if points:
            d.add(Rect(name, y + 3, max(2, room * points / most), 7, rx=2, ry=2, fillColor=NAVY2, strokeColor=None))
        d.add(String(name + room + 8, y + 4, plain(note), fontName=SEMI if points else REGULAR, fontSize=8.2, fillColor=TEXT if points else MUTED))
    return d


def panel(content: list, width: float = WIDTH, pad: float = 9, accent=None) -> Table:
    """A quiet surface for the part that must be seen first. ``accent``: a rule in this colour on its left side."""
    return Table([[content]], colWidths=[width], style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), SURFACE), ("LEFTPADDING", (0, 0), (-1, -1), pad + (3 if accent else 0)), ("RIGHTPADDING", (0, 0), (-1, -1), pad), ("TOPPADDING", (0, 0), (-1, -1), pad),
                                                                   ("BOTTOMPADDING", (0, 0), (-1, -1), pad), *([("LINEBEFORE", (0, 0), (0, -1), 3, accent)] if accent else [])]))


def figures(items: list[tuple], width: float = WIDTH) -> Table:
    """Figures in a row: (name, value, note, drawing or None). Each says what it is a share of."""
    w, s = width / len(items), styles()
    cells = [[p(name, "label"), p(value, "figure"), *([d, Spacer(1, 3)] if d is not None else []), p(note, "small")] for name, value, note, d in items]
    return Table([cells], colWidths=[w] * len(items), style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBEFORE", (1, 0), (-1, -1), 0.6, BORDER)])) if s else None


def parts_table(rows: list[dict], width: float, basis: str, numbered: bool = False, names: bool = True) -> Table:
    """The rows of an exposure: what kind of counterparty, its share, the value and how many transfers."""
    n = 7 * mm if numbered else 0
    wide = [n, 5 * mm, width - n - 5 * mm - 58 * mm, 19 * mm, 23 * mm, 16 * mm] if numbered else [5 * mm, width - 5 * mm - 58 * mm, 19 * mm, 23 * mm, 16 * mm]
    head = (["#"] if numbered else []) + ["", "Kind of counterparty", "Share", "Value", "Transfers"]
    body = [([str(i)] if numbered else []) + [dot(r["level"]), [p(r["title"], "cellstrong"), *([p(", ".join(x["name"] for x in r["entities"]), "small")] if names and r["entities"] else [])], "< 0.01%" if r["share_pct"] == 0 and (r["usd"] or 0) > 0 else percent(r["share_pct"]), usd(r["usd"]), str(r["transfers"])] for i, r in enumerate(rows, 1)]
    k = 1 if numbered else 0
    return table(head, body, wide, right=(2 + k, 3 + k, 4 + k))


def bullets(items: list, style="body") -> list:
    return [grid([[p("•", style), i if not isinstance(i, str) else p(i, style)]], [5 * mm, WIDTH - 5 * mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 3)) for i in items]


def block(*flowables) -> KeepTogether:
    """Stays on one page, so that no heading stands alone and no chart is cut."""
    return KeepTogether(list(flowables))


__all__ = ["BANDS", "BLUE", "CondPageBreak", "LEVELS", "LEVEL_WORDS", "MUTED", "NAVY", "NO_BAND", "Spacer", "TEAL", "WIDTH", "bar", "block", "bullets", "contributions", "count", "document", "donut", "facts", "facts2", "figures", "gauge", "grid", "mark", "measure", "mm", "moment", "p", "panel", "parts_table",
           "percent", "plain", "rich", "styles", "table", "usd"]
