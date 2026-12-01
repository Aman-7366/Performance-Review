"""
Scoring engine - a faithful Python port of the 'Monthly Scores', 'Helper' and
'Chart Data' sheets of the BDM Performance Tracker workbook.
"""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------
# Rules (the 'Score Rules' sheet)
# --------------------------------------------------------------------------
PARAMS = [  # key, label, group
    ("ontime", "On-time days", "Work habits"),
    ("half", "Half days", "Work habits"),
    ("absent", "Absent days", "Work habits"),
    ("lac", "Log a Call", "Work habits"),
    ("quality", "Quality events", "Work habits"),
    ("journeys", "Journeys", "Work habits"),
    ("customers", "Customers visited", "Work habits"),
    ("branches", "Branches visited", "Work habits"),
    ("pending", "Pending general tasks", "Work habits"),
    ("submission", "Submission tasks completed", "Work habits"),
    ("quest", "Excellence Quest", "Work habits"),
    ("esc", "Waybill escalations", "Results"),
    ("pickup", "Pickup requests", "Results"),
    ("appt", "Appointment deliveries", "Results"),
    ("undel", "Undelivered", "Results"),
]
PKEYS = [p[0] for p in PARAMS]

DEFAULT_RULES = {
    "marks": {  # parameter -> {set: marks}
        "ontime": {"Territory Manager": 5, "OST": 10},
        "half": {"Territory Manager": 5, "OST": 5},
        "absent": {"Territory Manager": 5, "OST": 5},
        "lac": {"Territory Manager": 10, "OST": 20},
        "quality": {"Territory Manager": 5, "OST": 0},
        "journeys": {"Territory Manager": 5, "OST": 0},
        "customers": {"Territory Manager": 15, "OST": 0},
        "branches": {"Territory Manager": 5, "OST": 0},
        "pending": {"Territory Manager": 5, "OST": 15},
        "submission": {"Territory Manager": 5, "OST": 10},
        "quest": {"Territory Manager": 5, "OST": 5},
        "esc": {"Territory Manager": 10, "OST": 10},
        "pickup": {"Territory Manager": 10, "OST": 10},
        "appt": {"Territory Manager": 5, "OST": 5},
        "undel": {"Territory Manager": 5, "OST": 5},
    },
    "lac_per_day": 5,
    "quality_per_day": 3,
    "visits_per_day": 3,
    "journeys_per_month": 15,
    "submission_per_month": 15,
    "zero_deduct": 0.2,
    "esc_allowed": 5,
    "esc_deduct": 0.5,
    "undel_for_zero": 70,
}


def default_rules() -> dict:
    return deepcopy(DEFAULT_RULES)


# --------------------------------------------------------------------------
# Column handling for the Data sheet
# --------------------------------------------------------------------------
def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


# canonical name -> normalised header text found in the Data sheet
DATA_COLS = {
    "region": "region",
    "area": "area",
    "name": "fullname",
    "id": "adid",
    "territory": "territoryname",
    "designation": "designation",
    "manager": "manager",
    "created": "createddate",
    "month_raw": "datamonth",
    "present": "present",
    "absent": "absent",
    "leave": "leave",
    "half": "halfday",
    "ontime": "ontimepresentdays",
    "journeys": "journeycreated",
    "visits": "physicalevents",          # customer visits
    "quality": "qualityevents",
    "branch_visits": "branchvisits",
    "lac": "logacall",
    "pending": "pendinggeneraltask",
    "submission": "submissiontaskcompleted",
    "leads_pending": "leadspendingmorethan1months",
    "leads": "leadscreated",
    "opps": "opportunitycreated",
    "won": "closedwonopportunity",
    "cust_mapped": "noofcustomersmapped",
    "cust_met": "noofcustomersmeetingdone",
    "sales_met": "salesinlacsmeetingdone",
    "sales_notmet": "salesinlacsmeetingnotdone",
    "esc": "waybillesclations",
    "appt": "appointmentdeliverydashboard",
    "waybills": "waybillcount",
    "pickup": "pickuprequest",
    "gross": "grosssales",
}
OPTIONAL_COLS = {"leave", "created", "territory", "leads_pending", "leads", "opps",
                 "won", "sales_met", "sales_notmet", "gross", "waybills", "manager",
                 "area", "region"}
NUMERIC = [c for c in DATA_COLS if c not in
           ("region", "area", "name", "id", "territory", "designation",
            "manager", "created", "month_raw")]

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def parse_month(v):
    """'Jun'26', Timestamp, 'June 2026', 'Jun-26' ... -> first of month (Timestamp) or NaT."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return pd.NaT
    if isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "year"):
        t = pd.Timestamp(v)
        return pd.Timestamp(t.year, t.month, 1)
    m = re.search(r"([A-Za-z]{3})[A-Za-z]*\W*(\d{2,4})", str(v).strip())
    if not m or m.group(1).lower() not in MONTHS:
        return pd.NaT
    yr = int(m.group(2))
    yr = yr + 2000 if yr < 100 else yr
    return pd.Timestamp(yr, MONTHS.index(m.group(1).lower()) + 1, 1)


def month_name_to_num(v):
    m = re.match(r"\s*([A-Za-z]{3})", str(v))
    if m and m.group(1).lower() in MONTHS:
        return MONTHS.index(m.group(1).lower()) + 1
    return None


def clean_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Drop empty / unnamed columns and rows."""
    df = df.copy()
    df = df.loc[:, [c for c in df.columns if not str(c).startswith("Unnamed")
                    and not (isinstance(c, float) and np.isnan(c))]]
    return df.dropna(how="all")


def prepare_data(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Rename to canonical columns, parse months, numeric-ise. Returns (df, warnings)."""
    raw = clean_frame(raw)
    lookup = {_norm(c): c for c in raw.columns}
    missing, rename = [], {}
    for canon, nrm in DATA_COLS.items():
        if nrm in lookup:
            rename[lookup[nrm]] = canon
        elif canon not in OPTIONAL_COLS:
            missing.append(canon)
    if missing:
        names = ", ".join(f"'{DATA_COLS[m]}'" for m in missing)
        raise ValueError(f"The Data file is missing required column(s): {names}")
    df = raw.rename(columns=rename)[list(rename.values())].copy()
    for c in DATA_COLS:
        if c not in df.columns:
            df[c] = np.nan if c in NUMERIC else ""
    warns = []
    df = df[df["id"].notna()].copy()
    df["id"] = pd.to_numeric(df["id"], errors="coerce")
    df = df[df["id"].notna()]
    df["id"] = df["id"].astype("int64").astype(str)
    df["month"] = df["month_raw"].map(parse_month)
    bad = df["month"].isna().sum()
    if bad:
        warns.append(f"{bad} Data row(s) have an unreadable 'Data Month' and were ignored.")
        df = df[df["month"].notna()]
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    for c in ("region", "area", "name", "territory", "designation", "manager"):
        df[c] = df[c].fillna("").astype(str).str.strip()
    dup = df.duplicated(["id", "month"], keep="first")
    if dup.any():
        warns.append(f"{int(dup.sum())} duplicate (AD ID, month) row(s) found - the first one is used.")
        df = df[~dup]
    return df.reset_index(drop=True), warns


def prepare_undelivered(raw: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["id", "month", "total"]
    if raw is None or raw.empty:
        return pd.DataFrame(columns=cols)
    raw = clean_frame(raw)
    n = {_norm(c): c for c in raw.columns}
    mcol = n.get("datamonth") or raw.columns[0]
    icol = n.get("empid") or raw.columns[1]
    tcol = n.get("grandtotal")
    if tcol is None:
        full, part = n.get("full"), n.get("part")
        tot = raw[full].apply(pd.to_numeric, errors="coerce").fillna(0) + \
              raw[part].apply(pd.to_numeric, errors="coerce").fillna(0)
    else:
        tot = pd.to_numeric(raw[tcol], errors="coerce").fillna(0)
    out = pd.DataFrame({"id": pd.to_numeric(raw[icol], errors="coerce"),
                        "month": raw[mcol].map(parse_month), "total": tot})
    out = out.dropna(subset=["id", "month"])
    out["id"] = out["id"].astype("int64").astype(str)
    return out


def prepare_quest(raw: pd.DataFrame | None, latest_month: pd.Timestamp) -> pd.DataFrame:
    cols = ["id", "month", "result", "marks"]
    if raw is None or raw.empty:
        return pd.DataFrame(columns=cols)
    raw = clean_frame(raw)
    n = {_norm(c): c for c in raw.columns}
    idc, mc, rc = n.get("empid"), n.get("month"), n.get("result")
    if not (idc and mc and rc):
        raise ValueError("Quest file needs columns: Emp ID, Marks, Month, Result (and optional Year).")
    yc, kc = n.get("year"), n.get("marks")
    rows = []
    for _, r in raw.iterrows():
        try:
            eid = str(int(float(r[idc])))
        except Exception:
            continue
        mv = r[mc]
        if hasattr(mv, "year"):
            mdate = pd.Timestamp(mv.year, mv.month, 1)
        else:
            mn = month_name_to_num(mv)
            if mn is None:
                continue
            yr = None
            if yc is not None and pd.notna(r[yc]) and float(r[yc]) > 0:
                yr = int(float(r[yc]))
            else:  # same assumption as the workbook: year of the latest data month
                yr = latest_month.year - (1 if mn > latest_month.month else 0)
            mdate = pd.Timestamp(yr, mn, 1)
        marks = np.nan
        if kc is not None and pd.notna(r[kc]):
            v = r[kc]
            try:
                marks = float(str(v).replace("%", "")) / (100 if "%" in str(v) else 1)
            except Exception:
                pass
        rows.append((eid, mdate, str(r[rc]).strip(), marks))
    return pd.DataFrame(rows, columns=cols).drop_duplicates(["id", "month"], keep="first")


def prepare_branches(raw: pd.DataFrame | None) -> dict[str, int]:
    if raw is None or raw.empty:
        return {}
    raw = clean_frame(raw)
    n = {_norm(c): c for c in raw.columns}
    idc = n.get("userid") or raw.columns[0]
    cc = n.get("branchesmapped") or raw.columns[1]
    out = {}
    for a, b in zip(raw[idc], raw[cc]):
        try:
            out.setdefault(str(int(float(a))), int(float(b)))
        except Exception:
            pass
    return out


def prepare_reviews(raw: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["id", "date", "remarks", "no"]
    if raw is None or raw.empty:
        return pd.DataFrame(columns=cols)
    raw = clean_frame(raw)
    n = {_norm(c): c for c in raw.columns}
    idc = n.get("adid") or raw.columns[0]
    dc = n.get("reviewdate") or raw.columns[1]
    rc = n.get("remarks") or raw.columns[2]
    out = pd.DataFrame({"id": pd.to_numeric(raw[idc], errors="coerce"),
                        "date": pd.to_datetime(raw[dc], errors="coerce", dayfirst=True),
                        "remarks": raw[rc].fillna("").astype(str)})
    out = out.dropna(subset=["id", "date"])
    out["id"] = out["id"].astype("int64").astype(str)
    out = out.sort_values(["id", "date"], kind="stable")
    out["no"] = out.groupby("id").cumcount() + 1
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------
# Monthly scores
# --------------------------------------------------------------------------
def _round1(x):
    # round-half-up like Excel (the inner round() absorbs float noise such as 512.4999999)
    return np.floor(np.round(np.asarray(x, dtype=float) * 10, 8) + 0.5) / 10


def compute_monthly(data: pd.DataFrame, undel: pd.DataFrame, quest: pd.DataFrame,
                    branches: dict, rules: dict) -> pd.DataFrame:
    d = data.copy()
    d["set"] = np.where(d["designation"].str.lower().str.startswith("retail"), "Not scored",
                np.where(d["designation"].str.lower().str.startswith("ost"), "OST",
                         "Territory Manager"))
    d["working"] = d["present"] + d["half"] + d["absent"]
    d["scored"] = (d["set"] != "Not scored") & (d["working"] > 0)
    is_ost = (d["set"] == "OST").to_numpy()

    def mk(key):
        m = rules["marks"][key]
        return np.where(is_ost, m["OST"], m["Territory Manager"]).astype(float)

    W = d["working"].to_numpy(float)
    Wsafe = np.where(W > 0, W, np.nan)
    sc = d["scored"].to_numpy()
    nan = np.nan
    ZD = rules["zero_deduct"]

    # previous-month lookups
    key = d[["id", "month"]].copy()
    key["prev"] = (key["month"].dt.to_period("M") - 1).dt.to_timestamp()
    look = d[["id", "month", "pickup", "appt"]].rename(
        columns={"month": "prev", "pickup": "p_pickup", "appt": "p_appt"})
    key = key.merge(look, on=["id", "prev"], how="left")
    has_prev = key["p_pickup"].notna().to_numpy()
    p_pick, p_appt = key["p_pickup"].to_numpy(float), key["p_appt"].to_numpy(float)

    # branches, quest, undelivered
    d["branches_mapped"] = d["id"].map(branches).fillna(0).astype(int)
    q = quest.set_index(["id", "month"])["result"].to_dict() if len(quest) else {}
    d["quest_result"] = [q.get((i, m), "") for i, m in zip(d["id"], d["month"])]
    und_months = set(undel["month"]) if len(undel) else set()
    und_sum = undel.groupby(["id", "month"])["total"].sum().to_dict() if len(undel) else {}
    d["undelivered"] = [und_sum.get((i, m), 0.0) if m in und_months else np.nan
                        for i, m in zip(d["id"], d["month"])]

    def where(mask, vals):
        return np.where(mask, vals, nan)

    m = {}
    m["ontime"] = where(sc, np.minimum(1, d["ontime"] / Wsafe) * mk("ontime"))
    m["half"] = where(sc, np.maximum(0, 1 - ZD * d["half"]) * mk("half"))
    m["absent"] = where(sc, np.maximum(0, 1 - ZD * d["absent"]) * mk("absent"))
    m["lac"] = where(sc, np.minimum(1, d["lac"] / (rules["lac_per_day"] * Wsafe)) * mk("lac"))
    m["quality"] = where(sc & (mk("quality") > 0),
                         np.minimum(1, d["quality"] / (rules["quality_per_day"] * Wsafe)) * mk("quality"))
    m["journeys"] = where(sc & (mk("journeys") > 0),
                          np.minimum(1, d["journeys"] / rules["journeys_per_month"]) * mk("journeys"))
    met_share = np.where(d["cust_mapped"] > 0, d["cust_met"] / d["cust_mapped"].replace(0, np.nan), 0)
    met_share = np.nan_to_num(met_share)
    vis_share = d["visits"] / (rules["visits_per_day"] * Wsafe)
    m["customers"] = where(sc & (mk("customers") > 0),
                           np.minimum(1, np.fmax(met_share, vis_share)) * mk("customers"))
    bm = d["branches_mapped"].to_numpy(float)
    m["branches"] = where(sc & (mk("branches") > 0) & (bm > 0),
                          np.minimum(1, d["branch_visits"] / np.where(bm > 0, bm, np.nan)) * mk("branches"))
    m["pending"] = where(sc, np.maximum(0, 1 - ZD * d["pending"]) * mk("pending"))
    m["submission"] = where(sc, np.minimum(1, d["submission"] / rules["submission_per_month"]) * mk("submission"))
    m["quest"] = where(sc & (d["quest_result"] != ""),
                       (d["quest_result"].str.strip() == "Qualified").astype(float) * mk("quest"))
    m["esc"] = where(sc, np.maximum(0, mk("esc") - rules["esc_deduct"] *
                                    np.maximum(0, d["esc"] - rules["esc_allowed"])))

    def growth(cur, prev, marks):
        r = np.where(prev == 0, np.where(cur > 0, 1.0, 0.0),
                     np.minimum(1, cur / np.where(prev == 0, np.nan, prev)))
        return where(sc & has_prev, r * marks)

    m["pickup"] = growth(d["pickup"].to_numpy(float), p_pick, mk("pickup"))
    m["appt"] = growth(d["appt"].to_numpy(float), p_appt, mk("appt"))
    und = d["undelivered"].to_numpy(float)
    m["undel"] = where(sc & ~np.isnan(und),
                       np.maximum(0, 1 - und / rules["undel_for_zero"]) * mk("undel"))

    M = pd.DataFrame(m)[PKEYS]
    full = np.column_stack([mk(k) for k in PKEYS])
    earned = M.sum(axis=1, min_count=1).to_numpy(float)
    counted = np.where(M.notna().to_numpy(), full, 0).sum(axis=1)
    score = np.where(sc & (counted > 0), _round1(earned / np.where(counted > 0, counted, np.nan) * 100), nan)

    out = d.copy()
    for k in PKEYS:
        out[f"m_{k}"] = M[k].to_numpy()
    out["earned"] = np.where(sc, np.nan_to_num(earned), nan)
    out["counted"] = np.where(sc, counted, nan)
    out["score"] = score

    # BDM-month number and "listed" flag (latest month decides)
    out = out.sort_values(["id", "month"]).reset_index(drop=True)
    out["month_no"] = out.groupby("id").cumcount() + 1
    out["n_months"] = out.groupby("id")["month"].transform("size")
    out["listed"] = (out["month_no"] == out["n_months"]) & (out["set"] != "Not scored")
    return out


# --------------------------------------------------------------------------
# Selected-BDM view (the 'Chart Data' sheet)
# --------------------------------------------------------------------------
@dataclass
class BDMView:
    id: str
    name: str
    months: list  # every month in the chosen From/To range (as many as the data has)
    rows: list    # DataFrame row (Series) or None per month
    latest_row: pd.Series
    first_month: pd.Timestamp
    last_month: pd.Timestamp
    first_review: pd.Series | None = None
    latest_review: pd.Series | None = None
    n_reviews: int = 0
    review_month: pd.Timestamp | None = None
    review_cycle: int = 0
    extra: dict = field(default_factory=dict)

    def series(self, col):
        return [None if r is None else r[col] for r in self.rows]

    @property
    def labels(self):
        multi = len({m.year for m in self.months}) > 1      # add the year once the view crosses a year
        return [m.strftime("%b %y" if multi else "%b") for m in self.months]


def build_view(monthly: pd.DataFrame, reviews: pd.DataFrame, bdm_id: str,
               from_month=None, to_month=None) -> BDMView | None:
    b = monthly[monthly["id"] == bdm_id].sort_values("month")
    if b.empty:
        return None
    latest_month = monthly["month"].max()
    bdm_first, bdm_last = b["month"].min(), b["month"].max()
    to_m = to_month if to_month is not None else latest_month
    from_m = from_month if from_month is not None else pd.Timestamp(1900, 1, 1)
    end = min(to_m, bdm_last)
    start = max(from_m, bdm_first)          # no fixed window: every month in the chosen range
    months = []
    cur = start
    while cur <= end:
        months.append(cur)
        cur = cur + pd.DateOffset(months=1)
    by_month = {r["month"]: r for _, r in b.iterrows()}
    rows = [by_month.get(m) for m in months]
    rv = reviews[reviews["id"] == bdm_id].sort_values("no") if len(reviews) else reviews
    first_rv = rv.iloc[0] if len(rv) else None
    last_rv = rv.iloc[-1] if len(rv) else None
    rmonth = pd.Timestamp(first_rv["date"].year, first_rv["date"].month, 1) if first_rv is not None else None
    cycle = 0
    if rmonth is not None:
        cycle = max(0, min(6, (end.year - rmonth.year) * 12 + end.month - rmonth.month + 1))
    return BDMView(id=bdm_id, name=b.iloc[-1]["name"], months=months, rows=rows,
                   latest_row=b.iloc[-1], first_month=bdm_first, last_month=bdm_last,
                   first_review=first_rv, latest_review=last_rv, n_reviews=len(rv),
                   review_month=rmonth, review_cycle=cycle)


def listed_bdms(monthly: pd.DataFrame) -> pd.DataFrame:
    l = monthly[monthly["listed"]].copy()
    l["sort"] = l["name"].str.casefold()
    return l.sort_values("sort").reset_index(drop=True)


def all_bdm_table(monthly: pd.DataFrame, n_months: int | None = None) -> pd.DataFrame:
    latest = monthly["month"].max()
    earliest = monthly["month"].min()
    first = earliest if n_months is None else max(earliest, latest - pd.DateOffset(months=n_months - 1))
    months = []
    cur = first
    while cur <= latest:
        months.append(cur)
        cur = cur + pd.DateOffset(months=1)
    lst = listed_bdms(monthly)
    piv = monthly.pivot_table(index="id", columns="month", values="score", aggfunc="first")
    out = lst[["name", "id", "designation", "set", "region", "area", "territory", "manager", "created"]].copy()
    out.columns = ["BDM", "AD ID", "Designation", "Score set", "Region", "Area", "Territory", "Manager", "Joined"]
    for m in months:
        out[m.strftime("%b %y")] = out["AD ID"].map(piv[m] if m in piv.columns else {})
    if len(months) >= 2:
        a, b = out[months[-1].strftime("%b %y")], out[months[-2].strftime("%b %y")]
        out[f"Change in {months[-1].strftime('%b %y')} vs previous month"] = (a - b).round(1)
    out.insert(0, "#", range(1, len(out) + 1))
    return out


def strip_id(name: str) -> str:
    """'Abhijeet Baraskar-14560' -> 'Abhijeet Baraskar'."""
    m = re.match(r"^(.*)-\s*\d+\s*$", str(name))
    return m.group(1).strip() if m else str(name)


def parse_created(v):
    if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() in ("", "0", "nan"):
        return pd.NaT
    if hasattr(v, "year"):
        return pd.Timestamp(v)
    return pd.to_datetime(str(v), dayfirst=True, errors="coerce")
