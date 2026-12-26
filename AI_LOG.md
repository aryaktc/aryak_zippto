# AI Log

Tracks what was generated, how it was verified, and every real mistake found. Nothing is invented.

## Phase 0 (Profile) & Phase 1 (Cleaning — M1)

### Generated
- `.gitignore`: ignores `data/raw/`, `dataset/`, local `data/clean/*.duckdb` working files, and Python caches so only `data/clean/orders.parquet` is committed.
- `requirements.txt`: pins `duckdb`, `pandas`, `scipy`, `matplotlib`, `pyarrow`, and `pytest`.
- `sql/01_clean.sql`: DuckDB SQL implementing Phase 1 steps 1–6 in order, plus `cleaning_waterfall` and `cleaning_order_check` audit tables.
- `analysis/run_pipeline.py`: executes `sql/01_clean.sql`, exports `data/clean/orders.parquet`, and prints the waterfall table and key diagnostics.
- `tests/test_checkpoints.py`: 10 pytest assertions verifying raw/UTC counts, city mapping, deduplication, test removal, status counts, order-of-operations equivalence, refund rollup integrity, nulls, and Parquet parity.
- `data/clean/orders.parquet`: cleaned delivered-orders table (316,981 rows, 12.6 MB).

### How It Was Checked
1. Ran a raw profiler script in DuckDB (`all_varchar=true`) across all 6 CSV files and `cost_sheet.json` to inspect inferred types, nulls, empty strings, distinct counts, low-cardinality values, and timestamp formats.
2. Verified cross-system duplicate pairs after UTC→IST conversion and city normalization: across all 3,702 duplicate `(order_id, status)` pairs, `created_at_ist`, normalized `city`, `gmv`, `discount`, `delivery_fee`, `promo_code`, `promised_minutes`, `customer_id`, `store_id`, `rider_id`, and `is_test` are identical.
3. Verified refund linkage and timing: all 10,005 deduplicated `REFUNDED` rows strip `-R` to an existing `DELIVERED` parent order (0 orphans), all carry `discount = 0` and `delivery_fee = 0`, and every refund timestamp is exactly 360 minutes (6 hours) after the parent order's IST timestamp.
4. Verified normalized city matches `stores.csv`, `customers.csv`, and `riders.csv` with 0 mismatches and 0 unmapped spellings.
5. Ran `python analysis/run_pipeline.py` and `python -m pytest -v tests/test_checkpoints.py`: all 10 tests passed in 0.63s and matched every specified checkpoint exactly.

### Real Mistakes / Issues Encountered
1. **Missing dependency (`duckdb`)**: Initial environment check raised `ModuleNotFoundError: No module named 'duckdb'`. First sandboxed `python -m pip install duckdb` failed with no matching distribution (no network in sandbox). Re-ran `pip install duckdb` with network access; installed `duckdb==2.0.1`.
2. **PowerShell inline quoting error**: An inline `python -c "..."` edge-case check failed with a PowerShell `ParserError` on single/double quote escaping inside `read_csv('data/raw/orders.csv', all_varchar=true, header=true)`. Fixed by running the check from a standalone Python file instead of inline quoting.
3. **Working DB ignore**: Initial `.gitignore` omitted `data/clean/*.duckdb`, which would have left the 78.9 MB rebuildable database untracked-dirty next to `orders.parquet`. Updated `.gitignore` to ignore `*.duckdb` and `*.duckdb.wal`.

## Phase 2 (Margin — M2) & Phase 3 (12 Business Questions — M3)

### Generated
- `sql/02_margin.sql`: loads cost constants from `cost_sheet.json` and `cost_rider_by_hour.csv` (no hardcoded constants), builds the 16 × 56 = 896 `store_night_calendar`, computes `orders_margin`, `store_cost_audit`, `margin_by_hour_band`, `margin_by_city_period`, `breakeven_summary`, `gmv_waterfall_night_vs_day`, and `margin_refund_sensitivity`.
- `sql/03_questions.sql`: loads `experiment_assignment.csv`, defines one named view (`q01_delivered_orders` through `q12_experiment_lift`) per question, and assembles `answer_table`.
- `analysis/run_pipeline.py`: extended to execute `01_clean.sql` → `02_margin.sql` → `03_questions.sql`, export `orders_margin` to `data/clean/orders.parquet`, print all Phase 2/3 tables, and generate `report/charts/m2_gmv_waterfall_night_vs_day.png`.
- `tests/test_checkpoints.py`: expanded from 10 to 26 tests covering the store-night calendar cost invariant (`2,060,800`), waterfall reconciliation, no night orders on non-night-enabled stores, and all 12 Q1–Q12 checkpoints.

### How It Was Checked
1. Executed `python analysis/run_pipeline.py` and verified all tables printed from DuckDB SQL directly.
2. Verified `allocated_store_cost + unallocated_store_cost = 2,060,800.00` (896 store-nights × ₹2,300; 0 empty store-nights in the historical window).
3. Verified all 12 business questions against checkpoints (all 12 matched exactly on the first run).
4. Visually inspected `report/charts/m2_gmv_waterfall_night_vs_day.png` via image read for label overlaps and formatting.
5. Ran `python -m pytest -v tests/test_checkpoints.py`: 26 passed in 1.63s.

### Real Mistakes / Issues Encountered
1. **Minor chart label sign (`−₹0.00`)**: Visual inspection of the initial waterfall chart showed Day's zero Store Cost bar formatted as `−₹0.00` instead of `₹0.00`. Fixed formatting in `analysis/run_pipeline.py` and regenerated the chart.

## Phase 4 (Experiment — M4)

### Generated
- `sql/04_experiment.sql`: customer-level table (`exp_customer_metrics`, 42,000 rows including zero-order users), `exp_city_balance`, `exp_night_orders`, `exp_night_economics_by_group`, `exp_customer_weekly_night` (weeks 9–16), `exp_customer_pooled_night` (9–10, 11–14, 15–16), and `exp_delivery_fee_check`.
- `analysis/experiment.py`: computes SRM chi-square, city chi-square, pre-launch covariate Welch t-tests, treatment effects (two-proportion z-test, Welch t-test with delta-method lift CIs, customer-clustered bootstrap with seed=42 and 4,000 resamples for night AOV), weekly & pooled novelty curves, and NIGHT15 promo balance check; exports `data/clean/exp_*.csv` and `report/charts/m4_novelty_curve.png`.
- Updated `analysis/run_pipeline.py` to execute `sql/04_experiment.sql`, and extended `tests/test_checkpoints.py` from 26 to 29 tests.

### How It Was Checked
1. Executed `python analysis/run_pipeline.py`, `python analysis/experiment.py`, and `python -m pytest -v tests/test_checkpoints.py`: 29 passed in 1.50s.
2. Verified treatment compliance (`exp_delivery_fee_check`): 100% of `free_delivery` night orders (15,754) have `delivery_fee = 0.0`, and 100% of `control` night orders (13,589) have `delivery_fee = 25.0`.
3. Verified all Phase 4 checkpoints: SRM 21,098 / 20,902 (p=0.3389), conversion 21.53% vs 21.18% (p=0.3773), night orders/user lift +14.85% (95% CI +9.99% to +19.72%), night CM/order before store cost ₹37.26 vs ₹61.99, night CM/user −30.96%, total CM/user −2.01% (p=0.0204), weekly lift fading from +36.57% (Wk 9) to −0.03% (Wk 16).
4. Visually inspected `report/charts/m4_novelty_curve.png` via image read.

### Real Mistakes / Issues Encountered
- None during statistical computation. Visual inspection of `m4_novelty_curve.png` caught two minor label polish items: text overlapped the vertical error-bar caps (moved labels above `lift_ci_high`) and Week 16 displayed `-0.0%` (formatted as `0.0%` when `abs(lift) < 0.05`). Also note one analytical nuance for the report: `NIGHT15` share *per night order* is balanced (18.01% vs 18.25%, p=0.6022), while `NIGHT15` *orders per assigned user* is higher in `free_delivery` (0.1345 vs 0.1186, p=0.0001) purely because free-delivery users placed 14.85% more night orders overall.

## Phase 5 (Looker Studio Dashboard Data — M5)

### Generated
- `analysis/export_looker.py`: exports four standalone UTF-8 CSVs under `dashboard/data/` (`looker_orders.csv` 38.26 MB / 316,981 rows, `sim_inputs.csv` 8 rows, `experiment_results.csv` 7 rows, `experiment_weekly.csv` 8 rows).
- `dashboard/BUILD_GUIDE.md`: step-by-step Looker Studio setup covering File Upload (no blending), exact calculated fields & default-aggregation resets, all 6 simulator parameters, the `selected = 1` chart filter, on-screen caveats (fixed repeat-rate flag since launch; fixed experiment results), and sharing as "Anyone on the internet with the link can view".
- `tests/test_checkpoints.py`: extended from 29 to 33 tests verifying file existence, <100 MB sizes, Overview scorecard parity against SQL, simulator default & 2-store profit checkpoints, and experiment CSV schemas.

### How It Was Checked
1. Ran `python analysis/export_looker.py`: verified file sizes (`looker_orders.csv` = 38.26 MB; others < 0.01 MB), Overview slice (`AOV=₹475.08`, `margin=−₹21.52`, `on-time=80.31%`, `repeat=85.72%`), and simulator checkpoints (default: Bengaluru +₹75,430, Mumbai −₹6,086, Gurugram −₹226,502, Hyderabad −₹210,871; 2 stores in GH: Gurugram +₹31,098, Hyderabad +₹46,729).
2. Ran `python -m pytest -v tests/test_checkpoints.py`: 33 passed.

### Real Mistakes / Issues Encountered
1. **Rounding drift in `looker_orders.csv` (`store_cost`)**: Our parity test failed on the first run because rounding per-order `store_cost` (e.g., `2300 / n`) to 2 decimal places across 29,343 night orders caused `SUM(store_cost)` to drift by **₹4.91** (`₹2,060,804.91` vs SQL `₹2,060,800.00`). Fixed by exporting `net_revenue`, `store_cost`, and `contribution` to 6 decimal places in `analysis/export_looker.py`, expanded the parity test to check `gmv`, `net_revenue`, `store_cost`, and `contribution`, and re-exported.
2. **Design note**: `breakeven_orders` in Looker Studio uses `AVG(p_store_cost / (avg_net_revenue - p_rider_cost - packaging))` across the 4 cities (unweighted city average) as specified, which closely tracks the order-weighted network break-even because unit contribution is nearly uniform across cities.

## Phase 6 (Forecast, Report & CFO Memo — M6, M7)

### Generated
- `analysis/forecast.py`: computes 4-store vs 2-store consolidation scenarios, minimum demand-retention kill-rule thresholds (control behaviour), on-time % kill floors (−5 pp), Weeks 9–10 launch-cohort retention (habit question), OLS weekly demand trend slopes (`scipy.stats.linregress`), and night vs day cancellation/refund risk tables; exports `data/clean/forecast_*.csv`, `report/charts/m6_breakeven_by_city.png`, and `report/charts/m6_habit_retention.png`.
- `analysis/build_reports.py`: pulls every figure dynamically from DuckDB SQL and Phase 4/6 CSV outputs (zero hand-typed numbers) to generate `report/report.md`, `report/report.pdf` (4 A4 pages), and `report/cfo_memo.pdf` (strictly 1 A4 page).
- `README.md`: complete repo overview, tech stack, reproduction steps, and Looker Studio publication note.

### How It Was Checked
1. Verified cancellation rates from `step4_no_test` (since launch, `DELIVERED + CANCELLED` denominator): night **4.10%** (`1,253 / 30,596`) vs day **2.49%** (`3,684 / 148,067`).
2. Verified 2-store consolidation kill-rule thresholds (`control` behaviour): Gurugram needs **89.23%** demand retained (baseline on-time 79.92% → kill floor 74.92%); Hyderabad needs **84.65%** (baseline on-time 80.08% → kill floor 75.08%).
3. Visually inspected all 5 rendered PDF pages (`cfo_memo.pdf` p.1 and `report.pdf` pp.1–4) plus both `m6_*.png` charts via image read.
4. Verified final `python -m pytest -v tests/test_checkpoints.py` passes all 33 assertions and removed temporary preview PNGs (`report/_previews/`).

### Real Mistakes / Issues Encountered
1. **Chart label collision (`m6_breakeven_by_city.png`)**: Initial render placed `45.0` directly on top of Bengaluru's red break-even dash marker (`46.6`). Moved bar labels inside the top of each bar in white bold text and regenerated.
2. **Initial PDF layout defects caught by visual inspection**:
   - `cfo_memo.pdf`: Evidence 2 right edge wrapped slightly past margin, `DECISION` second line sat tight to box border, and Week 16 displayed `-0.0%`. Fixed with `textwrap.fill(..., width=106)`, smaller decision font (`8.6`), and `0.0%` formatting.
   - `report.pdf` p.1: Long Q1–Q12 strings truncated with `…`. Fixed by wrapping full question and answer text inside taller rows with zero truncation.
   - `report.pdf` p.2: Last row of Refund Sensitivity table overlapped footer. Shifted waterfall image up slightly and tightened table row heights.
   - `report.pdf` p.3: Top intro paragraph and bottom limits line clipped past right page edge. Fixed with `textwrap.fill(..., width=108)`.

## Phase 7 (Bonuses 7A, 7B, 7C) & Phase 8 (Finish)

### Generated
- **7A:** `sql/05_day_behaviour.sql`, `analysis/day_behaviour.py`, `data/clean/bonus_7a_summary.csv`, `report/charts/bonus_7a_day_orders_weekly.png`.
- **7B:** Added 4-week same-weekday average daily forecast (`2026-11-23` to `2026-12-20`) + 2-week holdout backtest (`2026-11-09` to `2026-11-22`) inside `analysis/forecast.py`; exported `dashboard/data/forecast.csv` (336 rows), `data/clean/forecast_7b_backtest.csv`, and `report/charts/bonus_7b_forecast.png`. Added Page 4 (`Forecast`) instructions to `dashboard/BUILD_GUIDE.md`.
- **7C:** `app/chat_app.py` (read-only DuckDB SQL chat over committed clean files only, 1-SELECT validator, external access disabled, 200-row cap, 5s timeout, 15 Q/session cap, 5 saved example buttons), `app/requirements.txt`, `app/README_SECRETS.md`, `data/clean/answer_table.csv` (exported by `export_looker.py`), and `tests/test_chat.py` (15 tests).
- **Phase 8:** Added Bonus sections at the top of `README.md`, `report/report.md`, and `report/report.pdf` p.1; embedded `m6_breakeven_by_city.png` in `README.md`; added `.env` / `.streamlit/secrets.toml` to `.gitignore`.

### How It Was Checked
1. **7A checkpoint:** observational pre→post day-orders diff = **−0.0530** (95% CI `[−0.1141, +0.0081]`, p = 0.0889 — includes zero); randomised `free_delivery` effect on day orders/user = **+0.0326** (p = 0.2752). Chart visually inspected.
2. **7B backtest:** honest comparison showed **"repeat last week" baseline wins overall** (MAPE **8.10%** vs **8.35%** for 4-week weekday avg) because novelty decay lowered volume week-over-week; stated explicitly in code output, `BUILD_GUIDE.md`, `report.md`, and `README.md`. Chart visually inspected.
3. **7C chat tests:** `python -m pytest -v tests/test_chat.py` → **15/15 passed** (10 factual checkpoint queries, 5 saved example buttons, 3 unsafe inputs refused, 1 row-cap check).
4. **Phase 8 final audit:** rebuilt `report.md`/`report.pdf`, ran full `pytest -v` (**48/48 passed**), checked `requirements.txt` and confirmed no secrets/raw data are outside gitignored paths.

### Real Mistakes / Issues Encountered
- Initial `forecast.py` design needed careful unit alignment for `dashboard/data/forecast.csv` so `actual`, `forecast`, `low`, `high`, and `breakeven_orders` all share the same axis (**orders per store per night**, city daily ÷ 4). Resolved before export.
- Initial `report.pdf` p.1 Bonus callout box overlapped the subtitle line and overflowed on the right edge; lowered the box (`y=81.1`) and wrapped the bullet onto two lines, then re-inspected and confirmed clean.
- Note for Phase 8 clean install & public links: `pip install` into a separate venv cannot pull from PyPI inside the offline sandbox, and public Looker Studio / Streamlit Cloud links require manual deployment and incognito testing by the author.
