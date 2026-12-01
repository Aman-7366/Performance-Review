# BDM Performance Tracker – Streamlit

The Excel *Performance Review Tracker* rebuilt as a Streamlit app. Upload the raw files and the
dashboard, scores, charts and review notes are produced for you – no formulas to maintain.

## Run it

```bash
cd bdm_dashboard
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Files you upload (sidebar)

| # | File | What it needs |
|---|------|---------------|
| 1 | **Data** (required) | The monthly activity export – one row per BDM per month (`AD ID`, `Full Name`, `Designation`, `Data Month` like `Oct'26`, attendance, activity, customer, sales, waybill columns…). You can upload several Data files (e.g. one per month); they are combined. |
| 2 | **Undelivered** | `Data Month`, `Emp ID`, `Full`, `Part`, `Grand Total`. If your file has no month column the sidebar asks which month it is, so you can upload each month's snapshot separately. |
| 3 | **Branch Mapping** | Either the pivot (`User ID`, `Branches mapped`) or the raw sheet with one row per `User ID` + `Branch Name` – it is counted for you. |
| 4 | **Quest** | `Emp ID`, `Marks`, `Month`, `Result` (+ optional `Year`). Several files are combined. |
| 5 | **Reviews** (optional) | `AD ID`, `Review date`, `Remarks` – feeds *Review Notes*, the M1–M6 review cycle and the “FLAGGED” tags. |

Excel (.xlsx/.xlsm/.xls) or CSV both work. If you upload a whole workbook, the matching sheet
(`Data`, `Undelivered`, `Quest`, `Branches Mapped`, `Reviews`) is picked automatically, and header
rows that are not on row 1 are found for you.

**Shortcut:** put the files in a `data/` folder next to `app.py` (names starting with `data`,
`undelivered`, `quest`, `branch`, `review`) and they load automatically when nothing is uploaded.

## Tabs

* **Tracker** – search a name / Emp ID, pick From / To month (every month in the range is shown, however many the Data file has): profile card,
  score by month, sales funnel, customer portfolio, every review parameter month by month, review notes.
* **Score Breakdown** – marks earned per parameter and month for the selected BDM, with the rule used.
* **All BDMs** – every listed BDM × every month in the Data file, colour-scaled, change vs previous month, filters
  (region / area / manager / score set) and Excel downloads (including every BDM-month with all marks).
* **Score Rules** – all marks and settings from the workbook's *Score Rules* sheet; edit and everything recalculates.
* **Data check** – what was loaded, which months have no Quest / Undelivered, BDMs with no branches, row warnings.

## How scoring works

`scoring.py` is a line-by-line port of the workbook's *Monthly Scores*, *Helper* and *Chart Data* sheets
(Territory Manager vs OST marks, Retail not scored, parameters with no data left out and the score scaled to
100, pickup / appointment growth vs previous month, undelivered snapshot per month, Quest only for months that
have results, and so on). It was checked against the cached values in the original workbook: all 4,613
BDM-month scores and the selected-BDM Chart Data matched exactly.

## Project layout

```
app.py        Streamlit UI (tabs, sections, uploads)
scoring.py    scoring engine + data preparation (no Streamlit code – easy to test)
loaders.py    reading Excel/CSV uploads, finding sheets and header rows
ui.py         CSS theme, small HTML widgets and Plotly charts
```
