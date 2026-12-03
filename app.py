"""
BDM Performance Tracker - Streamlit dashboard
Upload Data / Undelivered / Branch Mapping / Quest (and optionally Reviews) and the
Performance Review Tracker is rebuilt, scored exactly like the Excel workbook.
"""
from __future__ import annotations

import inspect
import io
import re
import zipfile

import numpy as np
import pandas as pd
import streamlit as st

import loaders as L
import scoring as S
import ui as U
import extras as X

try:  # PDF export needs: pip install reportlab matplotlib
    import pdf_report as PR
    PDF_ERR = None
except Exception as _e:  # noqa: BLE001
    PR, PDF_ERR = None, str(_e)

st.set_page_config(page_title="BDM Performance Tracker", page_icon="↗", layout="wide")
st.markdown(U.CSS, unsafe_allow_html=True)
st.markdown(X.EXTRA_CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------- small helpers
def stretch(fn, *a, **k):
    """Full-width rendering that works on old and new Streamlit versions."""
    if "width" in inspect.signature(fn).parameters:
        return fn(*a, width="stretch", **k)
    return fn(*a, use_container_width=True, **k)


def cols(spec, wide=False):
    """Side-by-side columns, or - with many months - one full-width container per card."""
    if not wide:
        return st.columns(spec)
    return [st.container() for _ in range(len(spec) if isinstance(spec, (list, tuple)) else spec)]


def show_fig(fig):
    stretch(st.plotly_chart, fig, config={"displayModeBar": False})


def html(s: str):
    st.markdown(s, unsafe_allow_html=True)


def mfmt(ts, f="%b %Y"):
    return "" if ts is None or pd.isna(ts) else ts.strftime(f)


class MemFile:
    def __init__(self, name, content):
        self.name, self._b = name, content

    def getvalue(self):
        return self._b


@st.cache_data(show_spinner=False)
def read_cached(name: str, content: bytes, kind: str) -> pd.DataFrame:
    return L.read_table(MemFile(name, content), kind)


@st.cache_data(show_spinner=False, max_entries=12)
def to_excel(sheets: dict) -> bytes:
    """Cache workbook bytes; avoid rebuilding identical Excel downloads on every rerun."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for n, df in sheets.items():
            df.to_excel(xw, sheet_name=n[:31], index=False)
    return buf.getvalue()


# ----------------------------------------------------------------- rules (Score Rules tab)
SETTINGS = [
    ("lac_per_day", "Log a Call per working day", 1.0),
    ("quality_per_day", "Quality events per working day", 1.0),
    ("visits_per_day", "Customer visits per working day", 1.0),
    ("journeys_per_month", "Journeys per month", 1.0),
    ("submission_per_month", "Submission tasks per month", 1.0),
    ("zero_deduct", "Deduction per item where zero is the target (0.2 = 20%)", 0.05),
    ("esc_allowed", "Escalations allowed before deduction", 1.0),
    ("esc_deduct", "Marks deducted per escalation above that", 0.1),
    ("undel_for_zero", "Undelivered count that gives 0 marks", 1.0),
]
TAGS = (("Territory Manager", "tm"), ("OST", "ost"))


def get_rules() -> dict:
    r = S.default_rules()
    ss = st.session_state
    for key, _, _ in S.PARAMS:
        for setname, tag in TAGS:
            r["marks"][key][setname] = float(ss.get(f"r_{key}_{tag}", r["marks"][key][setname]))
    for k, _, _ in SETTINGS:
        r[k] = float(ss.get(f"s_{k}", r[k]))
    return r


def reset_rules():
    d = S.default_rules()
    for key, _, _ in S.PARAMS:
        for setname, tag in TAGS:
            st.session_state[f"r_{key}_{tag}"] = float(d["marks"][key][setname])
    for k, _, _ in SETTINGS:
        st.session_state[f"s_{k}"] = float(d[k])


@st.cache_data(show_spinner=False, max_entries=4)
def prepare_data_cached(raw_data):
    return S.prepare_data(raw_data)

@st.cache_data(show_spinner=False, max_entries=4)
def prepare_undelivered_cached(frame):
    return S.prepare_undelivered(frame)

@st.cache_data(show_spinner=False, max_entries=4)
def prepare_quest_cached(frame, latest_month):
    return S.prepare_quest(frame, latest_month)

@st.cache_data(show_spinner=False, max_entries=4)
def prepare_branches_cached(frame):
    return S.prepare_branches(L.branches_from_raw(frame))

@st.cache_data(show_spinner=False, max_entries=4)
def prepare_reviews_cached(frame):
    return S.prepare_reviews(frame)

@st.cache_data(show_spinner="Scoring every BDM-month ...", max_entries=4)
def score_all(data, und, quest, branches, rules):
    return S.compute_monthly(data, und, quest, branches, rules)

@st.cache_data(show_spinner=False, max_entries=4)
def all_bdm_table_cached(monthly):
    return S.all_bdm_table(monthly)

@st.cache_data(show_spinner=False, max_entries=8)
def listed_bdms_cached(monthly):
    return S.listed_bdms(monthly)


# ----------------------------------------------------------------- sidebar: uploads
EXT = ["xlsx", "xlsm", "xls", "csv"]
with st.sidebar:
    st.markdown("### Upload your files")
    st.caption("Excel or CSV. If a file is a full workbook, the matching sheet is picked automatically.")
    up_data = st.file_uploader("1 · Data (required)", type=EXT, accept_multiple_files=True, key="up_data")
    up_und = st.file_uploader("2 · Undelivered", type=EXT, accept_multiple_files=True, key="up_und")
    up_br = st.file_uploader("3 · Branch Mapping", type=EXT, key="up_br")
    up_q = st.file_uploader("4 · Quest", type=EXT, accept_multiple_files=True, key="up_q")
    up_rv = st.file_uploader("5 · Reviews (optional)", type=EXT, key="up_rv")
    up_aw = st.file_uploader("6 · BDM of the Month (optional)", type=EXT, accept_multiple_files=True, key="up_aw")
    up_ac = st.file_uploader("7 · Achievement % (optional)", type=EXT, accept_multiple_files=True, key="up_ac")
    up_tk = st.file_uploader("8 · Corporate Task (optional)", type=EXT, accept_multiple_files=True, key="up_tk")
    up_mv = st.file_uploader("9 · BDM Transfer & Revoked (optional)", type=EXT, accept_multiple_files=True, key="up_mv",
                             help="One workbook with the Transferred BDMs and Revoked Resignations sheets.")
    st.caption("Tip: files placed in a `data/` folder next to app.py (named data*, undelivered*, quest*, "
               "branch*, review*) load automatically when nothing is uploaded.")


def pick(uploaded, kind):
    if uploaded is None:
        files = []
    else:
        files = uploaded if isinstance(uploaded, list) else [uploaded]
    return files or L.local_files(kind)


data_files = pick(up_data, "data")
if not data_files:
    html('<div class="hdr"><div class="hdr-ico">↗</div><div><div class="hdr-t">Performance Review Tracker</div>'
         '<div class="hdr-s">SAFEXPRESS · ALL BDMS</div></div></div>')
    st.info("👈 Upload the **Data** file in the sidebar to begin. Then add **Undelivered**, **Branch Mapping** "
            "and **Quest**; **Reviews** is optional (it feeds the Review Notes section).")
    with st.expander("What each file needs", expanded=True):
        st.markdown(
            "- **Data** – one row per BDM per month (the monthly activity export). Needs `AD ID`, `Full Name`, "
            "`Designation`, `Data Month` (e.g. `Oct'26`), attendance, activity, customer, sales and waybill columns. "
            "Add `Present` (days present) and `Branch Mapped` (branches mapped that month) as columns too: each value "
            "belongs to that row's `Data Month`.\n"
            "- **Undelivered** – `Data Month`, `Emp ID`, `Full`, `Part`, `Grand Total`. If your file has no month "
            "column you will be asked which month it is.\n"
            "- **Branch Mapping** – either the pivot (`User ID`, `Branches mapped`) or the raw sheet with one row "
            "per `User ID` + `Branch Name` (it is counted for you).\n"
            "- **Quest** – `Emp ID`, `Marks`, `Month`, `Result` (+ optional `Year`).\n"
            "- **Reviews** (optional) – `AD ID`, `Review date`, `Remarks`.")
    st.stop()

# ----------------------------------------------------------------- load + prepare
try:
    raw_data = pd.concat([read_cached(f.name, f.getvalue(), "data") for f in data_files], ignore_index=True)
    data, warns = prepare_data_cached(raw_data)
except Exception as e:  # noqa: BLE001
    st.error(f"Could not read the Data file: {e}")
    st.stop()
latest_month = data["month"].max()

und_frames = []
for f in pick(up_und, "undelivered"):
    try:
        df = read_cached(f.name, f.getvalue(), "undelivered")
        if not L.has_month_column(df):
            with st.sidebar:
                m_txt = st.text_input(f"Month of “{f.name}”", value=latest_month.strftime("%b'%y"),
                                      key=f"und_month_{f.name}", help="e.g. Nov'26")
            df = df.copy()
            df.insert(0, "Data Month", m_txt)
        und_frames.append(df)
    except Exception as e:  # noqa: BLE001
        warns.append(f"Undelivered file “{f.name}” skipped: {e}")
try:
    und = prepare_undelivered_cached(pd.concat(und_frames, ignore_index=True) if und_frames else None)
except Exception as e:  # noqa: BLE001
    warns.append(f"Undelivered data skipped: {e}")
    und = prepare_undelivered_cached(None)

quest_frames = []
for f in pick(up_q, "quest"):
    try:
        quest_frames.append(read_cached(f.name, f.getvalue(), "quest"))
    except Exception as e:  # noqa: BLE001
        warns.append(f"Quest file “{f.name}” skipped: {e}")
try:
    quest = prepare_quest_cached(pd.concat(quest_frames, ignore_index=True) if quest_frames else None, latest_month)
except Exception as e:  # noqa: BLE001
    warns.append(f"Quest data skipped: {e}")
    quest = prepare_quest_cached(None, latest_month)

try:
    bfiles = pick(up_br, "branches")
    branches = S.prepare_branches(L.branches_from_raw(read_cached(bfiles[0].name, bfiles[0].getvalue(), "branches"))
                                  ) if bfiles else {}
except Exception as e:  # noqa: BLE001
    warns.append(f"Branch Mapping skipped: {e}")
    branches = {}

try:
    rfiles = pick(up_rv, "reviews")
    reviews = prepare_reviews_cached(read_cached(rfiles[0].name, rfiles[0].getvalue(), "reviews")) if rfiles \
        else prepare_reviews_cached(None)
except Exception as e:  # noqa: BLE001
    warns.append(f"Reviews skipped: {e}")
    reviews = S.prepare_reviews(None)

awards, achievement, tasks, moves = None, None, None, None
try:
    _aw = X.read_files(up_aw)
    awards = X.prepare_awards(_aw) if _aw is not None else None
except Exception as e:  # noqa: BLE001
    warns.append(f"BDM of the Month file skipped: {e}")
try:
    _ac = X.read_files(up_ac)
    achievement = X.prepare_achievement(_ac) if _ac is not None else None
except Exception as e:  # noqa: BLE001
    warns.append(f"Achievement % file skipped: {e}")
try:
    _tk = X.read_files(up_tk)
    tasks = X.prepare_tasks(_tk) if _tk is not None else None
except Exception as e:  # noqa: BLE001
    warns.append(f"Corporate Task file skipped: {e}")
try:
    moves = X.prepare_moves(up_mv)
except Exception as e:  # noqa: BLE001
    warns.append(f"BDM Transfer & Revoked file skipped: {e}")

has_leave = "leave" in {re.sub(r"[^a-z0-9]", "", str(c).lower()) for c in raw_data.columns}   # Data file has a Leave column
present_map = X.data_month_values(raw_data, "present")                       # {(emp id, Data Month): days present}
bmap = X.data_month_values(raw_data, "branch mapped", "branches mapped")     # {(emp id, Data Month): branches mapped}
if present_map is None:
    warns.append("The Data file has no “Present” column, so Present days are left out of the Attendance card.")

rules = get_rules()
monthly = score_all(data, und, quest, branches, rules)
all_months = sorted(monthly["month"].unique())
lst = listed_bdms_cached(monthly)
qmarks = {(r.id, r.month): r.marks for r in quest.itertuples()} if len(quest) else {}

# ----------------------------------------------------------------- page header + tabs
html(f'<div class="hdr"><div class="hdr-ico">↗</div><div><div class="hdr-t">Performance Review Tracker</div>'
     f'<div class="hdr-s">SAFEXPRESS · ALL BDMS · DATA UP TO {mfmt(latest_month).upper()}</div></div>'
     f'<div class="hdr-r">MONTH BY MONTH</div></div>')

tab_tr, tab_bd, tab_all, tab_rules, tab_chk = st.tabs(
    ["Tracker", "Score Breakdown", "All BDMs", "Score Rules", "Data check"])

# Build this lookup once. The previous implementation filtered the full raw DataFrame
# for every profile render and again for every PDF.
def build_area_type_lookup(frame):
    cols = {str(c).strip().lower(): c for c in frame.columns}
    c_at, c_id, c_mo = cols.get("area type"), cols.get("ad id"), cols.get("data month")
    if c_at is None or c_id is None:
        return {}
    d = frame[[c_id, c_at] + ([c_mo] if c_mo is not None else [])].copy()
    d["_id"] = d[c_id].astype("string").str.strip().str.replace(r"\\.0$", "", regex=True)
    d["_area"] = d[c_at].astype("string").str.strip()
    d = d[d["_area"].notna() & d["_area"].ne("")]
    if c_mo is not None:
        d["_month"] = d[c_mo].astype("string").str.strip().str.replace("’", "'", regex=False)
        by_month = d.drop_duplicates(["_id", "_month"], keep="last")
        exact = dict(zip(zip(by_month["_id"], by_month["_month"]), by_month["_area"]))
    else:
        exact = {}
    latest = d.drop_duplicates("_id", keep="last").set_index("_id")["_area"].to_dict()
    return exact, latest

AREA_TYPE_LOOKUP = build_area_type_lookup(raw_data)

def area_type_for(emp_id, month) -> str:
    try:
        exact, latest = AREA_TYPE_LOOKUP
        emp = str(emp_id).strip()
        label = pd.Timestamp(month).strftime("%b'%y")
        return exact.get((emp, label), latest.get(emp, "—"))
    except Exception:
        return "—"


# ----------------------------------------------------------------- sidebar: download BDM dashboards as PDF
def pdf_name(name, emp_id) -> str:
    """File name = Name-EmpID, e.g. Aman-60117"""
    nm = re.sub(r"[^A-Za-z0-9]+", "_", S.strip_id(name)).strip("_") or "BDM"
    return f"{nm}-{emp_id}"


@st.cache_data(show_spinner=False, max_entries=500)
def pdf_for(emp_id, f_lbl, t_lbl, rules_sig, data_sig, x_sig, _f, _t, _monthly, _reviews, _rules, _qmarks, _upto,
            _awards, _achievement, _tasks=None, _moves=None, _show_leave=True, _present=None, _bmap=None):
    """One employee's dashboard PDF -> (file name, bytes) or None. Cached, so only built once per selection."""
    pv = S.build_view(_monthly, _reviews, emp_id, _f, _t)
    if pv is None or not pv.months:
        return None
    b = PR.build_dashboard_pdf(pv, S=S, rules=_rules, qmarks=_qmarks,
                               area_type=area_type_for(pv.id, pv.latest_row["month"]), data_upto=_upto,
                               awards=X.awards_for(_awards, pv.id, pv.months),
                               target=X.target_series(_achievement, pv.id, pv.months),
                               tasks=X.task_series(_tasks, pv.id, pv.months),
                               moves=X.moves_display(_moves, pv.id), show_leave=_show_leave,
                               present=X.series_for(_present, pv.id, pv.months),
                               branch_mapped=X.series_for(_bmap, pv.id, pv.months))
    return f"{pdf_name(pv.name, pv.id)}.pdf", b


with st.sidebar:
    st.markdown("---")
    st.markdown("### Download dashboards (PDF)")
    if PR is None:
        st.warning(f"PDF export is unavailable: {PDF_ERR}. Run `pip install reportlab matplotlib`.")
    elif not len(lst):
        st.caption("No BDMs to export.")
    else:
        _names = dict(zip(lst["id"], lst["name"]))
        _sel = st.multiselect("Employees (select one or many)", list(_names.keys()),
                              format_func=lambda i: f"{S.strip_id(_names[i])}-{i}", key="pdf_emps")
        _paste = st.text_area("…or paste Emp IDs here", key="pdf_paste", height=100,
                              placeholder="One per line, or separated by commas / spaces.\nYou can paste a column straight from Excel.")
        _toks = list(dict.fromkeys(t.strip().removesuffix(".0") for t in re.split(r"[,\s;|]+", _paste) if t.strip()))
        _valid = [t for t in _toks if t in _names]
        _unknown = [t for t in _toks if t not in _names]
        pdf_ids = list(dict.fromkeys(list(_sel) + _valid))      # dropdown picks + pasted IDs, no duplicates
        if _toks:
            st.caption(f"{len(_valid)} of {len(_toks)} pasted IDs found.")
        if _unknown:
            st.warning("Not found (or not a listed BDM): " + ", ".join(_unknown[:40])
                       + (f" … +{len(_unknown) - 40} more" if len(_unknown) > 40 else ""))
        _ml = [m.strftime("%b %Y") for m in all_months]
        pc1, pc2 = st.columns(2)
        pdf_from = pc1.selectbox("From", ["Start"] + _ml, key="pdf_from")
        pdf_to = pc2.selectbox("To", _ml + ["Latest"], index=len(_ml), key="pdf_to")
        _pf = None if pdf_from == "Start" else all_months[_ml.index(pdf_from)]
        _pt = None if pdf_to == "Latest" else all_months[_ml.index(pdf_to)]

        if not pdf_ids:
            st.caption("Pick at least one employee and the download button appears.")
        else:
            _dsig = (len(monthly), round(float(monthly["score"].sum()), 4))
            _rsig = repr(rules)
            _xsig = (X.sig(awards), X.sig(achievement), X.sig(tasks), X.moves_sig(moves), has_leave,
                     X.map_sig(present_map), X.map_sig(bmap))
            _files = st.session_state.get("prepared_pdf_files", [])
            _skipped = st.session_state.get("prepared_pdf_skipped", [])
            build_pdfs = st.button("Prepare selected PDF dashboard(s)", key="prepare_pdfs")
            if build_pdfs:
                _files, _skipped = [], []
                with st.spinner(f"Preparing {len(pdf_ids)} PDF(s) ..."):
                    for _id in pdf_ids:
                        try:
                            _r = pdf_for(_id, pdf_from, pdf_to, _rsig, _dsig, _xsig, _pf, _pt, monthly, reviews, rules,
                                         qmarks, mfmt(latest_month), awards, achievement, tasks, moves, has_leave,
                                         present_map, bmap)
                        except Exception as e:  # noqa: BLE001
                            st.error(f"{S.strip_id(_names[_id])}-{_id}: could not build PDF ({e})")
                            continue
                        (_files if _r else _skipped).append(_r if _r else _id)
                st.session_state["prepared_pdf_files"] = _files
                st.session_state["prepared_pdf_skipped"] = _skipped
            for _id in _skipped:
                st.warning(f"{S.strip_id(_names[_id])}-{_id}: no data in the chosen months.")
            if len(_files) == 1:
                st.download_button(f"⬇ Download {_files[0][0]}", _files[0][1], _files[0][0],
                                   "application/pdf", key="pdf_dl")
            elif len(_files) > 1:
                _zb = io.BytesIO()
                with zipfile.ZipFile(_zb, "w", zipfile.ZIP_DEFLATED) as zf:
                    for fn, b in _files:
                        zf.writestr(fn, b)
                st.download_button(f"⬇ Download {len(_files)} PDFs (ZIP)", _zb.getvalue(),
                                   f"Dashboards_{len(_files)}_employees.zip", "application/zip", key="pdf_dl")

v = None
with tab_tr:
    # ------------------------------------------------------------- controls
    c1, c2, c3, c4 = st.columns([2.2, 3, 1.3, 1.3])
    q = c1.text_input("SEARCH · TYPE A NAME OR EMP ID", key="search", placeholder="e.g. Abhijeet or 14560")
    q = q.strip()
    matches = lst
    if q:
        exact = lst[lst["id"] == q] if q.isdigit() else lst.iloc[0:0]
        matches = exact if len(exact) else lst[lst["name"].str.contains(q, case=False, regex=False)]
    cap = ("PICK FROM LIST · ALL BDMS" if not q else
           f"PICK FROM LIST · {len(matches)} {'MATCH' if len(matches) == 1 else 'MATCHES'}")
    if len(matches):
        sel_name = c2.selectbox(cap, matches["name"].tolist(), key=f"bdm_sel|{q}")
        sel_id = matches.loc[matches["name"] == sel_name, "id"].iloc[0]
    else:
        sel_name = sel_id = None
        c2.selectbox(cap, [], key="bdm_sel_empty")
    month_labels = [m.strftime("%b %Y") for m in all_months]
    from_sel = c3.selectbox("FROM MONTH", ["Start"] + month_labels, key="from_m")
    to_sel = c4.selectbox("TO MONTH", month_labels + ["Latest"], index=len(month_labels), key="to_m")
    from_m = None if from_sel == "Start" else all_months[month_labels.index(from_sel)]
    to_m = None if to_sel == "Latest" else all_months[month_labels.index(to_sel)]

    if sel_id is None:
        st.warning(f"No BDM matches “{q}” — check the spelling or clear the search box.")
    else:
        if q:
            st.caption(f"Showing {sel_name} · {len(matches)} {'match' if len(matches) == 1 else 'matches'} for “{q}”")
        v = S.build_view(monthly, reviews, sel_id, from_m, to_m)

    if v is not None and not v.months:
        st.warning("No data for this BDM in the chosen months.")
        v = None

    if v is not None:
        n = len(v.months)
        wide = n > 12         # a very long range: one full-width card per row; otherwise two cards per row
        labels = v.labels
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
        first_lbl = mfmt(v.months[0], "%b %Y" if v.months[0].year != v.months[last].year else "%b")

        remarks = ("" if v.first_review is None else str(v.first_review["remarks"])).lower()

        def flagged(*keys):
            return any(k in remarks for k in keys)

        # ------------------------------------------------------------- profile card
        joined = S.parse_created(LR["created"])
        rv_period = "—"
        if v.review_month is not None:
            rv_period = (f"{(v.review_month - pd.DateOffset(months=3)).strftime('%b')} – "
                         f"{(v.review_month - pd.DateOffset(months=1)).strftime('%b %Y')}")
        first_rv_txt = "Not logged yet" if v.first_review is None else \
            f"{v.first_review['date'].day} {v.first_review['date']:%b %Y}"

        def kv(label, val):
            return f'<div><div class="lbl">{label}</div><div class="val">{U.esc(val) if val else "—"}</div></div>'

        delta_txt = "—"
        delta_sub = ""
        if U.isnum(s_first) and U.isnum(s_last) and n > 1:
            delta_txt = f"{s_last - s_first:+.1f} points"
        if U.isnum(s_first) and U.isnum(s_last):
            delta_sub = (f"{mfmt(v.months[first_i])}: {s_first:.1f} &nbsp;→&nbsp; {last_lbl}: {s_last:.1f}")
        pct = max(0, min(100, s_last)) if U.isnum(s_last) else 0
        score_txt = f"{round(s_last):.0f}" if U.isnum(s_last) else "—"
        vs_prev = ""
        if U.isnum(s_prev) and U.isnum(s_last):
            vs_prev = f"{v.months[n - 2]:%b} {s_prev:.1f} → {v.months[last]:%b} {s_last:.1f} ({s_last - s_prev:+.1f})"
        chips = ""
        for i in range(6):
            mlab = "" if v.review_month is None else (v.review_month + pd.DateOffset(months=i)).strftime("%b")
            chips += f'<div class="chip {"on" if i < v.review_cycle else ""}"><b>M{i + 1}</b>{mlab}</div>'
        cyc_txt = "No review yet" if v.review_month is None else f"Month {v.review_cycle} of 6"
        _bd = X.badges_html(X.awards_for(awards, v.id, v.months))      # BDM of the Month badges, beside the score
        badge_html = f'<div class="lbl" style="margin-top:14px">BDM OF THE MONTH</div>{_bd}' if _bd else ""
        html(
            '<div class="prof"><div class="prof-l">'
            f'<div class="pills"><div class="pill">{U.esc(LR["designation"]).upper()}</div></div>'
            f'<div class="nm">{U.esc(S.strip_id(v.name))}</div>'
            '<div class="grid3">'
            + kv("EMP ID", v.id) + kv("MANAGER", S.strip_id(LR["manager"]))
            + kv("JOINING DATE", "" if pd.isna(joined) else f"{joined.day} {joined:%b %Y}")
            + kv("FIRST REVIEW", first_rv_txt) + kv("REVIEW PERIOD", rv_period) + kv("SCORE SET", LR["set"])
            + kv("REGION", LR["region"]) + kv("AREA", LR["area"]) + kv("AREA TYPE", area_type_for(v.id, LR["month"]))
            + '</div></div>'
            f'<div class="scorebox"><div class="t">PERFORMANCE SCORE</div>'
            f'<div class="donut" style="background:conic-gradient(#fff {pct}%,rgba(255,255,255,.28) 0)">'
            f'<div class="donut-in">{score_txt}</div></div>'
            f'<div class="s">of 100 · {last_lbl}</div><div class="d">{vs_prev}</div></div>'
            '<div class="prof-r"><div class="lbl">SINCE FIRST MONTH IN VIEW</div>'
            f'<div class="delta">{delta_txt}</div><div class="csub">{delta_sub}</div>'
            f'<div class="lbl" style="margin-top:14px">MONTHLY REVIEW CYCLE &nbsp;·&nbsp; {cyc_txt}</div>'
            f'<div class="cycle">{chips}</div>{badge_html}</div></div>')

        # ------------------------------------------------------------- BDM of the Month, Corporate tasks, Target achievement
        if tasks is not None and achievement is not None and not wide:     # two cards in one row
            _tc, _gc = st.columns(2)
            with _tc:
                X.render_tasks(tasks, v.id, v.months, labels, show_fig, compact=True)
            with _gc:
                X.render_target(achievement, v.id, v.months, labels, show_fig, compact=True)
        else:
            X.render_tasks(tasks, v.id, v.months, labels, show_fig)
            X.render_target(achievement, v.id, v.months, labels, show_fig)
        X.render_moves(moves, v.id)

        # ------------------------------------------------------------- 01 at a glance
        html('<div class="sec">01 · SELECTED PERIOD AT A GLANCE</div>')
        html(f'<div class="sec-h">{first_lbl} → {last_lbl}: overall score, sales and customer portfolio</div>')

        # Every card has its own month window: it starts at the card's first month with a value and ends at its
        # last month with a value. Months with nothing recorded in between stay; those before/after are dropped.
        def lab_of(r):
            return list(labels)[r[0]:r[1] + 1]

        def mrange(r):
            return f"{mfmt(v.months[r[0]])} – {mfmt(v.months[r[1]])}"

        def nodata():
            html('<div class="note">No data for this card in the selected months.</div>')

        a, b = cols([1.65, 1], wide)
        with a.container(border=True):
            html('<div class="ct">Performance score by month<span class="tag">out of 100 · each month scored on its own</span></div>')
            r_sc = U.span(scores)
            if r_sc is None:
                nodata()
            else:
                show_fig(U.fig_score(lab_of(r_sc), U.cut(r_sc, scores)[0]))

            def stat(lbl, val, sub, hl=False):
                return (f'<div class="stat {"hl" if hl else ""}"><div class="lbl">{lbl}</div>'
                        f'<div class="big">{U.fnum(val, 1)}</div><div class="sm">{sub}</div></div>')

            d_prev = (f"{s_last - s_prev:+.1f} vs previous month" if U.isnum(s_last) and U.isnum(s_prev) else "")
            html('<div class="stats">'
                 + stat("FIRST MONTH", s_first, mfmt(v.months[first_i]) if first_i is not None else "")
                 + stat(f"LATEST · {mfmt(v.months[last], '%b').upper()}", s_last, d_prev, True)
                 + stat("BEST MONTH", s_max, mfmt(v.months[i_max]) if i_max is not None else "")
                 + stat("LOWEST MONTH", s_min, mfmt(v.months[i_min]) if i_min is not None else "")
                 + '</div>')

        leads, opps, won = col("leads"), col("opps"), col("won")
        lpend, gross, wbs = col("leads_pending"), col("gross"), col("waybills")
        tl, to_, tw = (sum(x for x in s if x is not None) for s in (leads, opps, won))
        with b.container(border=True):
            html('<div class="ct">Sales performance<span class="tag">LEADS → OPPS → WON</span></div>')
            r_sl = U.span(leads, opps, won, lpend, gross)
            mx = max(tl, 1)
            html('<div class="funnel">'
                 + "".join(
                     f'<div class="fr"><div class="bar" style="width:{max(28, w)}%;background:{c}">'
                     f'<span>{name}</span><span>{U.fnum(val)}</span></div></div>'
                     for name, val, w, c in (("Leads created", tl, 100, U.DGREEN),
                                             ("Opportunities created", to_, to_ / mx * 100, U.MID),
                                             ("Closed won", tw, tw / mx * 100, U.LIGHT)))
                 + f'</div><div class="csub">Total for {mrange(r_sl) if r_sl else f"{first_lbl} – {last_lbl}"}</div>')
            if r_sl is None:
                nodata()
            else:
                l_, o_, w_, p_, g_ = U.cut(r_sl, leads, opps, won, lpend, gross)
                html(U.month_table(lab_of(r_sl), [("Leads created", None, l_), ("Opportunities", None, o_),
                                                  ("Closed won", None, w_), ("Leads pending > 1 mo", None, p_),
                                                  ("Gross sales (₹ L)", None, g_)], 0))
            html(f'<div class="note">Over these months: {U.fnum(tl)} leads created, {U.fnum(to_)} opportunities, '
                 f'{U.fnum(tw)} closed won.</div>')

        # customer portfolio
        cm = col("cust_mapped")
        sv, sn = col("sales_met"), col("sales_notmet")
        if wide:
            p1, p2 = st.columns([1, 2])
            p3 = st.container()
        else:
            p1, p2, p3 = st.columns([1, 2, 2])
        with p1.container(border=True):
            html('<div class="ct">Customer portfolio</div><div class="csub">Customers mapped to this BDM, their sales and waybills</div>')
            r_cm = U.span(cm)
            earlier = ("  ·  ".join(f"{labels[i]} {U.fnum(cm[i])}" for i in range(r_cm[0], n - 1))
                       if r_cm is not None and n > 1 else "")
            html(f'<div class="cgreen"><div class="lbl">CUSTOMERS MAPPED · {mfmt(v.months[last], "%b").upper()}</div>'
                 f'<div class="big-n">{U.fnum(cm[-1])}</div><div style="font-size:11px">{earlier}</div></div>')
            html('<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px">'
                 f'<div><div class="lbl">SALES · {mfmt(v.months[last], "%b").upper()}</div>'
                 f'<div class="val">{"—" if gross[-1] is None else "₹" + U.fnum(gross[-1], 1) + " L"}</div></div>'
                 f'<div><div class="lbl">WAYBILLS · {mfmt(v.months[last], "%b").upper()}</div>'
                 f'<div class="val">{U.fnum(wbs[-1])}</div></div></div>')
        with p2.container(border=True):
            html('<div class="ct">Sales from mapped customers (₹ lacs)</div>')
            r_sv = U.span(sv, sn)
            if r_sv is None:
                nodata()
            else:
                show_fig(U.fig_sales_stack(lab_of(r_sv), *U.cut(r_sv, sv, sn)))
        with p3.container(border=True):
            html('<div class="ct">Waybills from mapped customers</div>')
            r_wb = U.span(wbs)
            if r_wb is None:
                nodata()
            else:
                show_fig(U.fig_line(lab_of(r_wb), U.cut(r_wb, wbs)[0], "Total waybills", U.INK, 0))

        # ------------------------------------------------------------- 02 parameters
        html('<div class="sec">02 · THE REVIEW PARAMETERS, MONTH BY MONTH</div>')
        h2, h3 = st.columns([3, 1])
        h2.markdown('<div class="sec-h">Every number for each month in view</div>', unsafe_allow_html=True)
        h3.markdown('<div class="lg"><span><span class="flag">FLAGGED</span>&nbsp; Raised in the first review</span></div>',
                    unsafe_allow_html=True)

        def ct(title, tag, flag=False):
            return (f'<div class="ct">{title}{"<span class=flag>FLAGGED</span>" if flag else ""}'
                    f'<span class="tag">{tag}</span></div>')

        def summary(lab, items, nd=0):
            """First → last value of each series inside the card's own window."""
            if len(lab) < 2:
                return ""
            parts = []
            for name, vals in items:
                f0 = U.fnum(vals[0], nd) if vals[0] is not None else "—"
                f1 = U.fnum(vals[-1], nd) if vals[-1] is not None else "—"
                parts.append(f"{name} {f0} → {f1}")
            return f'<div class="note">{lab[0]} → {lab[-1]}: &nbsp;' + " · ".join(parts) + "</div>"

        ontime, absent, leave = col("ontime"), col("absent"), col("leave")
        present = X.series_for(present_map, v.id, v.months)        # Present days from the Data file (None: no such column)
        lac, qual, jour = col("lac"), col("quality"), col("journeys")
        met, vis = col("cust_met"), col("visits")
        pend, subm = col("pending"), col("submission")
        esc, appt, pick_ = col("esc"), col("appt"), col("pickup")
        bm_data = X.series_for(bmap, v.id, v.months)               # Branch Mapped from the Data file, per Data Month
        bm = bm_data if bm_data is not None else col("branches_mapped")
        bv = col("branch_visits")

        r1a, r1b = cols(2, wide)
        with r1a.container(border=True):
            html(ct("Attendance", "DAYS PER MONTH", flagged("attendance", "late", "timing", "absent")))
            # Present, On time, Leave, Absent (Half days are no longer shown). Present includes the on-time days, so
            # the four are drawn side by side, not stacked.
            att = ([("Present", "Present", U.GREEN, present)] if present is not None and any(U.isnum(x) for x in present) else []) \
                + [("On time", "On time", U.LIGHT, ontime)] \
                + ([("Leave", "Leave", U.GREY, leave)] if has_leave else []) \
                + [("Absent", "Absent", U.INK, absent)]
            r_at = U.span(*[s for *_, s in att])
            if r_at is None:
                nodata()
            else:
                lab = lab_of(r_at)
                cs = U.cut(r_at, *[s for *_, s in att])
                html(U.legend([(nm, c) for nm, _, c, _ in att]))
                show_fig(U.fig_group(lab, [(nm, c, s) for (nm, _, c, _), s in zip(att, cs)]).update_layout(showlegend=False))
                html(U.month_table(lab, [(tn, c, s) for (_, tn, c, _), s in zip(att, cs)]))
                html(summary(lab, [(tn.lower() if tn != "On time" else "on-time", s) for (_, tn, _, _), s in zip(att, cs)]))
            if has_leave:
                html('<div class="note">Leave days are shown for information; they are not counted in working days or in the score.</div>')
        with r1b.container(border=True):
            html(ct("Field Activity", "COLUMNS + LINES", flagged("log a call", "quality", "journey")))
            r_fa = U.span(jour, qual, lac)
            if r_fa is None:
                nodata()
            else:
                lab = lab_of(r_fa)
                jour_, qual_, lac_ = U.cut(r_fa, jour, qual, lac)
                show_fig(U.fig_bars_line(lab, [("Journeys", U.GREEN, jour_), ("Quality events", U.LIGHT, qual_)],
                                         lac_, "Log a Call"))
                html(U.month_table(lab, [("Journeys", U.GREEN, jour_), ("Log a Call", U.INK, lac_),
                                         ("Quality", U.LIGHT, qual_)]))
                html(summary(lab, [("journeys", jour_), ("Log a Call", lac_), ("quality events", qual_)]))

        r2a, r2b = cols(2, wide)
        with r2a.container(border=True):
            html(ct("Customers Mapped & Visited", "RINGS", flagged("customer visit", "customer")))
            r_cv = U.span(met, cm, vis)
            if r_cv is None:
                nodata()
            else:
                lab = lab_of(r_cv)
                shares = [None if (cm[i] is None or not cm[i] > 0 or met[i] is None) else min(1, met[i] / cm[i])
                          for i in range(n)]
                subs = [("" if not has_row(i) else f"{U.fnum(met[i])} of {U.fnum(cm[i])}") for i in range(n)]
                sh_, sb_, met_, cm_, vis_ = U.cut(r_cv, shares, subs, met, cm, vis)
                html(U.legend([("Share of mapped customers visited", U.GREEN)]))
                html(U.rings(lab, sh_, sb_))
                html(U.month_table(lab, [("Met", U.GREEN, met_), ("Mapped", U.LIGHT, cm_), ("Visits", U.INK, vis_)]))
                html(summary(lab, [("customers met", met_), ("mapped", cm_)]))
        with r2b.container(border=True):
            html(ct("Submission & Pending Tasks", "COLUMNS + LINE", flagged("task")))
            r_sp = U.span(pend, subm)
            if r_sp is None:
                nodata()
            else:
                lab = lab_of(r_sp)
                pend_, subm_ = U.cut(r_sp, pend, subm)
                html(U.legend([("Pending general tasks", U.INK), ("Submission tasks completed", U.GREEN)]))
                show_fig(U.fig_bars_line(lab, [("Pending general tasks", U.INK, pend_)], subm_,
                                         "Submission tasks completed").update_layout(showlegend=False))
                html(U.month_table(lab, [("Pending", U.INK, pend_), ("Submission", U.GREEN, subm_)]))
                html(summary(lab, [("pending", pend_), ("submission tasks", subm_)]))

        r3a, r3b = cols(2, wide)
        with r3a.container(border=True):
            # Waybill escalations, appointment delivery and pickup requests in ONE combo chart:
            # appointments and pickups as columns, escalations as the line floating above them.
            html(ct("Escalations, Appointments &amp; Pickups", "COMBO",
                    flagged("escalation", "appointment", "pickup")))
            r_ep = U.span(esc, appt, pick_)
            if r_ep is None:
                nodata()
            else:
                lab = lab_of(r_ep)
                esc_, appt_, pick__ = U.cut(r_ep, esc, appt, pick_)
                show_fig(U.fig_bars_line(lab, [("Appointment deliveries", U.GREEN, appt_),
                                               ("Pickup requests", U.LIGHT, pick__)], esc_, "Waybill escalations"))
                html(U.month_table(lab, [("Escalations", U.INK, esc_), ("Appointments", U.GREEN, appt_),
                                         ("Pickups", U.LIGHT, pick__)]))
                html(summary(lab, [("escalations", esc_), ("appointment deliveries", appt_), ("pickup requests", pick__)]))
        with r3b.container(border=True):
            html(ct("Branches Mapped & Visited", "DOT COUNT", flagged("branch")))
            bm_c = [None if not has_row(i) else bm[i] for i in range(n)]
            bv_c = [None if not has_row(i) else bv[i] for i in range(n)]
            r_br = U.span(bm_c, bv_c)
            if r_br is None:
                nodata()
            else:
                lab = lab_of(r_br)
                bm_, bv_ = U.cut(r_br, bm_c, bv_c)
                html(U.legend([("Visited", U.GREEN), ("Not visited", U.GREY)]))
                html(U.branch_dots(lab, bm_, bv_))
                html(U.month_table(lab, [("Visits", U.GREEN, bv_), ("Mapped", U.GREY, bm_)]))
                html(summary(lab, [("branch visits", bv_), ("mapped", bm_)]))

        r5a, r5b = cols(2, wide)
        with r5a.container(border=True):
            html(ct("Excellence Quest", "QUEST MARKS", flagged("quest")))
            qm, qres = [], []
            for i in range(n):
                val = qmarks.get((v.id, v.months[i]))
                qm.append(None if (not has_row(i) or val is None or pd.isna(val)) else min(1, float(val)))
                qres.append("" if not has_row(i) else str(v.rows[i]["quest_result"]).strip())
            r_qu = U.span([1.0 if (qm[i] is not None or qres[i]) else None for i in range(n)])
            if r_qu is None:
                nodata()
            else:
                lab = lab_of(r_qu)
                qm_, qres_ = U.cut(r_qu, qm, qres)
                html(U.rings(lab, qm_, [("" if not has_row(r_qu[0] + j) else "Quest marks") for j in range(len(lab))]))
                st_html = ""
                for j in range(len(lab)):
                    res = qres_[j]
                    cls = "q" if res == "Qualified" else ("n" if res else "x")
                    st_html += (f'<div><div class="m">{lab[j].upper()}</div>'
                                f'<div class="stt {cls}">{U.esc(res) if res else "No quest"}</div></div>')
                html(f'<div class="qrow">{st_html}</div>')
            html('<div class="note">Qualified, Not Qualified or Not Attended, with the marks scored. '
                 '"No quest" = no result in the Quest sheet for that month.</div>')
        with r5b.container(border=True):
            html(ct("Undelivered", "WAYBILLS", flagged("undelivered")))
            und_v = col("undelivered")
            r_un = U.span(und_v)
            if r_un is None:
                nodata()
            else:
                lab = lab_of(r_un)
                und_w = U.cut(r_un, und_v)[0]
                cells = "".join(
                    f'<div class="dotsc"><div class="big-n">{U.fnum(und_w[j]) if und_w[j] is not None else "—"}</div>'
                    f'<div>{"waybills" if und_w[j] is not None else "No data"}</div><div>{lab[j]}</div></div>'
                    for j in range(len(lab)))
                html(f'<div class="dotsrow" style="margin-top:22px">{cells}</div>')
            html('<div class="note">Snapshot for the month it was taken (Undelivered sheet). Not in the snapshot = 0.</div>')

        # ------------------------------------------------------------- 03 review notes
        html('<div class="sec">03 · REVIEW NOTES</div>')
        n1, n2 = st.columns(2)
        with n1.container(border=True):
            ttl = "FIRST REVIEW" if v.first_review is None else \
                f"FIRST REVIEW · {v.first_review['date'].day} {v.first_review['date']:%b %Y}".upper()
            body = ("No review logged yet. Add it in the Reviews file." if v.first_review is None
                    else f"“{U.esc(v.first_review['remarks'])}”")
            html(f'<div class="lbl">{ttl}</div><div class="quote">{body}</div>')
        with n2.container(border=True):
            if v.n_reviews < 2:
                ttl, body = "LATEST REVIEW", "Monthly review remarks appear here once they are added to the Reviews file."
            else:
                ttl = f"LATEST REVIEW · {v.latest_review['date'].day} {v.latest_review['date']:%b %Y}".upper()
                body = f"“{U.esc(v.latest_review['remarks'])}”"
            html(f'<div class="lbl">{ttl}</div><div class="quote">{body}</div>')

# ----------------------------------------------------------------- Score Breakdown
HOW = lambda r: {  # noqa: E731
    "ontime": "On-time days ÷ working days",
    "half": f"Full marks at 0; −{r['zero_deduct']:.0%} of the marks per half day",
    "absent": f"Full marks at 0; −{r['zero_deduct']:.0%} of the marks per absent day",
    "lac": f"Calls ÷ ({r['lac_per_day']:g} × working days)",
    "quality": f"Quality events ÷ ({r['quality_per_day']:g} × working days)",
    "journeys": f"Journeys ÷ {r['journeys_per_month']:g}",
    "customers": f"Better of: customers met ÷ mapped, or visits ÷ ({r['visits_per_day']:g} × working days)",
    "branches": "Branch visits ÷ branches mapped",
    "pending": f"Full marks at 0; −{r['zero_deduct']:.0%} of the marks per pending task",
    "submission": f"Submission tasks ÷ {r['submission_per_month']:g}",
    "quest": "Qualified = full marks; otherwise 0",
    "esc": f"Full marks up to {r['esc_allowed']:g}; −{r['esc_deduct']:g} per escalation above {r['esc_allowed']:g}",
    "pickup": "This month ÷ last month (capped at full marks)",
    "appt": "This month ÷ last month (capped at full marks)",
    "undel": f"Full marks at 0; 0 marks at {r['undel_for_zero']:g} or more",
}

with tab_bd:
    if v is None:
        st.info("Pick a BDM on the Tracker tab first.")
    else:
        st.subheader("Score Breakdown")
        st.caption(f"{v.name} · Score set: {v.latest_row['set']} · marks earned in each month "
                   "(“–” = not part of the score that month, “no data” = no row for that month)")
        setname = v.latest_row["set"]
        how = HOW(rules)
        rows = []
        for key, label, grp in S.PARAMS:
            full = rules["marks"][key][setname] if setname in rules["marks"][key] else 0
            r_ = {"Group": grp, "Parameter": label, "Full marks": full}
            for i, m in enumerate(v.months):
                row = v.rows[i]
                val = "no data" if row is None else row[f"m_{key}"]
                r_[m.strftime("%b %Y")] = val if isinstance(val, str) else ("–" if pd.isna(val) else f"{val:.1f}")
            r_["How it is worked out"] = how[key]
            rows.append(r_)
        for lbl, c in (("Marks earned", "earned"), ("Marks counted that month", "counted"),
                       ("Performance score (out of 100)", "score")):
            r_ = {"Group": "", "Parameter": lbl, "Full marks": ""}
            for i, m in enumerate(v.months):
                row = v.rows[i]
                val = "no data" if row is None else row[c]
                r_[m.strftime("%b %Y")] = val if isinstance(val, str) else ("–" if pd.isna(val) else f"{val:.1f}")
            r_["How it is worked out"] = {"earned": "Sum of the marks above",
                                          "counted": "Full marks of the parameters that had data that month",
                                          "score": "Marks earned ÷ marks counted × 100"}[c]
            rows.append(r_)
        stretch(st.dataframe, pd.DataFrame(rows), hide_index=True)

# ----------------------------------------------------------------- All BDMs
with tab_all:
    st.subheader("All BDMs — performance score by month")
    st.caption("Score out of 100 for each month. Blank = no data or not scored that month. "
               "Filter by region, area, manager or role.")
    tbl = all_bdm_table_cached(monthly)
    tbl["Joined"] = tbl["Joined"].map(lambda x: (lambda t: "" if pd.isna(t) else f"{t.day} {t:%b %Y}")(S.parse_created(x)))
    f1, f2, f3, f4, f5 = st.columns(5)
    sel_reg = f1.multiselect("Region", sorted(tbl["Region"].unique()))
    sel_area = f2.multiselect("Area", sorted(tbl["Area"].unique()))
    sel_mgr = f3.multiselect("Manager", sorted(tbl["Manager"].unique()))
    sel_set = f4.multiselect("Score set", sorted(tbl["Score set"].unique()))
    txt = f5.text_input("Name / ID contains", key="all_search")
    t = tbl
    if sel_reg:
        t = t[t["Region"].isin(sel_reg)]
    if sel_area:
        t = t[t["Area"].isin(sel_area)]
    if sel_mgr:
        t = t[t["Manager"].isin(sel_mgr)]
    if sel_set:
        t = t[t["Score set"].isin(sel_set)]
    if txt.strip():
        t = t[t["BDM"].str.contains(txt.strip(), case=False, regex=False) | (t["AD ID"] == txt.strip())]
    mcols = [c for c in t.columns if re.match(r"^[A-Z][a-z]{2} \d{2}$", str(c))]
    chg = [c for c in t.columns if str(c).startswith("Change in")]

    def shade(x):
        if pd.isna(x):
            return ""
        a = max(0.0, min(1.0, x / 100))
        r_, g_, b_ = (int(235 - (235 - 22) * a), int(245 - (245 - 165) * a), int(236 - (236 - 30) * a))
        return f"background-color: rgb({r_},{g_},{b_}); color: {'#fff' if a > .6 else '#141414'}"

    def tint(x):
        if pd.isna(x) or x == 0:
            return ""
        return "color:#0E6B14;font-weight:700" if x > 0 else "color:#b3261e;font-weight:700"

    sty = t.style.format("{:.1f}", subset=mcols, na_rep="").format("{:+.1f}", subset=chg, na_rep="")
    mapper = getattr(sty, "map", None) or sty.applymap
    sty = mapper(shade, subset=mcols)
    if chg:
        sty = (getattr(sty, "map", None) or sty.applymap)(tint, subset=chg)
    st.caption(f"{len(t):,} BDMs shown of {len(tbl):,} listed")
    stretch(st.dataframe, sty, hide_index=True, height=560)
    d1, d2 = st.columns(2)
    d1.download_button("⬇ Download this table (Excel)", to_excel({"All BDMs": t}), "All_BDMs_scores.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    det = monthly.copy()
    det["month"] = det["month"].dt.strftime("%b %Y")
    keep = ["id", "name", "month", "designation", "set", "region", "area", "working"] + \
           [f"m_{k}" for k in S.PKEYS] + ["earned", "counted", "score"]
    det = det[keep].rename(columns={f"m_{k}": f"{lbl} (marks)" for k, lbl, _ in S.PARAMS})
    d2.download_button("⬇ Download every BDM-month with marks (Excel)", to_excel({"Monthly Scores": det}),
                       "Monthly_Scores.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ----------------------------------------------------------------- Score Rules
with tab_rules:
    st.subheader("Score Rules")
    st.caption("How each month's performance score is worked out. Change a number and every score in the "
               "dashboard recalculates. Scores are out of 100; no verdicts or bands are given.")
    st.button("↺ Reset to the workbook defaults", on_click=reset_rules)
    hdr = st.columns([2.4, 1.4, 1.2, 1.2])
    for c, t_ in zip(hdr, ["Parameter", "Group", "Territory Manager marks", "OST marks"]):
        c.markdown(f"**{t_}**")
    tot = {"tm": 0.0, "ost": 0.0}
    dflt = S.default_rules()
    for key, label, grp in S.PARAMS:
        cc = st.columns([2.4, 1.4, 1.2, 1.2])
        cc[0].write(label)
        cc[1].write(grp)
        for (setname, tag), c in zip(TAGS, cc[2:]):
            val = c.number_input(label, min_value=0.0, max_value=100.0, step=1.0,
                                 value=float(dflt["marks"][key][setname]), key=f"r_{key}_{tag}",
                                 label_visibility="collapsed")
            tot[tag] += val
    tc = st.columns([2.4, 1.4, 1.2, 1.2])
    tc[0].markdown("**Total**")
    tc[2].markdown(f"**{tot['tm']:g}**")
    tc[3].markdown(f"**{tot['ost']:g}**")
    if abs(tot["tm"] - 100) > 1e-9 or abs(tot["ost"] - 100) > 1e-9:
        st.warning("Marks do not add up to 100 — scores are still scaled to 100 from the marks counted.")
    st.markdown("#### Settings")
    sc_ = st.columns(3)
    for i, (k, label, step) in enumerate(SETTINGS):
        sc_[i % 3].number_input(label, min_value=0.0, step=step, value=float(dflt[k]), key=f"s_{k}")
    st.markdown(
        "**General rules**\n"
        "- Each month is scored on its own, from that month's row in the Data file.\n"
        "- Working days = Present + Half Day + Absent. Leave is not counted. Months with 0 working days are not scored.\n"
        "- No parameter can score above its full marks.\n"
        "- A parameter with no data that month is left out (shown as “–”) and the score is scaled to 100 from the marks that were counted.\n"
        "- Score set: OST designation → OST marks. Retail and Retail-Regional Head → not scored and not listed. "
        "Every other role → Territory Manager marks.\n"
        "- The BDM's latest month decides whether they are listed. If a role changes, each month is scored with that month's role.\n"
        "- Branches mapped comes from the Branch Mapping file (one count per BDM, used for every month).")

# ----------------------------------------------------------------- Data check
with tab_chk:
    st.subheader("Data check")
    for w in warns:
        st.warning(w)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Data rows", f"{len(data):,}")
    k2.metric("BDMs in data", f"{data['id'].nunique():,}")
    k3.metric("BDMs listed", f"{len(lst):,}")
    k4.metric("Months", f"{len(all_months)}")
    st.write("**Months in Data:** " + ", ".join(m.strftime("%b %Y") for m in all_months))
    und_m = sorted(und["month"].unique()) if len(und) else []
    q_m = sorted(quest["month"].unique()) if len(quest) else []
    st.write("**Undelivered snapshots:** " + (", ".join(pd.Timestamp(m).strftime("%b %Y") for m in und_m) or "none loaded")
             + f"  ({len(und):,} rows)")
    st.write("**Quest months:** " + (", ".join(pd.Timestamp(m).strftime("%b %Y") for m in q_m) or "none loaded")
             + f"  ({len(quest):,} rows)")
    missing_q = [m.strftime("%b %Y") for m in all_months if m not in set(q_m)]
    if missing_q:
        st.caption("Quest is left out of the score for: " + ", ".join(missing_q))
    missing_u = [m.strftime("%b %Y") for m in all_months if m not in set(und_m)]
    if missing_u:
        st.caption("Undelivered is left out of the score for: " + ", ".join(missing_u))
    if bmap is not None:
        st.write(f"**Branch Mapped (Data file):** {len(bmap):,} BDM-months with a value, each read from its own Data Month")
        st.caption("The Branches card uses these per-month values. The Branch Mapping file is still what the score uses.")
    else:
        st.write(f"**Branch Mapping:** {len(branches):,} BDMs with branches"
                 + f" · {int((~lst['id'].isin(branches.keys())).sum()):,} listed BDMs have none (Branches visited left out)")
        st.caption("No “Branch Mapped” column in the Data file, so the Branches card uses the Branch Mapping file.")
    st.write(f"**Reviews:** {len(reviews):,} logged")
    st.markdown("**Designations → score set**")
    ds = monthly.groupby(["designation", "set"]).size().reset_index(name="BDM-months")
    stretch(st.dataframe, ds, hide_index=True)