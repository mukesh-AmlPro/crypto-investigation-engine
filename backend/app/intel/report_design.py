"""The look of AMLPro's screening reports: fonts, colours, page frame, charts and tables. It knows nothing about wallets; the report modules fill it.

Text is real text in embedded fonts, charts are vector drawings, and nothing is fetched while a report is made. Every colour has a word or a number
beside it, so a report printed in grey says the same. Sources can hold any characters; what the fonts cannot draw becomes a question mark here and stays
complete in the JSON report.
"""
import functools
import html
import io
from pathlib import Path

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing, Path as Shape, Rect, String
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_RIGHT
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
            "side": _style("side", 9.6, 13, SEMI, NAVY), "boxhead": _style("boxhead", 12, 15.5, BOLD, white), "boxtext": _style("boxtext", 9.4, 14, REGULAR, HexColor("#DCE5F2")), "boxlabel": _style("boxlabel", 7.8, 10, SEMI, HexColor("#A9BBD3")), "note": _style("note", 9, 13.2, color=MUTED), "link": _style("link", 8.8, 12, SEMI, BLUE)}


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


def _kept(story: list) -> list:
    """Joins each heading with the block after it. A block inside a block would be measured wrongly and leave the heading alone at the end of a page."""
    out, heads = [], []
    for item in story:
        if isinstance(item, Table) and getattr(item, "keepWithNext", 0):
            heads.append(item)
        elif heads and isinstance(item, KeepTogether):
            out.append(KeepTogether([*heads, *item._content]))
            heads = []
        else:
            out += [*heads, item]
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


def timeline(events: list[dict], day) -> Table:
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
    rows = [[Line(e["level"], i == 0, i == len(events) - 1), p(day(e["at"]), "cellstrong"), link(e["text"], e["url"]) if e.get("url") else p(e["text"], "cell")] for i, e in enumerate(events)]
    return grid(rows, [8 * mm, 27 * mm, WIDTH - 35 * mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 5))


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


def dot(level: str) -> Drawing:
    d = Drawing(8, 9)
    d.add(Rect(0, 1, 7, 7, rx=1.6, ry=1.6, fillColor=LEVELS[level], strokeColor=None))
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


def figures(items: list[tuple], width: float = WIDTH) -> Table:
    """Figures in a row: (name, value, note). Each says what it is a share of or where it comes from."""
    w = width / len(items)
    return Table([[[p(name.upper(), "head"), p(value, "figure"), p(note, "small")] for name, value, note in items]], colWidths=[w] * len(items), style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LINEBEFORE", (1, 0), (-1, -1), 0.8, BORDER)]))


def block(*flowables) -> KeepTogether:
    """Stays on one page, so that no heading stands alone and no chart is cut."""
    return KeepTogether([x for f in flowables for x in (f._content if isinstance(f, KeepTogether) else [f])])


__all__ = ["inner_link", "subheading", "section_heading", "BANDS", "BLUE", "CondPageBreak", "LEVELS", "MUTED", "NAVY", "NO_BAND", "PageBreak", "Spacer", "TEAL", "WIDTH", "advice", "bar", "block", "chip", "contributions", "count", "document", "dot", "facts", "facts2", "figures", "flow", "grid", "heading", "legend", "link", "mark", "mm",
           "p", "plain", "qr", "rich", "rule", "side", "state_word", "styles", "table", "timeline", "usd", "verdict"]
