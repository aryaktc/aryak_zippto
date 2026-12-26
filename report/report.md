# Night Shift P&L: Should Zippto Keep the Lights On?

*All numbers in this report are generated programmatically from DuckDB SQL (`sql/*.sql`) and Python statistical outputs (`analysis/*.py`). Zero results are typed by hand.*

## Bonus (Phase 7 — No Code Required to Inspect)

- **7A — Do night users order more during the day?** Observational difference in pre→post change (`night_users` vs others, n = 42,000 assigned users, zeros included): **-0.0530 day orders/user** (95% CI **[-0.1141, +0.0081]**, p = 0.0889 — includes zero; observational, **not causal**). Randomised free-delivery effect on day orders/user: **+0.0326** (95% CI **[-0.0260, +0.0912]**, p = 0.2752). Chart: [bonus_7a_day_orders_weekly.png](charts/bonus_7a_day_orders_weekly.png).
- **7B — 4-week night demand forecast (23 Nov – 20 Dec 2026):** 4-week same-weekday average backtested on the last 2 weeks gives overall MAPE **8.35%** vs **"repeat last week" baseline 8.10%** — **the baseline wins slightly** because novelty decay pulled volume downward week-over-week. Assumes current fee experiment and 4 night stores/city continue. Output: `dashboard/data/forecast.csv` (Looker Studio Page 4: **Forecast** — *[paste public dashboard URL]*). Chart: [bonus_7b_forecast.png](charts/bonus_7b_forecast.png).
- **7C — Ask the data (Streamlit chat):** Public read-only DuckDB SQL assistant (`app/chat_app.py`) with 1-SELECT validation, external file access disabled, 200-row cap, 5s timeout, 15 Q/session cap, and 5 saved example buttons. Test suite (`tests/test_chat.py`): **15/15 passed** (10 checkpoint Qs + 5 saved examples + 3 unsafe inputs refused + row cap). Live app: *[paste public Streamlit Cloud URL]*.

---

## Executive Summary

**Unifying metric — break-even orders per store per night:** Every night-enabled store incurs **₹2,300/night** in fixed operating cost. Across all 16 night-enabled stores since launch (28 Sep – 22 Nov 2026; 56 nights), night orders earn **₹48.71** per order *before* store cost — meaning each store needs **47.22 orders/night** to break even. Actual volume is **32.75 orders/store/night**, turning a pre-store-cost profit of **₹1,429,287** into a net loss of **−₹631,513** (−₹21.52/order).

**Decision:** **Keep night delivery, stop free delivery, and run a 4-week test consolidating Gurugram and Hyderabad from 4 night stores to 2.** Do not expand yet. Under control-group behaviour (charging the ₹25 night delivery fee), network profit swings from **−₹368,029** to **₹147,171** over 56 nights with 100% demand retained — and stays profitable even at 90% demand retention in both test cities.

---

## 1. Data Quality & Cleaning (M1)

Raw data covers 16 weeks (3 Aug – 22 Nov 2026) across `orders.csv` (**340,249** rows) and 5 dimension/cost files. Four real-world defects required sequential cleaning in `sql/01_clean.sql`:

1. **Mixed time zones:** All **102,224** `legacy_pos` rows end in `Z` (UTC) and were shifted +5h30m to IST; `app` rows were already IST. `created_at_raw` is preserved.
2. **City spellings:** 13 raw variants trimmed, lowercased, and mapped to 4 canonical cities (0 unmapped, 0 mismatches vs `stores.csv`, `customers.csv`, and `riders.csv`).
3. **Cross-system duplicates:** Exact full-row matching caught only **1,133** duplicates. Deduplicating on `(order_id, status)` after time-zone and city normalization removed **3,702** duplicates — and all duplicate pairs are identical after fixing time zone and city spelling.
4. **Refund timing:** All **10,005** deduplicated `REFUNDED` rows (`-R` suffix, negative GMV, 0 orphans) are stamped **exactly 360 minutes (6 hours)** after their parent delivered order. Rolling them onto the parent order prevents misclassifying **2,946** day refunds as night and **1,357** night refunds as day.

| Step | Stage | Rows Before | Rows After | Removed | Fix Applied |
| ---: | --- | ---: | ---: | ---: | --- |
| 1 | Raw rows loaded | 340,249 | 340,249 | 0 | Load orders.csv with all_varchar=true to keep raw timestamps intact |
| 2 | Time zone UTC -> IST (in-place) | 340,249 | 340,249 | 0 | Add 5h30m to legacy_pos timestamps ending in Z (102224 rows) |
| 3 | City spellings mapped (in-place) | 340,249 | 340,249 | 0 | Trim, lowercase, map 13 raw spellings to 4 cities |
| 4 | Deduplicate on (order_id, status) | 340,249 | 336,547 | 3,702 | Keep 1 row per (order_id, status); catches cross-system app/legacy_pos copies |
| 5 | Drop QA test orders (is_test = true) | 336,547 | 335,647 | 900 | Filter out is_test = true (all customer_id = C_TEST_QA) |
| 6 | Join refunds to parent & keep DELIVERED | 335,647 | 316,981 | 18,666 | Roll up -R refund rows onto parent order_id; exclude CANCELLED and REFUNDED rows |

- **Status breakdown after dedup & test removal:** **316,981** `DELIVERED` + **8,661** `CANCELLED` + **10,005** `REFUNDED` = **335,647** rows.
- **Order-of-operations note:** Removing `is_test = true` rows first removes **917** test rows (339,332 left) and then **3,685** duplicates, producing the exact same final table (**335,647** rows; **316,981** delivered).

---

## 2. Unit Economics & Refund Sensitivity (M2)

Cost parameters are read straight from `cost_sheet.json` (22% gross margin on `GMV − discount`, ₹7 packaging/order, ₹2,300/store/night fixed cost) and `cost_rider_by_hour.csv` (₹58 during 00–04 IST, ₹42 during 04–06 & 22–24 IST, ₹34 during 06–22 IST). The full **16 stores × 56 nights = 896 store-night calendar** accounts for **₹2,060,800** allocated + **₹0** unallocated = **₹2,060,800** total fixed cost (0 empty store-nights).

### Margin by Hour Band (Since Launch)

| Hour Band | Orders | Avg GMV | Net Rev | Rider | CM Before Store | Store Cost | CM After Store | Total CM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Night 00-04 | 29,343 | ₹475.08 | ₹113.71 | ₹58.00 | ₹48.71 | ₹2,060,800 | −₹21.52 | −₹631,513 |
| Early 04-10 | 14,529 | ₹573.72 | ₹138.65 | ₹34.00 | ₹97.65 | ₹0 | ₹97.65 | ₹1,418,762 |
| Day 10-17 | 55,451 | ₹577.63 | ₹139.51 | ₹34.00 | ₹98.51 | ₹0 | ₹98.51 | ₹5,462,236 |
| Evening 17-22 | 59,747 | ₹573.48 | ₹138.58 | ₹34.00 | ₹97.58 | ₹0 | ₹97.58 | ₹5,829,943 |
| Late 22-24 | 14,656 | ₹575.48 | ₹139.02 | ₹42.00 | ₹90.02 | ₹0 | ₹90.02 | ₹1,319,373 |

### Break-Even Orders per Store per Night (Actual Blended)

| City | Store-Nights | Night Orders | Actual / Store-Night | CM Before Store | Break-Even / Store-Night | Gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ALL CITIES | 896 | 29,343 | 32.75 | ₹48.71 | 47.22 | -14.47 |
| Bengaluru | 224 | 10,070 | 44.96 | ₹49.39 | 46.57 | -1.61 |
| Mumbai | 224 | 8,973 | 40.06 | ₹48.01 | 47.91 | -7.85 |
| Hyderabad | 224 | 5,061 | 22.59 | ₹49.65 | 46.32 | -23.73 |
| Gurugram | 224 | 5,239 | 23.39 | ₹47.68 | 48.23 | -24.84 |

![GMV to Contribution Waterfall](charts/m2_gmv_waterfall_night_vs_day.png)

### Refund Sensitivity (Night Orders Since Launch)

Primary margin follows `cost_sheet.json` and does not deduct refunds. If refunds hit P&L:

- **Primary (no refund deduction):** CM/order = **−₹21.52** | Total = **−₹631,513** | Break-even = **47.22** orders/store-night.
- **(a) Lose 22% gross margin on refunded GMV:** CM/order = **−₹24.36** | Total = **−₹714,893** | Break-even = **50.14** orders/store-night.
- **(b) Lose 100% of refunded GMV:** CM/order = **−₹34.44** | Total = **−₹1,010,512** | Break-even = **64.26** orders/store-night.

---

## 3. The 12 Business Questions (M3)

| # | Question | Answer | SQL View |
| ---: | --- | --- | --- |
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 | `q01_delivered_orders` |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | 1. Bengaluru ₹32,123,772; 2. Mumbai ₹29,164,027; 3. Gurugram ₹17,017,373; 4. Hyderabad ₹16,815,853 | `q02_net_gmv_by_city` |
| 3 | What share of orders since launch are night orders (%)? | 16.89% | `q03_night_order_share` |
| 4 | What is the average order value (GMV) of night and day orders since launch? | night ₹475.08; day ₹575.30 | `q04_aov_night_vs_day` |
| 5 | What is the on-time % (delivered within promised minutes) for night and day since launch? | night 80.31%; day 66.58% | `q05_ontime_pct` |
| 6 | Contribution margin per order for night and day since launch (including empty store-nights)? | night -₹21.52; day ₹97.17 | `q06_cm_per_order` |
| 7 | Which city has the most negative contribution margin per night order? | Hyderabad -₹52.14 | `q07_worst_city_night_cm` |
| 8 | Night repeat rate (% of night customers since launch with 2+ night orders)? | 85.72% (7,687 of 8,968) | `q08_night_repeat_rate` |
| 9 | Refund rate (refunded GMV as % of GMV) for night and day orders since launch? | night 2.72%; day 1.81% | `q09_refund_rate` |
| 10 | How many duplicate order rows did you remove? | 3,702 | `q10_duplicates_removed` |
| 11 | How many raw rows have timestamps stamped in UTC? | 102,224 | `q11_raw_utc_rows` |
| 12 | Experiment: night orders per assigned user (free_delivery vs control) and % lift? | free 0.7467; control 0.6501; lift 14.85% | `q12_experiment_lift` |

---

## 4. Free-Delivery Experiment (M4)

Unit of analysis is the assigned customer (**42,000** users: **21,098** `free_delivery` vs **20,902** `control`, including zero-order users). Contribution is measured **before fixed night store cost** because both arms share the same 16 stores and riders.

- **Randomisation & compliance:** SRM χ² = 0.9147 (p = 0.3389); city balance p = 0.4925; pre-launch orders/user p = 0.8257; pre-launch GMV/user p = 0.5337. 100% of `free_delivery` night orders paid ₹0 delivery fee; 100% of `control` paid ₹25.
- **NIGHT15 promo balance:** 18.01% of `free_delivery` night orders vs 18.25% of `control` (p = 0.6022).

| Metric | Free Delivery | Control | Lift % | 95% CI | p-value | Method |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| Night conversion (share >=1 order) | 0.2153 | 0.2118 | +1.67% | [-2.07%, +5.40%] | 0.3773 | Two-prop z-test |
| Night orders per assigned user | 0.7467 | 0.6501 | +14.85% | [+9.99%, +19.72%] | 1.661e-10 | Welch t-test |
| Day orders per assigned user | 3.4539 | 3.4213 | +0.95% | [-0.77%, +2.67%] | 0.2752 | Welch t-test |
| Total orders per assigned user | 4.2006 | 4.0714 | +3.17% | [+1.54%, +4.81%] | 0.0001155 | Welch t-test |
| Night AOV (INR, customer-clustered) | 475.5359 | 474.5427 | +0.21% | [-0.88%, +1.33%] | 0.7107 | Cluster bootstrap (4000) |
| Night CM before store / user (INR) | 27.8211 | 40.2984 | -30.96% | [-34.36%, -27.56%] | 5.503e-48 | Welch t-test |
| Total CM before store / user (INR) | 364.3706 | 371.8357 | -2.01% | [-3.69%, -0.33%] | 0.02035 | Welch t-test |

- **Break-even impact by arm:** Waiving the ₹25 fee drops night CM/order before store cost from **₹61.99** (`control`) to **₹37.26** (`free_delivery`), raising break-even from **37.11** to **61.73** orders/store/night (+66%).
- **Novelty decay:** Weekly lift in night orders/user fell from **+36.57%** in Week 9 (p = 5.6e-17) to **-0.03%** in Week 16 (p = 0.9940). Pooled lift faded from **+31.90%** (Wks 9–10) to **+12.28%** (Wks 11–14) to **+3.67%** (Wks 15–16, p = 0.2287).
- **Limits:** Shared stores/riders across arms (SUTVA interference); multiple metrics/weekly slices tested; 8-week post-launch window only.

![Novelty Curve](charts/m4_novelty_curve.png)

---

## 5. Habit Question & Store-Footprint Forecast (M6)

Did early free-delivery orders create a lasting night habit, or simply pull forward demand? Tracking the launch cohort (Weeks 9–10 night buyers) through Weeks 15–16 answers this clearly:

| Window | Free Cohort Return % | Control Cohort Return % | Diff | p-value |
| --- | ---: | ---: | ---: | ---: |
| Weeks 11-12 | 56.02% | 52.27% | +3.76 pp | 0.0066 |
| Weeks 13-14 | 56.16% | 50.95% | +5.21 pp | 0.0002 |
| Weeks 15-16 | 53.13% | 54.30% | -1.17 pp | 0.4002 |

- By Weeks 15–16, launch-cohort retention is statistically indistinguishable (**53.13%** vs **54.30%**, p = 0.4002).
- **Organic demand trend (Weeks 9–16, scaled to 16 stores):** `control` slope = **+0.175 orders/store-night/week** (p = 0.2281, flat), while `free_delivery` decayed at **-1.091 orders/store-night/week** (p = 0.0017) to converge directly onto control in Week 16.

![Habit Retention & Trend](charts/m6_habit_retention.png)

### Store-Consolidation Scenarios (Control Behaviour, 56 Nights)

| City | 4-Store Orders/SN | Break-Even / SN | 4-Store Profit | 2-Store Orders/SN (100%) | 2-Store Profit (100%) | Min Demand % (2 Stores) | On-Time Kill Floor (−5 pp) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bengaluru | 42.64 | 37.20 | ₹75,430 | 85.29 | ₹333,030 | 43.61% | 75.26% |
| Gurugram | 21.10 | 37.66 | −₹226,502 | 42.20 | ₹31,098 | 89.23% | 74.92% |
| Hyderabad | 21.47 | 36.35 | −₹210,871 | 42.94 | ₹46,729 | 84.65% | 75.08% |
| Mumbai | 36.70 | 37.14 | −₹6,086 | 73.40 | ₹251,514 | 50.60% | 75.73% |

![Break-Even by City](charts/m6_breakeven_by_city.png)

---

## 6. Recommendation, 4-Week Test & Risks

- **Decision:** Keep night delivery live, **stop free delivery immediately**, and **do not expand** to additional stores yet.
- **Action:** Run a **4-week pilot** reducing Gurugram and Hyderabad from **4 → 2** night-enabled stores (keeping 4 in Bengaluru and Mumbai).
- **Kill rule:** Close night delivery in a pilot city if either (a) it retains **< 90%** of current control demand (break-even requires **89.2%** in Gurugram and **84.6%** in Hyderabad), or (b) night on-time % drops **> 5 pp** below baseline (79.92% → **74.92%** in Gurugram; 80.08% → **75.08%** in Hyderabad).
- **Risks:** Fewer stores lengthen rider distances and may hurt on-time % and retention; night **refund rates** (2.72% vs 1.81% day) and **cancellation rates** (4.10% vs 2.49% day) are elevated; 8 weeks is a short horizon; night availability may carry strategic halo value (e.g., brand trust, daytime retention) invisible in this dataset.

---

## 7. AI Usage & Judgment (Summary from `AI_LOG.md`)

AI accelerated SQL scaffolding, pytest assertions, matplotlib chart formatting, and Looker Studio documentation. Every generated number was verified programmatically against DuckDB SQL (`33 passed` in `tests/test_checkpoints.py`), and every chart was visually inspected. Real errors caught during verification included:

1. **Missing `duckdb` package & PowerShell quote escaping** during Phase 0/1 setup — resolved by installing `duckdb==2.0.1` and running checks via script files.
2. **Working database tracking** — added `data/clean/*.duckdb` to `.gitignore` so only `orders.parquet` is committed.
3. **Chart label polish** — fixed Day's zero Store Cost label (`−₹0.00` → `₹0.00`) on the waterfall chart, moved novelty-curve labels above error-bar caps (and `-0.0%` → `0.0%`), and placed bar labels inside bars on the city break-even chart to clear threshold markers.
4. **CSV rounding drift (real data bug caught by pytest)** — rounding per-order `store_cost` to 2 decimals in `looker_orders.csv` inflated `SUM(store_cost)` by **₹4.91** (`₹2,060,804.91` vs `₹2,060,800.00`); fixed by exporting 6 decimals on `net_revenue`, `store_cost`, and `contribution`.
