# Night Shift P&L: Should Zippto Keep the Lights On?

India AI Open, Round 2 — Data Analyst (Build) entry.

**Headline finding:** Night orders earn **₹48.71** before store cost but lose **₹21.52** after the ₹2,300/store/night fixed cost (actual **32.75** vs break-even **47.22** orders/store/night). **Decision:** keep night delivery, stop free delivery immediately, and run a 4-week test with **2 night stores instead of 4** in Gurugram and Hyderabad. Do not expand yet.

![Break-even orders per store per night by city](report/charts/m6_breakeven_by_city.png)

## Bonus (Phase 7)
- **7A — Day orders check (observational, not causal):** Night users vs others changed by **−0.0530 day orders/user** pre→post launch (95% CI **[−0.1141, +0.0081]**, p = 0.0889 — includes zero). Randomised free-delivery effect on day orders/user: **+0.0326** (p = 0.2752). See [bonus_7a_day_orders_weekly.png](report/charts/bonus_7a_day_orders_weekly.png) and [sql/05_day_behaviour.sql](sql/05_day_behaviour.sql).
- **7B — 4-week night demand forecast (23 Nov – 20 Dec 2026):** 4-week weekday avg backtest MAPE **8.35%** vs **"repeat last week" baseline 8.10%** (baseline wins slightly due to novelty decay). Data exported to [dashboard/data/forecast.csv](dashboard/data/forecast.csv). See [bonus_7b_forecast.png](report/charts/bonus_7b_forecast.png). *(Page 4 Forecast is omitted from the Looker Studio build.)*
- **7C — Ask the data (Streamlit chat):** Public read-only DuckDB SQL chat (`app/chat_app.py`) with 1-SELECT safety validation, external access disabled, 200-row cap, 5s timeout, 15 Q/session cap, and 5 saved example buttons. Test suite: **15/15 passed** (`tests/test_chat.py`).
  - **Live chat link:** *(paste public Streamlit Community Cloud URL after deploying `app/chat_app.py`)*

## Links & Key Deliverables
- **Looker Studio Dashboard (3 pages, view-only; Page 4 Forecast omitted):** https://datastudio.google.com/reporting/a261218e-272c-4521-b6aa-1e4acd8fcfe1
- **CFO Memo (1 page):** [report/cfo_memo.pdf](report/cfo_memo.pdf)
- **Full Report:** [report/report.pdf](report/report.pdf) · [report/report.md](report/report.md)
- **AI Log & Error Audit:** [AI_LOG.md](AI_LOG.md)
- **12 Business Questions Outputs (M3):** [sql/03_questions_output.md](sql/03_questions_output.md)
- **Remaining SQL Outputs (M1, M2, M4, 7A):** [sql/other_sql_outputs.md](sql/other_sql_outputs.md)
- **Ask the Data Chat App (Bonus 7C):** [app/chat_app.py](app/chat_app.py) *([local Streamlit app; deploy URL optional](https://aryaktc-aryak-zippto-appchat-app-yat436.streamlit.app/))*

## Executive Summary & Key Findings

| Metric | Night (00:00–04:00 IST) | Day (04:00–24:00 IST) | Context |
| :--- | :---: | :---: | :--- |
| **Delivered orders (since launch)** | 29,343 (16.89%) | 144,383 (83.11%) | 316,981 total over 16 weeks |
| **Average Order Value (GMV)** | ₹475.08 | ₹575.30 | Night basket is ~₹100 smaller |
| **On-time delivery %** | 80.31% | 66.58% | Lighter night traffic helps speed |
| **Refund rate (% of GMV)** | 2.72% | 1.81% | Higher night refund friction |
| **CM before store cost / order** | +₹48.71 | +₹97.17 | Unit economics are positive |
| **CM after store cost / order** | −₹21.52 | +₹97.17 | ₹2,300/store/night fixed cost (896 store-nights = ₹2,060,800) |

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

## Tech Stack
DuckDB SQL, Python (`pandas`, `numpy`, `scipy`, `matplotlib`, `pyarrow`, `pytest`, plus `streamlit`/`requests` for optional 7C chat app), and Looker Studio (free tier). No ML libraries. All business logic lives in `sql/*.sql`.

## Repository Layout
```text
data/raw/                     Raw CSV & JSON inputs (gitignored)
data/clean/orders.parquet     Cleaned + margin-enriched delivered orders (316,981 rows)
sql/
  01_clean.sql                M1: TZ -> City -> Dedup -> Test -> Refund rollup -> Delivered
  02_margin.sql               M2: Store-night calendar (896), margins, break-even, sensitivity
  03_questions.sql            M3: Named views q01..q12 + answer_table
  03_questions_output.md      Saved Markdown outputs for Q1–Q12
  04_experiment.sql           M4: Customer-level ITT tables (42,000), balance, novelty windows
  05_day_behaviour.sql        7A: Pre/post day orders (all 42,000 assigned users)
  other_sql_outputs.md        Saved Markdown outputs for 01, 02, 04, and 05 SQL tables
analysis/
  run_pipeline.py             Runs sql/01..04, exports orders.parquet, draws M2 waterfall
  experiment.py               SRM, Welch t, 2-prop z, cluster bootstrap, M4 novelty chart
  day_behaviour.py            7A observational & randomised day-order comparison + chart
  export_looker.py            Exports standalone CSVs (<100 MB) for Looker Studio & chat app
  forecast.py                 Habit retention, consolidation kill-rules, 7B forecast & backtest
  build_reports.py            Generates report.md, report.pdf (4 pp), cfo_memo.pdf (1 p)
app/
  chat_app.py                 7C: Read-only Streamlit SQL chat with 5 saved examples
  requirements.txt            Streamlit Cloud deployment dependencies
  README_SECRETS.md           Secrets setup reminder (no keys committed)
dashboard/
  BUILD_GUIDE.md              Menu-by-menu free Looker Studio guide (Pages 1–3 active; Page 4 omitted)
  data/*.csv                  looker_orders, sim_inputs, experiment_results, experiment_weekly, forecast
tests/
  test_checkpoints.py         33 pytest assertions across Phases 1–5
  test_chat.py                15 pytest assertions for 7C (10 Qs + 5 examples + 3 unsafe + row cap)
report/
  report.md, report.pdf, cfo_memo.pdf, charts/*.png
AI_LOG.md, requirements.txt, run_sql.py, run_remaining_sql.py
