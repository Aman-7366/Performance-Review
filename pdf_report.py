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
from reportlab.graphics.shapes import Circle, Drawing, Polygon, PolyLine, Rect  # noqa: E402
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


# ------------------------------------------------------------------ matplotlib charts
CHART_W, CHART_H = 3.8, 1.6   # sized for the half-width cards on a portrait page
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
    rot = n > (18 if (_SIZE["wide"] and w >= 6) else 8)      # narrow charts rotate their month labels sooner
    ax.set_xticklabels(labels, rotation=45 if rot else 0, ha="right" if rot else "center")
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
        if (n <= 10 or _SIZE["wide"]) and k <= 3:
            _vlabels(ax, xs, a, nd)
    ax.margins(y=0.15)


def ch_score(labels, scores):
    fig, ax = _new(labels, w=6.4, h=1.55)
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
        if n <= 10 or _SIZE["wide"]:                      # value inside each segment that is tall enough
            tc = "#1a1a1a" if color in (LIGHT, GREY) else "white"
            for x, v0, b0 in zip(range(n), a, bottom):
                if v0 >= floor:
                    ax.text(x, b0 + v0 / 2, f"{v0:,.{nd}f}", ha="center", va="center",
                            fontsize=6.2 if _SIZE["wide"] else 5.6, color=tc)
        bottom += a
    ax.margins(y=0.08)
    return _png(fig, ax)


def _bars_line_split(labels, bars, line_name, line_vals, line_color):
    """Wide mode: columns on top, the line in its own panel underneath, so no label sits on another."""
    n = len(labels)
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(_SIZE["w"], _SIZE["h"] * 1.55), dpi=200, sharex=True,
                                  gridspec_kw={"height_ratios": [3, 1.35], "hspace": 0.1})
    for a_ in (ax, ax2):
        for s in ("top", "right"):
            a_.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            a_.spines[s].set_color("#999999")
        a_.tick_params(labelsize=6.5, length=2, colors="#444444")
        a_.grid(axis="y", color="#e6e6e6", lw=0.6)
        a_.set_axisbelow(True)
    ax.set_xlim(-0.6, n - 0.4)
    ax2.set_xticks(range(n))
    ax2.set_xticklabels(labels, rotation=45 if n > 18 else 0, ha="right" if n > 18 else "center")
    _grouped(ax, labels, bars)
    xs = np.arange(n)
    a = arr(line_vals)
    ax2.plot(xs, a, color=line_color, marker="o", ms=3.5, lw=1.5, label=line_name)
    _vlabels(ax2, xs, a, 0, dy=0)
    ax2.set_ylim(bottom=0)
    ax2.margins(y=0.4)
    ax2.set_ylabel(line_name, fontsize=6, color="#444444")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=6, frameon=False, ncol=4, loc="lower left",
              bbox_to_anchor=(0, 1.0), handlelength=1.2, columnspacing=1.2)
    return _png(fig)


def ch_bars_line(labels, bars, line_name, line_vals, line_color=INK):
    if _SIZE["wide"]:
        return _bars_line_split(labels, bars, line_name, line_vals, line_color)
    fig, ax = _new(labels)
    _grouped(ax, labels, bars)
    ax2 = ax.twinx()
    a = arr(line_vals)
    ax2.plot(range(len(labels)), a, color=line_color, marker="o", ms=3.5, lw=1.5, label=line_name)
    ax2.tick_params(labelsize=6.5, length=2, colors="#444444")
    for s in ("top",):
        ax2.spines[s].set_visible(False)
    ax2.set_ylim(bottom=0)
    ax2.margins(y=0.15)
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
    if len(labels) <= 12 or _SIZE["wide"]:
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
    fig, ax = plt.subplots(figsize=(5.2, 1.0), dpi=200)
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


def awards_block(awards, FW, GAP):
    """Green cards: awards = [(category title, [month chips])] for the months in view (from extras.awards_for)."""
    if not awards:
        return Paragraph("No BDM of the Month awards in the selected period.",
                         ParagraphStyle("na", fontName=FONT, fontSize=7, leading=9, textColor=hx("#555555")))
    per_row = 3
    cw = (FW - (per_row - 1) * GAP) / per_row
    t_style = ParagraphStyle("awt", fontName=BOLD, fontSize=6.8, leading=8.6, textColor=colors.white)
    chip_style = ParagraphStyle("awc", fontName=BOLD, fontSize=6.6, leading=8, textColor=hx(DGREEN), alignment=1)
    cards = []
    for cat, labs in awards:
        chip_w = 34 if any(" " in lb for lb in labs) else 28
        chip_rows = []
        for i in range(0, len(labs), 4):
            row_labs = labs[i:i + 4]
            cells, widths = [], []
            for j, lb in enumerate(row_labs):
                if j:
                    cells.append("")
                    widths.append(3)
                cells.append(Paragraph(esc(lb), chip_style))
                widths.append(chip_w)
            chip_rows.append((cells, widths))
        chips = []
        for cells, widths in chip_rows:
            t = Table([cells], colWidths=widths, hAlign="LEFT")
            sty = [("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                   ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]
            for k in range(0, len(cells), 2):
                sty.append(("BACKGROUND", (k, 0), (k, 0), colors.white))
            for k in range(1, len(cells), 2):
                sty += [("LEFTPADDING", (k, 0), (k, 0), 0), ("RIGHTPADDING", (k, 0), (k, 0), 0)]
            t.setStyle(TableStyle(sty))
            chips += [t, Spacer(1, 2)]
        head = Table([[_award_icon(cat), Paragraph(esc(str(cat).upper()), t_style)]],
                     colWidths=[28, cw - 20 - 28], hAlign="LEFT")
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        card_t = Table([[head], [Spacer(1, 4)], [chips]], colWidths=[cw], hAlign="LEFT")
        card_t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), hx(DGREEN)),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                                    ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        cards.append(card_t)
    rows = []
    for i in range(0, len(cards), per_row):
        chunk = cards[i:i + per_row]
        cells, widths = [], []
        for j in range(per_row):
            if j:
                cells.append("")
                widths.append(GAP)
            cells.append(chunk[j] if j < len(chunk) else "")
            widths.append(cw)
        t = Table([cells], colWidths=widths, hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        rows += [t, Spacer(1, GAP)]
    return rows


def _target_colour(p):
    return GREEN if p >= 100 else (LIGHT if p >= 75 else INK)


def ch_target(labels, vals):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    fig, ax = _new(labels, w=4.7, h=1.9)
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


def tasks_items(tasks, labels, inner_w):
    """Flowables for the 'Corporate tasks' card. tasks = {'created','completed','pct'} lists (extras.task_series)."""
    cr, co, pc = tasks["created"], tasks["completed"], tasks["pct"]
    n = len(labels)
    has = [cr[i] is not None or co[i] is not None for i in range(n)]
    if not any(has):
        return [Paragraph("No corporate task data for this BDM in the selected period.",
                          ParagraphStyle("na3", fontName=FONT, fontSize=7, leading=9, textColor=hx("#555555")))]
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

    boxes = [[box(f"LATEST · {labels[-1].upper()}", "—" if latest is None else f"{latest:.0f}%", sub, True),
              box("OVERALL COMPLETION", overall, f"{labels[0]} → {labels[-1]}")],
             [box("TASKS CREATED", fnum(tc), "in the months shown"),
              box("TASKS COMPLETED", fnum(td), "in the months shown")]]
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
    """Flowables for the 'Transfer & retention' card. moves = extras.moves_display(...) (plain strings)."""
    tr, rt = moves["transfers"], moves["retentions"]
    gap = 12
    pw = (inner_w - gap) / 2
    iw = pw - 20
    ttl = ParagraphStyle("mvt", fontName=BOLD, fontSize=6.6, leading=8, textColor=hx(INK))
    pill_on = ParagraphStyle("mvp", fontName=BOLD, fontSize=5.6, leading=7, textColor=colors.white, alignment=1)
    pill_off = ParagraphStyle("mvq", parent=pill_on, textColor=hx("#5A635D"))
    key = ParagraphStyle("mvk", fontName=BOLD, fontSize=5.6, leading=7, textColor=hx("#5A635D"))
    small = ParagraphStyle("mvs", fontName=BOLD, fontSize=5.4, leading=7, textColor=hx("#5A635D"))
    boxs = ParagraphStyle("mvb", fontName=BOLD, fontSize=8, leading=9.6, textColor=hx(INK))
    boxw = ParagraphStyle("mvw", parent=boxs, textColor=colors.white)
    lw = ParagraphStyle("mvl", fontName=BOLD, fontSize=5.4, leading=7, textColor=colors.white)
    lk = ParagraphStyle("mvlk", parent=lw, textColor=hx("#5A635D"))
    big = ParagraphStyle("mvd", fontName=BOLD, fontSize=10.5, leading=13, textColor=hx(INK))
    bigw = ParagraphStyle("mvdw", parent=big, textColor=colors.white)
    arrow = ParagraphStyle("mva", fontName=BOLD, fontSize=9, leading=11, textColor=hx("#5A635D"), alignment=1)
    note = ParagraphStyle("mvn", fontName=FONT, fontSize=6.4, leading=8.2, textColor=hx("#555555"))
    tight = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
             ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]

    def head(title, on, yes, no):
        pw_ = 62
        t = Table([[Paragraph(title, ttl), Paragraph(yes if on else no, pill_on if on else pill_off)]],
                  colWidths=[iw - pw_, pw_])
        t.setStyle(TableStyle(tight + [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (1, 0), (1, 0), 2),
                                       ("BOTTOMPADDING", (1, 0), (1, 0), 2),
                                       ("BACKGROUND", (1, 0), (1, 0), hx(GREEN) if on else hx("#DFE7E1"))]))
        return t

    left = [head("TRANSFERRED", bool(tr), "TRANSFERRED", "NOT TRANSFERRED"), Spacer(1, 6)]
    if not tr:
        left.append(Paragraph("No transfer on record for this BDM.", note))
    for i, r in enumerate(tr):
        if i:
            left.append(Spacer(1, 6))
        if r["date"]:
            left += [Paragraph("REPORTED " + esc(r["date"].upper()), small), Spacer(1, 3)]
        kw, aw = 38, 12
        bw = (iw - kw - aw) / 2
        rows = [[Paragraph("", key), Paragraph("FROM", small), "", Paragraph("TO", small)]]
        for lab, a, b in (("PROFILE", r["profile_from"], r["profile_to"]), ("LOCATION", r["loc_from"], r["loc_to"])):
            rows.append([Paragraph(lab, key), Paragraph(esc(a or "—"), boxs), Paragraph("→", arrow),
                         Paragraph(esc(b or "—"), boxw)])
        t = Table(rows, colWidths=[kw, bw, aw, bw])
        sty = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
               ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]
        for ri in (1, 2):
            sty += [("BOX", (1, ri), (1, ri), 0.5, hx("#CFD8D0")), ("BACKGROUND", (3, ri), (3, ri), hx(DGREEN)),
                    ("LEFTPADDING", (1, ri), (1, ri), 5), ("LEFTPADDING", (3, ri), (3, ri), 5),
                    ("TOPPADDING", (1, ri), (3, ri), 4), ("BOTTOMPADDING", (1, ri), (3, ri), 4)]
        t.setStyle(TableStyle(sty))
        left.append(t)

    right = [head("RETAINED", bool(rt), "RETAINED", "NOT RESIGNED"), Spacer(1, 6)]
    if not rt:
        right.append(Paragraph("BDM Not Resigned", note))
    for i, r in enumerate(rt):
        if i:
            right.append(Spacer(1, 6))
        aw = 12
        bw = (iw - aw) / 2
        t = Table([[[Paragraph("DATE OF RESIGNATION", lk), Spacer(1, 2), Paragraph(esc(r["resigned"]), big)],
                    Paragraph("→", arrow),
                    [Paragraph("RETENTION DATE", lw), Spacer(1, 2), Paragraph(esc(r["retained"]), bigw)]]],
                  colWidths=[bw, aw, bw])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOX", (0, 0), (0, 0), 0.5, hx("#CFD8D0")),
                               ("BACKGROUND", (2, 0), (2, 0), hx(DGREEN)), ("LEFTPADDING", (0, 0), (0, 0), 6),
                               ("LEFTPADDING", (2, 0), (2, 0), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                               ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        right.append(t)
        if r.get("days") is not None:
            right += [Spacer(1, 3), Paragraph(f"Retained {r['days']} day{'s' if r['days'] != 1 else ''} after the resignation date.", note)]

    def panel(items):
        t = Table([[items]], colWidths=[pw])
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, hx(BORDER)), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    outer = Table([[panel(left), "", panel(right)]], colWidths=[pw, gap, pw], hAlign="LEFT")
    outer.setStyle(TableStyle(tight + [("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [outer]


def target_items(target, v, labels, inner_w):
    """Flowables for the 'Target achievement by month' card, or None when there is nothing to show."""
    vals = list(target)     # Achievement % per month in view, None where missing (from extras.target_series)
    got = [(i, x) for i, x in enumerate(vals) if x is not None]
    if not got:
        return [Paragraph("No achievement data for this BDM in the selected period.",
                          ParagraphStyle("na2", fontName=FONT, fontSize=7, leading=9, textColor=hx("#555555")))]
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

    boxes = [[box(f"LATEST · {labels[-1].upper()}", "—" if latest is None else f"{latest:.0f}%", sub, True),
              box("BEST MONTH", f"{bv:.0f}%", mfmt(v.months[bi]))],
             [box("AVERAGE", f"{avg:.0f}%", f"{mfmt(v.months[f0], '%b')} → {mfmt(v.months[l0])}"),
              box("MONTHS ON TARGET", f"{on_t} of {len(got)}", "at 100% or more")]]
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


def _paginate(flowables, FW, FH):
    """Split a long run of flowables into pages by measured height (headings stay with what follows)."""
    cap = FH * 1.03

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


# ------------------------------------------------------------------ main entry
def build_dashboard_pdf(v, *, S, rules, qmarks=None, area_type="—", data_upto="",
                        awards=None, target=None, tasks=None, moves=None) -> bytes:
    """Return the PDF (bytes) for the BDM view `v`.

    awards: extras.awards_for(...) -> [(category title, [month chips])]; target: extras.target_series(...) -> [% per month].
    None = file not uploaded (section left out). When given, the BDM of the Month cards and the Target achievement chart are added under the profile card."""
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
    wide = n > 8                      # many months: full-width parameter cards, every value labelled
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

    def summary(items, nd=0):
        if n < 2:
            return Spacer(1, 1)
        parts = []
        for name, vals in items:
            a = fnum(vals[0], nd) if vals[0] is not None else "—"
            b = fnum(vals[-1], nd) if vals[-1] is not None else "—"
            parts.append(f"{esc(name)} {a} → {b}")
        return P(f"{esc(labels[0])} → {esc(labels[-1])}: &nbsp;" + " · ".join(parts))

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
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    left = [P(esc(str(LR["designation"]).upper()), "pill"), Spacer(1, 2),
            P(esc(S.strip_id(v.name)), "nm"), Spacer(1, 6), grid]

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
    prof = Table([[left, mid], [nest, ""]], colWidths=[LW, 150])
    prof.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.6, hx(BORDER)),
                              ("SPAN", (1, 0), (1, 1)), ("BACKGROUND", (1, 0), (1, 1), hx(DGREEN)),
                              ("LINEABOVE", (0, 1), (0, 1), 0.4, hx(BORDER)),
                              ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                              ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story += [prof]

    big = tasks is not None or moves is not None   # many extra sections -> the 01 section starts page 2
    extra = awards is not None or target is not None or big
    if awards is not None:
        story += [P("BDM OF THE MONTH ACHIEVEMENTS", "sec"), Spacer(1, 2)]
        aw = awards_block(awards, FW, GAP)
        story += aw if isinstance(aw, list) else [aw, Spacer(1, GAP)]
    if tasks is not None:
        story += [Spacer(1, 2), P("CORPORATE TASKS", "sec"), Spacer(1, 2),
                  cards_row([card("Corporate tasks", "TASKS CREATED VS COMPLETED · EACH MONTH ON ITS OWN",
                                  tasks_items(tasks, labels, IN(FW)))], [FW])]
    if target is not None:
        story += [Spacer(1, 2), P("TARGET ACHIEVEMENT BY MONTH", "sec"), Spacer(1, 2),
                  cards_row([card("Target achievement by month", "% OF MONTHLY TARGET · EACH MONTH ON ITS OWN",
                                  target_items(target, v, labels, IN(FW)))], [FW])]

    mv_story = []
    if moves is not None:
        mv_story = [Spacer(1, 2), P("TRANSFER & RETENTION", "sec"), Spacer(1, 2),
                    cards_row([card("Transfer & retention", "PROFILE · LOCATION · RESIGNATION",
                                    moves_items(moves, IN(FW)))], [FW]), Spacer(1, GAP)]
        if tasks is None:          # room on page 1: the card sits under the target chart
            story += mv_story

    # ---------------------------------------------------------------- 01 at a glance
    first_lbl = mfmt(v.months[0], "%b %Y" if v.months[0].year != v.months[-1].year else "%b")
    sec01 = P("01 · SELECTED PERIOD AT A GLANCE", "sec")
    story += [sec01,
              P(f"{esc(first_lbl)} → {esc(last_lbl)}: overall score, sales and customer portfolio", "sech")]

    WA, WB = FW, FW

    def stat(lbl, val, sub):
        return [P(esc(lbl), "lbl"), P(fnum(val, 1), "big"), P(esc(sub), "note")]

    d_prev = f"{s_last - s_prev:+.1f} vs previous month" if isnum(s_last) and isnum(s_prev) else ""
    stats = Table([[stat("FIRST MONTH", s_first, mfmt(v.months[first_i]) if first_i is not None else ""),
                    stat(f"LATEST · {mfmt(v.months[last], '%b').upper()}", s_last, d_prev),
                    stat("BEST MONTH", s_max, mfmt(v.months[i_max]) if i_max is not None else ""),
                    stat("LOWEST MONTH", s_min, mfmt(v.months[i_min]) if i_min is not None else "")]],
                  colWidths=[IN(WA) / 4] * 4, hAlign="LEFT")
    stats.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                               ("BACKGROUND", (1, 0), (1, 0), hx("#eef7ee"))]))
    cardA = card("Performance score by month", "out of 100 · each month scored on its own",
                 [_img(ch_score(labels, scores), IN(WA)), Spacer(1, 3), stats])

    leads, opps, won = col("leads"), col("opps"), col("won")
    tl, to_, tw = (sum(x for x in s if x is not None) for s in (leads, opps, won))
    cardB = card("Sales performance", "LEADS → OPPS → WON", [
        _img(ch_funnel([("Leads created", tl, DGREEN), ("Opportunities", to_, MID), ("Closed won", tw, LIGHT)]),
             IN(WB) * 0.7),
        P(f"Total for {esc(first_lbl)} – {esc(last_lbl)}"), Spacer(1, 3),
        month_table(labels, [("Leads created", leads), ("Opportunities", opps), ("Closed won", won),
                             ("Leads pending > 1 mo", col("leads_pending")), ("Gross sales (₹ L)", col("gross"))],
                    IN(WB)),
    ])
    if wide:    # pages are split automatically (by measured height) at the end
        if mv_story and tasks is not None:
            story[story.index(sec01):story.index(sec01)] = mv_story
        story += [cards_row([cardA], [WA]), Spacer(1, GAP), cards_row([cardB], [WB])]
    elif big:     # profile + extras fill page 1; the 01 section starts page 2
        _i = story.index(sec01)
        story.insert(_i, PB)
        if mv_story and tasks is not None:     # tasks fill page 1, so transfer & retention opens page 2
            story[_i + 1:_i + 1] = mv_story
        story += [cards_row([cardA], [WA]), Spacer(1, GAP), cards_row([cardB], [WB])]
    elif extra:  # extra sections push the rest of page 1 onto page 2
        story += [cards_row([cardA], [WA]), PB, cards_row([cardB], [WB])]
    else:
        story += [cards_row([cardA], [WA]), Spacer(1, GAP), cards_row([cardB], [WB])]

    # customer portfolio
    cm = col("cust_mapped")
    sv, sn = col("sales_met"), col("sales_notmet")
    gross, wbs = col("gross"), col("waybills")
    W1 = 140
    W2 = (FW - W1 - 2 * GAP) / 2
    earlier = "  ·  ".join(f"{labels[i]} {fnum(cm[i])}" for i in range(n - 1)) if n > 1 else ""
    port = card("Customer portfolio", "", [
        P("Customers mapped to this BDM, their sales and waybills"), Spacer(1, 4),
        P(f"CUSTOMERS MAPPED · {esc(mfmt(v.months[last], '%b').upper())}", "lbl"),
        P(fnum(cm[-1]), "big"), P(esc(earlier)), Spacer(1, 6),
        P(f"SALES · {esc(mfmt(v.months[last], '%b').upper())}", "lbl"),
        P("—" if gross[-1] is None else "₹" + esc(fnum(gross[-1], 1)) + " L", "val"), Spacer(1, 3),
        P(f"WAYBILLS · {esc(mfmt(v.months[last], '%b').upper())}", "lbl"), P(fnum(wbs[-1]), "val"),
    ])
    sales_c = card("Sales from mapped customers (₹ lacs)", "", [
        _img(ch_stack(labels, [("Customers met", GREEN, sv), ("Customers not met", LIGHT, sn)]), IN(W2))])
    wb_c = card("Waybills from mapped customers", "", [
        _img(ch_line(labels, wbs, "Total waybills", INK, 0), IN(W2))])
    if wide:   # charts need room for every month: portfolio + sales chart, then waybills full width
        W2w = FW - W1 - GAP
        sales_c = card("Sales from mapped customers (₹ lacs)", "", [
            _img(ch_stack(labels, [("Customers met", GREEN, sv), ("Customers not met", LIGHT, sn)], nd=1), IN(W2w))])
        wb_c = card("Waybills from mapped customers", "", [
            _img(ch_line(labels, wbs, "Total waybills", INK, 0), IN(FW))])
        story += [Spacer(1, GAP), cards_row([port, sales_c], [W1, W2w]), Spacer(1, GAP), cards_row([wb_c], [FW])]
    else:
        story += [Spacer(1, GAP), cards_row([port, sales_c, wb_c], [W1, W2, W2])]

    # ---------------------------------------------------------------- 02 parameters
    story += ([] if (wide or (extra and not big)) else [PB]) + [P("02 · THE REVIEW PARAMETERS, MONTH BY MONTH", "sec"),
              P("Every number for each month in view", "sech")]

    ontime, half, absent = col("ontime"), col("half"), col("absent")
    lac, qual, jour = col("lac"), col("quality"), col("journeys")
    met, vis = col("cust_met"), col("visits")
    pend, subm = col("pending"), col("submission")
    esc_, appt, pick_ = col("esc"), col("appt"), col("pickup")
    bm, bv = col("branches_mapped"), col("branch_visits")
    wi = IN(FW) if wide else IN(HALF)

    def pair(left_card, right_card):
        if wide:       # one card per row, so a chart gets the whole page width
            story.extend([cards_row([left_card], [FW]), Spacer(1, GAP), cards_row([right_card], [FW]), Spacer(1, GAP)])
            return
        story.append(cards_row([left_card, right_card], [HALF, HALF]))
        story.append(Spacer(1, GAP))

    pair(card("Attendance", "STACKED DAYS", [
        _img(ch_stack(labels, [("On-time days", GREEN, ontime), ("Half days", LIGHT, half),
                               ("Absent days", INK, absent)]), wi),
        month_table(labels, [("On-time", ontime), ("Half days", half), ("Absent", absent)], wi),
        Spacer(1, 2), summary([("on-time", ontime), ("half days", half), ("absent", absent)])],
        flagged("attendance", "late", "timing", "absent")),
         card("Field Activity", "COLUMNS + LINES", [
             _img(ch_bars_line(labels, [("Journeys", GREEN, jour), ("Quality events", LIGHT, qual)],
                               "Log a Call", lac), wi),
             month_table(labels, [("Journeys", jour), ("Log a Call", lac), ("Quality", qual)], wi),
             Spacer(1, 2), summary([("journeys", jour), ("Log a Call", lac), ("quality events", qual)])],
              flagged("log a call", "quality", "journey")))

    pair(card("Customers Mapped & Visited", "MET VS MAPPED", [
        _img(ch_grouped(labels, [("Mapped", LIGHT, cm), ("Met", GREEN, met)]), wi),
        month_table(labels, [("Met", met), ("Mapped", cm), ("Visits", vis)], wi),
        Spacer(1, 2), summary([("customers met", met), ("mapped", cm)])],
        flagged("customer visit", "customer")),
         card("Submission & Pending Tasks", "COLUMNS + LINE", [
             _img(ch_bars_line(labels, [("Pending general tasks", INK, pend)],
                               "Submission tasks completed", subm, GREEN), wi),
             month_table(labels, [("Pending", pend), ("Submission", subm)], wi),
             Spacer(1, 2), summary([("pending", pend), ("submission tasks", subm)])],
              flagged("task")))

    if extra and not big and not wide:
        story.append(PB)
    pair(card("Waybill Escalations", "TREND LINE", [
        _img(ch_line(labels, esc_, "Escalations", INK, 0), wi),
        month_table(labels, [("Escalations", esc_)], wi), Spacer(1, 2), summary([("escalations", esc_)])],
        flagged("escalation")),
         card("Branches Mapped & Visited", "VISITED VS MAPPED", [
             _img(ch_grouped(labels, [("Mapped", GREY, [None if not has_row(i) else bm[i] for i in range(n)]),
                                      ("Visited", GREEN, [None if not has_row(i) else bv[i] for i in range(n)])]), wi),
             month_table(labels, [("Visits", bv), ("Mapped", bm)], wi),
             Spacer(1, 2), summary([("branch visits", bv), ("mapped", bm)])],
              flagged("branch")))

    if (big or not extra) and not wide:
        story.append(PB)
    pair(card("Appointment Delivery", "TREND LINE", [
        _img(ch_line(labels, appt, "Appointment deliveries", INK, 0), wi),
        month_table(labels, [("Deliveries", appt)], wi), Spacer(1, 2),
        summary([("appointment deliveries", appt)])], flagged("appointment")),
         card("Pickup Request", "LOLLIPOP", [
             _img(ch_lollipop(labels, pick_, "Pickup requests raised"), wi),
             month_table(labels, [("Pickups", pick_)], wi), Spacer(1, 2),
             summary([("pickup requests", pick_)])], flagged("pickup")))

    # quest + undelivered
    def short_q(r):
        return {"Qualified": "Qual.", "Not Qualified": "Not Q.", "Not Attended": "N/A", "": "–"}.get(r, r[:6])

    qm, qres = [], []
    for i in range(n):
        val = qmarks.get((v.id, v.months[i]))
        qm.append(None if (not has_row(i) or val is None or pd.isna(val)) else min(1, float(val)))
        qres.append("" if not has_row(i) else str(v.rows[i]["quest_result"]).strip())
    und_v = col("undelivered")
    pair(card("Excellence Quest", "QUEST MARKS", [
        _img(ch_quest(labels, qm, [short_q(r) for r in qres] if n > 6 else qres), wi),
        text_table(labels, "Result", [short_q(r) if n > 6 else (r or "No quest") for r in qres], wi),
        Spacer(1, 2),
        P('Qualified, Not Qualified or Not Attended, with the marks scored. "No quest" = no result in the '
          'Quest sheet for that month.' + (' Short forms: Qual. = Qualified, Not Q. = Not Qualified, N/A = Not Attended, – = no quest.' if n > 6 else ''))],
        flagged("quest")),
         card("Undelivered", "WAYBILLS", [
             _img(ch_grouped(labels, [("Undelivered waybills", INK, und_v)]), wi),
             month_table(labels, [("Waybills", und_v)], wi), Spacer(1, 2),
             P("Snapshot for the month it was taken (Undelivered sheet). Not in the snapshot = 0.")],
              flagged("undelivered")))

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
    chunks, cur = [], []
    for f in story:
        if isinstance(f, str) and f == PB:
            chunks.append(cur)
            cur = []
        else:
            cur.append(f)
    chunks.append(cur)
    if wide:
        chunks = [pg for ch in chunks for pg in _paginate(ch, FW, FH)]
    else:
        chunks = chunks[:4]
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
