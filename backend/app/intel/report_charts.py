"""The drawings of the Advanced report: fund flow, distribution, paths, activity and concentration. Vector shapes and real text, nothing rasterised.

Every drawing names what it shows in words and figures, so it reads the same in grey. A drawing is made only when there is data for it; what was not
traced is drawn as an empty, dashed box and never left out in silence.
"""
import math

from reportlab.graphics.shapes import Drawing, Path, Rect, String, Wedge
from reportlab.lib.colors import Color, HexColor, white
from reportlab.pdfbase import pdfmetrics

from app.intel.report_design import BORDER, LEVELS, MONO, MUTED, NAVY, NAVY2, REGULAR, SEMI, SURFACE, TEXT, WIDTH, _glyphs, plain

IN, OUT = HexColor("#2563EB"), HexColor("#15365B")


def _fit(text: str, font: str, size: float, room: float) -> str:
    """The text, cut with an ellipsis where it would leave its box."""
    _glyphs()
    text = plain(text)
    if pdfmetrics.stringWidth(text, font, size) <= room:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > room:
        text = text[:-1]
    return text + "…"


def _write(d, x, y, text, size=7.6, font=REGULAR, ink=TEXT, anchor="start", room=None):
    d.add(String(x, y, _fit(text, font, size, room) if room else plain(text), textAnchor=anchor, fontName=font, fontSize=size, fillColor=ink))


def _short(address: str, keep: int = 7) -> str:
    return address if len(address) <= 2 * keep + 3 else f"{address[:keep + 2]}…{address[-keep:]}"


def _arrow(d, x0, y0, x1, y1, ink=NAVY2, width=1.2, dash=None):
    a = math.atan2(y1 - y0, x1 - x0)
    ex, ey = x1 - 5 * math.cos(a), y1 - 5 * math.sin(a)
    d.add(Path(points=[x0, y0, ex, ey], operators=[0, 1], strokeColor=ink, strokeWidth=width, strokeDashArray=dash, fillColor=None))
    w = 3.2
    d.add(Path(points=[x1, y1, ex + w * math.sin(a), ey - w * math.cos(a), ex - w * math.sin(a), ey + w * math.cos(a)], operators=[0, 1, 1, 3], fillColor=ink, strokeColor=None))


def _box(d, x, y, w, h, level, lines, dashed=False, fill=None):
    d.add(Rect(x, y, w, h, rx=4, ry=4, fillColor=white if dashed else fill or SURFACE, strokeColor=BORDER if dashed else LEVELS[level], strokeWidth=0.9, strokeDashArray=[3, 2] if dashed else None))
    if not dashed and not fill:
        d.add(Rect(x, y, 3, h, rx=1.2, ry=1.2, fillColor=LEVELS[level], strokeColor=None))
    top = y + h / 2 + (len(lines) - 1) * 4.7 - 2.6
    for i, (text, font, size, ink) in enumerate(lines):
        _write(d, x + w / 2 + 1, top - i * 9.4, text, size, font, ink, "middle", w - 9)


def fund_flow(subject: tuple, ins: list[dict], outs: list[dict], more: tuple, heads: tuple = ("Senders", "This wallet", "Recipients")) -> Drawing:
    """Who paid the wallet, and whom it paid. ``subject``: (address, name, level). Rows: address, name, level, label (amount), note (transfers). ``more``: the rest of each side."""
    rows = max(len(ins), len(outs), 1) + (1 if any(more) else 0)
    step, bw, cw, run = 41, 132, 92, 50
    h = rows * step + 20
    d, mid = Drawing(WIDTH, h), (h - 14) / 2
    cx = WIDTH / 2 - cw / 2
    for x, text, anchor in ((0, heads[0], "start"), (WIDTH / 2, heads[1], "middle"), (WIDTH, heads[2], "end")):
        _write(d, x, h - 8, text.upper(), 7, SEMI, MUTED, anchor)
    for side, items, rest in (("in", ins, more[0]), ("out", outs, more[1])):
        shown = [*items, *([{"rest": rest}] if rest else [])]
        start = mid + (len(shown) - 1) * step / 2
        for i, r in enumerate(shown):
            y, x = start - i * step - 16, 0 if side == "in" else WIDTH - bw
            if "rest" in r:
                _box(d, x, y + 5, bw, 22, "unknown", [(r["rest"], REGULAR, 7.2, MUTED)], dashed=True)
                continue
            _box(d, x, y, bw, 32, r["level"], [(r["name"] or r["title"], SEMI, 7.8, TEXT), (_short(r["address"]), MONO, 6.8, MUTED)])
            at, line, ink = mid - 2 + max(-20, min(20, (y + 16 - mid) * 0.22)), y + 16, LEVELS[r["level"]] if r["level"] in ("high", "medium") else NAVY2
            # a level piece that carries the amount, then a slope to the wallet: no line crosses a figure
            if side == "in":
                d.add(Path(points=[bw, line, bw + run, line], operators=[0, 1], strokeColor=ink, strokeWidth=1.1, fillColor=None))
                _arrow(d, bw + run, line, cx - 3, at, ink, 1.1)
            else:
                d.add(Path(points=[cx + cw + 1, at, WIDTH - bw - run, line], operators=[0, 1], strokeColor=ink, strokeWidth=1.1, fillColor=None))
                _arrow(d, WIDTH - bw - run, line, WIDTH - bw - 2, line, ink, 1.1)
            tx = bw + run / 2 + 1 if side == "in" else WIDTH - bw - run / 2 - 3
            _write(d, tx, line + 3, r["label"], 6.8, SEMI, NAVY, "middle")
            _write(d, tx, line - 8, r["note"], 5.9, REGULAR, MUTED, "middle")
    _box(d, cx, mid - 27, cw, 50, subject[2], [(subject[1], SEMI, 8, white), (_short(subject[0], 6), MONO, 6.6, HexColor("#DCE5F2"))], fill=NAVY)
    return d


def distribution(ins: list[dict], outs: list[dict], centre: str) -> Drawing:
    """Shares of the incoming value on the left and of the outgoing value on the right, as bands whose width is the share. Rows: text, share, level."""
    h, bar, gap, left = 190, 9, 5, 128
    d, mid = Drawing(WIDTH, h), WIDTH / 2
    d.add(Rect(mid - bar / 2, 10, bar, h - 30, fillColor=NAVY, strokeColor=None))
    _write(d, mid, h - 12, centre, 7.6, SEMI, NAVY, "middle")
    for side, rows in (("in", ins), ("out", outs)):
        rows = [r for r in rows if (r["share"] or 0) > 0]
        if not rows:
            _write(d, 0 if side == "in" else WIDTH, h / 2, "no transfer reviewed", 7.6, REGULAR, MUTED, "start" if side == "in" else "end")
            continue
        room, whole = h - 30 - gap * (len(rows) - 1), sum(r["share"] for r in rows)
        sizes = [max(1.2, room * r["share"] / whole) for r in rows]
        scale = room / sum(sizes)
        y, c = h - 20, h - 20
        for r, size in zip(rows, sizes):
            size *= scale
            thick = (h - 30) * r["share"] / whole
            x0, x1 = (left, mid - bar / 2) if side == "in" else (WIDTH - left, mid + bar / 2)
            colour = LEVELS[r["level"]]
            m = (x0 + x1) / 2
            band = Path(fillColor=Color(colour.red, colour.green, colour.blue, alpha=0.34), strokeColor=None)
            band.moveTo(x0, y)
            band.curveTo(m, y, m, c, x1, c)
            band.lineTo(x1, c - thick)
            band.curveTo(m, c - thick, m, y - size, x0, y - size)
            band.closePath()
            d.add(band)
            d.add(Rect(x0 - bar if side == "in" else x0, y - size, bar, size, fillColor=colour, strokeColor=None))
            ty = y - size / 2
            if size > 17:
                _write(d, 0 if side == "in" else WIDTH, ty + 1, r["text"], 7.6, SEMI, TEXT, "start" if side == "in" else "end", left - bar - 5)
                _write(d, 0 if side == "in" else WIDTH, ty - 8, r["words"], 7.2, REGULAR, MUTED, "start" if side == "in" else "end")
            else:
                _write(d, 0 if side == "in" else WIDTH, ty - 2.6, f"{r['words']} {r['text']}", 7, REGULAR, TEXT, "start" if side == "in" else "end", left - bar - 5)
            y -= size + gap
            c -= thick
    return d


def months(rows: list[dict], unit: str) -> Drawing:
    """Incoming above the line, outgoing below it, one pair of bars for each month."""
    h, base, left = 128, 62, 34
    d, most = Drawing(WIDTH, h), max([max(r["in"], r["out"]) for r in rows] + [1e-9])
    room, step = 44, (WIDTH - left) / max(len(rows), 1)
    short = lambda v: f"${v / 1e6:.1f}M" if unit == "usd" and v >= 1e6 else f"${v / 1e3:.0f}k" if unit == "usd" and v >= 1e3 else f"${v:.0f}" if unit == "usd" else f"{v:.0f}"  # noqa: E731
    for v, y in ((most, base + room), (most, base - room)):
        d.add(Path(points=[left, y, WIDTH, y], operators=[0, 1], strokeColor=BORDER, strokeWidth=0.5, fillColor=None))
        _write(d, left - 4, y - 2.5, short(v), 6.4, REGULAR, MUTED, "end")
    _write(d, left - 4, base - 2.5, "0", 6.4, REGULAR, MUTED, "end")
    for i, r in enumerate(rows):
        x, w = left + i * step + step * 0.18, min(step * 0.64, 22)
        d.add(Rect(x, base, w, room * r["in"] / most, fillColor=IN, strokeColor=None))
        d.add(Rect(x, base - room * r["out"] / most, w, room * r["out"] / most, fillColor=HexColor("#7B8CA3"), strokeColor=None))
        if len(rows) <= 12 or i % 3 == 0:
            _write(d, x + w / 2, 4, f"{r['month'][5:]}/{r['month'][2:4]}", 6.2, REGULAR, MUTED, "middle")
    d.add(Path(points=[left, base, WIDTH, base], operators=[0, 1], strokeColor=NAVY2, strokeWidth=0.8, fillColor=None))
    d.add(Rect(left, h - 9, 6, 6, fillColor=IN, strokeColor=None))
    _write(d, left + 9, h - 8.5, "Incoming (above the line)", 6.8, REGULAR, MUTED)
    d.add(Rect(left + 112, h - 9, 6, 6, fillColor=HexColor("#7B8CA3"), strokeColor=None))
    _write(d, left + 121, h - 8.5, "Outgoing (below the line)", 6.8, REGULAR, MUTED)
    return d


def hours(counts: list[int], width: float) -> Drawing:
    """Number of transfers in each hour of the day, UTC."""
    h, base, most = 74, 13, max([*counts, 1])
    d, step = Drawing(width, h), width / 24
    for i, n in enumerate(counts):
        d.add(Rect(i * step + 1, base, step - 2, max(0.6, 46 * n / most), fillColor=NAVY2 if n else BORDER, strokeColor=None))
        if i % 6 == 0:
            _write(d, i * step + 1, 3, f"{i:02d}:00", 6.2, REGULAR, MUTED)
        if n == most:
            _write(d, i * step + step / 2, base + 49, str(n), 6.4, SEMI, TEXT, "middle")
    return d


def ranking(rows: list[tuple], width: float) -> Drawing:
    """Counterparties by their share: (name, share, words, level)."""
    line = 14
    d, most = Drawing(width, line * len(rows)), max([r[1] for r in rows] + [1e-9])
    name = width * 0.46
    for i, (text, share, words, level) in enumerate(rows):
        y = line * (len(rows) - 1 - i)
        _write(d, 0, y + 4, text, 7.4, REGULAR, TEXT, room=name - 6)
        d.add(Rect(name, y + 3, max(0.8, (width - name - 44) * share / most), 7, rx=1.5, ry=1.5, fillColor=LEVELS[level], strokeColor=None))
        _write(d, width, y + 4, words, 7.4, SEMI, TEXT, "end")
    return d


def slices(rows: list[dict]) -> list[tuple[float, float, dict]]:
    """Start and end in degrees of each part with a share, clockwise from the top. The parts are exact shares of their sum and never stretched."""
    rows, out, at = [r for r in rows if (r["share_pct"] or 0) > 0], [], 90.0
    whole = sum(r["share_pct"] for r in rows) or 1
    for r in rows:
        turn = 360 * r["share_pct"] / whole
        out.append((at - turn, at, r) if turn < 359.99 else (0, 360, r))
        at -= turn
    return out


def donut(rows: list[dict], size: float = 104) -> Drawing:
    """Both directions together, by kind. The number of a part is the number of its row in the legend beside it."""
    d, c, r, at = Drawing(size, size), size / 2, size / 2, 90.0
    whole = sum(x["share_pct"] or 0 for x in rows) or 1
    for i, x in enumerate(rows, 1):
        turn = 360 * (x["share_pct"] or 0) / whole
        if turn <= 0:
            continue
        d.add(Wedge(c, c, r, at - turn if turn < 359.9 else 0, at if turn < 359.9 else 360, radius1=r * 0.58, fillColor=LEVELS[x["level"]], strokeColor=white if turn < 359.9 else None, strokeWidth=1))
        if turn >= 16:
            a = math.radians(at - turn / 2)
            _write(d, c + r * 0.79 * math.cos(a), c + r * 0.79 * math.sin(a) - 3, str(i), 8, SEMI, NAVY if x["level"] == "unknown" else white, "middle")
        at -= turn
    return d


def layers(hops: list[dict]) -> Drawing:
    """One bar for each distance from the wallet: flagged, identified and unidentified addresses. What was not reviewed stands there as an empty, dashed bar."""
    line, rows = 19, [*hops, {"hop": max(h["hop"] for h in hops) + 1, "addresses": None}]
    most, left, room = max(h["addresses"] for h in hops) or 1, 92, WIDTH - 92 - 232
    d = Drawing(WIDTH, line * len(rows))
    for i, h in enumerate(rows):
        y = line * (len(rows) - 1 - i)
        _write(d, 0, y + 6, "Direct (hop 1)" if h["hop"] == 1 else f"Hop {h['hop']}" + (" and beyond" if h["addresses"] is None else ""), 8.2, SEMI, NAVY)
        if h["addresses"] is None:
            d.add(Rect(left, y + 3, room, 10, fillColor=None, strokeColor=BORDER, strokeWidth=0.8, strokeDashArray=[3, 2]))
            _write(d, left + room + 10, y + 5.5, "not reviewed", 8, REGULAR, MUTED)
            continue
        plain_, x = h["addresses"] - h["flagged"] - max(0, h["named"] - h["flagged"]), left
        for n, level in ((h["flagged"], "high"), (max(0, h["named"] - h["flagged"]), "service"), (plain_, "unknown")):
            w = room * n / most
            if n:
                d.add(Rect(x, y + 3, w, 10, fillColor=LEVELS[level], strokeColor=None))
            x += w
        _write(d, left + room + 10, y + 5.5, f"{h['addresses']} addresses: {h['flagged']} flagged, {max(0, h['named'] - h['flagged'])} identified, {plain_} unidentified", 8, REGULAR, TEXT, room=222)
    return d


def path(steps: list[dict]) -> Drawing:
    """One possible chain of payments. Steps: address, name, level, and what at most can have moved on to the next one."""
    n = len(steps)
    h, w = 42, min(128, (WIDTH - (n - 1) * 62) / n)
    d, gap = Drawing(WIDTH, h), 62
    for i, s in enumerate(steps):
        x = i * (w + gap)
        _box(d, x, 5, w, 32, s["level"], [(s["name"], SEMI, 7.4, TEXT), (_short(s["address"], 6), MONO, 6.6, MUTED)])
        if i < n - 1:
            _arrow(d, x + w + 3, 21, x + w + gap - 3, 21)
            _write(d, x + w + gap / 2, 25, s["moved"], 6.2, SEMI, NAVY, "middle", gap - 8)
    return d


def line(points: list[tuple], width: float) -> Drawing:
    """The score at each screening of this address: (day, score). Two screenings or more."""
    h, base, top = 70, 14, 52
    d, step = Drawing(width, h), (width - 40) / (len(points) - 1)
    for v in (0, 25, 60, 90, 100):
        y = base + top * v / 100
        d.add(Path(points=[18, y, width, y], operators=[0, 1], strokeColor=BORDER, strokeWidth=0.4, fillColor=None))
        if v != 100:
            _write(d, 14, y - 2.2, str(v), 5.8, REGULAR, MUTED, "end")
    xy = [(26 + i * step, base + top * s / 100) for i, (_, s) in enumerate(points)]
    flat = [v for p in xy for v in p]
    d.add(Path(points=flat, operators=[0] + [1] * (len(xy) - 1), strokeColor=NAVY2, strokeWidth=1.4, fillColor=None))
    for (x, y), (day, s) in zip(xy, points):
        d.add(Rect(x - 2, y - 2, 4, 4, fillColor=NAVY2, strokeColor=white, strokeWidth=0.6))
        _write(d, x, y + 5, f"{s:g}", 6.6, SEMI, TEXT, "middle")
        _write(d, x, 3, day, 5.8, REGULAR, MUTED, "middle")
    return d
