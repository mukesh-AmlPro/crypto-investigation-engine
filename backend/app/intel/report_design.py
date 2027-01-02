"""The look of AMLPro's screening reports: fonts, colours, page frame, charts and tables. It knows nothing about wallets; the report modules fill it.

Text is real text in embedded fonts, charts are vector drawings, and nothing is fetched while a report is made. Every colour has a word or a number
beside it, so a report printed in grey says the same. Sources can hold any characters; what the fonts cannot draw becomes a question mark here and stays
complete in the JSON report.
"""
import functools
import html
import io
import re
from pathlib import Path

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Circle, Drawing, Path as Shape, Rect, String, Wedge
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, CondPageBreak, Flowable, Frame, HRFlowable, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

FONTS = Path(__file__).resolve().parents[1] / "fonts"
REGULAR, SEMI, BOLD, MONO = "Inter", "Inter-SemiBold", "Inter-Bold", "JetBrainsMono"
NAVY, NAVY2, BLUE, TEAL = HexColor("#0B1F3A"), HexColor("#15365B"), HexColor("#2563EB"), HexColor("#0F766E")
TEXT, MUTED, SURFACE, BORDER = HexColor("#172033"), HexColor("#526174"), HexColor("#F4F7FA"), HexColor("#DCE3EC")
BANDS = {"Low": HexColor("#15803D"), "Medium": HexColor("#B7791F"), "High": HexColor("#C2410C"), "Critical": HexColor("#B91C1C")}
NO_BAND = HexColor("#64748B")
ON_DARK = {"Low": HexColor("#86EFAC"), "Medium": HexColor("#FCD34D"), "High": HexColor("#FDBA74"), "Critical": HexColor("#FCA5A5")}      # the same four on navy
TINTS = {"match": (HexColor("#FDF0F0"), HexColor("#B91C1C")), "frozen": (HexColor("#FDF0F0"), HexColor("#B91C1C")), "flagged": (HexColor("#FEF4E6"), HexColor("#92500B")), "missing": (HexColor("#F1F4F8"), HexColor("#3D4B5F")),
         "failed": (HexColor("#F1F4F8"), HexColor("#3D4B5F")), "pending": (HexColor("#F1F4F8"), HexColor("#3D4B5F")), "service": (HexColor("#FEF4E6"), HexColor("#92500B")), "clear": (HexColor("#EDF6F5"), HexColor("#0F5F59"))}
STATES = {"Completed": TEAL, "Partial": HexColor("#92500B"), "Failed": HexColor("#B91C1C"), "Skipped": HexColor("#526174"), "Not requested": HexColor("#526174"), "Not available": HexColor("#526174")}
LEVELS = {"high": HexColor("#B91C1C"), "medium": HexColor("#B7791F"), "service": HexColor("#2563EB"), "named": HexColor("#0F766E"), "contract": HexColor("#7B8CA3"), "unknown": HexColor("#AEBBCB")}
MARGIN, TOP, BOTTOM = 18 * mm, 24 * mm, 19 * mm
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
            "cell": _style("cell", 8.6, 12), "cellstrong": _style("cellstrong", 8.6, 12, SEMI), "cellright": _style("cellright", 8.6, 12, alignment=TA_RIGHT), "smallright": _style("smallright", 7.6, 10.4, color=MUTED, alignment=TA_RIGHT), "tiny": _style("tiny", 6.6, 9, MONO, wordWrap="CJK"), "head": _style("head", 8, 11, SEMI, MUTED), "headright": _style("headright", 8, 11, SEMI, MUTED, alignment=TA_RIGHT),
            "mono": _style("mono", 8.4, 12, MONO, wordWrap="CJK"), "monosmall": _style("monosmall", 7.4, 10.4, MONO, wordWrap="CJK"), "figure": _style("figure", 13.5, 17, BOLD, NAVY), "subject": _style("subject", 21, 26, BOLD, NAVY), "kicker": _style("kicker", 8.6, 12, SEMI, MUTED), "h3": _style("h3", 11, 15, BOLD, NAVY, spaceAfter=4, keepWithNext=1), "right": _style("right", 8.8, 12, SEMI, MUTED, alignment=TA_RIGHT),
            "side": _style("side", 9.6, 13, SEMI, NAVY), "boxhead": _style("boxhead", 12, 15.5, BOLD, white), "boxtext": _style("boxtext", 9.4, 14, REGULAR, HexColor("#DCE5F2")), "boxlabel": _style("boxlabel", 7.8, 10, SEMI, HexColor("#A9BBD3")), "note": _style("note", 9, 13.2, color=MUTED), "result": _style("result", 13.5, 17.5, BOLD, NAVY), "act": _style("act", 8.8, 12.2), "tilename": _style("tilename", 7.6, 10.2, color=MUTED), "tile": _style("tile", 11.2, 14.6, BOLD, NAVY), "tilenote": _style("tilenote", 7.6, 10.2, color=MUTED), "link": _style("link", 8.8, 12, SEMI, BLUE)}


def p(text, style="body", bold=False) -> Paragraph:
    """A paragraph of plain text. Nothing in it is read as markup, whatever a source put there."""
    safe = html.escape(plain(text), quote=False).replace("  ", "\u00a0 ")            # two spaces beside a slash are meant; a paragraph would join them
    return Paragraph(f"<b>{safe}</b>" if bold else safe, styles()[style])


def rich(parts: list[tuple[str, str]], style="body") -> Paragraph:
    """A paragraph of several pieces: (text, kind) with kind "", "b", "mono", "muted" or "accent"."""
    tags = {"": "{}", "b": "<b>{}</b>", "mono": f'<font name="{MONO}">{{}}</font>', "muted": '<font color="#526174">{}</font>', "accent": '<font color="#2563EB">{}</font>'}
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
            self.drawRightString(A4[0] - MARGIN, 10 * mm, f"Page {self._pageNumber} of {len(self._kept)}")
            super().showPage()
        super().save()


def mark(canvas, x: float, y: float, size: float = 8.5 * mm, tile=NAVY, ink=white) -> None:
    """The AMLPro mark: the letter A in a tile, drawn and not placed as a picture."""
    canvas.setFillColor(tile)
    canvas.roundRect(x, y, size, size, size * 0.24, stroke=0, fill=1)
    canvas.setFillColor(ink)
    canvas.setFont(BOLD, size * 0.62)
    canvas.drawCentredString(x + size / 2, y + size * 0.28, "A")


def document(story: list, *, product: str, subject: str, reference: str, made_at: str, confidentiality: str, accent) -> bytes:
    """White A4 pages. ``accent``: the colour of the rating, as a thin rule at the top edge of every page."""
    _glyphs()
    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, title=plain(f"AMLPro {product} {reference}"), author="AMLPro", subject=plain(product), creator="AMLPro", invariant=1)

    def page(canvas, _doc):
        canvas.saveState()
        top, right = A4[1] - 16.5 * mm, A4[0] - MARGIN
        canvas.setFillColor(accent)
        canvas.rect(0, A4[1] - 2 * mm, A4[0], 2 * mm, stroke=0, fill=1)
        mark(canvas, MARGIN, top, 7.4 * mm)
        canvas.setFillColor(NAVY)
        canvas.setFont(BOLD, 13)
        canvas.drawString(MARGIN + 10 * mm, top + 2.1 * mm, "AMLPro")
        canvas.setFont(SEMI, 8)
        canvas.setFillColor(MUTED)
        if canvas.getPageNumber() == 1:
            canvas.drawRightString(right, top + 2.3 * mm, plain(product).upper())
        else:
            short = plain(subject)
            canvas.drawRightString(right, top + 4 * mm, plain(product).upper())
            canvas.setFont(MONO, 7.2)
            canvas.drawRightString(right, top + 0.4 * mm, short if len(short) <= 70 else short[:34] + "…" + short[-30:])
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.8)
        canvas.line(MARGIN, A4[1] - 19.5 * mm, right, A4[1] - 19.5 * mm)
        canvas.line(MARGIN, 14.5 * mm, right, 14.5 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(REGULAR, 7.6)
        canvas.drawString(MARGIN, 10 * mm, plain(f"{reference}  ·  Issued {made_at}  ·  {confidentiality}"))
        canvas.restoreState()
    doc.addPageTemplates([PageTemplate(id="page", frames=[Frame(MARGIN, BOTTOM, WIDTH, A4[1] - TOP - BOTTOM, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)], onPage=page)])
    doc.build(_kept(story), canvasmaker=_Pages)
    return buf.getvalue()


def page_count(content: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b(?!s)", content))


def _kept(story: list) -> list:
    """Joins each heading with what follows it. A block inside a block would be measured wrongly, and a heading bound to a whole table would push the table to
    the next page; there the heading only asks for room for itself and the first rows."""
    out, heads = [], []
    for item in story:
        if isinstance(item, (Table, Paragraph)) and item.getKeepWithNext():
            heads.append(item)
            continue
        if heads and isinstance(item, KeepTogether):
            item = KeepTogether([*heads, *item._content])
        elif heads and isinstance(item, Table):
            for head in heads:
                head.keepWithNext = 0
            out += [CondPageBreak(38 * mm), *heads]
        else:
            out += heads
        out.append(item)
        heads = []
    return [*out, *heads]


def qr(text: str, size: float = 25 * mm) -> Drawing:
    """A code that opens the public check of this report. It holds the address of the check and the report number, nothing about the subject."""
    code = QrCodeWidget(text, barLevel="M", barFillColor=NAVY, barBorder=0)
    x0, y0, x1, y1 = code.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(code)
    return d


def heading(title: str, note: str | None = None) -> Table | Paragraph:
    """A section title, with a remark at the right edge where one belongs to it."""
    return p(title, "h1") if note is None else grid([[p(title, "h1"), p(note, "right")]], [WIDTH * 0.62, WIDTH * 0.38], ("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("TOPPADDING", (0, 0), (0, 0), 4), ("BOTTOMPADDING", (0, 0), (0, 0), 7), ("BOTTOMPADDING", (1, 0), (1, 0), 9.5))


class Target(Flowable):
    """An invisible place in the document that a link can open. It notes its page for the contents."""

    def __init__(self, key: str, title: str, pages: dict):
        super().__init__()
        self.key, self.title, self.pages, self.width, self.height = key, title, pages, 0, 0

    def wrap(self, *_):
        return 0, 0

    def draw(self):
        self.canv.bookmarkHorizontal(self.key, 0, 22)
        self.canv.addOutlineEntry(plain(self.title), self.key, 0, 0)
        self.pages[self.key] = self.canv.getPageNumber()


def subheading(title: str, note: str | None = None) -> Paragraph:
    return p(title, "h3")


def section_heading(title: str, key: str, note: str | None, pages: dict) -> Table:
    table = grid([[[Target(key, title, pages), heading(title, note)]]], [WIDTH], ("BOTTOMPADDING", (0, 0), (-1, -1), 0 if note else 7))
    table.keepWithNext = 1                              # a heading never ends a page
    return table


def inner_link(text: str, key: str) -> Paragraph:
    return Paragraph(f'<a href="#{key}" color="#15365B">{html.escape(plain(text), quote=False)}</a>', styles()["cell"])


def rule(before: float = 9, after: float = 9) -> HRFlowable:
    return HRFlowable(width="100%", thickness=0.8, color=BORDER, spaceBefore=before, spaceAfter=after)


class Rounded(Flowable):
    """Content on a surface with round corners."""

    def __init__(self, content: Table, fill, pad: float = 14, radius: float = 9, width: float = WIDTH):
        super().__init__()
        self.content, self.fill, self.pad, self.radius, self.width = content, fill, pad, radius, width

    def wrap(self, *_):
        self.inner = self.content.wrap(self.width - 2 * self.pad, 10000)[1]
        self.height = self.inner + 2 * self.pad
        return self.width, self.height

    def draw(self):
        self.canv.setFillColor(self.fill)
        self.canv.roundRect(0, 0, self.width, self.height, self.radius, stroke=0, fill=1)
        self.content.drawOn(self.canv, self.pad, self.pad)


def verdict(score: float | None, band: str, state: str, minimum: str | None, title: str, text: str) -> Rounded:
    """The box that must be read first: the number, its word, how complete it is, and the one thing that matters most."""
    colour, left = ON_DARK.get(band, HexColor("#CBD5E1")), 47 * mm
    number = Paragraph(f'<font name="{BOLD}" size="34" color="#FFFFFF">{"–" if score is None else format(score, "g")}</font><font name="{REGULAR}" size="12" color="#A9BBD3">\u00a0 / 100</font>', _style("number", 34, 39))
    words = Paragraph(f'<font color="{colour.hexval().replace("0x", "#")}">{html.escape(state)}</font>', _style("state", 10, 13, BOLD))
    side = [p("MODEL SCORE", "boxlabel"), number, words, *([Spacer(1, 2), p(minimum, "boxlabel")] if minimum else []), Spacer(1, 6), scale(score, left - 8 * mm)]
    body = Table([[side, [p(title, "boxhead"), Spacer(1, 5), p(text, "boxtext")]]], colWidths=[left, WIDTH - left - 32], style=TableStyle([*PLAIN, ("LINEAFTER", (0, 0), (0, 0), 0.8, HexColor("#41587A")), ("LEFTPADDING", (1, 0), (1, 0), 16), ("TOPPADDING", (1, 0), (1, 0), 1)]))
    return Rounded(body, NAVY, 16)


# A kind of counterparty keeps its colour in every view; kinds of one level are shades of its colour, and a number or a word always stands beside it.
SHADES = {"high": ("#B91C1C", "#E2675E", "#7F1D1D", "#F2A6A0"), "medium": ("#B7791F", "#DDA94A", "#855512", "#EBCB8F"), "service": ("#2563EB", "#7AA2F4", "#1E3A8A", "#B3CAF9"), "named": ("#0F766E", "#54A9A1", "#134E4A", "#A3D0CB"),
          "contract": ("#7B8CA3",) * 4, "unknown": ("#B7C3D1",) * 4}


def shade(row: dict):
    return HexColor(SHADES[row["level"]][row.get("shade", 0)])


def ring(rows: list[dict], size: float, lines: list[tuple[str, float, str]]) -> Drawing:
    """Parts of one whole. A part that is too thin to see is not made wider: the table beside it names it. ``lines``: text, size and font of the middle."""
    from app.intel.report_charts import slices
    dr, r = Drawing(size, size), size / 2
    for a, b, row in slices(rows):
        dr.add(Wedge(r, r, r, a, b, radius1=r * 0.68, fillColor=shade(row), strokeColor=white if b - a < 359 else None, strokeWidth=0.8))
    if not rows:
        dr.add(Circle(r, r, r * 0.84, fillColor=None, strokeColor=BORDER, strokeWidth=r * 0.32))
    y = r + sum(s for _, s, _ in lines) * 0.62 - lines[0][1] * 0.95
    for i, (text, s, font) in enumerate(lines):
        dr.add(String(r, y, plain(text), textAnchor="middle", fontName=font, fontSize=s, fillColor=NAVY if font == BOLD else MUTED))
        y -= (lines[i + 1][1] if i + 1 < len(lines) else 0) * 1.28
    return dr


def gauge(score: float | None, band: str, size: float = 110) -> Drawing:
    """The model score on a circle from 0 to 100, with the four classes as a thin scale around it. A missing score leaves the circle empty."""
    dr, r, colour = Drawing(size, size), size / 2, BANDS.get(band, NO_BAND)
    for name, start, end in (("Low", 0, 25), ("Medium", 25, 60), ("High", 60, 90), ("Critical", 90, 100)):
        dr.add(Wedge(r, r, r, 90 - end * 3.6 + 1.2, 90 - start * 3.6 - 1.2, radius1=r - 2.6, fillColor=BANDS[name], strokeColor=None))
    inner = r - 5.4
    dr.add(Wedge(r, r, inner, 0, 360, radius1=inner - 11, fillColor=HexColor("#E3E9F0"), strokeColor=None))
    if score:
        dr.add(Wedge(r, r, inner, 90 - min(score, 100) * 3.6, 90, radius1=inner - 11, fillColor=colour, strokeColor=None))
    dr.add(String(r, r - 3, "–" if score is None else format(score, "g"), textAnchor="middle", fontName=BOLD, fontSize=31 if score is None or len(format(score, "g")) < 4 else 25, fillColor=NAVY))
    dr.add(String(r, r - 15, "of 100", textAnchor="middle", fontName=REGULAR, fontSize=8, fillColor=MUTED))
    return dr


def hero(score: float | None, band: str, word: str, coverage: str, title: str, points: list[dict]) -> Table:
    """What must be understood in ten seconds: the number with its class, the main reason, and at most three findings."""
    left = 42 * mm
    under = _style("under", 8, 11, color=MUTED, alignment=TA_CENTER)
    chip_, half = chip(word, BANDS.get(band, NO_BAND), 9), (left - 110) / 2
    side_ = [grid([["", gauge(score, band)]], [half, 110]), Spacer(1, 6), Table([[chip_]], colWidths=[left], style=TableStyle([*PLAIN, ("ALIGN", (0, 0), (-1, -1), "CENTER")])), Spacer(1, 4), Paragraph(html.escape(plain(coverage)), under)]
    rows = [[dot(x["level"]), [p(x["title"], "cellstrong"), p(x["text"], "cell")]] for x in points]
    body = [p("PRIMARY RESULT", "head"), Spacer(1, 2), p(title, "result"), Spacer(1, 7), grid(rows, [5 * mm, WIDTH - left - 46 - 5 * mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 5)) if rows else ""]
    return Table([[side_, body]], colWidths=[left + 18, WIDTH - left - 18], style=TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, -1), SURFACE), ("ROUNDEDCORNERS", [8, 8, 8, 8]), ("LEFTPADDING", (0, 0), (0, 0), 9), ("RIGHTPADDING", (0, 0), (0, 0), 9),
                 ("LEFTPADDING", (1, 0), (1, 0), 14), ("RIGHTPADDING", (1, 0), (1, 0), 12), ("TOPPADDING", (0, 0), (-1, -1), 11), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))


def steps(situation: str, band: str, when: str, title: str, actions: list[str]) -> Rounded:
    """What the reader can do now, in the colour of the situation: a heading and two to four actions."""
    tint, ink = TINTS["match" if situation == "flagged" and band in ("High", "Critical") else situation]
    colour = ink.hexval().replace("0x", "#")
    head = [Paragraph(f'<font color="{colour}">WHAT SHOULD I DO NEXT?</font>', _style("ask", 7.8, 10, SEMI)), Paragraph(f'<font color="{colour}">{html.escape(plain(title))}</font>', _style("adv", 11.4, 15, BOLD)), p(when, "small")]
    body = grid([[Paragraph(f'<font color="{colour}">{i}</font>', _style("no", 9, 12.6, BOLD)), p(a, "act")] for i, a in enumerate(actions, 1)], [5 * mm, WIDTH - 26 - 52 * mm], ("BOTTOMPADDING", (0, 0), (-1, -2), 2.6))
    return Rounded(grid([[head, body]], [47 * mm, WIDTH - 26 - 47 * mm], ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("RIGHTPADDING", (0, 0), (0, 0), 12)), tint, 12)


def tiles(items: list[dict], columns: int = 4, width: float = WIDTH) -> Table:
    """Figures on small cards. Each has its name, its value and what it covers."""
    gap, w = 6, (width - 6 * (columns - 1)) / columns
    widths = [w if i % 2 == 0 else gap for i in range(2 * columns - 1)]
    rows, look = [], [*PLAIN]
    for start in range(0, len(items), columns):
        part = items[start:start + columns]
        rows.append([c for x in part for c in ([p(x["name"], "tilename"), p(x["value"], "tile"), p(x["note"], "tilenote")], "")][:-1] + [""] * (2 * (columns - len(part))))
        rows.append([""] * (2 * columns - 1))
        for i in range(len(part)):
            look += [("BACKGROUND", (2 * i, len(rows) - 2), (2 * i, len(rows) - 2), SURFACE), ("LEFTPADDING", (2 * i, len(rows) - 2), (2 * i, len(rows) - 2), 9), ("RIGHTPADDING", (2 * i, len(rows) - 2), (2 * i, len(rows) - 2), 4), ("TOPPADDING", (2 * i, len(rows) - 2), (2 * i, len(rows) - 2), 5.5), ("BOTTOMPADDING", (2 * i, len(rows) - 2), (2 * i, len(rows) - 2), 6)]
    return Table(rows[:-1], colWidths=widths, rowHeights=[None if i % 2 == 0 else gap for i in range(len(rows) - 1)], hAlign="LEFT", style=TableStyle(look))


def _sign(tone: str) -> Drawing:
    """A sign with a shape of its own for each kind of answer, so that no reader needs the colour."""
    dr, ink = Drawing(13, 12), {"high": HexColor("#B91C1C"), "medium": HexColor("#92500B"), "named": TEAL}.get(tone, HexColor("#64748B"))
    dr.add(Circle(6, 5.4, 5.2, fillColor=ink, strokeColor=None) if tone != "unknown" else Circle(6, 5.4, 4.7, fillColor=None, strokeColor=ink, strokeWidth=1))
    line = lambda *q: dr.add(Shape(points=list(q), operators=[0] + [1] * (len(q) // 2 - 1), strokeColor=white if tone != "unknown" else ink, strokeWidth=1.3, fillColor=None, strokeLineCap=1, strokeLineJoin=1))  # noqa: E731
    if tone == "named":
        line(3.7, 5.3, 5.4, 3.6, 8.4, 7.4)
    elif tone == "high":
        line(6, 8.2, 6, 5.2)
        line(6, 3, 6, 2.9)
    elif tone == "medium":
        line(3.8, 5.4, 8.2, 5.4)
    else:
        line(4, 5.4, 8, 5.4)
    return dr


def status_grid(items: list[dict], columns: int = 3) -> Table:
    """Each check with one of a few fixed answers."""
    w, rows = WIDTH / columns, []
    for start in range(0, len(items), columns):
        rows.append([c for x in items[start:start + columns] for c in (_sign(x["tone"]), [p(x["name"], "tilename"), p(x["status"], "cellstrong"), p(x["detail"], "tilenote")])])
    return grid(rows, [6 * mm, w - 6 * mm] * columns, ("BOTTOMPADDING", (0, 0), (-1, -2), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 1))


def reference(text: str, url: str | None) -> Paragraph:
    """A hash or a name of a record; it opens the public page where there is one."""
    kind = "tiny" if " " not in str(text) else "cell"
    safe = html.escape(plain(text), quote=False)
    return Paragraph(f'<a href="{html.escape(url, quote=True)}" color="#2563EB">{safe}</a>' if str(url or "").startswith("https://") else safe, styles()[kind])


def named(symbol: str, name: str) -> Table:
    chip_ = chip_of(symbol)
    return grid([[chip_, p(name, "cellstrong")]], [chip_.width + 5, 74], ("TOPPADDING", (0, 0), (0, 0), 1))


def chip_of(text: str) -> Drawing:
    """The short name of a network on a small tile; the logos of the networks belong to others."""
    w = pdfmetrics.stringWidth(plain(text), BOLD, 7.4) + 9
    dr = Drawing(w, 12)
    dr.add(Rect(0, -1, w, 12, rx=3, ry=3, fillColor=NAVY2, strokeColor=None))
    dr.add(String(w / 2, 2.3, plain(text), textAnchor="middle", fontName=BOLD, fontSize=7.4, fillColor=white))
    return dr


def advice(situation: str, band: str, when: str, title: str, text: str) -> Rounded:
    """The one next step, in the colour of its situation."""
    tint, ink = TINTS["match" if situation == "flagged" and band in ("High", "Critical") else situation]
    head = Paragraph(f'<font color="{ink.hexval().replace("0x", "#")}">{html.escape(plain(when))}\u00a0 /\u00a0 {html.escape(plain(title))}</font>', _style("adv", 10.2, 14, SEMI))
    return Rounded(grid([[head], [p(text, "body")]], [WIDTH - 28], ("TOPPADDING", (0, 1), (0, 1), 3)), tint, 13)


def state_word(state: str) -> Paragraph:
    ink = STATES.get(state, MUTED).hexval().replace("0x", "#")
    return Paragraph(f'<font color="{ink}">{html.escape(plain(state))}</font>', _style("st", 8.6, 12, SEMI))


def link(text: str, url: str) -> Paragraph:
    """Only https addresses become links; anything else is printed as it is."""
    safe = html.escape(plain(text), quote=False)
    return Paragraph(f'<a href="{html.escape(url, quote=True)}" color="#2563EB">{safe}</a>' if str(url).startswith("https://") else safe, styles()["link"])


def timeline(events: list[dict], day, kinds: bool = False) -> Table:
    """Dates in their order on one line, each with what happened. The dot is coloured; the words carry the meaning."""
    class Line(Flowable):
        def __init__(self, level, first, last):
            super().__init__()
            self.level, self.first, self.last, self.width, self.height = level, first, last, 12, 15

        def wrap(self, *_):
            return self.width, self.height

        def draw(self):
            self.canv.setStrokeColor(BORDER)
            self.canv.setLineWidth(1.2)
            if not self.first:
                self.canv.line(6, 9, 6, 19)
            if not self.last:
                self.canv.line(6, 9, 6, -6)
            self.canv.setFillColor(LEVELS[self.level])
            self.canv.circle(6, 9, 3.6, stroke=0, fill=1)
    rows = [[Line(e["level"], i == 0, i == len(events) - 1), p(day(e["at"]), "cellstrong"), *([p(e["kind"], "cell")] if kinds else []), link(e["text"], e["url"]) if e.get("url") else p(e["text"], "cell")] for i, e in enumerate(events)]
    return grid(rows, [8 * mm, 25 * mm, 23 * mm, WIDTH - 56 * mm] if kinds else [8 * mm, 27 * mm, WIDTH - 35 * mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 5))


def flow(left: tuple, right: tuple, amount: str) -> Drawing:
    """One payment: who sent, who received, what moved. What was not traced stands there as an empty, dashed box."""
    h, w, end, d = 64, 150, 62, Drawing(WIDTH, 64)
    gap = (WIDTH - 2 * w - 2 * end) / 3

    def box(x, width, head, lines, level, dashed=False):
        d.add(Rect(x, 8, width, h - 16, rx=5, ry=5, fillColor=white if dashed else SURFACE, strokeColor=BORDER if dashed else LEVELS[level], strokeWidth=1, strokeDashArray=[3, 2] if dashed else None))
        d.add(String(x + width / 2, h - 22, head, textAnchor="middle", fontName=SEMI, fontSize=7.4, fillColor=MUTED))
        for i, (line, font, size) in enumerate(lines):
            d.add(String(x + width / 2, h - 34 - i * 11, plain(line), textAnchor="middle", fontName=font, fontSize=size, fillColor=MUTED if dashed else TEXT))

    def arrow(x, width, text=None, dashed=False):
        ink = BORDER if dashed else NAVY2
        d.add(Shape(points=[x + 3, h / 2, x + width - 8, h / 2], operators=[0, 1], strokeColor=ink, strokeWidth=1.3, strokeDashArray=[3, 2] if dashed else None, fillColor=None))
        d.add(Shape(points=[x + width - 9, h / 2 + 3.6, x + width - 2, h / 2, x + width - 9, h / 2 - 3.6], operators=[0, 1, 1, 3], fillColor=ink, strokeColor=None))
        if text:
            d.add(String(x + width / 2 - 2, h / 2 + 6, plain(text), textAnchor="middle", fontName=SEMI, fontSize=7.6, fillColor=NAVY))
    short = lambda a: a if len(a) <= 20 else f"{a[:9]}…{a[-7:]}"  # noqa: E731
    box(0, end, "Before", [("not traced", REGULAR, 7.4)], "unknown", True)
    arrow(end, gap * 0.55, dashed=True)
    x = end + gap * 0.55
    wide = WIDTH - 2 * (x + w)
    box(x, w, "Sender", [(short(left[0]), MONO, 7.6), (left[1][:30], SEMI, 7.6)], left[2])
    arrow(x + w, wide, amount)
    box(x + w + wide, w, "Receiver", [(short(right[0]), MONO, 7.6), (right[1][:30], SEMI, 7.6)], right[2])
    arrow(x + 2 * w + wide, gap * 0.55, dashed=True)
    box(WIDTH - end, end, "After", [("not traced", REGULAR, 7.4)], "unknown", True)
    return d


# ------------------------------------------------------------------ charts
def chip(text: str, colour, size: float = 8.6) -> Drawing:
    """A word on its colour. The word alone carries the meaning."""
    _glyphs()
    w = pdfmetrics.stringWidth(text, BOLD, size) + 14
    d = Drawing(w, size + 7)
    d.add(Rect(0, 0, w, size + 7, rx=3, ry=3, fillColor=colour, strokeColor=None))
    d.add(String(7, 4.4, text, fontName=BOLD, fontSize=size, fillColor=white))
    return d


def scale(score: float | None, width: float) -> Drawing:
    """Where the number stands between 0 and 100: the four bands and a mark, on navy."""
    d, names = Drawing(width, 20), (("Low", 0, 25), ("Medium", 25, 60), ("High", 60, 90), ("Critical", 90, 100))
    for name, start, end in names:
        x, w = width * start / 100, width * (end - start) / 100
        here = score is not None and (start <= score < end or (end == 100 and score >= 90))
        d.add(Rect(x, 8, w - 1.2, 4, fillColor=ON_DARK[name] if here else HexColor("#33496B"), strokeColor=None))
        d.add(String(x, 0.5, str(start), fontName=REGULAR, fontSize=6.2, fillColor=HexColor("#A9BBD3")))
    if score is not None:
        x = width * min(score, 99.4) / 100
        d.add(Shape(points=[x - 3, 19, x + 3, 19, x, 13.5], operators=[0, 1, 1, 3], fillColor=white, strokeColor=None))
    return d


def bar(rows: list[dict], width: float = WIDTH, height: float = 11) -> Drawing:
    """One bar of parts that add up to all of it. The shares stand in words above it, so a part too thin to see is still named."""
    d, x = Drawing(width, height), 0.0
    d.add(Rect(0, 0, width, height, fillColor=SURFACE, strokeColor=BORDER, strokeWidth=0.5))
    for r in rows:
        w = width * (r["share_pct"] or 0) / 100
        if w <= 0:
            continue
        w = min(max(w, 0.9), width - x)
        d.add(Rect(x, 0, w, height, fillColor=LEVELS[r["level"]], strokeColor=white if w > 3 else None, strokeWidth=0.8))
        x += w
    return d


def side(title: str, rows: list[dict], words: str) -> Table:
    return grid([[grid([[p(title, "side"), p(words, "right")]], [WIDTH * 0.34, WIDTH * 0.66])], [bar(rows)]], [WIDTH], ("TOPPADDING", (0, 1), (0, 1), 5))


def legend(rows: list[dict], titles: dict) -> Table:
    levels = [x for x in LEVELS if any(r["level"] == x for r in rows)]
    cells = [c for x in levels for c in (dot(x), p(titles[x], "label"))]
    return Table([cells], colWidths=[w for x in levels for w in (4.2 * mm, pdfmetrics.stringWidth(titles[x], REGULAR, 8.2) + 15)], hAlign="LEFT", style=TableStyle(PLAIN))


def dot(level) -> Drawing:
    """``level``: a level, or a row of the exposure, which has a shade of its own."""
    d = Drawing(8, 9)
    d.add(Rect(0, 1, 7, 7, rx=1.6, ry=1.6, fillColor=shade(level) if isinstance(level, dict) else LEVELS[level], strokeColor=None))
    return d


# ------------------------------------------------------------------ figures and tables
def usd(value: float | None) -> str:
    return "–" if value is None else f"${value:,.2f}" if abs(value) < 1000 else f"${value:,.0f}"


def count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


PLAIN = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]


def grid(rows: list[list], widths: list[float], *more) -> Table:
    """Places things beside each other without lines."""
    return Table(rows, colWidths=widths, hAlign="LEFT", style=TableStyle([*PLAIN, *more]))


def table(head: list[str], rows: list[list], widths: list[float], right: tuple = (), pad: float = 3.8) -> Table:
    """A table with thin rules whose head comes back on the next page. Cells: text or a ready flowable."""
    cell = lambda v, i, kind: v if not isinstance(v, (str, int, float, type(None))) else p(v, kind + ("right" if i in right else ""))  # noqa: E731
    data = [[cell(h, i, "head") for i, h in enumerate(head)], *[[cell(v, i, "cell") for i, v in enumerate(r)] for r in rows]]
    return Table(data, colWidths=widths, repeatRows=1, style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, NAVY2), ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDER)]))


def facts(rows: list[tuple], width: float = WIDTH, label: float = 42 * mm) -> Table:
    """Name and value in two columns."""
    return Table([[p(k, "label"), v if not isinstance(v, (str, int, float, type(None))) else p(v, "cell")] for k, v in rows], colWidths=[label, width - label], style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 2.7), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.7), ("LINEBELOW", (0, 0), (-1, -2), 0.4, BORDER)]))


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


def figures(items: list[tuple], width: float = WIDTH) -> Table:
    """Figures in a row: (name, value, note). Each says what it is a share of or where it comes from."""
    w = width / len(items)
    return Table([[[p(name.upper(), "head"), p(value, "figure"), p(note, "small")] for name, value, note in items]], colWidths=[w] * len(items), style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LINEBEFORE", (1, 0), (-1, -1), 0.8, BORDER)]))


def block(*flowables) -> KeepTogether:
    """Stays on one page, so that no heading stands alone and no chart is cut."""
    return KeepTogether([x for f in flowables for x in (f._content if isinstance(f, KeepTogether) else [f])])


__all__ = ["page_count", "chip_of", "named", "reference", "gauge", "hero", "ring", "shade", "status_grid", "steps", "tiles", "inner_link", "subheading", "section_heading", "BANDS", "BLUE", "CondPageBreak", "LEVELS", "MUTED", "NAVY", "NO_BAND", "PageBreak", "Spacer", "TEAL", "WIDTH", "advice", "bar", "block", "chip", "contributions", "count", "document", "dot", "facts", "facts2", "figures", "flow", "grid", "heading", "legend", "link", "mark", "mm",
           "p", "plain", "qr", "rich", "rule", "side", "state_word", "styles", "table", "timeline", "usd", "verdict"]
