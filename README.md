# Night Shift P&L: Should Zippto Keep the Lights On?

India AI Open, Round 2 — Data Analyst (Build) entry.

**Headline Finding:** Night orders (00:00–04:00 IST) earn **₹48.71** before store cost, but lose **₹21.52** per order after allocating the **₹2,300/store/night** fixed night store cost (actual **32.75** vs. break-even **47.22** orders/store/night across 896 store-nights).

**Decision:** **Keep night delivery, stop free delivery immediately, and run a 4-week test with 2 night stores instead of 4 in Gurugram and Hyderabad** (keeping 4 night stores in Bengaluru and Mumbai). Do not expand yet.

![Break-even orders per store per night by city](report/charts/m6_breakeven_by_city.png)

---

## Live Links & Key Deliverables

- **Looker Studio Dashboard (3 pages, view-only):** [https://datastudio.google.com/reporting/a261218e-272c-4521-b6aa-1e4acd8fcfe1](https://datastudio.google.com/reporting/a261218e-272c-4521-b6aa-1e4acd8fcfe1)
  - Includes **Overview**, **Unit Economics / Experiment**, and **Simulations** (validated at default `control` baseline: **−₹368,029** total profit, **30.48** orders/store-night, **37.08** break-even orders/store-night).
  - *Note:* Page 4 (**Forecast**, `forecast.csv`) is intentionally omitted from the live Looker Studio dashboard; the full forecast data and chart are included in the repository (`dashboard/data/forecast.csv` and `report/charts/bonus_7b_forecast.png`).
- **CFO Memo (1 page):** [report/cfo_memo.pdf](report/cfo_memo.pdf)
- **Full Analysis Report (4 pages):** [report/report.pdf](report/report.pdf) · [report/report.md](report/report.md)
- **12 Business Questions Outputs (M3):** [sql/03_questions_output.md](sql/03_questions_output.md)
- **Remaining SQL Outputs (M1, M2, M4, 7A):** [sql/other_sql_outputs.md](sql/other_sql_outputs.md)
- **AI Judgment & Error Audit (M7):** [AI_LOG.md](AI_LOG.md)
- **Ask the Data Chat App (Bonus 7C):** [app/chat_app.py](app/chat_app.py) *(local Streamlit app; deploy URL optional)*

---

## Executive Summary & Key Findings

| Metric | Night (00:00–04:00 IST) | Day (04:00–24:00 IST) | Context |
| :--- | :---: | :---: | :--- |
| **Delivered orders (since launch)** | 29,343 (16.89%) | 144,383 (83.11%) | 316,981 total over 16 weeks |
| **Average Order Value (GMV)** | ₹475.08 | ₹575.30 | Night basket is ~₹100 smaller |
| **On-time delivery %** | 80.31% | 66.58% | Lighter night traffic helps speed |
| **Refund rate (% of GMV)** | 2.72% | 1.81% | Higher night refund friction |
| **CM before store cost / order** | **+₹48.71** | **+₹97.17** | Unit economics are positive |
| **CM after store cost / order** | **−₹21.52** | **+₹97.17** | ₹2,300/store/night fixed cost (896 store-nights = ₹2,060,800) |

### 1. Free-Delivery Experiment (42,000 Assigned Users: 21,098 Free vs. 20,902 Control)
- **Randomisation checks pass:** SRM *p* = 0.3389, city balance *p* = 0.4925, pre-launch orders *p* = 0.8257. `NIGHT15` order share is balanced (18.01% vs. 18.25%, *p* = 0.6022).
- **Order lift & margin impact:** Night orders/user lifted **+14.85%** (0.7467 vs. 0.6501, *p* = 1.66e-10), conversion moved negligibly (21.53% vs. 21.18%, *p* = 0.377), AOV was flat (+0.21%, *p* = 0.711), **night CM/user dropped −30.96%** (₹27.82 vs. ₹40.30, *p* = 5.5e-48), and **total CM/user fell −2.01%** (*p* = 0.0204).
- **Novelty decay:** Weekly lift faded from **+36.6%** (Week 9) → **+12.0%** (Week 11) → **+7.5%** (Week 15) → **0.0%** (Week 16).
- **Break-even impact:** Free delivery raises required volume from **37.1 → 61.7 orders/store/night (+66%)**.

### 2. City-Level Footprint Recommendation (56 Nights, Control Behaviour, ₹25 Fee)

| City | Proposed Stores | 4-St O/SN | BE O/SN | 4-St Profit | Plan O/SN | Plan Profit | Min Demand Retention | On-Time Floor |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Bengaluru** | 4 stores (keep) | 42.6 | 37.2 | +₹75,430 | 42.6 | +₹75,430 | 43.6% | 75.3% |
| **Mumbai** | 4 stores (keep) | 36.7 | 37.1 | −₹6,086 | 36.7 | −₹6,086 | 50.6% | 75.7% |
| **Gurugram** | 2 stores (test) | 21.1 | 37.7 | −₹226,502 | 42.2 | +₹31,098 | 89.2% | 74.9% |
| **Hyderabad** | 2 stores (test) | 21.5 | 36.3 | −₹210,871 | 42.9 | +₹46,729 | 84.6% | 75.1% |
| **TOTAL** | **12 stores** | **30.5** | **37.1** | **−₹368,029** | **40.6** | **+₹147,171** | — | — |

**Kill Rule (4-Week Test):** Exit a test city if retained night demand drops below **90%** of control baseline, OR if night on-time % drops **>5 pp** below baseline (below **74.9%** in Gurugram or **75.1%** in Hyderabad).

---

## Evaluation Rubric Checklist

| Area | What Is Checked | Points | Status & Where to Find It |
| :--- | :--- | :---: | :--- |
| **Data quality (M1)** | Finds planted issues, fixes them correctly | 12 | ✅ **Complete** — [sql/01_clean.sql](sql/01_clean.sql), `cleaning_waterfall` & `cleaning_order_check` in [sql/other_sql_outputs.md](sql/other_sql_outputs.md), `report/report.pdf` §1 |
| **Unit economics (M2)** | Correct margin build-up, right conclusion | 18 | ✅ **Complete** — [sql/02_margin.sql](sql/02_margin.sql), `margin_by_hour_band`, `margin_by_city_period`, `breakeven_summary`, `margin_refund_sensitivity` in [sql/other_sql_outputs.md](sql/other_sql_outputs.md), `report/report.pdf` §3 |
| **12 questions (M3)** | Checked against answer key | 20 | ✅ **Complete** — [sql/03_questions.sql](sql/03_questions.sql) (`q01`–`q12`), saved outputs in [sql/03_questions_output.md](sql/03_questions_output.md), `report/report.pdf` §2 |
| **Experiment analysis (M4)** | Sound method, honest uncertainty | 20 | ✅ **Complete** — [sql/04_experiment.sql](sql/04_experiment.sql), [analysis/experiment.py](analysis/experiment.py), outputs in [sql/other_sql_outputs.md](sql/other_sql_outputs.md), `report/report.pdf` §4 |
| **Dashboard (M5)** | Correct numbers, useful filters | 12 | ✅ **Complete (3 pages)** — [Live Looker Studio Dashboard](https://datastudio.google.com/reporting/a261218e-272c-4521-b6aa-1e4acd8fcfe1) & [dashboard/BUILD_GUIDE.md](dashboard/BUILD_GUIDE.md) *(Page 4 Forecast omitted)* |
| **CFO memo (M6)** | Clear decision backed by evidence | 10 | ✅ **Complete** — [report/cfo_memo.pdf](report/cfo_memo.pdf) (1 page) |
| **AI judgment (M7)** | Specific and honest | 8 | ✅ **Complete** — [AI_LOG.md](AI_LOG.md) & `report/report.pdf` §5 (33/33 `pytest` assertions passing) |
| **Bonus (Phase 7)** | Any bonus analysis | +30 | ✅ **7A, 7B (code/data/chart), 7C (working local app)** — see Bonus section below |

---

## Bonus (Phase 7)

- **7A — Day orders check (observational, not causal):** Night users vs. others changed by **−0.0530 day orders/user** pre→post launch (95% CI **[−0.1141, +0.0081]**, *p* = 0.0889 — includes zero). Randomised free-delivery effect on day orders/user: **+0.0326** (*p* = 0.2752).
  - Files: [sql/05_day_behaviour.sql](sql/05_day_behaviour.sql), [analysis/day_behaviour.py](analysis/day_behaviour.py), [report/charts/bonus_7a_day_orders_weekly.png](report/charts/bonus_7a_day_orders_weekly.png).
- **7B — 4-week night demand forecast (23 Nov – 20 Dec 2026):** 4-week same-weekday average backtest MAPE **8.35%** vs. **"repeat last week" baseline 8.10%** (baseline wins slightly due to novelty decay).
  - Files: [analysis/forecast.py](analysis/forecast.py), [dashboard/data/forecast.csv](dashboard/data/forecast.csv), [report/charts/bonus_7b_forecast.png](report/charts/bonus_7b_forecast.png). *(Not published as Page 4 in Looker Studio.)*
- **7C — Ask the data (Streamlit chat):** Read-only DuckDB SQL chat with 1-SELECT safety validation, external access disabled, 200-row cap, 5s timeout, 15 Q/session cap, and 5 saved example buttons. **15/15 tests passed** (`tests/test_chat.py`).
  - Files: [app/chat_app.py](app/chat_app.py), [app/requirements.txt](app/requirements.txt), [app/README_SECRETS.md](app/README_SECRETS.md).

---

## Repository Structure (What Is Stored Where)

```text
accio_round_2/
├── data/
│   ├── raw/                        Raw CSV & JSON inputs (gitignored)
│   ├── clean/orders.parquet        Cleaned + margin-enriched delivered orders (316,981 rows)
│   └── zippto.duckdb               Local DuckDB database (gitignored via *.duckdb)
├── sql/
│   ├── 01_clean.sql                M1: TZ -> City -> Dedup -> Test -> Refund rollup -> Delivered
│   ├── 02_margin.sql               M2: Store-night calendar (896), margins, break-even, sensitivity
│   ├── 03_questions.sql            M3: Named views q01..q12 + answer_table
│   ├── 03_questions_output.md      Saved Markdown output tables for all 12 business questions
│   ├── 04_experiment.sql           M4: Customer-level ITT tables (42,000), balance, novelty windows
│   ├── 05_day_behaviour.sql        7A: Pre/post day orders (all 42,000 assigned users)
│   └── other_sql_outputs.md        Saved Markdown outputs for 01, 02, 04, and 05 SQL tables
├── analysis/
│   ├── run_pipeline.py             Runs sql/01..04, exports orders.parquet, draws M2 waterfall
│   ├── experiment.py               SRM, Welch t, 2-prop z, cluster bootstrap, M4 novelty chart
│   ├── day_behaviour.py            7A observational & randomised day-order comparison + chart
│   ├── export_looker.py            Exports standalone CSVs (<100 MB) for Looker Studio & chat app
│   ├── forecast.py                 Habit retention, consolidation kill-rules, 7B forecast & backtest
│   └── build_reports.py            Generates report.md, report.pdf (4 pp), cfo_memo.pdf (1 p)
├── app/
│   ├── chat_app.py                 7C: Read-only Streamlit SQL chat with 5 saved examples
│   ├── requirements.txt            Streamlit Cloud deployment dependencies
│   └── README_SECRETS.md           Secrets setup reminder (no keys committed)
├── dashboard/
│   ├── BUILD_GUIDE.md              Menu-by-menu Looker Studio setup guide
│   └── data/                       looker_orders, sim_inputs, experiment_results, experiment_weekly, forecast CSVs
├── report/
│   ├── cfo_memo.pdf                1-page executive CFO memorandum (M6)
│   ├── report.md                   Full analysis report (Markdown)
│   ├── report.pdf                  Full analysis report (4-page PDF)
│   └── charts/                     Generated PNG charts (m2, m4, m6, bonus_7a, bonus_7b)
├── tests/
│   ├── test_checkpoints.py         33 pytest assertions across Phases 1–5
│   └── test_chat.py                15 pytest assertions for 7C (10 Qs + 5 examples + 3 unsafe + row cap)
├── run_remaining_sql.py            Helper script to export M1/M2/M4/7A SQL outputs to sql/other_sql_outputs.md
├── AI_LOG.md                       AI assistance log, verification checks & caught bugs (M7)
├── requirements.txt                Core Python dependencies
└── README.md                       Project overview, rubric mapping & reproduction guide
