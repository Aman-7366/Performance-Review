"""
Performance Review Tracker  (SafeXpress · New BDMs)
---------------------------------------------------
Run:    streamlit run app.py
Needs:  pip install "streamlit>=1.40" pandas plotly openpyxl

Upload the monthly Excel (one row per Emp ID per Data Month).
Filters (top black bar): Emp ID · Review month · Joining month · From → To month.
The file can hold a full year or only the months since each employee joined.

Optional columns (used automatically if present in the Excel):
  "Performance Score"  -> real score per month (otherwise an indicative score is computed)
  "Review Remarks"     -> shown in the Review Notes banner
  "Undelivered"        -> shown in the Undelivered card

Built for long histories (e.g. 24 months): Quick ranges, an automatic compact view above 9 months,
a heatmap, period comparison, peer benchmark, auto summary and an exportable report.
"""

import html as _html
import io
import math
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Performance Review Tracker",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --------------------------------------------------------------------------- #
# Design tokens (sampled from the reference PDF)
# --------------------------------------------------------------------------- #
HEADER = "#3c9a39"
PAGE_BG = "#e2f1e3"
GREEN = "#16a51e"
DKGREEN = "#0d7a14"
BANNER = "#128a19"
LTGREEN = "#9fd6a1"
AREA = "rgba(22,165,30,0.16)"
BLACK = "#111111"
RED = "#c0392b"
ORANGE = "#e8833a"
GREYDOT = "#c9cdc9"
TILE = "#ebeeeb"
FONT = "Plus Jakarta Sans, sans-serif"

STATUS_COLOR = {"ok": GREEN, "close": ORANGE, "bad": RED, "none": GREYDOT}
RANK = {"ok": 2, "close": 1, "bad": 0}


def _ver(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:2])


WIDE = {"width": "stretch"} if _ver(st.__version__) >= (1, 50) else {"use_container_width": True}
PCFG = {"displayModeBar": False}

# --------------------------------------------------------------------------- #
# Targets (from the reference dashboard) - editable in the sidebar
# --------------------------------------------------------------------------- #
DEFAULT_TARGETS = {
    "on_time": 22, "half_day": 2, "absent": 0, "journeys": 15, "log_call": 20,
    "quality": 4, "visit_pct": 80, "pending_tasks": 2, "escalations": 5, "branches": 7,
}
TARGET_LABELS = {
    "on_time": "On-time days (min)", "half_day": "Half days (max)", "absent": "Absent days (max)",
    "journeys": "Journeys (min)", "log_call": "Log a Call (min)", "quality": "Quality events (min)",
    "visit_pct": "Customer visit % (min)", "pending_tasks": "Pending general tasks (max)",
    "escalations": "Waybill escalations (max)", "branches": "Branches mapped / target visits",
}

# (group, label, column, direction, target key, number format)
SCORECARD = [
    ("Attendance", "On-time", "On Time Present (Days)", "higher", "on_time", "{:.0f}"),
    ("Attendance", "Half days", "Half Day", "lower", "half_day", "{:.0f}"),
    ("Attendance", "Absent", "Absent", "lower", "absent", "{:.0f}"),
    ("Field", "Journeys", "Journey Created", "higher", "journeys", "{:.0f}"),
    ("Field", "Log a Call", "Log a Call", "higher", "log_call", "{:.0f}"),
    ("Field", "Quality", "Quality Events", "higher", "quality", "{:.0f}"),
    ("Visits", "Visited share", "Visit %", "higher", "visit_pct", "{:.0f}%"),
    ("Tasks", "Pending general", "Pending General Task", "lower", "pending_tasks", "{:.0f}"),
    ("Escalations", "Escalations", "Waybill Esclations", "lower", "escalations", "{:.0f}"),
    ("Branches", "Branches visited", "Branch Visits", "higher", "branches", "{:.0f}"),
]
METRIC = {c: (dirn, tk) for _, _, c, dirn, tk, _ in SCORECARD}

NUM_COLS = [
    "Present", "Absent", "Half Day", "On Time Present (Days)", "Journey Created", "Log a Call",
    "Quality Events", "Branch Visits", "Pending General Task", "Unplanned Collection Tasks",
    "Leads Created", "Opportunity Created", "Closed Won Opportunity",
    "Leads Pending (more than 1 Months)", "No. of Customers Mapped",
    "No. of Customers (Meeting Done)", "Sales (in lacs) (Meeting Done)",
    "Sales (in lacs) (Meeting Not Done)", "Waybill Esclations", "Appointment Delivery Dashboard",
    "Waybill_Count", "Pickup Request", "Gross Sales",
]


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def _parse_month(x):
    if pd.isna(x):
        return pd.NaT
    if hasattr(x, "year"):
        return pd.Timestamp(x).to_period("M").to_timestamp()
    s = str(x).strip()
    for fmt in ("%b'%y", "%b-%y", "%b %Y", "%b'%Y", "%B %Y", "%Y-%m", "%b %y"):
        try:
            return pd.to_datetime(s, format=fmt).to_period("M").to_timestamp()
        except (ValueError, TypeError):
            continue
    out = pd.to_datetime(s, errors="coerce", dayfirst=True)
    return out.to_period("M").to_timestamp() if pd.notna(out) else pd.NaT


def _norm(c) -> str:
    return re.sub(r"\s+", " ", str(c)).strip()


def _frame_from_sheet(raw: pd.DataFrame):
    """Find the header row (the one containing 'Emp ID') in a headerless sheet dump."""
    for r in range(min(15, len(raw))):
        if "emp id" in [_norm(v).lower() for v in raw.iloc[r].tolist()]:
            df = raw.iloc[r + 1:].copy()
            df.columns = [_norm(v) for v in raw.iloc[r].tolist()]
            df = df.loc[:, [c for c in df.columns if c and c.lower() != "nan"]]
            return df.dropna(how="all").reset_index(drop=True)
    return None


@st.cache_data(show_spinner="Reading all worksheets…")
def load_data(file_bytes: bytes, filename: str):
    """Reads EVERY worksheet, stacks the ones that have an 'Emp ID' column.
    If a sheet has no 'Data Month' column the sheet name is used as the month (e.g. a sheet called Jun'26)."""
    if filename.lower().endswith(".csv"):
        sheets = {"CSV": pd.read_csv(io.BytesIO(file_bytes), header=None)}
    else:
        sheets = pd.read_excel(io.BytesIO(file_bytes), sheet_name=None, header=None)

    frames, info = [], []
    for name, raw in sheets.items():
        df = _frame_from_sheet(raw)
        if df is None or df.empty:
            info.append({"Sheet": name, "Rows": 0, "Status": "skipped (no 'Emp ID' header found)"})
            continue
        if "Data Month" not in df.columns:
            if pd.isna(_parse_month(name)):
                info.append({"Sheet": name, "Rows": len(df), "Status": "skipped (no 'Data Month' column and sheet name is not a month)"})
                continue
            df["Data Month"] = name
        df["Source Sheet"] = name
        frames.append(df)
        info.append({"Sheet": name, "Rows": len(df), "Status": "used"})

    if not frames:
        raise ValueError("No worksheet with an 'Emp ID' column was found.")

    # stack sheets (columns missing in some sheets become blank)
    df = pd.concat(frames, ignore_index=True, sort=False)

    df["Emp ID"] = pd.to_numeric(df["Emp ID"], errors="coerce")
    df = df.dropna(subset=["Emp ID"]).copy()
    df["Emp ID"] = df["Emp ID"].astype("int64")
    df["Month"] = df["Data Month"].apply(_parse_month)
    df = df.dropna(subset=["Month"]).copy()

    for c in NUM_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0) if c in df.columns else 0.0
    for c in ("Performance Score", "Undelivered"):
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df.columns else float("nan")
    for c in ("Full Name", "Manager", "Designation", "Region", "Area", "Territory Name", "Review Remarks"):
        df[c] = df[c].fillna("").astype(str) if c in df.columns else ""

    jd = pd.to_datetime(df["Created Date"], dayfirst=True, errors="coerce") if "Created Date" in df.columns else pd.NaT
    df["Joining Date"] = jd
    # if the same Emp ID + month appears on several sheets, keep the last one
    df = df.sort_values(["Emp ID", "Month"]).drop_duplicates(["Emp ID", "Month"], keep="last")
    first_month = df.groupby("Emp ID")["Month"].transform("min")
    df["Joining Month"] = pd.to_datetime(df["Joining Date"]).dt.to_period("M").dt.to_timestamp()
    df["Joining Month"] = df["Joining Month"].fillna(first_month)

    mapped = df["No. of Customers Mapped"].astype(float)
    done = df["No. of Customers (Meeting Done)"].astype(float)
    df["Visit %"] = (done / mapped.where(mapped > 0) * 100).fillna(0.0)
    df["Month Label"] = df["Month"].dt.strftime("%b %Y")
    return df.reset_index(drop=True), info


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def esc(x) -> str:
    return _html.escape(str(x))


def clean_name(s: str) -> str:
    return re.sub(r"-\s*\d+\s*$", "", str(s)).strip()


def status_of(val, target, direction):
    if target is None or direction is None or pd.isna(val):
        return "none"
    if direction == "higher":
        if val >= target:
            return "ok"
        return "close" if val >= 0.75 * target else "bad"
    if val <= target:
        return "ok"
    return "close" if val <= target * 1.25 else "bad"


def worst(statuses):
    real = [s for s in statuses if s in RANK]
    return min(real, key=lambda s: RANK[s]) if real else "none"


def group_trend(first, last, cols, T):
    """Status based trend over a set of metric columns. Returns ('better'|'worse'|'same', score)."""
    delta = 0
    for c in cols:
        dirn, tk = METRIC[c]
        a = status_of(first[c], T[tk], dirn)
        b = status_of(last[c], T[tk], dirn)
        if a in RANK and b in RANK:
            delta += RANK[b] - RANK[a]
    return ("better" if delta > 0 else "worse" if delta < 0 else "same"), delta


def trend_chip(kind, span, suffix=""):
    cls = {"better": "up", "worse": "down", "same": "same", "up": "same", "dn": "same"}[kind]
    sym = {"better": "▲ Better", "worse": "▼ Worse", "same": "▬ Same", "up": "▲ Up", "dn": "▼ Down"}[kind]
    return f'<span class="trend {cls}">{sym} {esc(span)}{esc(suffix)}</span>'


def value_trend(first, last):
    if last > first:
        return "up"
    if last < first:
        return "dn"
    return "same"


def fm(v, fmt="{:.0f}"):
    return "—" if pd.isna(v) else fmt.format(v)


# --------------------------------------------------------------------------- #
# CSS
# --------------------------------------------------------------------------- #
CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
html, body, .stApp, [class*="st-"], button, input {{ font-family:'Plus Jakarta Sans',sans-serif; }}
.stApp {{ background:{PAGE_BG}; }}
[data-testid="stHeader"] {{ background:transparent; }}
.block-container {{ padding:0 0 3rem 0 !important; max-width:100% !important; }}
[data-testid="stSidebar"] {{ background:#fff; }}

.topbar {{ background:{HEADER}; padding:22px 40px 16px; display:flex; align-items:center; justify-content:space-between; }}
.topbar .l {{ display:flex; gap:16px; align-items:center; }}
.topbar .ico {{ width:34px; height:34px; border-radius:9px; background:#111; color:#fff; display:flex; align-items:center; justify-content:center; font-size:18px; }}
.topbar h1 {{ margin:0; font-size:21px; font-weight:800; color:#fff; line-height:1.1; }}
.topbar .sub {{ color:#e5f5e5; font-size:11px; font-weight:700; letter-spacing:.04em; margin-top:3px; }}
.topbar .pill {{ background:#111; color:#fff; border-radius:999px; padding:6px 16px; font-size:11px; font-weight:800; letter-spacing:.06em; }}

.st-key-filterbar {{ background:#111; padding:14px 40px 12px; }}
.st-key-filterbar label p {{ color:#3fd04a !important; font-size:10px !important; font-weight:800 !important; letter-spacing:.06em; text-transform:uppercase; }}
.st-key-filterbar div[data-baseweb="select"] > div {{ background:#fff !important; border-radius:10px; border:0 !important; min-height:40px; }}
.st-key-filterbar div[data-baseweb="select"] * {{ color:#111 !important; font-weight:700; font-size:14px; }}
.st-key-rangebox {{ background:{GREEN}; border-radius:12px; padding:6px 10px 2px; }}
.st-key-rangebox label p {{ color:#fff !important; }}
.rng-arrow {{ color:#fff; font-weight:800; text-align:center; padding-top:34px; }}
.rng-count {{ color:#fff; text-align:center; padding-top:26px; line-height:1; font-weight:800; font-size:20px; }}
.rng-count small {{ display:block; font-size:10px; font-weight:700; }}

.st-key-body {{ padding:26px 40px 10px; max-width:1360px; margin:0 auto; }}
[class*="st-key-card_"] {{ background:#fff; border-radius:20px; padding:20px 22px 14px; box-shadow:0 1px 2px rgba(0,0,0,.04); }}
[class*="st-key-card_"] [data-testid="stVerticalBlock"] {{ gap:.5rem; }}

.hero {{ display:flex; background:#fff; border-radius:20px; overflow:hidden; box-shadow:0 1px 2px rgba(0,0,0,.04); min-height:250px; }}
.hero .hl {{ flex:1.5; padding:26px 30px; }}
.hero .hm {{ width:243px; background:{GREEN}; color:#fff; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:20px; text-align:center; }}
.hero .hr {{ flex:1.1; padding:26px 30px; }}
.chip {{ display:inline-block; background:#eef0ee; color:#444; font-size:11px; font-weight:800; letter-spacing:.03em; padding:5px 11px; border-radius:7px; margin-right:6px; }}
.chip.g {{ background:{PAGE_BG}; color:{DKGREEN}; }}
.hero .name {{ font-size:36px; font-weight:800; line-height:1.05; margin:16px 0 18px; color:#111; max-width:430px; }}
.meta {{ display:grid; grid-template-columns:repeat(3,auto); gap:12px 34px; justify-content:start; }}
.meta .k {{ font-size:10px; font-weight:800; letter-spacing:.05em; color:#666; text-transform:uppercase; }}
.meta .v {{ font-size:15px; font-weight:800; color:#111; }}
.ring {{ width:150px; height:150px; border-radius:50%; display:flex; align-items:center; justify-content:center; margin:10px 0; }}
.ring .in {{ width:118px; height:118px; border-radius:50%; background:{GREEN}; display:flex; flex-direction:column; align-items:center; justify-content:center; }}
.ring .in b {{ font-size:42px; font-weight:800; line-height:1; }}
.ring .in small {{ font-size:10px; font-weight:600; margin-top:4px; }}
.hm .lbl {{ font-size:11px; font-weight:800; letter-spacing:.08em; }}
.hm .foot {{ font-size:12px; font-weight:700; }}
.hr .k {{ font-size:11px; font-weight:800; letter-spacing:.06em; color:#666; }}
.prog {{ display:flex; align-items:center; gap:12px; margin:8px 0 6px; }}
.prog .bx {{ width:38px; height:38px; border-radius:10px; background:#eef0ee; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:20px; color:#444; }}
.prog .t {{ font-size:28px; font-weight:800; color:#111; }}
.hr .desc {{ font-size:12px; color:#777; line-height:1.4; padding-bottom:12px; border-bottom:1px solid #e6e8e6; }}
.cyc {{ display:flex; gap:14px; margin:12px 0; }}
.cyc div {{ text-align:center; font-size:10px; color:#666; font-weight:600; }}
.cyc span {{ display:flex; width:26px; height:26px; border-radius:50%; background:#eef0ee; color:#666; align-items:center; justify-content:center; font-weight:800; font-size:10px; margin:0 auto 3px; }}
.cyc .done span {{ background:{RED}; color:#fff; }}
.cyc .next span {{ background:#fff; border:2px solid #111; color:#111; }}

.secpill {{ display:inline-block; background:#111; color:#fff; border-radius:7px; padding:5px 12px; font-size:11px; font-weight:800; letter-spacing:.07em; margin-top:10px; }}
.sectitle {{ font-size:25px; font-weight:800; color:#111; margin:8px 0 4px; display:flex; justify-content:space-between; align-items:flex-end; }}
.sectitle .leg {{ font-size:12px; font-weight:600; color:#444; }}
.sectitle .leg i {{ display:inline-block; width:9px; height:9px; border-radius:50%; margin:0 4px 0 12px; }}
.flag {{ background:#111; color:#fff; font-size:9px; font-weight:800; padding:2px 7px; border-radius:4px; letter-spacing:.05em; margin-left:8px; vertical-align:middle; }}

.ch {{ display:flex; justify-content:space-between; align-items:center; gap:8px; }}
.ct {{ font-size:18px; font-weight:800; color:#111; }}
.ctag {{ font-size:10px; font-weight:700; color:#888; letter-spacing:.05em; margin-left:8px; }}
.trend {{ font-size:11px; font-weight:800; padding:5px 11px; border-radius:999px; white-space:nowrap; }}
.trend.up {{ background:#e1f4e2; color:{DKGREEN}; }}
.trend.down {{ background:#fbe3e0; color:{RED}; }}
.trend.same {{ background:#eef0ee; color:#444; }}
.leg2 {{ font-size:12px; color:#333; display:flex; gap:16px; flex-wrap:wrap; }}
.leg2 i {{ display:inline-block; width:12px; height:12px; border-radius:3px; margin-right:6px; vertical-align:-1px; }}
.strip {{ display:flex; padding-right:10px; align-items:flex-start; }}
.strip .ml {{ width:84px; font-size:10px; font-weight:800; letter-spacing:.06em; color:#666; padding-top:2px; }}
.strip .mc {{ flex:1; text-align:center; font-size:12px; font-weight:800; }}
.strip .mc span {{ display:block; font-size:10px; font-weight:500; color:#666; }}
.strip .mc i {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:4px; }}
.vr {{ display:flex; padding-right:10px; align-items:center; border-top:1px solid #eef0ee; padding-top:7px; padding-bottom:7px; }}
.vr .vl {{ width:84px; font-size:12px; font-weight:600; color:#222; }}
.vr .vl i {{ display:inline-block; width:9px; height:9px; border-radius:2px; margin-right:6px; }}
.vr .vc {{ flex:1; text-align:center; font-size:17px; font-weight:800; }}
.note {{ font-size:12px; color:#666; border-top:1px solid #e6e8e6; padding-top:10px; margin-top:4px; }}

.rings {{ display:flex; padding:14px 10px 6px 0; align-items:flex-start; }}
.rings .rl {{ width:84px; font-size:11px; font-weight:700; color:#222; padding-top:28px; }}
.rings .rl small {{ display:block; font-weight:500; color:#666; margin-top:2px; }}
.rings .rc {{ flex:1; text-align:center; }}
.vring {{ width:84px; height:84px; border-radius:50%; margin:0 auto; display:flex; align-items:center; justify-content:center; }}
.vring div {{ width:62px; height:62px; border-radius:50%; background:#fff; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:18px; }}
.rc .sub {{ font-size:11px; font-weight:700; color:#444; margin-top:6px; }}
.dots {{ display:flex; padding:20px 10px 8px 0; }}
.dots .dl {{ width:84px; font-size:11px; font-weight:700; color:#222; }}
.dots .dc {{ flex:1; text-align:center; }}
.dgrid {{ display:grid; grid-template-columns:repeat(4,16px); gap:6px; justify-content:center; }}
.dgrid i {{ width:16px; height:16px; border-radius:50%; border:2px solid #b9c0b9; background:#fff; }}
.dgrid i.on {{ background:{GREEN}; border-color:{GREEN}; }}
.dc .of {{ font-size:13px; font-weight:800; margin-top:10px; }}

.funnel div {{ border-radius:10px; padding:9px 14px; margin:0 auto 7px; display:flex; justify-content:space-between; align-items:center; font-weight:700; font-size:13px; }}
.funnel b {{ font-size:20px; }}
.tbl {{ width:100%; border-collapse:collapse; font-size:13px; margin-top:6px; }}
.tbl th {{ font-size:10px; letter-spacing:.07em; color:#666; font-weight:800; text-align:center; padding:6px 0; }}
.tbl td {{ text-align:center; font-weight:800; padding:7px 0; border-top:1px solid #eef0ee; }}
.tbl td:first-child, .tbl th:first-child {{ text-align:left; font-weight:600; }}
.tiles {{ display:flex; gap:10px; }}
.tile {{ flex:1; background:{TILE}; border-radius:12px; padding:11px 14px; }}
.tile .k {{ font-size:10px; font-weight:800; letter-spacing:.06em; color:#666; text-transform:uppercase; }}
.tile .v {{ font-size:24px; font-weight:800; color:#111; line-height:1.15; }}
.tile .s {{ font-size:11px; color:#666; }}
.tile.g {{ background:{GREEN}; }}
.tile.g .k, .tile.g .v, .tile.g .s {{ color:#fff; }}
.bigtile {{ background:{GREEN}; color:#fff; border-radius:16px; padding:16px 18px; margin-bottom:10px; }}
.bigtile .k {{ font-size:11px; font-weight:800; letter-spacing:.07em; }}
.bigtile .v {{ font-size:46px; font-weight:800; line-height:1.05; }}
.bigtile .s {{ font-size:11px; font-weight:600; }}
.ctitle {{ font-size:18px; font-weight:800; color:#111; }}
.csub {{ font-size:12px; color:#666; text-align:right; }}
.ctl {{ font-size:15px; font-weight:800; color:#111; margin-bottom:4px; }}
.mini {{ display:flex; gap:8px; flex-wrap:wrap; }}
.mini div {{ flex:1; min-width:64px; background:{TILE}; border-radius:10px; text-align:center; padding:10px 4px; font-size:11px; font-weight:800; }}
.mini div b {{ display:block; font-size:16px; color:#555; margin:3px 0; }}
.mini div span {{ font-weight:500; color:#666; font-size:10px; }}
.dash {{ width:62px; height:62px; border-radius:50%; border:2px dashed #c4c9c4; margin:4px auto; display:flex; align-items:center; justify-content:center; color:#888; font-weight:800; }}

.banner {{ background:{BANNER}; color:#fff; border-radius:16px; padding:22px 28px; display:flex; gap:26px; }}
.banner .p {{ flex:1; }}
.banner .p + .p {{ border-left:1px solid rgba(255,255,255,.3); padding-left:26px; }}
.banner .k {{ font-size:11px; font-weight:800; letter-spacing:.07em; margin-bottom:10px; }}
.banner .q {{ font-size:15px; line-height:1.55; font-weight:500; }}
.banner .q.dim {{ font-size:13px; }}
.badge {{ background:#fff; color:{DKGREEN}; font-size:9px; font-weight:800; padding:2px 8px; border-radius:999px; margin-left:6px; }}
.heatwrap {{ overflow-x:auto; }}
.heat {{ border-collapse:separate; border-spacing:3px; font-size:12px; width:100%; }}
.heat th {{ font-size:10px; font-weight:800; color:#555; padding:4px 6px; white-space:nowrap; }}
.heat td {{ text-align:center; font-weight:700; padding:7px 6px; border-radius:6px; min-width:38px; }}
.heat td.rl, .heat th.rl {{ text-align:left; background:#fff; position:sticky; left:0; z-index:1; white-space:nowrap; font-weight:600; color:#222; border-radius:0; }}
.strip.dense .mc {{ font-size:9px; font-weight:700; }}
.infobar {{ background:#fff8e6; border:1px solid #f0dca8; color:#7a5b00; border-radius:12px; padding:9px 14px; font-size:12px; font-weight:600; }}
@media print {{
  [data-testid="stSidebar"], [data-testid="stHeader"], [data-testid="stSidebarCollapsedControl"] {{ display:none !important; }}
  .stApp {{ background:#fff !important; }}
  * {{ -webkit-print-color-adjust:exact; print-color-adjust:exact; }}
  [class*="st-key-card_"], .hero, .banner {{ break-inside:avoid; }}
}}
.empty {{ background:#fff; border-radius:20px; padding:40px; text-align:center; font-size:15px; color:#333; }}
</style>
"""

st.html(CSS)

# --------------------------------------------------------------------------- #
# Upload (sidebar) + targets
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.markdown("### 📁 Data file")
    up = st.file_uploader("Upload performance Excel / CSV", type=["xlsx", "xls", "csv"])
    with st.expander("🎯 Targets (editable)"):
        T = {k: st.number_input(TARGET_LABELS[k], value=float(v), step=1.0) for k, v in DEFAULT_TARGETS.items()}
        st.caption("🟢 meets target · 🟠 within 25% · 🔴 below · ⚪ no target")


def top_bar(data_upto: str):
    st.html(
        f'<div class="topbar"><div class="l"><div class="ico">📈</div><div>'
        f'<h1>Performance Review Tracker</h1>'
        f'<div class="sub">SAFEXPRESS · NEW BDMS · {esc(data_upto)}</div></div></div>'
        f'<div class="pill">OPTION 1 · CHARTS</div></div>'
    )


if up is None:
    top_bar("UPLOAD A FILE TO BEGIN")
    with st.container(key="body"):
        st.html('<div class="empty">⬅️ Upload the performance Excel file in the sidebar to see the dashboard.</div>')
    st.stop()

try:
    data, sheet_info = load_data(up.getvalue(), up.name)
except Exception as e:  # noqa: BLE001
    top_bar("ERROR")
    st.error(f"Could not read the file: {e}")
    st.stop()
if data.empty:
    st.warning("No usable rows found (check Emp ID and Data Month columns).")
    st.stop()

top_bar("DATA UP TO " + data["Month"].max().strftime("%b %Y").upper())
with st.sidebar:
    with st.expander(f"📑 Worksheets read ({sum(i['Status'] == 'used' for i in sheet_info)}/{len(sheet_info)})"):
        st.dataframe(pd.DataFrame(sheet_info), hide_index=True, **WIDE)
        st.caption(f"{data['Emp ID'].nunique()} employees · {len(data)} employee-months")
    SECT = st.multiselect("Extra sections to show",
                          ["Heatmap", "Compare periods", "Peer benchmark", "Review summary"],
                          default=["Heatmap", "Compare periods", "Peer benchmark", "Review summary"])


def est_score_series(df_):
    """Indicative score = % of the targeted metrics that are on target (vectorised)."""
    n = 0
    for _, _, c, dirn, tk, _ in SCORECARD:
        n = n + ((df_[c] >= T[tk]) if dirn == "higher" else (df_[c] <= T[tk])).astype(int)
    return (100 * n / len(SCORECARD)).round()


data["Score"] = data["Performance Score"].where(data["Performance Score"].notna(), est_score_series(data))


def preset_idx(p, months, hy_map=None):
    n = len(months)
    idx = []
    if hy_map and p in hy_map:
        s0, e0 = hy_map[p]
        idx = [i for i, m in enumerate(months) if s0 <= m <= e0]
        return (idx[0], idx[-1]) if idx else (0, n - 1)
    if p.startswith("Last "):
        return max(0, n - int(p.split()[1])), n - 1
    if p.startswith("CY "):
        y = int(p[3:])
        idx = [i for i, m in enumerate(months) if m.year == y]
    elif p.startswith("FY "):
        y = int(p[3:7])
        idx = [i for i, m in enumerate(months) if (m.year == y and m.month >= 4) or (m.year == y + 1 and m.month <= 3)]
    return (idx[0], idx[-1]) if idx else (0, n - 1)

# --------------------------------------------------------------------------- #
# Filter bar
# --------------------------------------------------------------------------- #
join_opts = sorted(data["Joining Month"].dropna().unique())
join_lbl = {pd.Timestamp(m).strftime("%b %Y"): pd.Timestamp(m) for m in join_opts}

with st.container(key="filterbar"):
    c_emp, c_rev, c_join, c_quick, c_rng = st.columns([1, 1, 1, 1.35, 2.4])

    with c_join:
        join_sel = st.selectbox("Joining month", ["All"] + list(join_lbl.keys()), key="join")
    pool = data if join_sel == "All" else data[data["Joining Month"] == join_lbl[join_sel]]
    emp_ids = sorted(pool["Emp ID"].unique())
    if not emp_ids:
        st.warning("No employees for this joining month.")
        st.stop()

    with c_emp:
        emp = st.selectbox("Emp ID", emp_ids, key="emp")

    emp_all = data[data["Emp ID"] == emp].sort_values("Month").reset_index(drop=True)
    labels = emp_all["Month Label"].tolist()

    with c_rev:
        rev_lbl = st.selectbox("Review month", labels, index=len(labels) - 1, key=f"rev_{emp}")
    months_list = emp_all["Month"].tolist()
    yrs = sorted({m.year for m in months_list})
    fy_starts = sorted({m.year if m.month >= 4 else m.year - 1 for m in months_list})
    # half-yearly review windows: Mar–Aug and Sep–Feb (the last one is shown as "… – Current")
    def _hy_start(m):
        if 3 <= m.month <= 8:
            return pd.Timestamp(m.year, 3, 1)
        return pd.Timestamp(m.year if m.month >= 9 else m.year - 1, 9, 1)

    hy_map = {}
    for st0 in sorted({_hy_start(m) for m in months_list}):
        en0 = st0 + pd.DateOffset(months=5)
        end_txt = "Current" if en0 > months_list[-1] else f"{en0:%b %Y}"
        hy_map[f"{st0:%b %Y} – {end_txt}"] = (st0, en0)
    hy_labels = list(hy_map.keys())
    presets = (["All months"] + hy_labels + ["Last 3 months", "Last 6 months", "Last 12 months"]
               + [f"CY {y}" for y in yrs] + [f"FY {y}-{str(y + 1)[2:]}" for y in fy_starts])
    # default: everything for short histories, otherwise the current half-year review window
    default_p = presets.index("All months") if len(labels) <= 9 else presets.index(hy_labels[-1])
    with c_quick:
        quick = st.selectbox("Quick range · half-yearly", presets, index=default_p, key=f"quick_{emp}")
    q0, q1 = preset_idx(quick, months_list, hy_map)

    with c_rng:
        with st.container(key="rangebox"):
            r1, r2, r3, r4 = st.columns([1, 0.12, 1, 0.45])
            with r1:
                f_lbl = st.selectbox("From month", labels, index=q0, key=f"from_{emp}_{quick}")
            with r2:
                st.html('<div class="rng-arrow">→</div>')
            with r3:
                t_lbl = st.selectbox("To month", labels, index=q1, key=f"to_{emp}_{quick}")

i0, i1 = sorted([labels.index(f_lbl), labels.index(t_lbl)])
with c_rng:
    with r4:
        st.html(f'<div class="rng-count">{i1 - i0 + 1}<small>months</small></div>')

d = emp_all.iloc[i0: i1 + 1].copy().reset_index(drop=True)
rev_ts = emp_all.loc[labels.index(rev_lbl), "Month"]
multi_year = d["Month"].dt.year.nunique() > 1
d["Short"] = d["Month"].dt.strftime("%b '%y" if multi_year else "%b")
d["Idx"] = (d["Month"].dt.year - rev_ts.year) * 12 + d["Month"].dt.month - rev_ts.month + 1
d["Tag"] = d["Idx"].apply(lambda k: "Review" if k < 1 else f"M{k}")
xs = d["Month Label"].tolist()
DENSE = len(d) > 9          # compact view for long periods (e.g. 12-24 months)
if DENSE:
    first_m = d["Month"].iloc[0]
    d["Short"] = d["Month"].apply(lambda m: m.strftime("%b '%y") if (m.month == 1 or m == first_m) else m.strftime("%b"))
LM_T = "lines+markers" if DENSE else "lines+markers+text"
TT = None if DENSE else "<b>%{y}</b>"


# --------------------------------------------------------------------------- #
# Scores
# --------------------------------------------------------------------------- #
def month_targets_met(row):
    return sum(status_of(row[c], T[tk], dirn) == "ok" for _, _, c, dirn, tk, _ in SCORECARD)


d["Cust Sales"] = d["Sales (in lacs) (Meeting Done)"] + d["Sales (in lacs) (Meeting Not Done)"]
n_targets = len(SCORECARD)
d["Est Score"] = d.apply(lambda r: round(100 * month_targets_met(r) / n_targets), axis=1)
d["Score"] = d["Performance Score"].where(d["Performance Score"].notna(), d["Est Score"])
score_estimated = d["Performance Score"].isna().any()

rev_df = d[d["Month"] < rev_ts]
review_avg = rev_df["Score"].mean() if len(rev_df) else None
first, last = d.iloc[0], d.iloc[-1]
latest_score = float(d["Score"].iloc[-1])
delta = None if review_avg is None else latest_score - review_avg

# parameters better / worse (first -> last in range)
better = worse = 0
for _, _, c, dirn, tk, _ in SCORECARD:
    a, b = status_of(first[c], T[tk], dirn), status_of(last[c], T[tk], dirn)
    if a in RANK and b in RANK:
        better += RANK[b] > RANK[a]
        worse += RANK[b] < RANK[a]

# --------------------------------------------------------------------------- #
# Small renderers
# --------------------------------------------------------------------------- #
def new_fig(h=290, l=84, r=10, t=14, b=6):
    fig = go.Figure()
    fig.update_layout(
        height=h, margin=dict(l=l, r=r, t=t, b=b), showlegend=False, dragmode=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", bargap=0.55,
        font=dict(family=FONT, size=12, color=BLACK), hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False, showticklabels=False, linecolor=BLACK, linewidth=2, zeroline=False,
                     categoryorder="array", categoryarray=xs)
    fig.update_yaxes(gridcolor="#e6ebe6", zeroline=False, rangemode="tozero",
                     tickfont=dict(size=11, color="#777"))
    return fig


def show(fig, key):
    st.plotly_chart(fig, key=key, config=PCFG, **WIDE)


def legend(items):
    return '<div class="leg2">' + "".join(
        f'<span><i style="background:{c}"></i>{esc(n)}</span>' for c, n in items) + "</div>"


def strip(dot_statuses, left=84, dots=True):
    cells = ""
    for r, stt in zip(d.itertuples(), dot_statuses):
        dot = f'<i style="background:{STATUS_COLOR[stt]}"></i>' if dots else ""
        tag = "" if DENSE else esc(r.Tag)
        cells += f'<div class="mc">{esc(r.Short)}<span>{dot}{tag}</span></div>'
    lab = "MONTH" if dots else ""
    cls = "strip dense" if DENSE else "strip"
    return (f'<div class="{cls}"><div class="ml" style="width:{left}px">{lab}</div>{cells}</div>')


def vrows(rows):
    """rows: (swatch colour, label, column, fmt)"""
    if DENSE:
        return ""
    out = ""
    for sw, lab, col, fmt in rows:
        cells = ""
        for _, r in d.iterrows():
            dirn, tk = METRIC.get(col, (None, None))
            s = status_of(r[col], T[tk] if tk else None, dirn)
            colr = {"ok": GREEN, "close": ORANGE, "bad": RED, "none": BLACK}[s]
            cells += f'<div class="vc" style="color:{colr}">{fm(r[col], fmt)}</div>'
        out += f'<div class="vr"><div class="vl"><i style="background:{sw}"></i>{esc(lab)}</div>{cells}</div>'
    return out


def card_head(title, tag, flagged, chip):
    fl = '<span class="flag">FLAGGED</span>' if flagged else ""
    return (f'<div class="ch"><div><span class="ct">{esc(title)}</span>{fl}'
            f'<span class="ctag">{esc(tag)}</span></div>{chip}</div>')


def month_dots(cols):
    out = []
    for _, r in d.iterrows():
        out.append(worst([status_of(r[c], T[METRIC[c][1]], METRIC[c][0]) for c in cols]))
    return out


def is_flagged(cols):
    ref = rev_df.iloc[-1] if len(rev_df) else d[d["Month"] == rev_ts].iloc[0] if (d["Month"] == rev_ts).any() else d.iloc[-1]
    return worst([status_of(ref[c], T[METRIC[c][1]], METRIC[c][0]) for c in cols]) == "bad"


span = f"{first['Short']} → {last['Short']}"
fmt_inr = lambda v: f"₹{v:,.1f} L"

# =========================================================================== #
# BODY
# =========================================================================== #
with st.container(key="body"):
    if DENSE:
        st.html(f'<div class="infobar">Compact view · {len(d)} months selected. Charts drop their value labels and '
                'month dots are shown without numbers — the Heatmap below has every value. '
                'Pick a Quick range of 9 months or less for the detailed view.</div>')

    # ----------------------------- HERO ------------------------------------- #
    join_dt = emp_all["Joining Date"].dropna()
    join_txt = join_dt.iloc[0].strftime("%d %b %Y") if len(join_dt) else "—"
    if len(rev_df):
        a, b = rev_df["Month"].iloc[0], rev_df["Month"].iloc[-1]
        rp_txt = (f"{a:%b} – {b:%b %Y}" if a.year == b.year else f"{a:%b %Y} – {b:%b %Y}") if a != b else f"{a:%b %Y}"
    else:
        rp_txt = "—"
    cohort = emp_all["Month"].iloc[0].strftime("%B").upper()

    if delta is None:
        prog_sym, prog_txt, prog_desc = "−", "Baseline", "No months before the review month in this range."
    elif delta >= 5:
        prog_sym, prog_txt = "▲", "Improving"
        prog_desc = f"Score up {delta:.0f} points. {better} parameters better, {worse} worse."
    elif delta <= -5:
        prog_sym, prog_txt = "▼", "Declining"
        prog_desc = f"Score down {abs(delta):.0f} points. {better} parameters better, {worse} worse."
    else:
        prog_sym, prog_txt = "−", "No progress"
        prog_desc = f"Score moved less than 5 points. {better} parameters better, {worse} worse."

    pct = max(0, min(100, latest_score))
    rp_line = (f"Review period {review_avg:.0f} → {latest_score:.0f} {delta:+.0f}"
               if delta is not None else f"Latest score {latest_score:.0f}")

    cyc_html = ""
    cycle_n = max(0, (last["Month"].year - rev_ts.year) * 12 + last["Month"].month - rev_ts.month + 1)
    for k in range(1, 7):
        m = rev_ts + pd.DateOffset(months=k - 1)
        cls = "done" if k <= cycle_n else "next" if k == cycle_n + 1 else ""
        cyc_html += f'<div class="{cls}"><span>M{k}</span>{m:%b}</div>'

    est_note = '<div style="font-size:10px;margin-top:6px;opacity:.85">Indicative: % of targets met</div>' if score_estimated else ""

    st.html(f"""
    <div class="hero">
      <div class="hl">
        <span class="chip g">{esc(cohort)} JOINEES</span><span class="chip">{esc(last['Designation'].upper() or '—')}</span>
        <div class="name">{esc(clean_name(last['Full Name']) or f'Emp {emp}')}</div>
        <div class="meta">
          <div><div class="k">Emp ID</div><div class="v">{emp}</div></div>
          <div><div class="k">Manager</div><div class="v">{esc(clean_name(last['Manager']) or '—')}</div></div>
          <div><div class="k">Joining date</div><div class="v">{join_txt}</div></div>
          <div><div class="k">Review month</div><div class="v">{rev_ts:%b %Y}</div></div>
          <div><div class="k">Review period</div><div class="v">{rp_txt}</div></div>
          <div><div class="k">Region · Area</div><div class="v">{esc(last['Region'] or '—')} · {esc(last['Area'] or '—')}</div></div>
        </div>
      </div>
      <div class="hm">
        <div class="lbl">PERFORMANCE SCORE</div>
        <div class="ring" style="background:conic-gradient(#fff {pct}%, {DKGREEN} 0)">
          <div class="in"><b>{latest_score:.0f}</b><small>of 100 · {last['Month']:%b %Y}</small></div></div>
        <div class="foot">{rp_line}</div>{est_note}
      </div>
      <div class="hr">
        <div class="k">SINCE FIRST REVIEW</div>
        <div class="prog"><div class="bx">{prog_sym}</div><div class="t">{prog_txt}</div></div>
        <div class="desc">{esc(prog_desc)}</div>
        <div style="display:flex;justify-content:space-between;margin-top:12px"><span class="k">MONTHLY REVIEW CYCLE</span>
          <b style="font-size:13px">Month {min(max(cycle_n,1),6)} of 6</b></div>
        <div class="cyc">{cyc_html}</div>
        <div style="font-size:12px;font-weight:600">Latest data: {last['Month']:%b %Y}</div>
      </div>
    </div>""")

    # ------------------------- SECTION 01 ----------------------------------- #
    st.html(f'<span class="secpill">01 · SELECTED PERIOD AT A GLANCE</span>'
            f'<div class="sectitle">{esc(first["Short"])} → {esc(last["Short"])} {last["Month"]:%Y}: '
            f'overall score, sales and customer portfolio</div>')

    col_a, col_b = st.columns([1.9, 1])

    # --- score by month
    with col_a:
        with st.container(key="card_score"):
            st.html('<div class="ch"><span class="ct">Performance score by month</span>'
                    f'<span style="font-size:12px;color:#666">dashed = review-period score'
                    f'{f" ({review_avg:.0f})" if review_avg is not None else ""}</span></div>')
            fig = new_fig(h=300, l=40, r=40, t=24, b=6)
            ymax = max(50, math.ceil(d["Score"].max() / 25) * 25 + 10)
            fig.update_yaxes(range=[0, ymax], dtick=25)
            n_rev = len(rev_df)
            if n_rev:
                fig.add_vrect(x0=-0.5, x1=n_rev - 0.5, fillcolor="rgba(22,165,30,0.07)", line_width=0,
                              annotation_text="REVIEW PERIOD", annotation_position="top left",
                              annotation_font=dict(size=10, color=DKGREEN))
            if n_rev < len(d):
                fig.add_annotation(x=n_rev - 0.5 + 0.05, xref="x", y=1.0, yref="paper", text="AFTER REVIEW",
                                   showarrow=False, xanchor="left", font=dict(size=10, color=DKGREEN))
            if review_avg is not None:
                fig.add_hline(y=review_avg, line_dash="dash", line_color="#666", line_width=1)
            fig.add_scatter(x=xs, y=d["Score"], mode=LM_T, text=d["Score"].round(0).astype(int),
                            textposition="top center", textfont=dict(size=13, color=BLACK, family=FONT),
                            line=dict(color=GREEN, width=3), fill="tozeroy", fillcolor=AREA,
                            marker=dict(size=11, color=["#fff"] * (len(d) - 1) + [BLACK],
                                        line=dict(color=GREEN, width=3)))
            show(fig, "score")
            st.html(strip(["none"] * len(d), left=40, dots=False).replace("padding-right:10px", "padding-right:40px"))
            best, low = d.loc[d["Score"].idxmax()], d.loc[d["Score"].idxmin()]
            st.html(f"""<div class="tiles">
              <div class="tile"><div class="k">Review period</div><div class="v">{'—' if review_avg is None else f'{review_avg:.0f}'}</div>
                <div class="s">{esc(rp_txt)} average</div></div>
              <div class="tile g"><div class="k">Latest · {last['Month']:%b}</div><div class="v">{latest_score:.0f}</div>
                <div class="s">{'—' if delta is None else f'{delta:+.0f} vs review'}</div></div>
              <div class="tile"><div class="k">Best month</div><div class="v">{best['Score']:.0f}</div><div class="s">{best['Month Label']}</div></div>
              <div class="tile"><div class="k">Lowest month</div><div class="v">{low['Score']:.0f}</div><div class="s">{low['Month Label']}</div></div>
            </div>""")

    # --- sales performance
    with col_b:
        with st.container(key="card_sales"):
            L, O, W = (int(d["Leads Created"].sum()), int(d["Opportunity Created"].sum()),
                       int(d["Closed Won Opportunity"].sum()))
            dd = d.tail(6) if DENSE else d
            head = "".join(f"<th>{esc(s.upper())}</th>" for s in dd["Short"])

            def trow(label, col, mode):
                tds = ""
                for v in dd[col]:
                    c = (GREEN if v > 0 else RED) if mode == "gr" else RED if mode == "red" else BLACK
                    tds += f'<td style="color:{c}">{v:,.0f}</td>' if mode != "blk" else f'<td style="color:{c}">{v:.1f}</td>'
                return f"<tr><td>{label}</td>{tds}</tr>"

            nmon = len(d)
            lp_last = int(last["Leads Pending (more than 1 Months)"])
            st.html(f"""
            <div class="ch"><span class="ct">Sales performance</span>
              <span class="ctag">LEADS → OPPORTUNITIES → WON</span></div>
            <div class="funnel" style="margin-top:10px">
              <div style="width:100%;background:{DKGREEN};color:#fff">Leads created<b>{L}</b></div>
              <div style="width:84%;background:{GREEN};color:#fff">Opportunities created<b>{O}</b></div>
              <div style="width:66%;background:{LTGREEN};color:#111">Closed won<b>{W}</b></div>
            </div>
            <div style="text-align:center;font-size:10px;color:#777">Total for {esc(first['Short'])} – {esc(last['Short'])}</div>
            <table class="tbl"><tr><th></th>{head}</tr>
              {trow('Leads created','Leads Created','gr')}
              {trow('Opportunities','Opportunity Created','gr')}
              {trow('Closed won','Closed Won Opportunity','gr')}
              {trow('Leads pending &gt; 1 mo','Leads Pending (more than 1 Months)','red')}
              {trow('Gross sales (₹ L)','Gross Sales','blk')}
            </table>
            <div class="note" style="border:0">{L} leads and {O} opportunities created in {nmon} month(s); {W} won.
              Leads pending over a month: {lp_last} in {esc(last['Month Label'])}.</div>
            """)

    # --- customer portfolio
    with st.container(key="card_portfolio"):
        others = " · ".join(f"{sh} {int(v)}" for sh, v in zip(d["Short"][-4:-1], d["No. of Customers Mapped"][-4:-1]))
        st.html('<div class="ch"><span class="ct">Customer portfolio</span>'
                '<span class="csub">Customers mapped to this BDM, their sales and waybills</span></div>')
        p1, p2, p3 = st.columns([1, 1.7, 1.7])
        with p1:
            st.html(f"""
            <div class="bigtile"><div class="k">CUSTOMERS MAPPED · {last['Short'].upper()}</div>
              <div class="v">{int(last['No. of Customers Mapped'])}</div><div class="s">{esc(others) or '&nbsp;'}</div></div>
            <div class="tiles">
              <div class="tile"><div class="k">Sales · {esc(last['Short'])}</div><div class="v" style="font-size:20px">{fmt_inr(last['Cust Sales'])}</div>
                <div class="s">{esc(first['Short'])} {fmt_inr(first['Cust Sales'])}</div></div>
              <div class="tile"><div class="k">Waybills · {esc(last['Short'])}</div><div class="v" style="font-size:20px">{last['Waybill_Count']:,.0f}</div>
                <div class="s">{esc(first['Short'])} {first['Waybill_Count']:,.0f}</div></div>
            </div>""")
        with p2:
            st.html('<div class="ctl">Sales from mapped customers (₹ lacs)</div>' +
                    legend([(GREEN, "Visited customers"), (BLACK, "Not visited")]))
            fig = new_fig(h=250, l=40, r=10, t=24, b=6)
            fig.update_xaxes(showticklabels=True, tickvals=xs, ticktext=list(d["Short"]),
                             tickfont=dict(size=12, color=BLACK, family=FONT))
            fig.add_bar(x=xs, y=d["Sales (in lacs) (Meeting Done)"], marker_color=GREEN,
                        texttemplate=None if DENSE else "%{y:.1f}", textfont=dict(color="#fff", size=11), textposition="inside")
            fig.add_bar(x=xs, y=d["Sales (in lacs) (Meeting Not Done)"], marker_color=BLACK)
            fig.add_scatter(x=xs, y=d["Cust Sales"], mode="text", text=None if DENSE else d["Cust Sales"].round(1),
                            textposition="top center", textfont=dict(size=12, color=BLACK, family=FONT))
            fig.update_layout(barmode="stack")
            show(fig, "cust_sales")
        with p3:
            st.html('<div class="ctl">Waybills from mapped customers</div>' + legend([(GREEN, "Total waybills")]))
            fig = new_fig(h=250, l=50, r=10, t=24, b=6)
            fig.update_xaxes(showticklabels=True, tickvals=xs, ticktext=list(d["Short"]),
                             tickfont=dict(size=12, color=BLACK, family=FONT))
            fig.add_scatter(x=xs, y=d["Waybill_Count"], mode=LM_T, text=d["Waybill_Count"].map("{:,.0f}".format),
                            textposition="top center", textfont=dict(size=12, color=BLACK, family=FONT),
                            line=dict(color=GREEN, width=3), fill="tozeroy", fillcolor=AREA,
                            marker=dict(size=9, color=GREEN, line=dict(color="#fff", width=2)))
            show(fig, "waybills")

    # ------------------------- SECTION 02 ----------------------------------- #
    st.html(f"""<span class="secpill">02 · THE 11 REVIEW PARAMETERS, MONTH BY MONTH</span>
      <div class="sectitle"><span>Every number for each selected month</span>
      <span class="leg">Status dots:<i style="background:{GREEN}"></i>On target<i style="background:{ORANGE}"></i>Close
      <i style="background:{RED}"></i>Below <span class="flag" style="margin-left:12px">FLAGGED</span> Below target in last review-period month</span></div>""")

    # --- Row 1: Attendance | Field activity
    g1, g2 = st.columns(2)
    att_cols = ["On Time Present (Days)", "Half Day", "Absent"]
    with g1:
        with st.container(key="card_att"):
            kind, _ = group_trend(first, last, att_cols, T)
            st.html(card_head("Attendance", "STACKED DAYS", is_flagged(att_cols), trend_chip(kind, span)) +
                    legend([(GREEN, "On-time days"), (LTGREEN, "Half days"), (BLACK, "Absent days")]))
            fig = new_fig()
            for col, c in (("On Time Present (Days)", GREEN), ("Half Day", LTGREEN), ("Absent", BLACK)):
                fig.add_bar(x=xs, y=d[col], marker_color=c)
            fig.update_layout(barmode="stack")
            show(fig, "att")
            st.html(strip(month_dots(att_cols)) + vrows([
                (GREEN, "On-time", "On Time Present (Days)", "{:.0f}"), (LTGREEN, "Half days", "Half Day", "{:.0f}"),
                (BLACK, "Absent", "Absent", "{:.0f}")]) +
                f'<div class="note">Targets: on-time ≥ {T["on_time"]:.0f} · half days ≤ {T["half_day"]:.0f} · absent ≤ {T["absent"]:.0f}. '
                f'Absences {"fell" if last["Absent"] < first["Absent"] else "rose" if last["Absent"] > first["Absent"] else "stayed"} '
                f'from {first["Absent"]:.0f} to {last["Absent"]:.0f}; half days {first["Half Day"]:.0f} → {last["Half Day"]:.0f}.</div>')
    fld_cols = ["Journey Created", "Log a Call", "Quality Events"]
    with g2:
        with st.container(key="card_field"):
            kind, _ = group_trend(first, last, fld_cols, T)
            st.html(card_head("Field Activity", "COLUMNS + LINES", is_flagged(fld_cols), trend_chip(kind, span)) +
                    legend([(LTGREEN, "Journeys"), (GREEN, "Log a Call"), (BLACK, "Quality events")]))
            fig = new_fig()
            fig.add_bar(x=xs, y=d["Journey Created"], marker_color=LTGREEN, texttemplate=TT, textposition="outside")
            fig.add_scatter(x=xs, y=d["Log a Call"], mode="lines+markers", line=dict(color=GREEN, width=3),
                            marker=dict(size=8, color="#fff", line=dict(color=GREEN, width=2)))
            fig.add_scatter(x=xs, y=d["Quality Events"], mode="lines+markers", line=dict(color=BLACK, width=2, dash="dash"),
                            marker=dict(size=8, color="#fff", line=dict(color=BLACK, width=2)))
            fig.add_hline(y=T["journeys"], line_dash="dash", line_color="#555", line_width=1.5,
                          annotation_text=f"journeys target {T['journeys']:.0f}", annotation_position="top right",
                          annotation_font=dict(size=10))
            fig.update_yaxes(range=[0, max(d["Journey Created"].max(), T["journeys"], T["log_call"]) * 1.25 + 1])
            show(fig, "field")
            st.html(strip(month_dots(fld_cols)) + vrows([
                (LTGREEN, "Journeys", "Journey Created", "{:.0f}"), (GREEN, "Log a Call", "Log a Call", "{:.0f}"),
                (BLACK, "Quality", "Quality Events", "{:.0f}")]) +
                f'<div class="note">Targets: journeys ≥ {T["journeys"]:.0f} · Log a Call ≥ {T["log_call"]:.0f} · quality events ≥ {T["quality"]:.0f}.</div>')

    # --- Row 2: Customers mapped & visited | Tasks
    g1, g2 = st.columns(2)
    with g1:
        with st.container(key="card_visit"):
            kind, _ = group_trend(first, last, ["Visit %"], T)
            st.html(card_head("Customers Mapped & Visited", "RINGS", is_flagged(["Visit %"]), trend_chip(kind, span)) +
                    legend([(RED, "Share of mapped customers visited")]))
            if DENSE:
                fig = new_fig(h=250)
                fig.add_bar(x=xs, y=d["Visit %"], marker_color=[
                    STATUS_COLOR[status_of(v, T["visit_pct"], "higher")] for v in d["Visit %"]])
                fig.add_hline(y=T["visit_pct"], line_dash="dash", line_color="#555", line_width=1.5,
                              annotation_text=f"target {T['visit_pct']:.0f}%", annotation_position="top right",
                              annotation_font=dict(size=10))
                fig.update_yaxes(range=[0, 105])
                show(fig, "visit_dense")
            else:
                rings = ""
                for _, r in d.iterrows():
                    s = status_of(r["Visit %"], T["visit_pct"], "higher")
                    colr = STATUS_COLOR[s] if s != "none" else GREEN
                    rings += (f'<div class="rc"><div class="vring" style="background:conic-gradient({colr} {min(r["Visit %"],100):.1f}%, #e2e8e2 0)">'
                              f'<div>{r["Visit %"]:.0f}%</div></div>'
                              f'<div class="sub">{r["No. of Customers (Meeting Done)"]:.0f} of {r["No. of Customers Mapped"]:.0f}</div></div>')
                st.html(f'<div class="rings"><div class="rl">Visited share of mapped customers'
                        f'<small>target {T["visit_pct"]:.0f}%</small></div>{rings}</div>')
            best_m = d.loc[d["Visit %"].idxmax()]
            st.html(strip(month_dots(["Visit %"])) +
                    f'<div class="note">Target: visit ≥ {T["visit_pct"]:.0f}% of mapped customers. Best month was '
                    f'{best_m["Short"]} ({best_m["Visit %"]:.0f}%); latest {last["Short"]}: {last["Visit %"]:.0f}%.</div>')
    tsk_cols = ["Pending General Task"]
    with g2:
        with st.container(key="card_tasks"):
            kind, _ = group_trend(first, last, tsk_cols, T)
            st.html(card_head("Submission & Collection Tasks", "COLUMNS + LINE", is_flagged(tsk_cols), trend_chip(kind, span)) +
                    legend([(BLACK, "Pending general tasks"), (GREEN, "Unplanned collection tasks")]))
            fig = new_fig()
            fig.add_bar(x=xs, y=d["Pending General Task"], marker_color=BLACK, texttemplate=TT, textposition="outside")
            fig.add_scatter(x=xs, y=d["Unplanned Collection Tasks"], mode=LM_T,
                            text=d["Unplanned Collection Tasks"].astype(int), textposition="top center",
                            textfont=dict(size=11, color=GREEN, family=FONT), line=dict(color=GREEN, width=3),
                            marker=dict(size=8, color="#fff", line=dict(color=GREEN, width=2)))
            fig.update_yaxes(range=[0, d["Pending General Task"].max() * 1.2 + 2])
            show(fig, "tasks")
            st.html(strip(month_dots(tsk_cols)) + vrows([
                (BLACK, "Pending", "Pending General Task", "{:.0f}"), (GREEN, "Unplanned", "Unplanned Collection Tasks", "{:.0f}")]) +
                f'<div class="note">Target: pending general tasks ≤ {T["pending_tasks"]:.0f}. Unplanned collections have no target yet.</div>')

    # --- Row 3: Escalations | Branches
    g1, g2 = st.columns(2)
    esc_cols = ["Waybill Esclations"]
    with g1:
        with st.container(key="card_esc"):
            kind, _ = group_trend(first, last, esc_cols, T)
            st.html(card_head("Waybill Escalations", "TREND LINE", is_flagged(esc_cols), trend_chip(kind, span)) +
                    legend([(BLACK, "Escalations (dot = status)")]))
            fig = new_fig()
            dots = [STATUS_COLOR[s] for s in month_dots(esc_cols)]
            fig.add_scatter(x=xs, y=d["Waybill Esclations"], mode=LM_T,
                            text=d["Waybill Esclations"].astype(int), textposition="top center",
                            textfont=dict(size=12, color=BLACK, family=FONT), line=dict(color="#222", width=2.5),
                            fill="tozeroy", fillcolor=AREA, marker=dict(size=12, color=dots, line=dict(color="#fff", width=2)))
            fig.add_hline(y=T["escalations"], line_dash="dash", line_color="#666", line_width=1.5,
                          annotation_text=f"target ≤ {T['escalations']:.0f}", annotation_position="bottom right",
                          annotation_font=dict(size=10))
            fig.update_yaxes(range=[0, max(d["Waybill Esclations"].max(), T["escalations"]) * 1.25 + 1])
            show(fig, "esc")
            st.html(strip(month_dots(esc_cols)) +
                    f'<div class="note">Lower is better. {first["Short"]}: {first["Waybill Esclations"]:.0f} → '
                    f'{last["Short"]}: {last["Waybill Esclations"]:.0f}; target ≤ {T["escalations"]:.0f}.</div>')
    br_cols = ["Branch Visits"]
    with g2:
        with st.container(key="card_branch"):
            kind, _ = group_trend(first, last, br_cols, T)
            st.html(card_head("Branches Mapped & Visited", "DOT COUNT", is_flagged(br_cols), trend_chip(kind, span)) +
                    legend([(GREEN, "Visited"), ("#dcdfdc", "Not visited")]))
            total_b = int(T["branches"])
            cells = ""
            if DENSE:
                fig = new_fig(h=230)
                fig.add_bar(x=xs, y=d["Branch Visits"], marker_color=DKGREEN)
                fig.add_hline(y=total_b, line_dash="dash", line_color="#555", line_width=1.5,
                              annotation_text=f"target {total_b}", annotation_position="top right",
                              annotation_font=dict(size=10))
                fig.update_yaxes(range=[0, max(total_b, d["Branch Visits"].max()) + 1])
                show(fig, "branch_dense")
            for _, r in (d.iloc[0:0] if DENSE else d).iterrows():
                v = int(min(r["Branch Visits"], total_b))
                dots_html = "".join(f'<i class="{"on" if k < v else ""}"></i>' for k in range(total_b))
                cells += f'<div class="dc"><div class="dgrid">{dots_html}</div><div class="of">{int(r["Branch Visits"])} of {total_b}</div></div>'
            st.html((f'<div class="dots"><div class="dl">Each dot = 1 branch</div>{cells}</div>' if not DENSE else "") +
                    strip(month_dots(br_cols)) +
                    f'<div class="note">Target: visit every mapped branch each month ({total_b} of {total_b}). '
                    f'Currently {int(last["Branch Visits"])} of {total_b}.</div>')

    # --- Row 4: Appointment delivery | Pickup request
    g1, g2 = st.columns(2)
    with g1:
        with st.container(key="card_appt"):
            ap = d["Appointment Delivery Dashboard"]
            vt = value_trend(ap.iloc[0], ap.iloc[-1])
            st.html(card_head("Appointment Delivery", "TREND LINE", False, trend_chip(vt, span, " · no target")) +
                    legend([(GREEN, "Appointment deliveries")]))
            fig = new_fig()
            fig.add_scatter(x=xs, y=ap, mode=LM_T, text=ap.astype(int), textposition="top center",
                            textfont=dict(size=12, color=BLACK, family=FONT), line=dict(color=GREEN, width=3),
                            fill="tozeroy", fillcolor=AREA, marker=dict(size=10, color=GREEN, line=dict(color="#fff", width=2)))
            fig.update_yaxes(range=[0, ap.max() * 1.2 + 1])
            show(fig, "appt")
            st.html(strip(["none"] * len(d)) +
                    f'<div class="note">No target set yet, shown for trend. {first["Short"]}: {ap.iloc[0]:.0f} → {last["Short"]}: {ap.iloc[-1]:.0f}.</div>')
    with g2:
        with st.container(key="card_pickup"):
            pk = d["Pickup Request"]
            vt = value_trend(pk.iloc[0], pk.iloc[-1])
            st.html(card_head("Pickup Request", "LOLLIPOP", False, trend_chip(vt, span, " · no target")) +
                    legend([(GREEN, "Pickup requests raised")]))
            fig = new_fig()
            fig.add_bar(x=xs, y=pk, marker_color="#777", width=0.025)
            fig.add_scatter(x=xs, y=pk, mode="markers" if DENSE else "markers+text", text=pk.astype(int), textposition="top center",
                            textfont=dict(size=12, color=BLACK, family=FONT),
                            marker=dict(size=11, color=GREEN, line=dict(color="#fff", width=2)))
            fig.update_yaxes(range=[0, pk.max() * 1.25 + 1])
            show(fig, "pickup")
            peak = d.loc[pk.idxmax()]
            st.html(strip(["none"] * len(d)) +
                    f'<div class="note">No target set yet, shown for trend. Peak: {pk.max():.0f} in {peak["Short"]}; '
                    f'latest {last["Short"]}: {pk.iloc[-1]:.0f}.</div>')

    # --- Row 5: Excellence Quest | Undelivered | Task completion
    h1, h2, h3 = st.columns(3)
    with h1:
        with st.container(key="card_quest"):
            st.html('<div class="ch"><span class="ct">Excellence Quest</span></div><div class="mini">' +
                    "".join(f'<div><div class="dash">—</div>{esc(s)}<span><br>No data</span></div>' for s in d["Short"].tail(6)) +
                    '</div><div class="note">Not available in the uploaded file.</div>')
    with h2:
        with st.container(key="card_undel"):
            tiles = ""
            for r in d.tail(6).itertuples():
                v = getattr(r, "Undelivered")
                val = "—" if pd.isna(v) else f"{v:,.0f}"
                sub = "No data" if pd.isna(v) else "waybills"
                tiles += f"<div>{esc(r.Short)}<b>{val}</b><span>{sub}</span></div>"
            st.html(f'<div class="ch"><span class="ct">Undelivered</span></div><div class="mini">{tiles}</div>'
                    '<div class="note">Monthly snapshot · no target set yet.</div>')
    with h3:
        with st.container(key="card_taskc"):
            tiles = "".join(f"<div>{esc(s)}<b>—</b><span>To be added</span></div>" for s in d["Short"].tail(6))
            st.html(f'<div class="ch"><span class="ct">Task Completion</span></div><div class="mini">{tiles}</div>'
                    '<div class="note">App download &amp; onboarding data will be added later.</div>')

    # ------------------------- SECTION 03 ----------------------------------- #
    st.html('<span class="secpill">03 · REVIEW NOTES</span>')
    notes = emp_all[emp_all["Review Remarks"].str.strip() != ""]
    left = right = None
    if len(notes) >= 1:
        n = notes.iloc[0]
        left = (f"FIRST REVIEW · {n['Month']:%b %Y}", n["Review Remarks"])
    if len(notes) >= 2:
        n = notes.iloc[1]
        right = (f"{n['Month']:%b} REVIEW", n["Review Remarks"])
    l_html = (f'<div class="k">{esc(left[0])} <span class="badge">DONE</span></div><div class="q">“{esc(left[1])}”</div>'
              if left else f'<div class="k">FIRST REVIEW</div><div class="q dim">Remarks and action points appear here once the review is logged '
                           f'(add a “Review Remarks” column to the Excel).</div>')
    sess_note = str(st.session_state.get(f"notes_{emp}_{rev_lbl}", "")).strip()
    if right:
        r_html = f'<div class="k">{esc(right[0])}</div><div class="q">“{esc(right[1])}”</div>'
    elif sess_note:
        r_html = (f'<div class="k">{rev_ts:%b} REVIEW <span class="badge">LIVE</span></div>'
                  f'<div class="q" style="white-space:pre-wrap">{esc(sess_note)}</div>')
    else:
        r_html = (f'<div class="k">{rev_ts:%b} REVIEW</div><div class="q dim">Remarks and action points appear here '
                  'once the monthly review is logged (type them in section 07).</div>')
    st.html(f'<div class="banner"><div class="p">{l_html}</div><div class="p">{r_html}</div></div>')

    # ----------------------------------------------------------------------- #
    #  EXTRA SECTIONS 04-07  (heatmap · compare · peers · summary & report)
    # ----------------------------------------------------------------------- #
    HEAT_EXTRA = [
        ("Gross sales (₹ L)", "Gross Sales", "{:.1f}", "higher"),
        ("Waybills", "Waybill_Count", "{:,.0f}", "higher"),
        ("Appointment deliveries", "Appointment Delivery Dashboard", "{:.0f}", "higher"),
        ("Pickup requests", "Pickup Request", "{:.0f}", "higher"),
    ]
    CMP_EXTRA = HEAT_EXTRA + [
        ("Leads created", "Leads Created", "{:.1f}", "higher"),
        ("Opportunities", "Opportunity Created", "{:.1f}", "higher"),
        ("Closed won", "Closed Won Opportunity", "{:.1f}", "higher"),
        ("Leads pending > 1 mo", "Leads Pending (more than 1 Months)", "{:.0f}", "lower"),
    ]
    HEAT_BG = {"ok": "#d6f0d8", "close": "#fde6cf", "bad": "#f8d9d5", "none": "#f0f2f0"}
    HEAT_FG = {"ok": DKGREEN, "close": "#b5611c", "bad": RED, "none": "#444"}


    def tgt_txt(dirn, tk, fmt):
        return ("≥ " if dirn == "higher" else "≤ ") + fmt.format(T[tk])


    def heat_cell(v, fmt, tgt, dirn):
        s = status_of(v, tgt, dirn)
        return f'<td style="background:{HEAT_BG[s]};color:{HEAT_FG[s]}">{fm(v, fmt)}</td>'


    def heatmap_html(df_):
        hdr = [m.strftime("%b %y") for m in df_["Month"]]
        rows = ['<tr><th class="rl"></th>' + "".join(f"<th>{esc(h)}</th>" for h in hdr) + "</tr>"]
        rows.append('<tr><td class="rl"><b>Performance score</b></td>' +
                    "".join(f'<td style="background:#e3e9e3;color:#111">{v:.0f}</td>' for v in df_["Score"]) + "</tr>")
        for grp, lab, c, dirn, tk, fmt in SCORECARD:
            tds = "".join(heat_cell(v, fmt, T[tk], dirn) for v in df_[c])
            rows.append(f'<tr><td class="rl">{esc(grp)}: {esc(lab)}</td>{tds}</tr>')
        for lab, c, fmt, dirn in HEAT_EXTRA:
            tds = "".join(heat_cell(v, fmt, None, None) for v in df_[c])
            rows.append(f'<tr><td class="rl">{esc(lab)}</td>{tds}</tr>')
        return '<div class="heatwrap"><table class="heat">' + "".join(rows) + "</table></div>"


    def bad_streak(c, dirn, tk):
        k = 0
        for v in reversed(d[c].tolist()):
            if status_of(v, T[tk], dirn) == "bad":
                k += 1
            else:
                break
        return k


    # ---- insights (used by section 07 and by the downloadable report) ----------
    strengths, attention = [], []
    for grp, lab, c, dirn, tk, fmt in SCORECARD:
        s_last = status_of(last[c], T[tk], dirn)
        s_first = status_of(first[c], T[tk], dirn)
        val = fm(last[c], fmt)
        if s_last == "ok":
            strengths.append(f"<b>{esc(lab)}</b> meets target: {val} ({tgt_txt(dirn, tk, fmt)})")
        elif s_last == "bad":
            k = bad_streak(c, dirn, tk)
            extra = f" — below target {k} months in a row" if k > 1 else ""
            attention.append(f"<b>{esc(lab)}</b> is {val} against a target of {tgt_txt(dirn, tk, fmt)}{extra}")
        elif s_last == "close":
            attention.append(f"<b>{esc(lab)}</b> is close to target: {val} ({tgt_txt(dirn, tk, fmt)})")
        if len(d) > 1 and s_first in RANK and s_last in RANK:
            if RANK[s_last] > RANK[s_first]:
                strengths.append(f"<b>{esc(lab)}</b> improved from {fm(first[c], fmt)} to {val}")
            elif RANK[s_last] < RANK[s_first]:
                attention.append(f"<b>{esc(lab)}</b> slipped from {fm(first[c], fmt)} to {val}")
    if first["Gross Sales"] > 0 and len(d) > 1:
        pct_g = (last["Gross Sales"] - first["Gross Sales"]) / first["Gross Sales"] * 100
        (strengths if pct_g >= 0 else attention).append(
            f"<b>Gross sales</b> {'grew' if pct_g >= 0 else 'fell'} {abs(pct_g):.0f}% "
            f"({first['Gross Sales']:.1f} → {last['Gross Sales']:.1f} ₹ L)")
    if d["Closed Won Opportunity"].sum() == 0 and len(d) > 1:
        attention.append(f"<b>No opportunity closed won</b> in {len(d)} months "
                         f"({int(d['Leads Created'].sum())} leads, {int(d['Opportunity Created'].sum())} opportunities created)")
    if not strengths:
        strengths = ["No metric is on target in the latest month."]
    if not attention:
        attention = ["Nothing flagged — all targeted metrics are on target."]
    best_row, low_row = d.loc[d["Score"].idxmax()], d.loc[d["Score"].idxmin()]
    ok_now = sum(status_of(last[c], T[tk], dirn) == "ok" for _, _, c, dirn, tk, _ in SCORECARD)


    def ul(items, n=7):
        return '<ul style="margin:8px 0 0 18px;padding:0;font-size:13px;line-height:1.7">' + \
            "".join(f"<li>{i}</li>" for i in items[:n]) + "</ul>"


    def build_report(remarks: str) -> str:
        rows = ""
        for grp, lab, c, dirn, tk, fmt in SCORECARD:
            s = status_of(last[c], T[tk], dirn)
            name = {"ok": "On target", "close": "Close", "bad": "Below"}[s]
            rows += (f"<tr><td>{esc(grp)}: {esc(lab)}</td><td>{fm(first[c], fmt)}</td><td><b>{fm(last[c], fmt)}</b></td>"
                     f'<td>{tgt_txt(dirn, tk, fmt)}</td><td style="color:{HEAT_FG[s]};font-weight:800">{name}</td></tr>')
        rem = f'<div class="q" style="color:#111;white-space:pre-wrap">{esc(remarks)}</div>' if remarks.strip() else \
            '<div class="note">No remarks entered.</div>'
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>Review {emp}</title>{CSS}
    <style>body{{background:#fff;font-family:'Plus Jakarta Sans',sans-serif;max-width:1100px;margin:0 auto;padding:28px;color:#111}}
    h2{{margin:26px 0 8px;font-size:18px}} .tbl td,.tbl th{{padding:7px 8px}}
    @media print{{ body{{padding:0}} h2{{break-after:avoid}} table{{break-inside:avoid}} }}</style></head><body>
    <div class="topbar" style="border-radius:14px"><div class="l"><div class="ico">📈</div><div><h1>Performance Review · {esc(clean_name(last['Full Name']))}</h1>
    <div class="sub">EMP ID {emp} · MANAGER {esc(clean_name(last['Manager']) or '—')} · {esc(first['Month Label'])} → {esc(last['Month Label'])} · REVIEW MONTH {rev_ts:%b %Y}</div></div></div></div>
    <div class="tiles" style="margin-top:16px">
     <div class="tile g"><div class="k">Latest score</div><div class="v">{latest_score:.0f}</div><div class="s">{'indicative' if score_estimated else 'actual'}</div></div>
     <div class="tile"><div class="k">Targets met</div><div class="v">{ok_now} / {n_targets}</div><div class="s">{last['Month Label']}</div></div>
     <div class="tile"><div class="k">Best month</div><div class="v">{best_row['Score']:.0f}</div><div class="s">{best_row['Month Label']}</div></div>
     <div class="tile"><div class="k">Lowest month</div><div class="v">{low_row['Score']:.0f}</div><div class="s">{low_row['Month Label']}</div></div></div>
    <h2>Strengths</h2>{ul(strengths, 10)}<h2>Needs attention</h2>{ul(attention, 10)}
    <h2>Scorecard · {esc(last['Month Label'])}</h2>
    <table class="tbl"><tr><th>Metric</th><th>{esc(first['Short'])}</th><th>{esc(last['Short'])}</th><th>Target</th><th>Status</th></tr>{rows}</table>
    <h2>Month by month</h2>{heatmap_html(d)}
    <h2>Reviewer remarks &amp; action points</h2>{rem}
    </body></html>"""


    # ============================ SECTION 04 · HEATMAP ========================= #
    if "Heatmap" in SECT:
        st.html(f"""<span class="secpill">04 · HEATMAP</span>
          <div class="sectitle"><span>Every metric, every month — {esc(first['Short'])} → {esc(last['Short'])}</span>
          <span class="leg"><i style="background:{GREEN}"></i>On target<i style="background:{ORANGE}"></i>Close
          <i style="background:{RED}"></i>Below<i style="background:{GREYDOT}"></i>No target</span></div>""")
        with st.container(key="card_heat"):
            st.html(heatmap_html(d))

    # ============================ SECTION 05 · COMPARE ========================= #
    if "Compare periods" in SECT:
        st.html('<span class="secpill">05 · COMPARE PERIODS</span>'
                '<div class="sectitle">Selected period vs an earlier period (monthly averages)</div>')
        with st.container(key="card_cmp"):
            cmp_mode = st.selectbox("Compare the selected period with",
                                    ["Previous period (same length)", "Same period last year"], key=f"cmp_{emp}")
            if cmp_mode.startswith("Previous"):
                base = emp_all.iloc[max(0, i0 - len(d)): i0]
            else:
                want = set(d["Month"].apply(lambda m: m - pd.DateOffset(months=12)))
                base = emp_all[emp_all["Month"].isin(want)]
            if base.empty:
                st.info("No earlier data for this employee to compare with. Try the other option or a later period.")
            else:
                b_lbl = f"{base['Month'].iloc[0]:%b %Y} – {base['Month'].iloc[-1]:%b %Y} ({len(base)} mo)"
                c_lbl = f"{first['Month']:%b %Y} – {last['Month']:%b %Y} ({len(d)} mo)"
                rows = ""
                items = [("Performance score", "Score", "{:.0f}", "higher", None)] + \
                        [(f"{g}: {lab}", c, f, dr, tk) for g, lab, c, dr, tk, f in SCORECARD] + \
                        [(lab, c, f, dr, None) for lab, c, f, dr in CMP_EXTRA]
                for lab, c, fmt, dirn, tk in items:
                    bv, cv = float(base[c].mean()), float(d[c].mean())
                    af = "{:.1f}%" if fmt.endswith("%") else "{:,.1f}"
                    diff = cv - bv
                    pct = f" ({diff / bv * 100:+.0f}%)" if bv else ""
                    if abs(diff) < 1e-9:
                        chip = '<span class="trend same">▬ Same</span>'
                    elif (diff > 0) == (dirn == "higher"):
                        chip = '<span class="trend up">▲ Better</span>'
                    else:
                        chip = '<span class="trend down">▼ Worse</span>'
                    s = status_of(cv, T[tk], dirn) if tk else "none"
                    cc = {"ok": GREEN, "close": ORANGE, "bad": RED, "none": BLACK}[s]
                    rows += (f"<tr><td>{esc(lab)}</td><td>{af.format(bv)}</td>"
                             f'<td style="color:{cc}">{af.format(cv)}</td><td>{diff:+.1f}{pct}</td><td>{chip}</td></tr>')
                st.html(f'<table class="tbl"><tr><th>Metric (avg / month)</th><th>{esc(b_lbl)}</th>'
                        f'<th>{esc(c_lbl)}</th><th>Change</th><th></th></tr>{rows}</table>')

    # ============================ SECTION 06 · PEERS =========================== #
    if "Peer benchmark" in SECT:
        st.html('<span class="secpill">06 · PEER BENCHMARK</span>'
                '<div class="sectitle">How does this employee compare with peers over the same months?</div>')
        with st.container(key="card_peer"):
            scope = st.selectbox("Compare with", ["All employees", "Same manager", "Same region", "Same area",
                                                  "Same joining month"], key="peer_scope")
            pcols = ["Score"] + [c for _, _, c, *_ in SCORECARD] + ["Gross Sales", "Waybill_Count"]
            pa = data[data["Month"].isin(set(d["Month"]))].groupby("Emp ID")[pcols].mean()
            attrs = data.sort_values("Month").groupby("Emp ID").last()[
                ["Full Name", "Manager", "Region", "Area", "Joining Month"]]
            pa = pa.join(attrs)
            me = attrs.loc[emp]
            key_col = {"Same manager": "Manager", "Same region": "Region", "Same area": "Area",
                       "Same joining month": "Joining Month"}.get(scope)
            pas = pa if key_col is None else pa[pa[key_col] == me[key_col]]
            n_p = len(pas)
            if emp not in pas.index or n_p < 2:
                st.info("Only this employee is in the chosen group — pick a wider group (e.g. All employees).")
            else:
                rows = ""
                plist = [("Performance score", "Score", "higher", None, "{:.0f}")] + \
                        [(f"{g}: {lab}", c, dr, tk, f) for g, lab, c, dr, tk, f in SCORECARD] + \
                        [("Gross sales (₹ L)", "Gross Sales", "higher", None, "{:.1f}"),
                         ("Waybills", "Waybill_Count", "higher", None, "{:,.0f}")]
                for lab, c, dirn, tk, fmt in plist:
                    ev, pv = float(pas.loc[emp, c]), float(pas[c].mean())
                    rank = 1 + int((pas[c] < ev).sum() if dirn == "lower" else (pas[c] > ev).sum())
                    if abs(ev - pv) < 1e-9:
                        chip = '<span class="trend same">▬ In line</span>'
                    elif (ev > pv) == (dirn == "higher"):
                        chip = '<span class="trend up">▲ Better than peers</span>'
                    else:
                        chip = '<span class="trend down">▼ Below peers</span>'
                    af = "{:.1f}%" if fmt.endswith("%") else "{:,.1f}"
                    s = status_of(ev, T[tk], dirn) if tk else "none"
                    cc = {"ok": GREEN, "close": ORANGE, "bad": RED, "none": BLACK}[s]
                    rows += (f'<tr><td>{esc(lab)}</td><td style="color:{cc}">{af.format(ev)}</td><td>{af.format(pv)}</td>'
                             f"<td>{rank} of {n_p}</td><td>{chip}</td></tr>")
                lb = pas.sort_values("Score", ascending=False).reset_index()
                lb["Rank"] = range(1, len(lb) + 1)
                shown = lb.head(10)
                if emp not in shown["Emp ID"].values:
                    shown = pd.concat([shown, lb[lb["Emp ID"] == emp]])
                lrows = ""
                for _, r in shown.iterrows():
                    mine = int(r["Emp ID"]) == int(emp)
                    bg = f"background:{PAGE_BG};" if mine else ""
                    lrows += (f'<tr style="{bg}"><td>{int(r["Rank"])}</td><td>{int(r["Emp ID"])}{" ◀" if mine else ""}</td>'
                              f'<td style="text-align:left">{esc(clean_name(r["Full Name"]))}</td><td>{r["Score"]:.0f}</td>'
                              f'<td>{r["Gross Sales"]:.1f}</td><td>{r["Visit %"]:.0f}%</td><td>{r["Absent"]:.1f}</td></tr>')
                pc1, pc2 = st.columns([1.35, 1])
                with pc1:
                    st.html(f'<div class="ctl">Employee vs {esc(scope.lower())} ({n_p} employees)</div>'
                            f'<table class="tbl"><tr><th>Metric (avg / month)</th><th>Employee</th><th>Peer avg</th>'
                            f'<th>Rank</th><th></th></tr>{rows}</table>')
                with pc2:
                    st.html('<div class="ctl">Leaderboard · average score</div>'
                            '<table class="tbl"><tr><th>#</th><th>Emp ID</th><th>Name</th><th>Score</th>'
                            f'<th>Sales ₹L</th><th>Visit</th><th>Absent</th></tr>{lrows}</table>')
                st.caption("Averages over the same months as the selected period; peers with fewer months use the months they have.")

    # ============================ SECTION 07 · SUMMARY ========================= #
    if "Review summary" in SECT:
        st.html('<span class="secpill">07 · REVIEW SUMMARY</span>'
                f'<div class="sectitle">Talking points · {esc(first["Short"])} → {esc(last["Short"])}</div>')
        st.html(f"""<div class="tiles">
          <div class="tile g"><div class="k">Average score</div><div class="v">{d['Score'].mean():.0f}</div><div class="s">{'indicative' if score_estimated else 'actual'}</div></div>
          <div class="tile"><div class="k">Targets met · {esc(last['Short'])}</div><div class="v">{ok_now} / {n_targets}</div><div class="s">targeted metrics</div></div>
          <div class="tile"><div class="k">Avg customer visit</div><div class="v">{d['Visit %'].mean():.0f}%</div><div class="s">target {T['visit_pct']:.0f}%</div></div>
          <div class="tile"><div class="k">Absent days</div><div class="v">{d['Absent'].sum():.0f}</div><div class="s">in {len(d)} months</div></div>
          <div class="tile"><div class="k">Closed won</div><div class="v">{d['Closed Won Opportunity'].sum():.0f}</div><div class="s">{d['Opportunity Created'].sum():.0f} opportunities</div></div>
        </div>""")
        s1, s2 = st.columns(2)
        with s1:
            with st.container(key="card_ins_good"):
                st.html(f'<div class="ct" style="color:{DKGREEN}">✅ Strengths</div>{ul(strengths)}')
        with s2:
            with st.container(key="card_ins_bad"):
                st.html(f'<div class="ct" style="color:{RED}">⚠️ Needs attention</div>{ul(attention)}')
        with st.container(key="card_remarks"):
            st.html('<div class="ct">📝 Reviewer remarks &amp; action points</div>'
                    '<div class="note" style="border:0">Typed here, they appear in the Review Notes banner above and in the exported report.</div>')
            remarks = st.text_area("Remarks", key=f"notes_{emp}_{rev_lbl}", height=130, label_visibility="collapsed",
                                   placeholder="e.g. Improve Log a Call to 20/month; visit all mapped branches; recheck in Oct review…")
            st.download_button("🖨️ Download review report (HTML → print / save as PDF)",
                               build_report(remarks).encode("utf-8"),
                               file_name=f"review_{emp}_{last['Month']:%b%Y}.html", mime="text/html")

# --------------------------------------------------------------------------- #
# Download
# --------------------------------------------------------------------------- #
with st.sidebar:
    out_cols = ["Month Label", "Score"] + [c for _, _, c, *_ in SCORECARD] + [
        "Gross Sales", "Leads Created", "Opportunity Created", "Closed Won Opportunity",
        "Waybill_Count", "Appointment Delivery Dashboard", "Pickup Request"]
    st.download_button("⬇️ Download this view (CSV)", d[out_cols].to_csv(index=False).encode(),
                       file_name=f"performance_{emp}.csv", mime="text/csv")