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
.mv-grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
.mv-pan{{border:1px solid rgba(0,0,0,.14);background:#fff;padding:12px 14px}}
.mv-h{{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}}
.mv-t{{font-size:10.5px;font-weight:700;letter-spacing:.1em;text-transform:uppercase}}
.mv-pill{{font-size:9px;font-weight:700;letter-spacing:.12em;padding:3px 8px;border-radius:2px;background:{GREEN};color:#fff}}
.mv-pill.off{{background:#dfe7e1;color:#5A635D}}
.mv-rec{{border-top:1px solid #e3ebe4;padding:10px 0 2px}}
.mv-rec.first{{border-top:none;padding-top:2px}}
.mv-date{{font-size:10px;letter-spacing:.1em;color:#5A635D;margin-bottom:6px;font-weight:600}}
.mv-hd{{display:grid;grid-template-columns:78px 1fr 22px 1fr;gap:6px;font-size:9px;letter-spacing:.12em;color:#5A635D;font-weight:600;margin-bottom:3px}}
.mv-row{{display:grid;grid-template-columns:78px 1fr 22px 1fr;align-items:center;gap:6px;margin-bottom:6px}}
.mv-k{{font-size:9.5px;letter-spacing:.12em;color:#5A635D;font-weight:600}}
.mv-box{{border:1px solid #cfd8d0;padding:6px 8px;font-family:Georgia,'Source Serif Pro',serif;font-size:14px;font-weight:700;line-height:1.2}}
.mv-box.to{{background:{DGREEN};border-color:{DGREEN};color:#fff}}
.mv-arr{{text-align:center;color:#5A635D;font-size:15px}}
.mv-empty{{font-size:12px;color:#5A635D;padding:4px 0 8px}}
.mv-dates{{display:grid;grid-template-columns:1fr 22px 1fr;align-items:center;gap:6px}}
.mv-dbox{{border:1px solid rgba(0,0,0,.14);padding:10px 12px}}
.mv-dbox.hl{{background:{DGREEN};border-color:{DGREEN};color:#fff}}
.mv-dbox .l{{font-size:9.5px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;opacity:.85}}
.mv-dbox .b{{font-family:Georgia,'Source Serif Pro',serif;font-size:20px;font-weight:700;margin-top:4px}}
.mv-sub{{font-size:11px;color:#5A635D;margin-top:6px}}
.tl-wrap{{overflow-x:auto;padding-bottom:2px}}
.tl{{display:grid;margin-top:2px}}
.tl-n{{position:relative;text-align:center;padding:0 8px}}
.tl-n:before{{content:"";position:absolute;top:20px;left:0;right:0;height:2px;background:#C9D6CC}}
.tl-n.first:before{{left:50%}}
.tl-n.last:before{{right:50%}}
.tl-n.first.last:before{{display:none}}
.tl-dot{{position:relative;z-index:1;width:14px;height:14px;border-radius:50%;margin:14px auto 8px}}
.tl-d{{font-family:Georgia,'Source Serif Pro',serif;font-size:15px;font-weight:700}}
.tl-d.red{{color:#B3261E}}
.tl-p{{margin:5px 0 4px}}
.tl-s{{font-size:11.5px;color:#5A635D;line-height:1.4}}
.tl-s b{{font-weight:600;color:#141414}}
.mv-pill.red{{background:#B3261E}}
.mv-pill.dg{{background:{DGREEN}}}
.tl-empty{{font-size:12px;color:#5A635D;padding:6px 0 2px}}
.aw-row{{display:flex;flex-wrap:wrap;gap:10px 8px;margin-top:6px}}
.aw-b{{display:flex;flex-direction:column;align-items:center;text-align:center;width:92px}}
.aw-oct,.aw-oct i{{display:flex;align-items:center;justify-content:center;clip-path:polygon(30% 0,70% 0,100% 30%,100% 70%,70% 100%,30% 100%,0 70%,0 30%)}}
.aw-oct{{width:48px;height:48px;background:{DGREEN}}}
.aw-oct i{{width:41px;height:41px;background:{GREEN}}}
.aw-oct svg{{width:21px;height:21px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}}
.aw-bt{{font-size:9px;font-weight:700;letter-spacing:.04em;line-height:1.25;margin-top:4px;text-transform:uppercase}}
.aw-bm{{display:flex;flex-wrap:wrap;justify-content:center;gap:3px;margin-top:4px}}
.aw-bm span{{background:{DGREEN};color:#fff;border-radius:10px;padding:0 7px;font-size:10px;font-weight:700;line-height:16px}}
.ta-stats.c4{{grid-template-columns:repeat(4,minmax(0,1fr))}}
.ta-stats.c4 .b{{font-size:22px}}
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


def prepare_tasks(df: pd.DataFrame | None) -> pd.DataFrame:
    """Corporate Task file: E CODE | EMPLOYEE NAME | CREATED | COMPLETED | COMPLETED % | MONTH."""
    cols = ["id", "name", "created", "completed", "pct", "period"]
    if df is None or not len(df):
        return pd.DataFrame(columns=cols)
    c_id = _col(df, "e code", "ecode", "emp id", "ad id")
    c_nm = _col(df, "employee name", "name", required=False)
    c_cr = _col(df, "created")
    c_co = _col(df, "completed")
    c_pc = _col(df, "completed %", "completed%", "completion", "percent", required=False)
    if c_pc == c_co:
        c_pc = None
    c_mo = _col(df, "month")
    created = pd.to_numeric(df[c_cr], errors="coerce")
    completed = pd.to_numeric(df[c_co], errors="coerce")
    computed = (completed / created.where(created > 0)) * 100
    if c_pc is not None:
        raw = df[c_pc]
        pct = pd.to_numeric(raw.astype(str).str.replace("%", "", regex=False).str.strip(), errors="coerce")
        # Excel stores 80% as 0.8 - scale up when the whole column looks like fractions
        if not raw.astype(str).str.contains("%").any() and pct.notna().any() and pct.max() <= 1:
            pct = pct * 100
        pct = computed.fillna(pct)          # created/completed is exact; the file's % only fills the gaps
    else:
        pct = computed
    out = pd.DataFrame({
        "id": df[c_id].map(_id),
        "name": df[c_nm].astype(str).str.strip() if c_nm else "",
        "created": created, "completed": completed, "pct": pct,
        "period": df[c_mo].map(parse_month),
    })
    out = out[out["period"].notna()]
    return out.drop_duplicates(["id", "period"], keep="last").reset_index(drop=True)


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


def task_series(tasks: pd.DataFrame | None, emp_id, months):
    """{'created': [...], 'completed': [...], 'pct': [...]} per month in view (None = no row). None = no file."""
    if tasks is None:
        return None
    mine = tasks[tasks["id"] == _id(emp_id)].set_index("period")
    out = {"created": [], "completed": [], "pct": []}
    for m in months:
        p = pd.Timestamp(m).to_period("M")
        r = mine.loc[p] if p in mine.index else None
        for k in out:
            x = None if r is None else r[k]
            out[k].append(None if x is None or pd.isna(x) else float(x))
    return out


def sig(df: pd.DataFrame | None) -> str:
    """Content fingerprint, so cached PDFs rebuild when an uploaded file changes."""
    if df is None:
        return "none"
    import hashlib
    return hashlib.md5(df.astype(str).to_csv(index=False).encode()).hexdigest()


def data_month_values(raw: pd.DataFrame | None, *needles: str) -> dict | None:
    """One numeric column of the main Data file as {(emp id, month): value}. The month is each row's own
    Data Month, so a value always belongs to the month it was entered for. If a BDM-month appears twice the last
    non-blank value is used. None when the Data file has no such column (the caller then uses its old source)."""
    if raw is None or not len(raw):
        return None
    c_val = _ncol(raw, *needles, required=False)
    c_id = _ncol(raw, "ad id", "emp id", "e code", "emp code", required=False)
    c_mo = _ncol(raw, "data month", "month", required=False)
    if c_val is None or c_id is None or c_mo is None:
        return None
    parsed = {m: parse_month(m) for m in raw[c_mo].dropna().unique()}          # each distinct month text once
    df = pd.DataFrame({
        "id": raw[c_id].map(lambda x: "" if pd.isna(x) else _id(x)),
        "p": raw[c_mo].map(lambda x: None if (not isinstance(x, str) and pd.isna(x)) else parsed.get(x)),
        "v": pd.to_numeric(raw[c_val], errors="coerce"),
    })
    df = df[(df["id"] != "") & (df["id"].str.lower() != "nan")].dropna(subset=["p", "v"])
    return {(i, p): float(x) for (i, p), x in df.groupby(["id", "p"])["v"].last().items()}


def series_for(vals: dict | None, emp_id, months) -> list | None:
    """data_month_values() for one BDM: one number per month in view, None where the Data file has none."""
    if vals is None:
        return None
    eid = _id(emp_id)
    return [vals.get((eid, pd.Timestamp(m).to_period("M"))) for m in months]


def map_sig(vals: dict | None) -> str:
    """Content fingerprint of a data_month_values() result (cache key for the PDFs)."""
    if vals is None:
        return "none"
    import hashlib
    return hashlib.md5(repr(sorted(vals.items(), key=str)).encode()).hexdigest()


def badges_html(awards_list) -> str:
    """Octagon badges (title + month chips) for the profile card. awards_list = awards_for(...)."""
    if not awards_list:
        return ""
    out = ""
    for title, chips in awards_list:
        ch = "".join(f"<span>{_html.escape(c)}</span>" for c in chips)
        out += (f'<div class="aw-b"><div class="aw-oct"><i>{_icon(title)}</i></div>'
                f'<div class="aw-bt">{_html.escape(_title(title))}</div><div class="aw-bm">{ch}</div></div>')
    return f'<div class="aw-row">{out}</div>'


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


def render_target(ach: pd.DataFrame | None, emp_id, months, labels, show_fig, compact: bool = False) -> None:
    vals = target_series(ach, emp_id, months)
    if vals is None:
        return
    rng = U.span(vals)                                  # chart runs from its first month with a value to its last
    if rng is not None:
        vals, labels, months = U.cut(rng, vals, labels, months)
    got = [(i, x) for i, x in enumerate(vals) if x is not None]

    with st.container(border=True):
        hc1, hc2 = (st.container(), st.container()) if compact else st.columns([1.2, 1])
        hc1.markdown('<div class="ct" style="font-size:22px">Target achievement by month</div>',
                     unsafe_allow_html=True)
        hc2.markdown(f'<div style="text-align:{"left" if compact else "right"};font-size:11px;letter-spacing:.08em;margin-top:{"0" if compact else "10px"}">'
                     '% OF MONTHLY TARGET · EACH MONTH ON ITS OWN</div>', unsafe_allow_html=True)
        if not got:
            st.caption("No achievement data for this BDM in the selected period.")
            return

        a, b = (st.container(), st.container()) if compact else st.columns([1.75, 1])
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
                height=250 if compact else 310, margin=dict(l=10, r=70, t=20, b=10), showlegend=False,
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
                f'<div class="ta-stats{" c4" if compact else ""}">'
                f'<div class="ta-stat hl"><div class="l">LATEST · {labels[-1].upper()}</div>'
                f'<div class="b">{"—" if latest is None else f"{latest:.0f}%"}</div><div class="s">{sub}</div></div>'
                f'<div class="ta-stat"><div class="l">BEST MONTH</div><div class="b">{best_v:.0f}%</div>'
                f'<div class="s">{pd.Timestamp(months[best_i]):%b %Y}</div></div>'
                f'<div class="ta-stat"><div class="l">AVERAGE</div><div class="b">{avg:.0f}%</div>'
                f'<div class="s">{pd.Timestamp(months[got[0][0]]):%b} → {pd.Timestamp(months[got[-1][0]]):%b %Y}</div></div>'
                f'<div class="ta-stat"><div class="l">MONTHS ON TARGET</div>'
                f'<div class="b">{on_t} of {len(got)}</div><div class="s">at 100% or more</div></div>'
                '</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- corporate tasks
def render_tasks(tasks: pd.DataFrame | None, emp_id, months, labels, show_fig, compact: bool = False) -> None:
    ser = task_series(tasks, emp_id, months)
    if ser is None:
        return
    cr, co, pc = ser["created"], ser["completed"], ser["pct"]
    rng = U.span(cr, co)                                # chart runs from its first month with a value to its last
    if rng is not None:
        cr, co, pc, labels = U.cut(rng, cr, co, pc, labels)
    has = [cr[i] is not None or co[i] is not None for i in range(len(labels))]

    with st.container(border=True):
        hc1, hc2 = (st.container(), st.container()) if compact else st.columns([1.2, 1])
        hc1.markdown('<div class="ct" style="font-size:22px">Corporate tasks</div>', unsafe_allow_html=True)
        hc2.markdown(f'<div style="text-align:{"left" if compact else "right"};font-size:11px;letter-spacing:.08em;margin-top:{"0" if compact else "10px"}">'
                     'TASKS CREATED VS COMPLETED · EACH MONTH ON ITS OWN</div>', unsafe_allow_html=True)
        if not any(has):
            st.caption("No corporate task data for this BDM in the selected period.")
            return

        a, b = (st.container(), st.container()) if compact else st.columns([1.75, 1])
        with a:
            st.markdown(
                '<div class="ta-legend">'
                f'<span><i style="background:{LIGHT}"></i>Tasks created</span>'
                f'<span><i style="background:{GREEN}"></i>Tasks completed</span></div>', unsafe_allow_html=True)
            fig = go.Figure()
            fig.add_bar(x=labels, y=cr, name="Created", marker_color=LIGHT,
                        text=[None if x is None else f"{x:.0f}" for x in cr], textposition="outside",
                        textfont=dict(size=12, color=INK), cliponaxis=False)
            fig.add_bar(x=labels, y=co, name="Completed", marker_color=GREEN,
                        text=[None if x is None else f"{x:.0f}" for x in co], textposition="outside",
                        textfont=dict(size=12, color=INK), cliponaxis=False)
            top = max([x for x in cr + co if x is not None] + [1]) * 1.2
            fig.update_layout(
                height=210 if compact else 250, margin=dict(l=10, r=10, t=20, b=10), showlegend=False, barmode="group",
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", bargap=0.3, bargroupgap=0.05,
                yaxis=dict(range=[0, top], gridcolor="rgba(0,0,0,.08)", zeroline=False,
                           dtick=1 if top <= 10 else None, tickformat="d"),
                xaxis=dict(showgrid=False, type="category"))
            show_fig(fig)
            st.markdown('<div class="lbl" style="margin-top:2px">COMPLETION % BY MONTH</div>', unsafe_allow_html=True)
            shares = [None if (not has[i] or pc[i] is None) else max(0.0, min(1.0, pc[i] / 100)) for i in range(len(labels))]
            subs = ["" if not has[i] else f"{U.fnum(co[i])} of {U.fnum(cr[i])}" for i in range(len(labels))]
            st.markdown(U.rings(labels, shares, subs), unsafe_allow_html=True)

        with b:
            tc = sum(x for x in cr if x is not None)
            td = sum(x for x in co if x is not None)
            overall = f"{td / tc * 100:.0f}%" if tc > 0 else "—"
            latest = pc[-1]
            prev = pc[-2] if len(pc) > 1 else None
            sub = f"{latest - prev:+.0f} pts vs previous month" if latest is not None and prev is not None else ""
            st.markdown(
                f'<div class="ta-stats{" c4" if compact else ""}">'
                f'<div class="ta-stat hl"><div class="l">LATEST · {labels[-1].upper()}</div>'
                f'<div class="b">{"—" if latest is None else f"{latest:.0f}%"}</div><div class="s">{sub}</div></div>'
                f'<div class="ta-stat"><div class="l">OVERALL COMPLETION</div><div class="b">{overall}</div>'
                f'<div class="s">{labels[0]} → {labels[-1]}</div></div>'
                f'<div class="ta-stat"><div class="l">TASKS CREATED</div><div class="b">{U.fnum(tc)}</div>'
                f'<div class="s">in the months shown</div></div>'
                f'<div class="ta-stat"><div class="l">TASKS COMPLETED</div><div class="b">{U.fnum(td)}</div>'
                f'<div class="s">in the months shown</div></div>'
                '</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- transfers & retention
def _norm(x) -> str:
    return re.sub(r"[^a-z0-9]", "", str(x).lower())


def _ncol(df: pd.DataFrame, *needles: str, required: bool = True):
    m = {_norm(c): c for c in df.columns}
    for n in needles:
        if _norm(n) in m:
            return m[_norm(n)]
    for n in needles:
        for k, c in m.items():
            if _norm(n) in k:
                return c
    if required:
        raise ValueError(f"column like “{needles[0]}” not found (columns: {', '.join(map(str, df.columns))})")
    return None


def _tables(f):
    """Every sheet (Excel) or the single table (CSV) of an uploaded file, with the header row found."""
    raw = f.getvalue()
    if f.name.lower().endswith(".csv"):
        raws = [pd.read_csv(io.BytesIO(raw), header=None, dtype=object, encoding_errors="replace")]
    else:
        xl = pd.ExcelFile(io.BytesIO(raw))
        raws = [xl.parse(n, header=None, dtype=object) for n in xl.sheet_names]
    for r in raws:
        for i in range(min(len(r), 15)):
            cells = [_norm(c) for c in r.iloc[i].tolist()]
            if any(c in ("empcode", "ecode", "empid", "adid") for c in cells):
                df = r.iloc[i + 1:].copy()
                df.columns = [str(c).strip() if pd.notna(c) else f"Unnamed: {j}" for j, c in enumerate(r.iloc[i].tolist())]
                yield df.reset_index(drop=True)
                break


def _txt(series: pd.Series) -> pd.Series:
    return series.map(lambda x: "" if x is None or (not isinstance(x, str) and pd.isna(x)) else str(x).strip())


def _date(x):
    """A real date -> Timestamp; blank -> None; anything unreadable is kept as the text it was."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return None
    if isinstance(x, str) and not x.strip():
        return None
    t = pd.to_datetime(x, dayfirst=True, errors="coerce")
    return str(x).strip() if pd.isna(t) else t


def fmt_date(x) -> str:
    if x is None:
        return "—"
    return x.strftime("%d %b %Y") if isinstance(x, pd.Timestamp) else str(x)


def prepare_moves(uploaded) -> dict | None:
    """BDM Transfer & Revoked workbook (sheets found by their columns, so names do not matter).
    Transferred : EMP CODE | EMP NAME | PROFILE FROM | PROFILE TO | LOCATION FROM | LOCATION TO | REPORTING DATE
    Revoked     : EMP CODE | NAME | DATE OF RESIGNATION | Retention Date"""
    files = as_list(uploaded)
    if not files:
        return None
    tr, rt = [], []
    for f in files:
        for df in _tables(f):
            ncols = {_norm(c) for c in df.columns}
            if "profilefrom" in ncols:
                c_id = _ncol(df, "emp code", "e code", "emp id")
                c_nm = _ncol(df, "emp name", "employee name", "name", required=False)
                c = {k: _ncol(df, k) for k in ("profile from", "profile to", "location from", "location to")}
                c_dt = _ncol(df, "reporting date", "date", required=False)
                for _, r in df.iterrows():
                    eid = _id(r[c_id]) if pd.notna(r[c_id]) else ""
                    if eid and eid.lower() != "nan":
                        tr.append({"id": eid, "name": _txt(pd.Series([r[c_nm]])).iloc[0] if c_nm else "",
                                   "profile_from": _txt(pd.Series([r[c["profile from"]]])).iloc[0],
                                   "profile_to": _txt(pd.Series([r[c["profile to"]]])).iloc[0],
                                   "loc_from": _txt(pd.Series([r[c["location from"]]])).iloc[0],
                                   "loc_to": _txt(pd.Series([r[c["location to"]]])).iloc[0],
                                   "date": _date(r[c_dt]) if c_dt else None})
            elif "retentiondate" in ncols or any(k.startswith("dateofresignation") for k in ncols):
                c_id = _ncol(df, "emp code", "e code", "emp id")
                c_nm = _ncol(df, "name", "emp name", "employee name", required=False)
                c_rs = _ncol(df, "date of resignation", "resignation")
                c_rt = _ncol(df, "retention date", "retention")
                for _, r in df.iterrows():
                    eid = _id(r[c_id]) if pd.notna(r[c_id]) else ""
                    if eid and eid.lower() != "nan":
                        rt.append({"id": eid, "name": _txt(pd.Series([r[c_nm]])).iloc[0] if c_nm else "",
                                   "resigned": _date(r[c_rs]), "retained": _date(r[c_rt])})
    if not tr and not rt:
        raise ValueError("no Transferred sheet (PROFILE FROM …) or Revoked sheet (DATE OF RESIGNATION, Retention Date) found")
    return {"transfers": pd.DataFrame(tr, columns=["id", "name", "profile_from", "profile_to", "loc_from", "loc_to", "date"]),
            "retentions": pd.DataFrame(rt, columns=["id", "name", "resigned", "retained"])}


def moves_for(moves: dict | None, emp_id) -> dict | None:
    """{'transfers': [...], 'retentions': [...]} for one BDM, oldest first. None = file not uploaded."""
    if moves is None:
        return None
    eid = _id(emp_id)

    def key(r, k):
        return (r[k] if isinstance(r[k], pd.Timestamp) else pd.Timestamp.max)

    t = [r for r in moves["transfers"].to_dict("records") if r["id"] == eid]
    q = [r for r in moves["retentions"].to_dict("records") if r["id"] == eid]
    return {"transfers": sorted(t, key=lambda r: key(r, "date")), "retentions": sorted(q, key=lambda r: key(r, "resigned"))}


def moves_sig(moves: dict | None) -> str:
    if moves is None:
        return "none"
    import hashlib
    return hashlib.md5((moves["transfers"].astype(str).to_csv(index=False)
                        + moves["retentions"].astype(str).to_csv(index=False)).encode()).hexdigest()


def moves_events(moves: dict | None, emp_id) -> dict | None:
    """All of one BDM's events in date order, as plain data used by both the tracker and the PDF.
    kind: 'resign' | 'retain' | 'transfer';  lines: short detail lines under the date."""
    d = moves_for(moves, emp_id)
    if d is None:
        return None
    ev = []
    for r in d["transfers"]:
        lines = []
        if r["profile_from"] or r["profile_to"]:
            lines.append(("Profile", r["profile_from"] or "—", r["profile_to"] or "—"))
        if r["loc_from"] or r["loc_to"]:
            lines.append(("Location", r["loc_from"] or "—", r["loc_to"] or "—"))
        ev.append({"kind": "transfer", "when": r["date"], "lines": lines, "note": ""})
    for r in d["retentions"]:
        days = retention_days(r)
        ev.append({"kind": "resign", "when": r["resigned"], "lines": [], "note": "Resignation given"})
        ev.append({"kind": "retain", "when": r["retained"], "lines": [],
                   "note": "Resignation revoked" if days is None else
                           f"{days} day{'s' if days != 1 else ''} after the resignation"})
    order = {"resign": 0, "retain": 1, "transfer": 2}
    ev.sort(key=lambda e: (e["when"] if isinstance(e["when"], pd.Timestamp) else pd.Timestamp.max, order[e["kind"]]))
    return {"events": ev, "transferred": bool(d["transfers"]), "resigned": bool(d["retentions"])}


def moves_display(moves: dict | None, emp_id) -> dict | None:
    """moves_events() with the dates turned into text, for the PDF (which does not import this module's UI code)."""
    d = moves_events(moves, emp_id)
    if d is None:
        return None
    return {"transferred": d["transferred"], "resigned": d["resigned"],
            "events": [{**e, "when": fmt_date(e["when"]) if e["when"] is not None else ""} for e in d["events"]]}


def retention_days(r):
    a, b = r.get("resigned"), r.get("retained")
    return (b - a).days if isinstance(a, pd.Timestamp) and isinstance(b, pd.Timestamp) else None


def render_moves(moves: dict | None, emp_id) -> None:
    """Transfer & retention as a timeline: every event in date order, resignation in red, retention in green."""
    data = moves_events(moves, emp_id)
    if data is None:
        return
    e = _html.escape
    col = {"resign": "#B3261E", "retain": GREEN, "transfer": DGREEN}
    name = {"resign": "RESIGNED", "retain": "RETAINED", "transfer": "TRANSFERRED"}

    def pill(text, cls=""):
        return f'<span class="mv-pill {cls}">{text}</span>'

    status = (pill("TRANSFERRED") if data["transferred"] else pill("NOT TRANSFERRED", "off")) + " "
    if data["resigned"]:
        status += pill("RESIGNED", "red") + " " + pill("RETAINED")
    else:
        status += pill("NOT RESIGNED", "off")

    ev = data["events"]
    if not ev:
        body = '<div class="tl-empty">No transfer or resignation on record for this BDM.</div>'
    else:
        nodes = ""
        for i, x in enumerate(ev):
            k = x["kind"]
            cls = "tl-n" + (" first" if i == 0 else "") + (" last" if i == len(ev) - 1 else "")
            lines = "".join(f'<div><b>{e(a)}</b> {e(f)} → {e(t)}</div>' for a, f, t in x["lines"])
            note = f'<div>{e(x["note"])}</div>' if x["note"] else ""
            nodes += (f'<div class="{cls}"><div class="tl-dot" style="background:{col[k]}"></div>'
                      f'<div class="tl-d{" red" if k == "resign" else ""}">{e(fmt_date(x["when"]) if x["when"] is not None else "Date not given")}</div>'
                      f'<div class="tl-p"><span class="mv-pill {"red" if k == "resign" else ("dg" if k == "transfer" else "")}">{name[k]}</span></div>'
                      f'<div class="tl-s">{note}{lines}</div></div>')
        body = (f'<div class="tl-wrap"><div class="tl" style="grid-template-columns:repeat({len(ev)},minmax(150px,1fr))">'
                f'{nodes}</div></div>')

    with st.container(border=True):
        hc1, hc2 = st.columns([1.2, 1])
        hc1.markdown('<div class="ct" style="font-size:22px">Transfer &amp; retention</div>', unsafe_allow_html=True)
        hc2.markdown(f'<div style="text-align:right;margin-top:6px">{status}</div>', unsafe_allow_html=True)
        st.markdown(body, unsafe_allow_html=True)
