"""
pdf_report.py - render ONE BDM's dashboard as a portrait A4 PDF (no score breakdown).

Needs:  pip install reportlab matplotlib
Usage:  pdf_bytes = build_dashboard_pdf(view, S=scoring, rules=rules, qmarks=qmarks,
                                        area_type="Urban", data_upto="Oct 2026")
`view` is the object returned by scoring.build_view(...), the same one the Tracker tab uses.
"""
from __future__ import annotations

import io
import types
import os
from datetime import datetime
from xml.sax.saxutils import escape as _esc

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.graphics.shapes import Circle, Drawing, Group, Polygon, PolyLine, Rect  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, Image, KeepInFrame, PageBreak, PageTemplate,  # noqa: E402
                                Paragraph, Spacer, Table, TableStyle)

# ------------------------------------------------------------------ palette
GREEN, DGREEN, MID, LIGHT = "#16A51E", "#0E6B14", "#5BBF62", "#A8D5AB"
INK, GREY, RED, BORDER = "#141414", "#BDBDBD", "#b3261e", "#d9d9d9"
AMBER = "#E3A72F"
hx = colors.HexColor


# ------------------------------------------------------------------ fonts (DejaVu ships with matplotlib -> has ₹ and →)
def _register_fonts():
    try:
        d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
        pdfmetrics.registerFont(TTFont("DJ", os.path.join(d, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DJ-B", os.path.join(d, "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFont(TTFont("DJ-I", os.path.join(d, "DejaVuSans-Oblique.ttf")))
        pdfmetrics.registerFontFamily("DJ", normal="DJ", bold="DJ-B", italic="DJ-I", boldItalic="DJ-B")
        return "DJ", "DJ-B", "DJ-I", True
    except Exception:  # noqa: BLE001
        return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", False


FONT, BOLD, ITAL, UNICODE_OK = _register_fonts()


def esc(x) -> str:
    s = "" if x is None else str(x)
    if not UNICODE_OK:
        s = s.replace("→", "->").replace("₹", "Rs ")
    return _esc(s)


# ------------------------------------------------------------------ small helpers
def isnum(x) -> bool:
    try:
        return x is not None and not isinstance(x, str) and bool(pd.notna(x))
    except Exception:  # noqa: BLE001
        return False


def fnum(x, nd=0) -> str:
    return "—" if not isnum(x) else f"{float(x):,.{nd}f}"


def arr(vals):
    return np.array([np.nan if not isnum(x) else float(x) for x in vals], dtype=float)


def mfmt(ts, f="%b %Y") -> str:
    return "" if ts is None or pd.isna(ts) else ts.strftime(f)


def _span(*series):
    """Month window of ONE card: from the first month where any series has a value to the last such month.
    Months with nothing recorded in between stay; those before the first / after the last value are dropped.
    Returns (lo, hi) inclusive, or None when no series has a value."""
    n = max((len(s) for s in series), default=0)
    hit = [i for i in range(n) if any(i < len(s) and isnum(s[i]) for s in series)]
    return (hit[0], hit[-1]) if hit else None


# ------------------------------------------------------------------ matplotlib charts
CHART_W, CHART_H = 3.8, 1.3   # sized for the half-width cards on a portrait page
# "wide" mode (more than 8 months): the parameter cards are full width, so charts are drawn wider and
# every value label is shown. build_dashboard_pdf sets this for each PDF.
_SIZE = {"w": CHART_W, "h": CHART_H, "wide": False}


def _new(labels, w=None, h=None):
    w = _SIZE["w"] if w is None else w
    h = _SIZE["h"] if h is None else h
    fig, ax = plt.subplots(figsize=(w, h), dpi=200)
    n = len(labels)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#999999")
    ax.tick_params(labelsize=6.5, length=2, colors="#444444")
    ax.set_xticks(range(n))
    rot = n > 18                                              # very many months: slanted labels
    two_line = n > 8 and not rot and w < 6                    # half-width charts: "Oct\n25" instead of slanting
    ax.set_xticklabels([l.replace(" ", "\n") for l in labels] if two_line else labels,
                       rotation=45 if rot else 0, ha="right" if rot else "center")
    ax.set_xlim(-0.6, n - 0.4)
    ax.grid(axis="y", color="#e6e6e6", lw=0.6)
    ax.set_axisbelow(True)
    return fig, ax


def _png(fig, legend_ax=None):
    if legend_ax is not None:
        h, l = legend_ax.get_legend_handles_labels()
        if h:
            legend_ax.legend(h, l, fontsize=6, frameon=False, ncol=4, loc="lower left",
                             bbox_to_anchor=(0, 1.0), handlelength=1.2, columnspacing=1.2)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", pad_inches=0.05, facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf


def _img(buf, width):
    ir = ImageReader(buf)
    iw, ih = ir.getSize()
    buf.seek(0)
    return Image(buf, width=width, height=width * ih / iw)


def _vlabels(ax, xs, vals, nd=0, dy=0.0, size=None):
    size = size or (6.4 if _SIZE["wide"] else 5.8)
    for x, v in zip(xs, vals):
        if not np.isnan(v):
            ax.text(x, v + dy, f"{v:,.{nd}f}", ha="center", va="bottom", fontsize=size, color="#222222")


def _grouped(ax, labels, series, nd=0):
    n, k = len(labels), len(series)
    w = 0.8 / k
    for j, (name, color, vals) in enumerate(series):
        a = arr(vals)
        xs = np.arange(n) - 0.4 + w * (j + 0.5)
        ax.bar(xs, np.nan_to_num(a), w * 0.92, color=color, label=name)
        if (n <= 12 and k <= 3) or (k == 4 and n <= 6):
            _vlabels(ax, xs, a, nd, size=5.2 if k == 4 else None)
    ax.margins(y=0.15)


def ch_score(labels, scores):
    fig, ax = _new(labels, w=6.4, h=0.95)
    a = arr(scores)
    xs = np.arange(len(labels))
    ax.bar(xs, np.nan_to_num(a), 0.55, color=LIGHT)
    ax.plot(xs, a, color=DGREEN, marker="o", ms=4, lw=1.6)
    _vlabels(ax, xs, a, 1, dy=2)
    ax.set_ylim(0, 112)
    ax.set_yticks([0, 25, 50, 75, 100])
    return _png(fig)


def ch_stack(labels, series, nd=0):
    fig, ax = _new(labels)
    n = len(labels)
    bottom = np.zeros(n)
    total = sum(np.nan_to_num(arr(vals)) for _, _, vals in series)
    floor = max(float(np.max(total)) if n else 0, 1e-9) * (0.07 if _SIZE["wide"] else 0.09)
    for name, color, vals in series:
        a = np.nan_to_num(arr(vals))
        ax.bar(range(n), a, 0.6, bottom=bottom, color=color, label=name)
        if n <= 12:                                       # value inside each segment that is tall enough
            tc = "#1a1a1a" if color in (LIGHT, GREY) else "white"
            for x, v0, b0 in zip(range(n), a, bottom):
                if v0 >= floor:
                    ax.text(x, b0 + v0 / 2, f"{v0:,.{nd}f}", ha="center", va="center",
                            fontsize=6.2 if _SIZE["wide"] else 5.6, color=tc)
        bottom += a
    ax.margins(y=0.08)
    return _png(fig, ax)


def ch_bars_line(labels, bars, line_name, line_vals, line_color=INK):
    """Combo chart in ONE panel: columns use the lower part, the line (secondary axis) floats above them,
    so neither hides the other's value labels."""
    fig, ax = _new(labels)
    n = len(labels)
    xs = np.arange(n)
    _grouped(ax, labels, bars)
    allv = [float(x) for _, _, v in bars for x in arr(v) if not np.isnan(x)]
    bmax = max([1.0] + allv)
    ax.set_ylim(0, bmax * 2.35)
    ax.set_yticks(sorted({0.0, round(bmax / 2), float(round(bmax))}))
    ax2 = ax.twinx()
    a_ = arr(line_vals)
    lmax = float(np.nanmax(a_)) if not np.all(np.isnan(a_)) else 1.0
    lmax = max(lmax, 1.0)
    ax2.plot(xs, a_, color=line_color, marker="o", ms=3.4, lw=1.4, label=line_name)
    ax2.set_ylim(-lmax * 1.3, lmax * 1.35)
    ax2.set_yticks([])
    for sp in ("top", "right"):
        ax2.spines[sp].set_visible(False)
    _vlabels(ax2, xs, a_, 0, dy=0)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=6, frameon=False, ncol=4, loc="lower left",
              bbox_to_anchor=(0, 1.0), handlelength=1.2, columnspacing=1.2)
    return _png(fig)


def ch_grouped(labels, series, nd=0, w=None, h=None):
    fig, ax = _new(labels, w, h)
    _grouped(ax, labels, series, nd)
    if nd == 0:                                    # counts: whole-number ticks only
        from matplotlib.ticker import MaxNLocator
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    return _png(fig, ax)


def ch_line(labels, vals, name, color=INK, nd=0):
    fig, ax = _new(labels)
    a = arr(vals)
    xs = np.arange(len(labels))
    ax.plot(xs, a, color=color, marker="o", ms=4, lw=1.6, label=name)
    if len(labels) <= 14:
        _vlabels(ax, xs, a, nd, dy=0)
    ax.set_ylim(bottom=0)
    ax.margins(y=0.2)
    return _png(fig, ax)


def ch_lollipop(labels, vals, name):
    fig, ax = _new(labels)
    a = arr(vals)
    xs = np.arange(len(labels))
    for x, v in zip(xs, a):
        if not np.isnan(v):
            ax.vlines(x, 0, v, color=LIGHT, lw=2)
    ax.scatter(xs, a, color=GREEN, s=26, zorder=3, label=name)
    _vlabels(ax, xs, a, 0, dy=0)
    ax.set_ylim(bottom=0)
    ax.margins(y=0.2)
    return _png(fig, ax)


def ch_quest(labels, marks, results):
    fig, ax = _new(labels, h=1.45)
    xs = np.arange(len(labels))
    a = arr(marks)
    cols = [GREEN if r in ("Qualified", "Qual.") else (INK if r not in ("", "–") else GREY) for r in results]
    ax.bar(xs, np.nan_to_num(a), 0.55, color=cols)
    for x, v, r in zip(xs, a, results):
        ax.text(x, (0 if np.isnan(v) else v) + 0.03, r or "No quest", ha="center", va="bottom",
                fontsize=5.5 if len(labels) > 6 else 6.2, color="#222222")
    ax.set_ylim(0, 1.3)
    ax.set_yticks([0, 0.5, 1])
    return _png(fig)


def ch_funnel(items):
    fig, ax = plt.subplots(figsize=(5.2, 0.8), dpi=200)
    names = [i[0] for i in items][::-1]
    vals = [i[1] for i in items][::-1]
    cols = [i[2] for i in items][::-1]
    ax.barh(names, vals, color=cols, height=0.6)
    mx = max(max(vals), 1)
    for y, v in enumerate(vals):
        ax.text(v + mx * 0.02, y, f"{v:,.0f}", va="center", fontsize=6.5)
    ax.set_xlim(0, mx * 1.18)
    for s in ("top", "right", "bottom"):
        ax.spines[s].set_visible(False)
    ax.set_xticks([])
    ax.tick_params(labelsize=6.5, length=0)
    return _png(fig)


# ------------------------------------------------------------------ platypus helpers
def _styles():
    f = dict(fontName=FONT, textColor=hx(INK))
    return {
        "title": ParagraphStyle("title", fontName=BOLD, fontSize=15, leading=18, textColor=hx(INK)),
        "sub": ParagraphStyle("sub", fontSize=7, leading=9, textColor=hx("#777777"), **{"fontName": FONT}),
        "ct": ParagraphStyle("ct", fontName=BOLD, fontSize=9, leading=11, textColor=hx(INK)),
        "note": ParagraphStyle("note", fontSize=6.6, leading=8.6, textColor=hx("#555555"), fontName=FONT),
        "sec": ParagraphStyle("sec", fontName=BOLD, fontSize=8, leading=10, textColor=hx(GREEN),
                              spaceBefore=8, spaceAfter=1, keepWithNext=1),
        "sech": ParagraphStyle("sech", fontName=BOLD, fontSize=11, leading=14, spaceAfter=5, keepWithNext=1,
                               textColor=hx(INK)),
        "lbl": ParagraphStyle("lbl", fontName=BOLD, fontSize=5.8, leading=7.5, textColor=hx("#888888")),
        "val": ParagraphStyle("val", fontName=BOLD, fontSize=8.5, leading=10.5, textColor=hx(INK)),
        "nm": ParagraphStyle("nm", fontName=BOLD, fontSize=19, leading=22, textColor=hx(INK)),
        "pill": ParagraphStyle("pill", fontName=BOLD, fontSize=6.5, leading=8, textColor=hx(DGREEN)),
        "quote": ParagraphStyle("quote", fontName=ITAL, fontSize=9, leading=12.5, textColor=hx(INK)),
        "big": ParagraphStyle("big", fontName=BOLD, fontSize=22, leading=26, textColor=hx(INK)),
        "big2": ParagraphStyle("big2", fontName=BOLD, fontSize=16, leading=19, textColor=hx(INK)),
        "wl": ParagraphStyle("wl", fontName=BOLD, fontSize=6.2, leading=8, textColor=colors.white),
        "ws": ParagraphStyle("ws", fontName=FONT, fontSize=7, leading=9, textColor=colors.white),
        "wb": ParagraphStyle("wb", fontName=BOLD, fontSize=34, leading=38, textColor=colors.white, alignment=1),
        "wc": ParagraphStyle("wc", fontName=FONT, fontSize=7, leading=9, textColor=colors.white, alignment=1),
        "_": f,
    }


def month_table(labels, rows, width, nd=0):
    n = len(labels)
    roomy = width > 400 and n <= 18                       # full-width card: keep the table readable
    fs = 6.5 if (n <= 7 or roomy) else (5.8 if n <= 10 else 5.2)
    first = 92 if width > 400 else 66
    data = [[""] + [l.replace(" ", "\n") for l in labels]] if (n > 8 and not roomy) else [[""] + list(labels)]
    for name, vals in rows:
        data.append([name] + [fnum(x, nd) for x in vals])
    t = Table(data, colWidths=[first] + [(width - first) / n] * n, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), FONT, fs), ("FONT", (0, 0), (-1, 0), BOLD, fs),
        ("FONT", (0, 1), (0, -1), BOLD, fs),
        ("TEXTCOLOR", (0, 0), (-1, 0), hx("#666666")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, hx("#999999")),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, hx("#e5e5e5")),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    return t


def text_table(labels, name, texts, width):
    n = len(labels)
    roomy = width > 400 and n <= 18
    fs = 6.0 if (n <= 7 or roomy) else 5.0
    first = 66
    cell = ParagraphStyle("cell", fontName=FONT, fontSize=fs, leading=fs + 1.5, alignment=2)
    hl = [l.replace(" ", "\n") for l in labels] if (n > 8 and not roomy) else list(labels)
    data = [[""] + hl, [name] + [Paragraph(esc(t), cell) for t in texts]]
    t = Table(data, colWidths=[first] + [(width - first) / n] * n, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), BOLD, fs + 0.5), ("FONT", (0, 1), (0, 1), BOLD, fs + 0.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), hx("#666666")), ("ALIGN", (1, 0), (-1, 0), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, hx("#999999")),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    return t


def cards_row(cards, widths, gap=6):
    """cards = list of flowable-lists; widths = column widths of each card."""
    cells, cw = [], []
    for i, (c, w) in enumerate(zip(cards, widths)):
        if i:
            cells.append("")
            cw.append(gap)
        cells.append(c)
        cw.append(w)
    t = Table([cells], colWidths=cw, hAlign="LEFT")
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
          ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
    for i in range(len(cards)):
        c = i * 2
        st.append(("BOX", (c, 0), (c, 0), 0.6, hx(BORDER)))
    for i in range(len(cards) - 1):  # gap cells carry no padding
        g = i * 2 + 1
        st += [("LEFTPADDING", (g, 0), (g, 0), 0), ("RIGHTPADDING", (g, 0), (g, 0), 0)]
    t.setStyle(TableStyle(st))
    return t


# ------------------------------------------------------------------ BDM of the Month + target achievement
def _award_icon(cat, size=22):
    """Small round icon; glyph chosen from keywords in the category name."""
    c = str(cat).lower()
    d = Drawing(size, size)
    d.add(Circle(size / 2, size / 2, size / 2, fillColor=hx("#3E8F44"), strokeColor=None))
    W = colors.white
    if "territory" in c or "manager" in c:                    # trophy
        d.add(Polygon([6, 16, 16, 16, 15, 11, 12.5, 9.5, 9.5, 9.5, 7, 11], fillColor=W, strokeColor=None))
        d.add(Rect(10, 6.5, 2, 3, fillColor=W, strokeColor=None))
        d.add(Rect(7, 5, 8, 1.6, fillColor=W, strokeColor=None))
    elif "revenue" in c or "collection" in c:                 # trend line
        d.add(PolyLine([5, 6.5, 9, 10.5, 12, 8.5, 17, 15], strokeColor=W, strokeWidth=1.6))
        d.add(Polygon([13.5, 15.5, 17.5, 15.5, 17.5, 11.5], fillColor=W, strokeColor=None))
    elif "customer" in c:                                     # people
        d.add(Circle(8.5, 14, 2.6, fillColor=W, strokeColor=None))
        d.add(Polygon([4, 5.5, 4, 9, 6, 11, 11, 11, 13, 9, 13, 5.5], fillColor=W, strokeColor=None))
        d.add(Circle(14.5, 13.5, 2, fillColor=W, strokeColor=None))
        d.add(Polygon([14, 6, 14, 10, 15, 10.5, 18, 10, 18, 6], fillColor=W, strokeColor=None))
    elif "sales" in c or "blazer" in c:                       # target
        d.add(Circle(11, 11, 7, fillColor=None, strokeColor=W, strokeWidth=1.3))
        d.add(Circle(11, 11, 4, fillColor=None, strokeColor=W, strokeWidth=1.3))
        d.add(Circle(11, 11, 1.4, fillColor=W, strokeColor=None))
    else:                                                     # star
        import math
        pts = []
        for k in range(10):
            r = 7.5 if k % 2 == 0 else 3.1
            a = math.pi / 2 + k * math.pi / 5
            pts += [11 + r * math.cos(a), 11 + r * math.sin(a)]
        d.add(Polygon(pts, fillColor=W, strokeColor=None))
    return d


def _badge_icon(cat, size=26):
    """Octagon badge: white ring, green face, white glyph."""
    d = Drawing(size, size)
    def octagon(inset, fill):
        s_ = size - 2 * inset
        o = inset
        pts = [(.3, 0), (.7, 0), (1, .3), (1, .7), (.7, 1), (.3, 1), (0, .7), (0, .3)]
        flat = []
        for px, py in pts:
            flat += [o + px * s_, o + py * s_]
        d.add(Polygon(flat, fillColor=fill, strokeColor=None))
    octagon(0, colors.white)
    octagon(2, hx(GREEN))
    glyph = _award_icon(cat, 22)
    g = Group(*glyph.contents[1:])                   # skip the round background of the small icon
    k = (size - 6) / 22                              # fit the glyph inside the face of the octagon
    g.transform = (k, 0, 0, k, 3, 3)
    d.add(g)
    return d


def badges_strip(awards, width):
    """'BDM of the Month' strip for the profile card: one octagon badge per award with its title and month chips."""
    per = 5
    cw = width / per
    t_style = ParagraphStyle("bgt", fontName=BOLD, fontSize=5.3, leading=6.4, textColor=hx(INK), alignment=1)
    c_style = ParagraphStyle("bgc", fontName=BOLD, fontSize=5.6, leading=8, textColor=hx(INK), alignment=1)
    rows = []
    for i in range(0, len(awards), per):
        cells = []
        for title, chips in awards[i:i + per]:
            chip_txt = "&nbsp;".join(f'<font backColor="{DGREEN}" color="white">&nbsp;{esc(c)}&nbsp;</font>' for c in chips)
            cells.append([_badge_icon(title), Spacer(1, 2), Paragraph(esc(str(title).upper()), t_style),
                          Spacer(1, 2), Paragraph(chip_txt, c_style)])
        cells += [""] * (per - len(cells))
        rows.append(cells)
    t = Table(rows, colWidths=[cw] * per, hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _target_colour(p):
    return GREEN if p >= 100 else (LIGHT if p >= 75 else INK)


def ch_target(labels, vals, w=4.7, h=1.9):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    fig, ax = _new(labels, w=w, h=h)
    a = arr(vals)
    xs = np.arange(len(labels))
    for x, v in zip(xs, a):
        if not np.isnan(v):
            ax.bar(x, v, 0.55, color=_target_colour(v))
            ax.text(x, v + 2, f"{v:.0f}%", ha="center", va="bottom", fontsize=6.5, fontweight="bold", color=INK)
    ax.axhline(100, ls="--", color=INK, lw=0.8)
    top = max(115, float(np.nanmax(a)) * 1.18) if not np.all(np.isnan(a)) else 115
    ax.set_ylim(0, top)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_yticklabels([f"{t}%" for t in (0, 25, 50, 75, 100)])
    ax.annotate("Target\n100%", xy=(1.0, 100), xycoords=("axes fraction", "data"), xytext=(3, 0),
                textcoords="offset points", fontsize=5.5, va="center", color=INK, annotation_clip=False)
    handles = [Patch(color=GREEN, label="Target met (100%+)"), Patch(color=LIGHT, label="Close (75-99%)"),
               Patch(color=INK, label="Below 75%"), Line2D([0], [0], color=INK, ls="--", lw=0.8, label="Monthly target")]
    ax.legend(handles=handles, fontsize=5.6, frameon=False, ncol=4, loc="lower left", bbox_to_anchor=(0, 1.0),
              handlelength=1.2, columnspacing=1.0)
    return _png(fig)


def tasks_items(tasks, labels, inner_w, half=False):
    """Flowables for the 'Corporate tasks' card. tasks = {'created','completed','pct'} lists (extras.task_series)."""
    cr, co, pc = tasks["created"], tasks["completed"], tasks["pct"]
    r_ = _span(cr, co)                                # chart runs from its first month with a value to its last
    if r_ is None:
        return [Paragraph("No corporate task data for this BDM in the selected period.",
                          ParagraphStyle("na3", fontName=FONT, fontSize=7, leading=9, textColor=hx("#555555")))]
    cr, co, pc, labels = [list(x[r_[0]:r_[1] + 1]) for x in (cr, co, pc, labels)]
    n = len(labels)
    tc = sum(x for x in cr if x is not None)
    td = sum(x for x in co if x is not None)
    overall = f"{td / tc * 100:.0f}%" if tc > 0 else "—"
    latest = pc[-1]
    prev = pc[-2] if n > 1 else None
    sub = f"{latest - prev:+.0f} pts vs previous month" if latest is not None and prev is not None else ""

    lb = ParagraphStyle("kl", fontName=BOLD, fontSize=5.6, leading=7, textColor=hx("#666666"))
    bg = ParagraphStyle("kb", fontName=BOLD, fontSize=16, leading=19, textColor=hx(INK))
    sm = ParagraphStyle("ks", fontName=FONT, fontSize=5.8, leading=7.2, textColor=hx("#666666"))
    wl = ParagraphStyle("kwl", parent=lb, textColor=colors.white)
    wb_ = ParagraphStyle("kwb", parent=bg, textColor=colors.white)
    ws = ParagraphStyle("kws", parent=sm, textColor=colors.white)

    def box(label, big, small, hl=False):
        a_, b_, c_ = (wl, wb_, ws) if hl else (lb, bg, sm)
        return [Paragraph(esc(label), a_), Paragraph(esc(big), b_), Paragraph(esc(small), c_)]

    if half:                                  # half-width card: smaller numbers, four boxes in one row
        for sty in (bg, wb_):
            sty.fontSize, sty.leading = 12, 14
    boxes = [[box(f"LATEST · {labels[-1].upper()}", "—" if latest is None else f"{latest:.0f}%", sub, True),
              box("OVERALL", overall, f"{labels[0]} → {labels[-1]}")],
             [box("CREATED", fnum(tc), "tasks in the months shown"),
              box("COMPLETED", fnum(td), "tasks in the months shown")]]
    if half:
        row = Table([[boxes[0][0], boxes[0][1], boxes[1][0], boxes[1][1]]], colWidths=[inner_w / 4] * 4, hAlign="LEFT")
        row.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, hx(BORDER)), ("INNERGRID", (0, 0), (-1, -1), 0.4, hx(BORDER)),
                                 ("BACKGROUND", (0, 0), (0, 0), hx(DGREEN)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        chart = ch_grouped(labels, [("Tasks created", LIGHT, cr), ("Tasks completed", GREEN, co)], w=3.6, h=0.95)
        return [_img(chart, inner_w), Spacer(1, 3), row, Spacer(1, 3),
                month_table(labels, [("Created", cr), ("Completed", co), ("Completion %", pc)], inner_w)]
    sw = inner_w * 0.34
    st_ = Table(boxes, colWidths=[sw / 2 - 2] * 2, hAlign="LEFT")
    st_.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, hx(BORDER)), ("INNERGRID", (0, 0), (-1, -1), 0.4, hx(BORDER)),
                             ("BACKGROUND", (0, 0), (0, 0), hx(DGREEN)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    chart = ch_grouped(labels, [("Tasks created", LIGHT, cr), ("Tasks completed", GREEN, co)], w=4.7, h=1.9)
    nest = Table([[_img(chart, inner_w * 0.62), st_]], colWidths=[inner_w * 0.64, inner_w * 0.36], hAlign="LEFT")
    nest.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return [nest, Spacer(1, 3),
            month_table(labels, [("Created", cr), ("Completed", co), ("Completion %", pc)], inner_w)]


def moves_items(moves, inner_w):
    """Flowables for the 'Transfer & retention' timeline card. moves = extras.moves_display(...):
    {'transferred', 'resigned', 'events': [{'kind', 'when', 'lines', 'note'}]} in date order."""
    ev = moves["events"]
    COL = {"resign": RED, "retain": GREEN, "transfer": DGREEN}
    NAME = {"resign": "RESIGNED", "retain": "RETAINED", "transfer": "TRANSFERRED"}
    pill_s = ParagraphStyle("tlp", fontName=BOLD, fontSize=5.8, leading=7, textColor=colors.white, alignment=1)
    date_s = ParagraphStyle("tld", fontName=BOLD, fontSize=9.5, leading=11.5, textColor=hx(INK), alignment=1)
    date_r = ParagraphStyle("tldr", parent=date_s, textColor=hx(RED))
    sub_s = ParagraphStyle("tls", fontName=FONT, fontSize=6.6, leading=8.4, textColor=hx("#555555"), alignment=1)
    note = ParagraphStyle("tln", fontName=FONT, fontSize=7, leading=9, textColor=hx("#555555"))
    tight = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
             ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]

    def pill(text, color, w=64):
        t = Table([[Paragraph(text, pill_s)]], colWidths=[w], hAlign="CENTER")
        t.setStyle(TableStyle(tight + [("BACKGROUND", (0, 0), (-1, -1), hx(color)),
                                       ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return t

    # status pills, top right
    st_items = [(("TRANSFERRED", DGREEN) if moves["transferred"] else ("NOT TRANSFERRED", "#DFE7E1"), 70)]
    if moves["resigned"]:
        st_items += [(("RESIGNED", RED), 56), (("RETAINED", GREEN), 56)]
    else:
        st_items += [(("NOT RESIGNED", "#DFE7E1"), 62)]
    cells, widths = [], []
    gapw = 4
    for (txt, colr), w in st_items:
        grey = colr == "#DFE7E1"
        if cells:
            cells.append("")
            widths.append(gapw)
        cells.append(Table([[Paragraph(txt, ParagraphStyle("sp", parent=pill_s,
                                                            textColor=hx("#5A635D") if grey else colors.white))]],
                           colWidths=[w], style=TableStyle(tight + [("BACKGROUND", (0, 0), (-1, -1), hx(colr)),
                                                                   ("TOPPADDING", (0, 0), (-1, -1), 2),
                                                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 2)])))
        widths.append(w)
    status = Table([[""] + cells], colWidths=[max(10, inner_w - sum(widths))] + widths, hAlign="LEFT")
    status.setStyle(TableStyle(tight))
    out = [status, Spacer(1, 4)]

    if not ev:
        return out + [Paragraph("No transfer or resignation on record for this BDM.", note)]

    per_row = 5
    for r0 in range(0, len(ev), per_row):
        row = ev[r0:r0 + per_row]
        cw = inner_w / max(len(row), 3)
        w_total = cw * len(row)
        rows = [[], [], [], []]
        for i, x in enumerate(row):
            k = x["kind"]
            line = Drawing(cw, 12)
            x0 = cw / 2 if i == 0 else 0
            x1 = cw / 2 if i == len(row) - 1 else cw
            if x1 > x0:
                line.add(PolyLine([x0, 7, x1, 7], strokeColor=hx("#C9D6CC"), strokeWidth=1.4))
            line.add(Circle(cw / 2, 7, 5, fillColor=hx(COL[k]), strokeColor=None))
            rows[0].append(line)
            rows[1].append(Paragraph(esc(x["when"] or "Date not given"), date_r if k == "resign" else date_s))
            rows[2].append(pill(NAME[k], COL[k]))
            subs = [esc(x["note"])] if x["note"] else []
            subs += [f"<b>{esc(a_)}</b> {esc(f_)} → {esc(t_)}" for a_, f_, t_ in x["lines"]]
            rows[3].append(Paragraph("<br/>".join(subs), sub_s))
        t = Table(rows, colWidths=[cw] * len(row), hAlign="LEFT")
        t.setStyle(TableStyle(tight + [("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                       ("LEFTPADDING", (0, 1), (-1, -1), 4), ("RIGHTPADDING", (0, 1), (-1, -1), 4),
                                       ("TOPPADDING", (0, 1), (-1, 1), 3), ("TOPPADDING", (0, 2), (-1, 2), 3),
                                       ("TOPPADDING", (0, 3), (-1, 3), 3), ("BOTTOMPADDING", (0, 3), (-1, 3), 2)]))
        out += [t, Spacer(1, 4)]
    return out


def target_items(target, v, labels, inner_w, half=False):
    """Flowables for the 'Target achievement by month' card, or None when there is nothing to show."""
    vals = list(target)     # Achievement % per month in view, None where missing (from extras.target_series)
    r_ = _span(vals)                                  # chart runs from its first month with a value to its last
    if r_ is None:
        return [Paragraph("No achievement data for this BDM in the selected period.",
                          ParagraphStyle("na2", fontName=FONT, fontSize=7, leading=9, textColor=hx("#555555")))]
    vals, labels, months = [list(x[r_[0]:r_[1] + 1]) for x in (vals, labels, v.months)]
    got = [(i, x) for i, x in enumerate(vals) if x is not None]
    latest = vals[-1]
    prev = vals[-2] if len(vals) > 1 else None
    sub = f"{latest - prev:+.0f} pts vs previous month" if latest is not None and prev is not None else ""
    bi, bv = max(got, key=lambda t: t[1])
    avg = sum(x for _, x in got) / len(got)
    on_t = sum(1 for _, x in got if x >= 100)
    f0, l0 = got[0][0], got[-1][0]

    lb = ParagraphStyle("tl", fontName=BOLD, fontSize=5.6, leading=7, textColor=hx("#666666"))
    bg = ParagraphStyle("tb", fontName=BOLD, fontSize=16, leading=19, textColor=hx(INK))
    sm = ParagraphStyle("ts", fontName=FONT, fontSize=5.8, leading=7.2, textColor=hx("#666666"))
    wl = ParagraphStyle("twl", parent=lb, textColor=colors.white)
    wb_ = ParagraphStyle("twb", parent=bg, textColor=colors.white)
    ws = ParagraphStyle("tws", parent=sm, textColor=colors.white)

    def box(label, big, small, hl=False):
        a_, b_, c_ = (wl, wb_, ws) if hl else (lb, bg, sm)
        return [Paragraph(esc(label), a_), Paragraph(esc(big), b_), Paragraph(esc(small), c_)]

    if half:
        for sty in (bg, wb_):
            sty.fontSize, sty.leading = 12, 14
    boxes = [[box(f"LATEST · {labels[-1].upper()}", "—" if latest is None else f"{latest:.0f}%", sub, True),
              box("BEST MONTH", f"{bv:.0f}%", mfmt(months[bi]))],
             [box("AVERAGE", f"{avg:.0f}%", f"{mfmt(months[f0], '%b')} → {mfmt(months[l0])}"),
              box("ON TARGET", f"{on_t} of {len(got)}", "months at 100% or more")]]
    if half:
        row = Table([[boxes[0][0], boxes[0][1], boxes[1][0], boxes[1][1]]], colWidths=[inner_w / 4] * 4, hAlign="LEFT")
        row.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, hx(BORDER)), ("INNERGRID", (0, 0), (-1, -1), 0.4, hx(BORDER)),
                                 ("BACKGROUND", (0, 0), (0, 0), hx(DGREEN)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        return [_img(ch_target(labels, vals, w=3.6, h=1.3), inner_w), Spacer(1, 3), row]
    sw = inner_w * 0.34
    st_ = Table(boxes, colWidths=[sw / 2 - 2] * 2, hAlign="LEFT")
    st_.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, hx(BORDER)), ("INNERGRID", (0, 0), (-1, -1), 0.4, hx(BORDER)),
                             ("BACKGROUND", (0, 0), (0, 0), hx(DGREEN)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    nest = Table([[_img(ch_target(labels, vals), inner_w * 0.62), st_]], colWidths=[inner_w * 0.64, inner_w * 0.36],
                 hAlign="LEFT")
    nest.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    out = [nest]
    if len(got) > 1:
        out += [Spacer(1, 2), Paragraph(
            f"{esc(labels[f0])} → {esc(labels[l0])}: target achievement {got[0][1]:.0f}% → {got[-1][1]:.0f}%",
            ParagraphStyle("tn", fontName=FONT, fontSize=6.6, leading=8.6, textColor=hx("#555555")))]
    return out


def _paginate(flowables, FW, FH, cap=None):
    """Split a long run of flowables into pages by measured height (headings stay with what follows)."""
    cap = cap or FH * 1.03

    def hgt(f):
        try:
            return f.wrap(FW, FH * 20)[1]
        except Exception:  # noqa: BLE001
            return 0

    atoms, cur = [], []
    for f in flowables:
        cur.append(f)
        head = getattr(getattr(f, "style", None), "name", "") in ("sec", "sech")
        if not head and not isinstance(f, Spacer):
            atoms.append(cur)
            cur = []
    if cur:
        atoms.append(cur)
    pages, page, used = [], [], 0.0
    for a in atoms:
        h = sum(hgt(f) for f in a)
        if page and used + h > cap:
            pages.append(page)
            page, used = [], 0.0
        if not page:
            while a and isinstance(a[0], Spacer):
                a = a[1:]
        page += a
        used += h
    if page:
        pages.append(page)
    return pages


def _fit_pages(flowables, FW, FH, max_pages=3):
    """Pack the whole report into at most `max_pages` pages: fill each page, and allow a few percent of
    shrink (KeepInFrame) only as far as needed to make everything fit."""
    cap = FH
    pages = _paginate(flowables, FW, FH, cap)
    while len(pages) > max_pages and cap < FH * 1.6:
        cap *= 1.02
        pages = _paginate(flowables, FW, FH, cap)
    if os.environ.get("PDF_DEBUG"):
        tot = sum(sum(f.wrap(FW, FH * 20)[1] for f in pg) for pg in pages)
        print("FH", round(FH), "total", round(tot), "ratio", round(tot / FH, 2), "cap", round(cap / FH, 2),
              "page heights", [round(sum(f.wrap(FW, FH * 20)[1] for f in pg)) for pg in pages])
    return pages


# ------------------------------------------------------------------ main entry
def build_dashboard_pdf(v, *, S, rules, qmarks=None, area_type="—", data_upto="",
                        awards=None, target=None, tasks=None, moves=None, show_leave=True,
                        present=None, branch_mapped=None) -> bytes:
    """Return the PDF (bytes) for the BDM view `v`.

    awards: extras.awards_for(...) -> [(category title, [month chips])]; target: extras.target_series(...) -> [% per month].
    None = file not uploaded (section left out). When given, the BDM of the Month cards and the Target achievement chart are added under the profile card.
    present / branch_mapped: one number per month in view, read from the Data file's own Data Month (None entries =
    no value). present=None leaves Present out of Attendance; branch_mapped=None falls back to the scoring view.
    Every card is drawn over its own month window: first month with a value to last month with a value."""
    qmarks = qmarks or {}
    st = _styles()
    PW, PH = A4                       # portrait
    M = 34
    FW = PW - 2 * M                       # usable width
    GAP = 6
    HALF = (FW - GAP) / 2
    FH = PH - 26 - 18                 # frame height
    PB = "__PAGE_BREAK__"            # marker: page break
    IN = lambda w: w - 12                 # inner width of a card  # noqa: E731

    n = len(v.months)
    wide = False                      # the report is always packed into 3 pages: two cards per row
    _SIZE.update(w=7.2 if wide else CHART_W, h=1.75 if wide else CHART_H, wide=wide)
    labels = list(v.labels)
    last = n - 1
    LR = v.latest_row

    def col(c):
        return [None if r is None else (None if pd.isna(r[c]) else float(r[c])) for r in v.rows]

    def has_row(i):
        return v.rows[i] is not None

    scores = col("score")
    s_last = scores[-1]
    s_prev = scores[-2] if n >= 2 else None
    first_i = next((i for i, x in enumerate(scores) if x is not None), None)
    s_first = scores[first_i] if first_i is not None else None
    nums = [x for x in scores if x is not None]
    s_max, s_min = (max(nums), min(nums)) if nums else (None, None)
    i_max = scores.index(s_max) if nums else None
    i_min = scores.index(s_min) if nums else None
    last_lbl = mfmt(v.months[last])
    remarks = ("" if v.first_review is None else str(v.first_review["remarks"])).lower()

    def flagged(*keys):
        return any(k in remarks for k in keys)

    P = lambda txt, style="note": Paragraph(txt, st[style])  # noqa: E731

    def card(title, tag, items, flag=False):
        head = (f"<b>{esc(title)}</b>"
                + (f' &nbsp;<font color="{RED}" size="6"><b>FLAGGED</b></font>' if flag else "")
                + f' &nbsp;<font color="#888888" size="6">{esc(tag)}</font>')
        return [Paragraph(head, st["ct"]), Spacer(1, 3)] + items

    def summary(lab, items, nd=0):
        """First -> last value of each series inside the card's own window."""
        if len(lab) < 2:
            return Spacer(1, 1)
        parts = []
        for name, vals in items:
            a = fnum(vals[0], nd) if vals[0] is not None else "—"
            b = fnum(vals[-1], nd) if vals[-1] is not None else "—"
            parts.append(f"{esc(name)} {a} → {b}")
        return P(f"{esc(lab[0])} → {esc(lab[-1])}: &nbsp;" + " · ".join(parts))

    def win(*series):
        """One card's month window -> (labels, [series cut to it], (lo, hi)); (None, None, None) if no values."""
        r = _span(*series)
        if r is None:
            return None, None, None
        return labels[r[0]:r[1] + 1], [list(x[r[0]:r[1] + 1]) for x in series], r

    def none_p():
        return [P("No data for this card in the selected months.")]

    story = []

    # ---------------------------------------------------------------- page header
    story += [Paragraph("Performance Review Tracker", st["title"]),
              Paragraph(f"SAFEXPRESS · ALL BDMS" + (f" · DATA UP TO {esc(data_upto).upper()}" if data_upto else ""),
                        st["sub"]), Spacer(1, 6)]

    # ---------------------------------------------------------------- profile card
    joined = S.parse_created(LR["created"])
    rv_period = "—"
    if v.review_month is not None:
        rv_period = (f"{(v.review_month - pd.DateOffset(months=3)).strftime('%b')} – "
                     f"{(v.review_month - pd.DateOffset(months=1)).strftime('%b %Y')}")
    first_rv_txt = ("Not logged yet" if v.first_review is None
                    else f"{v.first_review['date'].day} {v.first_review['date']:%b %Y}")

    def kv(label, val):
        return [P(esc(label), "lbl"), P(esc(val) if val else "—", "val")]

    grid_data = [
        [kv("EMP ID", v.id), kv("MANAGER", S.strip_id(LR["manager"])),
         kv("JOINING DATE", "" if pd.isna(joined) else f"{joined.day} {joined:%b %Y}")],
        [kv("FIRST REVIEW", first_rv_txt), kv("REVIEW PERIOD", rv_period), kv("SCORE SET", LR["set"])],
        [kv("REGION", LR["region"]), kv("AREA", LR["area"]), kv("AREA TYPE", area_type)],
    ]
    grid = Table(grid_data, colWidths=[112, 112, 112], hAlign="LEFT")
    grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    left = [P(esc(str(LR["designation"]).upper()), "pill"), Spacer(1, 2),
            P(esc(S.strip_id(v.name)), "nm"), Spacer(1, 3), grid]

    score_txt = f"{round(s_last):.0f}" if isnum(s_last) else "—"
    vs_prev = ""
    if isnum(s_prev) and isnum(s_last):
        vs_prev = f"{v.months[n - 2]:%b} {s_prev:.1f} → {v.months[last]:%b} {s_last:.1f} ({s_last - s_prev:+.1f})"
    mid = [P("PERFORMANCE SCORE", "wl"), Spacer(1, 3), P(score_txt, "wb"),
           P(f"of 100 · {esc(last_lbl)}", "wc"), Spacer(1, 2), P(esc(vs_prev), "wc")]

    delta_txt, delta_sub = "—", ""
    if isnum(s_first) and isnum(s_last) and n > 1:
        delta_txt = f"{s_last - s_first:+.1f} points"
    if isnum(s_first) and isnum(s_last):
        delta_sub = f"{mfmt(v.months[first_i])}: {s_first:.1f} → {last_lbl}: {s_last:.1f}"
    cyc_txt = "No review yet" if v.review_month is None else f"Month {v.review_cycle} of 6"
    chip_cells, chip_style = [], [("FONT", (0, 0), (-1, -1), BOLD, 6), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                  ("GRID", (0, 0), (-1, -1), 1.5, colors.white),
                                  ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for i in range(6):
        mlab = "" if v.review_month is None else (v.review_month + pd.DateOffset(months=i)).strftime("%b")
        chip_cells.append(f"M{i + 1}\n{mlab}")
        on = i < v.review_cycle
        chip_style += [("BACKGROUND", (i, 0), (i, 0), hx(GREEN) if on else hx("#ececec")),
                       ("TEXTCOLOR", (i, 0), (i, 0), colors.white if on else hx("#777777"))]
    chips = Table([chip_cells], colWidths=[28] * 6, hAlign="LEFT")
    chips.setStyle(TableStyle(chip_style))
    right_l = [P("SINCE FIRST MONTH IN VIEW", "lbl"), P(esc(delta_txt), "big"), P(esc(delta_sub), "note")]
    right_r = [P(f"MONTHLY REVIEW CYCLE &nbsp;·&nbsp; {esc(cyc_txt)}", "lbl"), Spacer(1, 3), chips]
    LW = FW - 150
    nest = Table([[right_l, right_r]], colWidths=[(LW - 20) / 2] * 2)
    nest.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    rows_ = [[left, mid], [nest, ""]]
    extra_sty = []
    if awards:                                   # BDM of the Month badges, right under the score
        rows_.append([[P("BDM OF THE MONTH", "lbl"), Spacer(1, 3), badges_strip(awards, FW - 20)], ""])
        extra_sty = [("SPAN", (0, 2), (1, 2)), ("LINEABOVE", (0, 2), (1, 2), 0.4, hx(BORDER))]
    prof = Table(rows_, colWidths=[LW, 150])
    prof.setStyle(TableStyle(extra_sty + [("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.6, hx(BORDER)),
                              ("SPAN", (1, 0), (1, 1)), ("BACKGROUND", (1, 0), (1, 1), hx(DGREEN)),
                              ("LINEABOVE", (0, 1), (0, 1), 0.4, hx(BORDER)),
                              ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                              ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [prof]

    # ---------------------------------------------------------------- corporate tasks | target, then the timeline
    pair_ok = tasks is not None and target is not None          # both present: two half-width cards in one row
    tk_card = tg_card = None
    if tasks is not None:
        tk_card = card("Corporate tasks", "CREATED VS COMPLETED",
                       tasks_items(tasks, labels, IN(HALF if pair_ok else FW), pair_ok))
    if target is not None:
        tg_card = card("Target achievement by month", "% OF MONTHLY TARGET",
                       target_items(target, v, labels, IN(HALF if pair_ok else FW), pair_ok))
    if pair_ok:
        story += [Spacer(1, GAP), cards_row([tk_card, tg_card], [HALF, HALF])]
    else:
        for c_ in (tk_card, tg_card):
            if c_ is not None:
                story += [Spacer(1, GAP), cards_row([c_], [FW])]
    if moves is not None:
        story += [Spacer(1, GAP), cards_row([card("Transfer & retention", "IN DATE ORDER",
                                                  moves_items(moves, IN(FW)))], [FW])]
    story.append(Spacer(1, GAP))

    # ---------------------------------------------------------------- 01 at a glance
    first_lbl = mfmt(v.months[0], "%b %Y" if v.months[0].year != v.months[-1].year else "%b")
    sec01 = P("01 · SELECTED PERIOD AT A GLANCE", "sec")
    story += [sec01,
              P(f"{esc(first_lbl)} → {esc(last_lbl)}: overall score, sales and customer portfolio", "sech")]

    WA, WB = FW, FW

    def stat(lbl, val, sub):
        return [P(esc(lbl), "lbl"), P(fnum(val, 1), "big2"), P(esc(sub), "note")]

    d_prev = f"{s_last - s_prev:+.1f} vs previous month" if isnum(s_last) and isnum(s_prev) else ""
    stats = Table([[stat("FIRST MONTH", s_first, mfmt(v.months[first_i]) if first_i is not None else ""),
                    stat(f"LATEST · {mfmt(v.months[last], '%b').upper()}", s_last, d_prev),
                    stat("BEST MONTH", s_max, mfmt(v.months[i_max]) if i_max is not None else ""),
                    stat("LOWEST MONTH", s_min, mfmt(v.months[i_min]) if i_min is not None else "")]],
                  colWidths=[IN(WA) / 4] * 4, hAlign="LEFT")
    stats.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                               ("BACKGROUND", (1, 0), (1, 0), hx("#eef7ee"))]))
    lab, cs, _ = win(scores)
    cardA = card("Performance score by month", "out of 100 · each month scored on its own",
                 ([_img(ch_score(lab, cs[0]), IN(WA))] if lab else none_p()) + [Spacer(1, 3), stats])

    leads, opps, won = col("leads"), col("opps"), col("won")
    lpend, gross, wbs = col("leads_pending"), col("gross"), col("waybills")
    tl, to_, tw = (sum(x for x in s if x is not None) for s in (leads, opps, won))
    lab, cs, r = win(leads, opps, won, lpend, gross)
    span_txt = f"{esc(mfmt(v.months[r[0]]))} – {esc(mfmt(v.months[r[1]]))}" if r else f"{esc(first_lbl)} – {esc(last_lbl)}"
    cardB = card("Sales performance", "LEADS → OPPS → WON", [
        _img(ch_funnel([("Leads created", tl, DGREEN), ("Opportunities", to_, MID), ("Closed won", tw, LIGHT)]),
             IN(WB) * 0.7),
        P(f"Total for {span_txt}"), Spacer(1, 3)]
        + ([month_table(lab, [("Leads created", cs[0]), ("Opportunities", cs[1]), ("Closed won", cs[2]),
                              ("Leads pending > 1 mo", cs[3]), ("Gross sales (₹ L)", cs[4])], IN(WB))]
           if lab else none_p()))
    story += [cards_row([cardA], [WA]), Spacer(1, GAP), cards_row([cardB], [WB])]

    # customer portfolio
    cm = col("cust_mapped")
    sv, sn = col("sales_met"), col("sales_notmet")
    W1 = 140
    W2 = (FW - W1 - 2 * GAP) / 2
    r_cm = _span(cm)
    earlier = ("  ·  ".join(f"{labels[i]} {fnum(cm[i])}" for i in range(r_cm[0], n - 1))
               if r_cm is not None and n > 1 else "")
    port = card("Customer portfolio", "", [
        P("Customers mapped to this BDM, their sales and waybills"), Spacer(1, 4),
        P(f"CUSTOMERS MAPPED · {esc(mfmt(v.months[last], '%b').upper())}", "lbl"),
        P(fnum(cm[-1]), "big"), P(esc(earlier)), Spacer(1, 6),
        P(f"SALES · {esc(mfmt(v.months[last], '%b').upper())}", "lbl"),
        P("—" if gross[-1] is None else "₹" + esc(fnum(gross[-1], 1)) + " L", "val"), Spacer(1, 3),
        P(f"WAYBILLS · {esc(mfmt(v.months[last], '%b').upper())}", "lbl"), P(fnum(wbs[-1]), "val"),
    ])
    lab, cs, _ = win(sv, sn)
    sales_c = card("Sales from mapped customers (₹ lacs)", "",
                   [_img(ch_stack(lab, [("Customers met", GREEN, cs[0]), ("Customers not met", LIGHT, cs[1])]), IN(W2))]
                   if lab else none_p())
    lab, cs, _ = win(wbs)
    wb_c = card("Waybills from mapped customers", "",
                [_img(ch_line(lab, cs[0], "Total waybills", INK, 0), IN(W2))] if lab else none_p())
    story += [Spacer(1, GAP), cards_row([port, sales_c, wb_c], [W1, W2, W2])]

    # ---------------------------------------------------------------- 02 parameters
    story += [P("02 · THE REVIEW PARAMETERS, MONTH BY MONTH", "sec"),
              P("Every number for each month in view", "sech")]

    ontime, absent, leave = col("ontime"), col("absent"), col("leave")
    lac, qual, jour = col("lac"), col("quality"), col("journeys")
    met, vis = col("cust_met"), col("visits")
    pend, subm = col("pending"), col("submission")
    esc_, appt, pick_ = col("esc"), col("appt"), col("pickup")
    bm = branch_mapped if branch_mapped is not None else col("branches_mapped")   # Branch Mapped from the Data file
    bv = col("branch_visits")
    wi = IN(FW) if wide else IN(HALF)

    def pair(left_card, right_card):
        if wide:       # one card per row, so a chart gets the whole page width
            story.extend([cards_row([left_card], [FW]), Spacer(1, GAP), cards_row([right_card], [FW]), Spacer(1, GAP)])
            return
        story.append(cards_row([left_card, right_card], [HALF, HALF]))
        story.append(Spacer(1, GAP))

    # Attendance: Present, On time, Leave, Absent (Half days are no longer shown). Present includes the on-time
    # days, so the four are drawn side by side, not stacked.
    att = ([("Present", GREEN, present)] if present is not None and any(isnum(x) for x in present) else []) \
        + [("On time", LIGHT, ontime)] \
        + ([("Leave", GREY, leave)] if show_leave else []) + [("Absent", INK, absent)]
    lab, cs, _ = win(*[s for *_, s in att])
    att_items = none_p() if not lab else (
        [_img(ch_grouped(lab, [(nm, c, s) for (nm, c, _), s in zip(att, cs)]), wi),
         month_table(lab, [(nm, s) for (nm, _, _), s in zip(att, cs)], wi),
         Spacer(1, 2), summary(lab, [(nm.lower() if nm != "On time" else "on-time", s)
                                     for (nm, _, _), s in zip(att, cs)])]
        + ([P("Leave is shown for information; it is not counted in working days or in the score.")]
           if show_leave else []))
    lab, cs, _ = win(jour, qual, lac)
    field_items = none_p() if not lab else [
        _img(ch_bars_line(lab, [("Journeys", GREEN, cs[0]), ("Quality events", LIGHT, cs[1])],
                          "Log a Call", cs[2]), wi),
        month_table(lab, [("Journeys", cs[0]), ("Log a Call", cs[2]), ("Quality", cs[1])], wi),
        Spacer(1, 2), summary(lab, [("journeys", cs[0]), ("Log a Call", cs[2]), ("quality events", cs[1])])]
    pair(card("Attendance", "DAYS PER MONTH", att_items, flagged("attendance", "late", "timing", "absent")),
         card("Field Activity", "COLUMNS + LINES", field_items, flagged("log a call", "quality", "journey")))

    lab, cs, _ = win(met, cm, vis)
    cust_items = none_p() if not lab else [
        _img(ch_grouped(lab, [("Mapped", LIGHT, cs[1]), ("Met", GREEN, cs[0])]), wi),
        month_table(lab, [("Met", cs[0]), ("Mapped", cs[1]), ("Visits", cs[2])], wi),
        Spacer(1, 2), summary(lab, [("customers met", cs[0]), ("mapped", cs[1])])]
    lab, cs, _ = win(pend, subm)
    sub_items = none_p() if not lab else [
        _img(ch_bars_line(lab, [("Pending general tasks", INK, cs[0])], "Submission tasks completed", cs[1], GREEN), wi),
        month_table(lab, [("Pending", cs[0]), ("Submission", cs[1])], wi),
        Spacer(1, 2), summary(lab, [("pending", cs[0]), ("submission tasks", cs[1])])]
    pair(card("Customers Mapped & Visited", "MET VS MAPPED", cust_items, flagged("customer visit", "customer")),
         card("Submission & Pending Tasks", "COLUMNS + LINE", sub_items, flagged("task")))

    # Waybill escalations + appointment delivery + pickup requests: ONE combo chart
    # (appointments and pickups as columns, escalations as the line floating above them).
    lab, cs, _ = win(esc_, appt, pick_)
    combo_items = none_p() if not lab else [
        _img(ch_bars_line(lab, [("Appointment deliveries", GREEN, cs[1]), ("Pickup requests", LIGHT, cs[2])],
                          "Waybill escalations", cs[0]), wi),
        month_table(lab, [("Escalations", cs[0]), ("Appointments", cs[1]), ("Pickups", cs[2])], wi),
        Spacer(1, 2), summary(lab, [("escalations", cs[0]), ("appointment deliveries", cs[1]),
                                    ("pickup requests", cs[2])])]
    bm_c = [None if not has_row(i) else bm[i] for i in range(n)]
    bv_c = [None if not has_row(i) else bv[i] for i in range(n)]
    lab, cs, _ = win(bm_c, bv_c)
    br_items = none_p() if not lab else [
        _img(ch_grouped(lab, [("Mapped", GREY, cs[0]), ("Visited", GREEN, cs[1])]), wi),
        month_table(lab, [("Visits", cs[1]), ("Mapped", cs[0])], wi),
        Spacer(1, 2), summary(lab, [("branch visits", cs[1]), ("mapped", cs[0])])]
    pair(card("Escalations, Appointments & Pickups", "COMBO", combo_items,
              flagged("escalation", "appointment", "pickup")),
         card("Branches Mapped & Visited", "VISITED VS MAPPED", br_items, flagged("branch")))

    # quest + undelivered
    def short_q(r):
        return {"Qualified": "Qual.", "Not Qualified": "Not Q.", "Not Attended": "N/A", "": "–"}.get(r, r[:6])

    qm, qres = [], []
    for i in range(n):
        val = qmarks.get((v.id, v.months[i]))
        qm.append(None if (not has_row(i) or val is None or pd.isna(val)) else min(1, float(val)))
        qres.append("" if not has_row(i) else str(v.rows[i]["quest_result"]).strip())
    lab, cs, _ = win([1.0 if (qm[i] is not None or qres[i]) else None for i in range(n)])
    if lab:
        r_q = _span([1.0 if (qm[i] is not None or qres[i]) else None for i in range(n)])
        qm_w, qres_w = [list(s[r_q[0]:r_q[1] + 1]) for s in (qm, qres)]
        quest_items = [
            _img(ch_quest(lab, qm_w, [short_q(r) for r in qres_w] if len(lab) > 6 else qres_w), wi),
            text_table(lab, "Result", [short_q(r) if len(lab) > 6 else (r or "No quest") for r in qres_w], wi),
            Spacer(1, 2),
            P('Qualified, Not Qualified or Not Attended, with the marks scored. "No quest" = no result in the '
              'Quest sheet for that month.' + (' Short forms: Qual. = Qualified, Not Q. = Not Qualified, N/A = Not Attended, – = no quest.' if len(lab) > 6 else ''))]
    else:
        quest_items = none_p()
    und_v = col("undelivered")
    lab, cs, _ = win(und_v)
    und_items = none_p() if not lab else [
        _img(ch_grouped(lab, [("Undelivered waybills", INK, cs[0])]), wi),
        month_table(lab, [("Waybills", cs[0])], wi), Spacer(1, 2),
        P("Snapshot for the month it was taken (Undelivered sheet). Not in the snapshot = 0.")]
    pair(card("Excellence Quest", "QUEST MARKS", quest_items, flagged("quest")),
         card("Undelivered", "WAYBILLS", und_items, flagged("undelivered")))

    # ---------------------------------------------------------------- 03 review notes
    ttl1 = ("FIRST REVIEW" if v.first_review is None
            else f"FIRST REVIEW · {v.first_review['date'].day} {v.first_review['date']:%b %Y}".upper())
    body1 = ("No review logged yet." if v.first_review is None else f"“{esc(v.first_review['remarks'])}”")
    if v.n_reviews < 2:
        ttl2, body2 = "LATEST REVIEW", "Monthly review remarks appear here once they are added to the Reviews file."
    else:
        ttl2 = f"LATEST REVIEW · {v.latest_review['date'].day} {v.latest_review['date']:%b %Y}".upper()
        body2 = f"“{esc(v.latest_review['remarks'])}”"
    story += [P("03 · REVIEW NOTES", "sec"), Spacer(1, 2),
              cards_row([[P(esc(ttl1), "lbl"), Spacer(1, 3), Paragraph(body1.replace("\n", "<br/>"), st["quote"])],
                         [P(esc(ttl2), "lbl"), Spacer(1, 3), Paragraph(body2.replace("\n", "<br/>"), st["quote"])]],
                        [HALF, HALF])]

    # ---------------------------------------------------------------- build (portrait A4, 3 pages; 3 pages also with the new sections)
    flat = [f for f in story if not (isinstance(f, str) and f == PB)]
    chunks = _fit_pages(flat, FW, FH, 3)
    story = []
    for k, ch in enumerate(chunks):
        if k:
            story.append(PageBreak())
        story.append(KeepInFrame(FW, FH - 2, ch, mode="shrink", hAlign="LEFT", vAlign="TOP"))

    title = f"{S.strip_id(v.name)} - Performance Dashboard"
    generated = datetime.now().strftime("%d %b %Y, %H:%M")

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(hx(GREEN))
        canvas.rect(0, PH - 7, PW, 7, fill=1, stroke=0)
        canvas.setFont(FONT, 6.8)
        canvas.setFillColor(hx("#777777"))
        canvas.drawString(M, 14, f"Performance Review Tracker · {S.strip_id(v.name)} · Generated {generated}")
        canvas.drawRightString(PW - M, 14, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=M, rightMargin=M, topMargin=18,
                          bottomMargin=26, title=title, author="BDM Performance Tracker")
    frame = Frame(M, 26, FW, PH - 26 - 18, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate("p", [frame], onPage=decorate)])
    doc.build(story)
    return buf.getvalue()
