"""Styling, small HTML widgets and Plotly charts for the Tracker page."""
from __future__ import annotations

import html as _html

import plotly.graph_objects as go
import streamlit as st

GREEN, DGREEN, MID, LIGHT = "#16A51E", "#0E6B14", "#3C9A39", "#9BD39E"
AMBER = "#E3A72F"          # leave days
BG, INK, MUTED, GREY, TRACK = "#E2F1E3", "#141414", "#5A635D", "#B9C6BF", "#D5E6D6"
FONT_SERIF = "Georgia, 'Source Serif Pro', 'Times New Roman', serif"
FONT_SANS = "'Segoe UI', Inter, Helvetica, Arial, sans-serif"

CSS = f"""
<style>
.stApp {{ background:{BG}; }}
header[data-testid="stHeader"] {{ background:transparent; }}
.block-container {{ padding-top:1.2rem; max-width:1500px; }}
html, body, [class*="css"] {{ font-family:{FONT_SANS}; color:{INK}; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ background:#fff; border:1px solid #d3e4d4 !important;
  border-radius:6px !important; box-shadow:0 1px 2px rgba(0,0,0,.04); }}
section[data-testid="stSidebar"] {{ background:#F4F7F4; }}
.hdr {{ background:#111; color:#fff; padding:14px 22px; display:flex; align-items:center; gap:16px;
  border-top:5px solid {GREEN}; border-radius:4px 4px 0 0; }}
.hdr-ico {{ background:{GREEN}; width:34px; height:34px; display:flex; align-items:center; justify-content:center;
  font-weight:700; border-radius:3px; }}
.hdr-t {{ font-family:{FONT_SERIF}; font-size:24px; font-weight:700; line-height:1.1; }}
.hdr-s {{ font-size:10.5px; letter-spacing:.14em; color:{LIGHT}; margin-top:3px; }}
.hdr-r {{ margin-left:auto; background:#000; border:1px solid #333; padding:8px 14px; font-size:10px;
  letter-spacing:.16em; color:#fff; }}
.sec {{ display:inline-block; background:#111; color:#fff; font-size:10px; letter-spacing:.14em;
  padding:5px 10px; margin:22px 0 6px 0; }}
.sec-h {{ font-family:{FONT_SERIF}; font-size:24px; font-weight:700; margin:0 0 12px 0; }}
.ct {{ font-family:{FONT_SERIF}; font-size:17px; font-weight:700; display:flex; align-items:center; gap:10px; }}
.ct .tag {{ margin-left:auto; font-family:{FONT_SANS}; font-size:9px; letter-spacing:.14em; color:{MUTED}; font-weight:500; }}
.flag {{ background:{GREEN}; color:#fff; font-family:{FONT_SANS}; font-size:9px; letter-spacing:.12em; padding:3px 7px;
  border-radius:2px; font-weight:700; }}
.csub {{ font-size:11px; color:{MUTED}; margin:2px 0 6px 0; }}
.lg {{ font-size:11px; color:{MUTED}; display:flex; gap:14px; flex-wrap:wrap; margin:2px 0 4px 0; }}
.sq {{ display:inline-block; width:9px; height:9px; margin-right:5px; }}
.lbl {{ font-size:9.5px; letter-spacing:.14em; color:{MUTED}; font-weight:600; }}
.val {{ font-family:{FONT_SERIF}; font-size:16px; font-weight:700; margin-top:2px; }}
.prof {{ display:grid; grid-template-columns:5fr 2.2fr 3.4fr; gap:0; background:#fff; border:1px solid #d3e4d4;
  border-radius:6px; overflow:hidden; margin-top:12px; }}
.prof-l {{ padding:20px 24px; }}
.prof-l .nm {{ font-family:{FONT_SERIF}; font-size:30px; font-weight:700; margin:6px 0 14px 0; }}
.prof-l .pills {{ display:flex; gap:8px; margin-bottom:6px; }}
.pill {{ border:1px solid #cfd8d0; font-size:9.5px; letter-spacing:.12em; padding:5px 12px; color:{MUTED}; }}
.grid3 {{ display:grid; grid-template-columns:repeat(3,1fr); gap:14px 18px; }}
.scorebox {{ background:{GREEN}; color:#fff; padding:18px 14px; text-align:center; display:flex; flex-direction:column;
  align-items:center; justify-content:center; gap:8px; }}
.scorebox .t {{ font-size:9.5px; letter-spacing:.16em; font-weight:700; }}
.donut {{ width:104px; height:104px; border-radius:50%; display:flex; align-items:center; justify-content:center; }}
.donut-in {{ width:74px; height:74px; border-radius:50%; background:{GREEN}; display:flex; align-items:center;
  justify-content:center; font-family:{FONT_SERIF}; font-size:30px; font-weight:700; }}
.scorebox .s {{ font-size:10px; letter-spacing:.12em; opacity:.9; }}
.scorebox .d {{ font-size:10.5px; opacity:.95; }}
.prof-r {{ padding:18px 22px; }}
.delta {{ font-family:{FONT_SERIF}; font-size:30px; font-weight:700; margin:6px 0 2px 0; }}
.cycle {{ display:flex; gap:8px; margin-top:8px; }}
.chip {{ flex:1; text-align:center; border:1px solid #cfd8d0; padding:6px 0; font-size:10px; color:{MUTED}; }}
.chip b {{ display:block; font-size:11px; }}
.chip.on {{ background:{GREEN}; color:#fff; border-color:{GREEN}; }}
.stats {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-top:6px; }}
.stat {{ border:1px solid #d3e4d4; padding:10px 12px; }}
.stat.hl {{ background:{GREEN}; color:#fff; border-color:{GREEN}; }}
.stat.hl .lbl, .stat.hl .sm {{ color:#fff; }}
.stat .big {{ font-family:{FONT_SERIF}; font-size:22px; font-weight:700; }}
.stat .sm {{ font-size:10.5px; color:{MUTED}; }}
.mtw {{ overflow-x:auto; }}
.mt.wide td, .mt.wide th {{ white-space:nowrap; padding:4px 5px; }}
.mt {{ width:100%; border-collapse:collapse; font-size:12px; margin-top:6px; }}
.mt th {{ font-size:9.5px; letter-spacing:.1em; color:{MUTED}; font-weight:600; text-align:center; padding:4px 3px;
  border-bottom:1px solid #e3ebe4; }}
.mt th:first-child, .mt td:first-child {{ text-align:left; }}
.mt td {{ text-align:center; padding:4px 3px; border-bottom:1px solid #f0f4f0; }}
.mt tr:last-child td {{ border-bottom:none; }}
.note {{ font-size:10.5px; color:{MUTED}; margin-top:8px; border-top:1px solid #e3ebe4; padding-top:6px; }}
.funnel {{ margin:6px 0; }}
.fr {{ display:flex; align-items:center; margin:4px 0; }}
.fr .bar {{ background:{MID}; color:#fff; font-size:11px; padding:5px 8px; display:flex; justify-content:space-between;
  font-weight:600; }}
.rings {{ display:flex; flex-wrap:wrap; justify-content:space-around; gap:10px 4px; margin:10px 0 6px 0; }}
.ringc {{ text-align:center; font-size:10px; color:{MUTED}; }}
.ring {{ width:62px; height:62px; border-radius:50%; display:flex; align-items:center; justify-content:center;
  margin:0 auto 4px auto; }}
.ring-in {{ width:44px; height:44px; border-radius:50%; background:#fff; display:flex; align-items:center;
  justify-content:center; font-size:11px; font-weight:700; color:{INK}; }}
.dotsrow {{ display:flex; flex-wrap:wrap; justify-content:space-around; gap:12px 6px; margin:10px 0 6px 0; }}
.dotsc {{ text-align:center; font-size:10.5px; color:{MUTED}; }}
.dgrid {{ display:grid; grid-template-columns:repeat(3,14px); gap:4px; justify-content:center; margin-bottom:6px; }}
.dot {{ width:12px; height:12px; border-radius:50%; border:1.5px solid {GREY}; }}
.dot.on {{ background:{GREEN}; border-color:{GREEN}; }}
.dot.on2 {{ background:{GREEN}; border-color:{GREEN}; }}
.qrow {{ display:flex; flex-wrap:wrap; justify-content:space-around; gap:10px 6px; text-align:center; margin-top:8px; }}
.qrow .m {{ font-size:10px; color:{MUTED}; letter-spacing:.1em; }}
.qrow .stt {{ font-size:11px; font-weight:700; margin-top:4px; }}
.qrow .stt.q {{ color:{DGREEN}; }}
.qrow .stt.n {{ color:#b3261e; }}
.qrow .stt.x {{ color:{MUTED}; font-weight:500; }}
.big-n {{ font-family:{FONT_SERIF}; font-size:30px; font-weight:700; }}
.quote {{ font-family:{FONT_SERIF}; font-size:17px; line-height:1.45; margin-top:8px; }}
.cgreen {{ background:{GREEN}; color:#fff; padding:14px 16px; border-radius:3px; }}
.cgreen .lbl {{ color:#fff; }}
.cgreen .big-n {{ font-size:44px; }}
</style>
"""


def esc(x) -> str:
    return _html.escape(str(x))


def fnum(v, d=0, dash="—"):
    if v is None:
        return dash
    try:
        if v != v:
            return dash
        return f"{v:,.{d}f}"
    except Exception:
        return dash


def isnum(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and v == v


def clean(v):
    """NaN -> None for plotting."""
    return v if isnum(v) else None


def span(*series):
    """Month window of ONE card. Starts at the first month where any of the series has a value and ends at the
    last such month; months with nothing recorded in between stay (gaps are kept), nothing recorded before the
    first or after the last value is dropped. Returns (lo, hi) inclusive, or None when no series has a value."""
    n = max((len(s) for s in series), default=0)
    hit = [i for i in range(n) if any(i < len(s) and isnum(s[i]) for s in series)]
    return (hit[0], hit[-1]) if hit else None


def cut(rng, *seqs):
    """Slice every sequence to the window returned by span()."""
    lo, hi = rng
    return [list(s[lo:hi + 1]) for s in seqs]


# ---------------------------------------------------------------- html widgets
def legend(items) -> str:
    return '<div class="lg">' + "".join(
        f'<span><span class="sq" style="background:{c}"></span>{esc(t)}</span>' for t, c in items) + "</div>"


def month_table(labels, rows, nd=0) -> str:
    """rows: [(label, colour, [values...])]; values None/NaN -> '—'."""
    h = f'<div class="mtw"><table class="mt{" wide" if len(labels) > 7 else ""}"><tr><th>MONTH</th>' + "".join(f"<th>{esc(l)}</th>" for l in labels) + "</tr>"
    for name, col, vals in rows:
        sq = f'<span class="sq" style="background:{col}"></span>' if col else ""
        h += f"<tr><td>{sq}{esc(name)}</td>" + "".join(
            f"<td>{fnum(v, nd) if not isinstance(v, str) else esc(v)}</td>" for v in vals) + "</tr>"
    return h + "</table></div>"


def rings(labels, shares, subs) -> str:
    out = '<div class="rings">'
    for l, s, sub in zip(labels, shares, subs):
        if s is None:
            out += (f'<div class="ringc"><div class="ring" style="background:{TRACK}"><div class="ring-in">—</div></div>'
                    f'<div>{esc(sub)}</div><div>{esc(l)}</div></div>')
        else:
            p = max(0, min(100, round(s * 100)))
            out += (f'<div class="ringc"><div class="ring" style="background:conic-gradient({GREEN} {p}%,{TRACK} 0)">'
                    f'<div class="ring-in">{p}%</div></div><div>{esc(sub)}</div><div>{esc(l)}</div></div>')
    return out + "</div>"


def branch_dots(labels, mapped, visited) -> str:
    """Up to 9 dots per month: filled = visited, hollow = not visited (scaled if more than 9 branches)."""
    out = '<div class="dotsrow">'
    for l, m, v in zip(labels, mapped, visited):
        if m is None or v is None:
            out += f'<div class="dotsc"><div class="dgrid"></div><div>—</div><div>{esc(l)}</div></div>'
            continue
        if m > 9:
            filled, total = round(min(1, v / m) * 9), 9
        else:
            filled, total = int(min(v, m)), int(m)
        dots = "".join(f'<div class="dot {"on" if i < filled else ""}"></div>' for i in range(total))
        txt = "none mapped" if m == 0 else f"{int(v)} of {int(m)}"
        out += f'<div class="dotsc"><div class="dgrid">{dots}</div><div>{txt}</div><div>{esc(l)}</div></div>'
    return out + "</div>"


# ---------------------------------------------------------------- plotly charts
def _nx(fig) -> int:
    """How many months (x positions) the figure has."""
    for t in fig.data:
        x = getattr(t, "x", None)
        if x is not None:
            return len(x)
    return 0


def _seg(v, d=0) -> str:
    """Label for a stacked segment: blank for zero / missing, so no stray 0s sit on top of each other."""
    return "" if (v is None or v != v or v <= 0) else fnum(v, d, "")


def _txtcol(c) -> str:
    return INK if c in (LIGHT, GREY, AMBER) else "#fff"


def _base(fig, h=260, legend_on=True):
    many = _nx(fig) > 12             # very many months: a little taller and bigger type so values stay readable
    if many:
        h = int(h * 1.2)
    fig.update_layout(
        height=h, margin=dict(l=8, r=8, t=24 if legend_on else 8, b=8), paper_bgcolor="#fff", plot_bgcolor="#fff",
        font=dict(family=FONT_SANS, size=12 if many else 11, color=INK), showlegend=legend_on, bargap=0.45,
        legend=dict(orientation="h", y=1.12, x=0, font=dict(size=10)))
    fig.update_xaxes(showgrid=False, showline=True, linecolor="#222", ticks="", type="category")
    fig.update_yaxes(gridcolor="#e8eee9", zeroline=False, ticks="")
    return fig


@st.cache_data(show_spinner=False, max_entries=256)
def fig_score(labels, scores):
    fig = go.Figure(go.Scatter(
        x=labels, y=[clean(s) for s in scores], mode="lines+markers+text", connectgaps=False,
        text=[fnum(s, 1, "") for s in scores], textposition="top center", textfont=dict(size=11, family=FONT_SERIF),
        line=dict(color=GREEN, width=3), marker=dict(size=9, color=GREEN, line=dict(color="#fff", width=2))))
    _base(fig, 280, False)
    fig.update_yaxes(range=[0, 105], dtick=20)
    return fig


@st.cache_data(show_spinner=False, max_entries=256)
def fig_stack(labels, series):
    """series: [(name, colour, values)] stacked columns."""
    fig = go.Figure()
    for n, c, v in series:
        fig.add_bar(x=labels, y=[clean(x) for x in v], name=n, marker_color=c,
                    text=[_seg(x, 0) for x in v], textposition="inside", insidetextanchor="middle",
                    textangle=0, constraintext="none", textfont=dict(color=_txtcol(c), size=11))
    fig.update_layout(barmode="stack")
    return _base(fig, 250)


@st.cache_data(show_spinner=False, max_entries=256)
def fig_stack_dec(labels, series, d=1):
    fig = go.Figure()
    for n, c, v in series:
        fig.add_bar(x=labels, y=[clean(x) for x in v], name=n, marker_color=c,
                    text=[_seg(x, d) for x in v], textposition="inside", insidetextanchor="middle",
                    textangle=0, constraintext="none", textfont=dict(color=_txtcol(c), size=11))
    fig.update_layout(barmode="stack")
    return _base(fig, 250)


@st.cache_data(show_spinner=False, max_entries=256)
def fig_group(labels, series, d=0):
    """series: [(name, colour, values)] as side-by-side columns, the value on top of each column.
    Used where the series overlap (e.g. Present includes On time), so stacking them would double count."""
    fig = go.Figure()
    k, n = len(series), len(labels)
    show = n * k <= 40                      # a dense chart keeps its numbers in the table underneath
    for nm, c, v in series:
        fig.add_bar(x=labels, y=[clean(x) for x in v], name=nm, marker_color=c,
                    text=[fnum(x, d, "") for x in v] if show else None, textposition="outside", cliponaxis=False,
                    textfont=dict(size=10 if k <= 3 else 9, color=INK))
    fig.update_layout(barmode="group", bargroupgap=0.04)
    _base(fig, 250)
    fig.update_layout(bargap=0.22)
    fig.update_yaxes(rangemode="tozero")
    return fig


@st.cache_data(show_spinner=False, max_entries=256)
def fig_bars_line(labels, bars, line, line_name):
    """Combo chart in ONE panel: columns use the lower band, the line (secondary axis) floats above them,
    so neither hides the other's value labels and the card stays short."""
    fig = go.Figure()
    bmax = max([1] + [x for _, _, v in bars for x in v if isnum(x)])
    lmax = max([1] + [x for x in line if isnum(x)])
    for n, c, v in bars:
        fig.add_bar(x=labels, y=[clean(x) for x in v], name=n, marker_color=c,
                    text=[fnum(x, 0, "") for x in v], textposition="outside", cliponaxis=False)
    fig.add_scatter(x=labels, y=[clean(x) for x in line], name=line_name, yaxis="y2", mode="lines+markers+text",
                    text=[fnum(x, 0, "") for x in line], textposition="top center", connectgaps=False,
                    cliponaxis=False, line=dict(color=INK, width=2, dash="dash"), marker=dict(size=7, color=INK))
    fig.update_layout(barmode="group", bargroupgap=0.05)
    _base(fig, 290)
    fig.update_layout(
        yaxis=dict(range=[0, bmax * 2.4], tickvals=sorted({0, round(bmax / 2), round(bmax)})),
        yaxis2=dict(overlaying="y", side="right", range=[-lmax * 1.3, lmax * 1.35], showgrid=False,
                    showticklabels=False, zeroline=False))
    return fig


@st.cache_data(show_spinner=False, max_entries=256)
def fig_line(labels, values, name, color=INK, d=0):
    fig = go.Figure(go.Scatter(
        x=labels, y=[clean(v) for v in values], name=name, mode="lines+markers+text", connectgaps=False,
        text=[fnum(v, d, "") for v in values], textposition="top center",
        line=dict(color=color, width=2.5), marker=dict(size=8, color=GREEN, line=dict(color="#fff", width=1.5))))
    _base(fig, 250, False)
    fig.update_yaxes(rangemode="tozero")
    return fig


@st.cache_data(show_spinner=False, max_entries=256)
def fig_lollipop(labels, values, name):
    ys = [clean(v) for v in values]
    fig = go.Figure(go.Bar(x=labels, y=ys, width=0.07, marker_color=GREY, name=name, showlegend=False))
    fig.add_scatter(x=labels, y=ys, mode="markers+text", text=[fnum(v, 0, "") for v in values],
                    textposition="top center", marker=dict(size=13, color=GREEN), name=name, showlegend=False)
    _base(fig, 250, False)
    fig.update_yaxes(rangemode="tozero")
    return fig


@st.cache_data(show_spinner=False, max_entries=256)
def fig_sales_stack(labels, vis, notvis):
    fig = go.Figure()
    fig.add_bar(x=labels, y=[clean(x) for x in vis], name="Visited customers", marker_color=GREEN,
                text=[_seg(x, 1) for x in vis], textposition="inside", insidetextanchor="middle",
                textangle=0, constraintext="none", textfont=dict(color="#fff", size=11))
    fig.add_bar(x=labels, y=[clean(x) for x in notvis], name="Not visited", marker_color=INK,
                text=[_seg(x, 1) for x in notvis], textposition="inside", insidetextanchor="middle",
                textangle=0, constraintext="none", textfont=dict(color="#fff", size=11))
    fig.update_layout(barmode="stack")
    return _base(fig, 250)
