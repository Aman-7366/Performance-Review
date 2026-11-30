"""
extras.py - "BDM of the Month Achievements" cards + "Target achievement by month" chart
for the Tracker tab.

Two optional uploads feed it:
  * BDM of the Month data : E CODE | EMPLOYEE NAME | Category | MONTH      (e.g. OCTOBER'25)
  * Achievement % data    : E CODE | EMPLOYEE NAME | Achievement % | Month (e.g. January-26)
"""
from __future__ import annotations

import html as _html
import io
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui as U

GREEN = getattr(U, "GREEN", "#16a51e")
LIGHT = getattr(U, "LIGHT", "#a8d8a8")
INK = getattr(U, "INK", "#141414")
DGREEN = getattr(U, "DGREEN", "#0E7A14")

EXTRA_CSS = f"""
<style>
.aw-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:6px 0 22px}}
.aw-card{{background:{DGREEN};color:#fff;border-radius:8px;padding:16px 16px 14px}}
.aw-top{{display:flex;align-items:center;gap:12px}}
.aw-ico{{width:38px;height:38px;border-radius:50%;background:rgba(255,255,255,.18);display:flex;
        align-items:center;justify-content:center;flex:0 0 38px}}
.aw-ico svg{{width:20px;height:20px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}}
.aw-t{{font-size:12px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;line-height:1.25}}
.aw-chips{{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 0 50px}}
.aw-chip{{background:#fff;color:{DGREEN};border-radius:999px;padding:3px 12px;font-size:12px;font-weight:700}}
.ta-legend{{display:flex;flex-wrap:wrap;gap:16px;font-size:12px;margin:2px 0 4px}}
.ta-legend i{{display:inline-block;width:11px;height:11px;margin-right:6px;vertical-align:-1px}}
.ta-legend i.dash{{height:0;width:18px;border-top:2px dashed {INK};vertical-align:3px}}
.ta-stats{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}
.ta-stat{{border:1px solid rgba(0,0,0,.14);padding:12px 14px;background:#fff}}
.ta-stat.hl{{background:{DGREEN};color:#fff;border-color:{DGREEN}}}
.ta-stat .l{{font-size:10.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;opacity:.85}}
.ta-stat .b{{font-family:Georgia,'Source Serif Pro',serif;font-size:34px;font-weight:700;line-height:1.1;margin:4px 0}}
.ta-stat .s{{font-size:12px;opacity:.85}}
</style>
"""

# --------------------------------------------------------------------------- reading
def as_list(uploaded) -> list:
    if uploaded is None:
        return []
    return list(uploaded) if isinstance(uploaded, (list, tuple)) else [uploaded]


def read_files(uploaded) -> pd.DataFrame | None:
    """Read one or many uploaded Excel/CSV files (first sheet) into one DataFrame."""
    frames = []
    for f in as_list(uploaded):
        raw = f.getvalue()
        if f.name.lower().endswith(".csv"):
            try:
                df = pd.read_csv(io.BytesIO(raw))
            except UnicodeDecodeError:
                df = pd.read_csv(io.BytesIO(raw), encoding="latin-1")
        else:
            df = pd.read_excel(io.BytesIO(raw))
        df.columns = [str(c).strip() for c in df.columns]
        frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else None


def _col(df: pd.DataFrame, *needles: str, required: bool = True):
    low = {c: str(c).lower() for c in df.columns}
    for n in needles:                                  # exact first, then "contains"
        for c, l in low.items():
            if l == n:
                return c
    for n in needles:
        for c, l in low.items():
            if n in l:
                return c
    if required:
        raise ValueError(f"column like “{needles[0]}” not found (columns: {', '.join(map(str, df.columns))})")
    return None


def _id(x) -> str:
    s = str(x).strip()
    return s[:-2] if s.endswith(".0") else s


_MON = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_month(x):
    """'January-26', "OCTOBER'25", "Oct'26", 'Oct 2026', dates -> pd.Period (month) or None."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return None
    if isinstance(x, (pd.Timestamp,)) or hasattr(x, "year") and hasattr(x, "month"):
        return pd.Period(year=x.year, month=x.month, freq="M")
    s = re.sub(r"[’‘`´]", "'", str(x).strip().lower())
    m = re.match(r"^([a-z]{3,9})\W*(\d{2,4})$", s)
    if m and m.group(1)[:3] in _MON:
        y = int(m.group(2))
        return pd.Period(year=y + 2000 if y < 100 else y, month=_MON[m.group(1)[:3]], freq="M")
    try:
        t = pd.to_datetime(s)
        return pd.Period(year=t.year, month=t.month, freq="M")
    except Exception:  # noqa: BLE001
        return None


def prepare_awards(df: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["id", "name", "category", "period"]
    if df is None or not len(df):
        return pd.DataFrame(columns=cols)
    c_id = _col(df, "e code", "ecode", "emp id", "ad id")
    c_nm = _col(df, "employee name", "name", required=False)
    c_cat = _col(df, "category")
    c_mo = _col(df, "month")
    out = pd.DataFrame({
        "id": df[c_id].map(_id),
        "name": df[c_nm].astype(str).str.strip() if c_nm else "",
        "category": df[c_cat].astype(str).str.strip(),
        "period": df[c_mo].map(parse_month),
    })
    out = out[out["period"].notna() & (out["category"] != "") & (out["category"].str.lower() != "nan")]
    return out.drop_duplicates(["id", "category", "period"]).reset_index(drop=True)


def prepare_achievement(df: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["id", "name", "pct", "period"]
    if df is None or not len(df):
        return pd.DataFrame(columns=cols)
    c_id = _col(df, "e code", "ecode", "emp id", "ad id")
    c_nm = _col(df, "employee name", "name", required=False)
    c_pc = _col(df, "achievement")
    c_mo = _col(df, "month")
    raw = df[c_pc]
    num = pd.to_numeric(raw.astype(str).str.replace("%", "", regex=False).str.strip(), errors="coerce")
    has_pct_sign = raw.astype(str).str.contains("%").any()
    # Excel stores 100% as 1.0 - scale up when the whole column looks like fractions
    if not has_pct_sign and num.notna().any() and num.max() <= 2:
        num = num * 100
    out = pd.DataFrame({
        "id": df[c_id].map(_id),
        "name": df[c_nm].astype(str).str.strip() if c_nm else "",
        "pct": num,
        "period": df[c_mo].map(parse_month),
    })
    out = out[out["period"].notna() & out["pct"].notna()]
    return out.drop_duplicates(["id", "period"], keep="last").reset_index(drop=True)


# --------------------------------------------------------------------------- BDM of the month
_ICONS = {
    "trophy": '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/>'
              '<path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/>'
              '<path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/>',
    "trend": '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
             '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "target": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "star": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
}


def _icon(category: str) -> str:
    c = category.lower()
    if "territory" in c or "manager" in c:
        k = "trophy"
    elif "revenue" in c or "collection" in c:
        k = "trend"
    elif "customer" in c:
        k = "users"
    elif "sales" in c or "blazer" in c:
        k = "target"
    else:
        k = "star"
    return f'<svg viewBox="0 0 24 24">{_ICONS[k]}</svg>'


def _title(cat: str) -> str:
    return re.sub(r"\bOf\b", "of", cat.title())


def awards_for(awards: pd.DataFrame | None, emp_id, months):
    """[(category title, [month chips])] for the months in view. None = no file uploaded."""
    if awards is None:
        return None
    view = {pd.Timestamp(m).to_period("M") for m in months}
    mine = awards[(awards["id"] == _id(emp_id)) & (awards["period"].isin(view))]
    if not len(mine):
        return []
    order = list(dict.fromkeys(awards["category"]))    # same card order every time (file order)
    multi_year = len({p.year for p in mine["period"]}) > 1
    out = []
    for cat in sorted(mine["category"].unique(), key=order.index):
        ps = sorted(mine.loc[mine["category"] == cat, "period"])
        out.append((_title(cat), [p.strftime("%b %y") if multi_year else p.strftime("%b") for p in ps]))
    return out


def target_series(ach: pd.DataFrame | None, emp_id, months):
    """Achievement % per month in view (None where missing). None = no file uploaded."""
    if ach is None:
        return None
    mine = ach[ach["id"] == _id(emp_id)].set_index("period")["pct"]
    out = []
    for m in months:
        p = pd.Timestamp(m).to_period("M")
        out.append(float(mine[p]) if p in mine.index else None)
    return out


def sig(df: pd.DataFrame | None) -> str:
    """Content fingerprint, so cached PDFs rebuild when an uploaded file changes."""
    if df is None:
        return "none"
    import hashlib
    return hashlib.md5(df.astype(str).to_csv(index=False).encode()).hexdigest()


def render_awards(awards: pd.DataFrame | None, emp_id, months) -> None:
    """Cards: one per category the BDM has won in the months shown; chips = the months."""
    items = awards_for(awards, emp_id, months)
    if items is None:
        return                                         # nothing uploaded -> section hidden
    st.markdown('<div class="sec-h">BDM of the Month Achievements</div>', unsafe_allow_html=True)
    if not items:
        st.caption("No BDM of the Month awards in the selected period.")
        return
    cards = ""
    for title, chips_l in items:
        chips = "".join(f'<span class="aw-chip">{_html.escape(c)}</span>' for c in chips_l)
        cards += (f'<div class="aw-card"><div class="aw-top"><div class="aw-ico">{_icon(title)}</div>'
                  f'<div class="aw-t">{_html.escape(title)}</div></div>'
                  f'<div class="aw-chips">{chips}</div></div>')
    st.markdown(f'<div class="aw-grid">{cards}</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- target achievement
def _bar_color(p):
    if p is None:
        return "rgba(0,0,0,0)"
    return GREEN if p >= 100 else (LIGHT if p >= 75 else INK)


def render_target(ach: pd.DataFrame | None, emp_id, months, labels, show_fig) -> None:
    vals = target_series(ach, emp_id, months)
    if vals is None:
        return
    got = [(i, x) for i, x in enumerate(vals) if x is not None]

    with st.container(border=True):
        hc1, hc2 = st.columns([1.2, 1])
        hc1.markdown('<div class="ct" style="font-size:22px">Target achievement by month</div>',
                     unsafe_allow_html=True)
        hc2.markdown('<div style="text-align:right;font-size:11px;letter-spacing:.08em;margin-top:10px">'
                     '% OF MONTHLY TARGET · EACH MONTH ON ITS OWN</div>', unsafe_allow_html=True)
        if not got:
            st.caption("No achievement data for this BDM in the selected period.")
            return

        a, b = st.columns([1.75, 1])
        with a:
            st.markdown(
                '<div class="ta-legend">'
                f'<span><i style="background:{GREEN}"></i>Target met (100% or more)</span>'
                f'<span><i style="background:{LIGHT}"></i>Close (75 to 99%)</span>'
                f'<span><i style="background:{INK}"></i>Below 75%</span>'
                '<span><i class="dash"></i>Monthly target</span></div>', unsafe_allow_html=True)
            fig = go.Figure(go.Bar(
                x=labels, y=vals, marker_color=[_bar_color(x) for x in vals],
                text=[None if x is None else f"{x:.0f}%" for x in vals], textposition="outside",
                textfont=dict(size=13, color=INK), cliponaxis=False,
                hovertemplate="%{x}: %{y:.1f}%<extra></extra>"))
            top = max(115, max(x for _, x in got) * 1.15)
            fig.add_hline(y=100, line_dash="dash", line_color=INK, line_width=1.2)
            fig.add_annotation(xref="paper", x=1.0, xanchor="left", y=100, yanchor="middle", showarrow=False,
                               text="<b>Target</b><br>100%", font=dict(size=11, color=INK))
            fig.update_layout(
                height=310, margin=dict(l=10, r=70, t=20, b=10), showlegend=False,
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", bargap=0.3,
                yaxis=dict(range=[0, top], tickvals=[0, 25, 50, 75, 100], ticksuffix="%",
                           gridcolor="rgba(0,0,0,.08)", zeroline=False),
                xaxis=dict(showgrid=False, type="category"))
            show_fig(fig)
            f_i, f_v = got[0]
            l_i, l_v = got[-1]
            if len(got) > 1:
                st.caption(f"{labels[f_i]} → {labels[l_i]}: target achievement {f_v:.0f}% → {l_v:.0f}%")

        with b:
            latest = vals[-1]
            prev = vals[-2] if len(vals) > 1 else None
            sub = f"{latest - prev:+.0f} pts vs previous month" if latest is not None and prev is not None else ""
            best_i, best_v = max(got, key=lambda t: t[1])
            avg = sum(x for _, x in got) / len(got)
            on_t = sum(1 for _, x in got if x >= 100)
            st.markdown(
                '<div class="ta-stats">'
                f'<div class="ta-stat hl"><div class="l">LATEST · {labels[-1].upper()}</div>'
                f'<div class="b">{"—" if latest is None else f"{latest:.0f}%"}</div><div class="s">{sub}</div></div>'
                f'<div class="ta-stat"><div class="l">BEST MONTH</div><div class="b">{best_v:.0f}%</div>'
                f'<div class="s">{pd.Timestamp(months[best_i]):%b %Y}</div></div>'
                f'<div class="ta-stat"><div class="l">AVERAGE</div><div class="b">{avg:.0f}%</div>'
                f'<div class="s">{pd.Timestamp(months[got[0][0]]):%b} → {pd.Timestamp(months[got[-1][0]]):%b %Y}</div></div>'
                f'<div class="ta-stat"><div class="l">MONTHS ON TARGET</div>'
                f'<div class="b">{on_t} of {len(got)}</div><div class="s">at 100% or more</div></div>'
                '</div>', unsafe_allow_html=True)
