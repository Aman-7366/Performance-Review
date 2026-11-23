"""Reading the uploaded files (xlsx / xls / csv), whatever sheet or header row they use."""
from __future__ import annotations

import io
import os
import re

import pandas as pd

# what each file kind looks like
SHEET_HINTS = {
    "data": ["data"],
    "undelivered": ["undelivered"],
    "quest": ["quest", "excellence quest"],
    "branches": ["branches mapped", "branch mapping", "branch"],
    "reviews": ["reviews", "review"],
}
HEADER_TOKENS = {  # a header row must contain one of these (after normalising)
    "data": ["adid"],
    "undelivered": ["empid"],
    "quest": ["empid"],
    "branches": ["userid"],
    "reviews": ["adid"],
}


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


class LocalFile:
    """Makes a file on disk look like a Streamlit UploadedFile."""

    def __init__(self, path: str):
        self.name = os.path.basename(path)
        with open(path, "rb") as fh:
            self._b = fh.read()

    def getvalue(self) -> bytes:
        return self._b


def local_files(kind: str, folder: str = "data") -> list[LocalFile]:
    """Files in ./data whose name starts with the kind (e.g. data*.xlsx, quest*.csv)."""
    if not os.path.isdir(folder):
        return []
    prefixes = {"data": ["data"], "undelivered": ["undelivered"], "quest": ["quest"],
                "branches": ["branch"], "reviews": ["review"]}[kind]
    out = []
    for f in sorted(os.listdir(folder)):
        if f.startswith("~$") or not f.lower().endswith((".xlsx", ".xlsm", ".xls", ".csv")):
            continue
        if any(f.lower().startswith(p) for p in prefixes):
            out.append(LocalFile(os.path.join(folder, f)))
    return out


def _pick_sheet(xl: pd.ExcelFile, kind: str) -> str:
    names = xl.sheet_names
    low = {n.lower().strip(): n for n in names}
    for h in SHEET_HINTS[kind]:
        if h in low:
            return low[h]
    for h in SHEET_HINTS[kind]:
        for k, n in low.items():
            if h in k:
                return n
    return names[0]


def _with_header(raw: pd.DataFrame, kind: str) -> pd.DataFrame:
    """raw was read with header=None; find the header row and promote it."""
    tokens = HEADER_TOKENS[kind]
    for i in range(min(len(raw), 15)):
        cells = [_norm(c) for c in raw.iloc[i].tolist()]
        if any(t in cells for t in tokens):
            df = raw.iloc[i + 1:].copy()
            df.columns = [str(c).strip() if pd.notna(c) else f"Unnamed: {j}"
                          for j, c in enumerate(raw.iloc[i].tolist())]
            return df.reset_index(drop=True)
    raise ValueError(f"Could not find the header row (a column like '{tokens[0]}') in the {kind} file.")


def read_table(file, kind: str) -> pd.DataFrame:
    """Read one uploaded file into a DataFrame with a proper header."""
    name = file.name.lower()
    buf = io.BytesIO(file.getvalue())
    if name.endswith(".csv"):
        raw = pd.read_csv(buf, header=None, dtype=object, encoding_errors="replace")
    else:
        xl = pd.ExcelFile(buf)
        raw = xl.parse(_pick_sheet(xl, kind), header=None, dtype=object)
    df = _with_header(raw, kind)
    # types come back as 'object'; let pandas infer numbers/dates again
    return df.infer_objects()


def has_month_column(df: pd.DataFrame) -> bool:
    return any(_norm(c) in ("datamonth", "month") for c in df.columns)


def branches_from_raw(df: pd.DataFrame) -> pd.DataFrame:
    """Accept either the pivot (User ID, Branches mapped) or the raw BRANCH MAPPING sheet
    (one row per User ID + Branch Name) and return the pivot."""
    cols = {_norm(c): c for c in df.columns}
    if "branchesmapped" in cols:
        return df
    if "userid" in cols:
        uid = cols["userid"]
        g = df.dropna(subset=[uid]).groupby(uid).size().reset_index(name="Branches mapped")
        g.columns = ["User ID", "Branches mapped"]
        return g
    raise ValueError("Branch file needs a 'User ID' column (and optionally 'Branches mapped').")
