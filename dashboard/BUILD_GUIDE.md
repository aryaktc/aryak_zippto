# Looker Studio (Data Studio) Build Guide — Zippto Night Shift P&L

Build this dashboard with the **free** version of Looker Studio (`https://lookerstudio.google.com`). Every file uploads directly with the **File Upload** connector. **Do not blend data sources.**

> **Unifying idea:** Every page points back to **break-even orders per store per night**.

---

## 0. Files to Upload (`dashboard/data/`)

| File | Rows | Size | Used On |
| --- | ---: | ---: | --- |
| `looker_orders.csv` | 316,981 | 39.53 MB | Page 1: Overview |
| `experiment_results.csv` | 7 | < 0.01 MB | Page 2: Experiment |
| `experiment_weekly.csv` | 8 | < 0.01 MB | Page 2: Experiment |
| `sim_inputs.csv` | 8 | < 0.01 MB | Page 3: Break-even simulator |
| `forecast.csv` | 336 | 0.01 MB | Page 4: Forecast (Bonus 7B) |

All files are UTF-8, well under the 100 MB File Upload limit, use `YYYY-MM-DD` dates, and encode flags as `0`/`1`.

### Upload Steps (repeat for all 4 CSVs)
1. Go to Looker Studio → click **Blank Report** (top left).
2. In the **Add data to report** panel, search and click **File Upload**.
3. Click **Click to upload files**, select `dashboard/data/looker_orders.csv`, wait until the green checkmark says **Uploaded**, then click **Add** → **Add to report**.
4. To add the remaining 3 CSVs: top menu **Resource → Manage added data sources → Add a data source → File Upload**. Upload `experiment_results.csv`, `experiment_weekly.csv`, and `sim_inputs.csv` one by one as separate sources.
5. Delete the default table Looker Studio drops on Page 1.
6. Rename the report (top left): `Zippto Night Shift P&L — Break-Even Dashboard`.
7. Add 3 pages via top menu **Page → New page**:
   - Page 1: **Overview**
   - Page 2: **Experiment**
   - Page 3: **Break-even simulator**

---

## 1. Page 1: Overview (`looker_orders.csv`)

### Data Source Field Setup
Open **Resource → Manage added data sources → Edit** next to `looker_orders.csv`:
- Verify `order_date` is type **Date** (`YYYYMMDD`).
- Verify `week`, `since_launch`, `hour`, `night_flag`, `on_time`, `night_repeat_customer` are **Number**.
- Click **+ Add a field** (top right) and create these 4 calculated fields:

| Field Name | Formula | Data Type | Format | Default Aggregation |
| --- | --- | --- | --- | --- |
| `AOV` | `SUM(gmv) / COUNT(order_id)` | Number | Currency (INR ₹) | **Auto** (reset if Looker sets SUM) |
| `Margin per order` | `SUM(contribution) / COUNT(order_id)` | Number | Currency (INR ₹) | **Auto** |
| `On-time %` | `AVG(on_time)` | Number | Percent (`%`) | **Auto** |
| `Repeat rate` | `COUNT_DISTINCT(CASE WHEN night_repeat_customer = 1 THEN customer_id END) / COUNT_DISTINCT(customer_id)` | Number | Percent (`%`) | **Auto** |

> **Important caveat to label on the Repeat Rate scorecard:** `night_repeat_customer` is a **fixed flag computed since launch** (1 if the customer placed 2+ night orders since 28 Sep 2026). It does **not** recalculate if a viewer narrows the `week` filter. Label the scorecard: **`Repeat rate (since launch, night filter on)`**.

Click **Done** when finished.

### Filter Controls (top bar)
Use **Insert → Drop-down list** for each control, all sourced from `looker_orders.csv`:
1. `since_launch` — set **Default selection** to `1` (right panel → **Setup → Default selection → type `1`**).
2. `city`
3. `hour_band`
4. `week`
5. `experiment_group`

### Charts to Place on Page 1
1. **Six Scorecards** (**Insert → Scorecard**):
   - Orders: metric = `Record Count` (or `COUNT(order_id)`)
   - GMV: metric = `gmv` (Aggregation: `SUM`, Currency INR)
   - AOV: metric = `AOV`
   - Margin per order: metric = `Margin per order`
   - Repeat rate (since launch, night filter on): metric = `Repeat rate`
   - On-time %: metric = `On-time %`
2. **Weekly Time Series** (**Insert → Time series chart** or **Line chart**):
   - Dimension: `week` (sorted ascending)
   - Metrics: `Record Count` (Orders, left axis) and `Margin per order` (right axis, **Style → Series #2 → Axis: Right**)
   - Optional breakdown dimension: `night_flag`
3. **City × Hour Band Margin Heatmap** (**Insert → Pivot table with heatmap**):
   - Row dimension: `city`
   - Column dimension: `hour_band`
   - Metric: `Margin per order`
   - **Style → Metric 1**: choose Heatmap color scale (Red = negative, White = ₹0, Green = positive)
4. **Drill-down Bar Chart** (**Insert → Bar chart**):
   - Toggle **Drill down** ON (Setup panel).
   - Dimensions (in order): `city` → `store_id` → `hour` (default drill level: `city`).
   - Metric: `Margin per order`.
   - Under **Chart interactions**, enable **Cross-filtering** ON.
5. **Order Detail Table** (**Insert → Table**):
   - Dimensions: `order_date`, `order_id`, `city`, `store_id`, `hour_band`, `experiment_group`.
   - Metrics: `gmv`, `discount`, `delivery_fee`, `refund`, `contribution`, `on_time`.
   - Enable **Cross-filtering** so clicking any city/store/hour in the drill-down chart filters this table.

### Checkpoint Verification (Page 1)
Set `since_launch = 1` and `hour_band = Night 00-04` (all cities, all weeks, both experiment groups):
- **Orders:** `29,343`
- **AOV:** `₹475.08`
- **Margin per order:** `−₹21.52`
- **On-time %:** `80.31%`
- **Repeat rate:** `85.72%`

---

## 2. Page 2: Experiment (`experiment_results.csv` & `experiment_weekly.csv`)

Add a prominent text banner (**Insert → Text**) at the top of the page:
> **Note:** Fixed intent-to-treat results across all **42,000 assigned customers** (21,098 `free_delivery` vs 20,902 `control`). Contribution is **before fixed night store cost** so treatment volume cannot contaminate control. **No city, week, or hour filters apply to this page.**

### Chart 1: Experiment Results Table
- **Insert → Table**, data source = `experiment_results.csv`.
- Dimensions: `metric`.
- Metrics: `control`, `free`, `difference`, `ci_low`, `ci_high`, `p_value`.
- Under each metric's **Edit (pencil) icon**, set **Aggregation** to `AVG` (1 row per metric, so `AVG` returns the exact value) and decimal places to `4` (`p_value` to `4` or `6`).
- Add conditional formatting (**Style → Conditional formatting**) to highlight `p_value < 0.05`.

### Chart 2: Weekly Lift with 95% Confidence Intervals
- **Insert → Line chart**, data source = `experiment_weekly.csv`.
- Dimension: `week` (sorted ascending, 9 to 16).
- Metrics (3 series): `lift`, `ci_low`, `ci_high` (set aggregation to `AVG`).
- Under **Style**:
  - `lift`: thick solid blue line, **Show points** ON, **Data labels** ON.
  - `ci_low` and `ci_high`: thin dashed gray lines.
  - Add a **Reference line** at `y = 0` labeled `"No effect (0%)"`.
- Title: `Novelty Decay: Weekly Lift in Night Orders per User (%) with 95% CI`.

---

## 3. Page 3: Break-even Simulator (`sim_inputs.csv`)

### Step A: Create the 6 Parameters
Open **Resource → Manage added data sources → Edit** next to `sim_inputs.csv`. Click **+ Add a parameter** (top right) for each:

| Parameter Name | Parameter ID (exact) | Data Type | Permitted Values | Default |
| --- | --- | --- | --- | --- |
| `Behaviour` | `p_behaviour` | Text | **List of values:** `control`, `free_delivery` | `control` |
| `Stores (Gurugram & Hyderabad)` | `p_stores_gh` | Number (Whole) | **Range:** Min `1`, Max `4`, Step `1` | `4` |
| `Stores (Bengaluru & Mumbai)` | `p_stores_bm` | Number (Whole) | **Range:** Min `1`, Max `4`, Step `1` | `4` |
| `Night store cost (₹/store/night)` | `p_store_cost` | Number (Whole) | **Range:** Min `1000`, Max `4000`, Step `100` | `2300` |
| `Night rider cost (₹/order)` | `p_rider_cost` | Number (Whole) | **Range:** Min `30`, Max `80`, Step `1` | `58` |
| `Demand retained (%)` | `p_demand` | Number (Whole) | **Range:** Min `50`, Max `120`, Step `5` | `100` |

> *Tip:* In Looker Studio, verify the **Parameter ID** field matches the exact name above (`p_behaviour`, `p_stores_gh`, etc.) before clicking **Save**.

### Step B: Create the 5 Calculated Fields
Still inside `sim_inputs.csv`, click **+ Add a field** for each. **Reset Default aggregation where noted** so Looker Studio does not double-sum ratios or overwrite `AVG`:

| Field Name | Exact Formula | Default Aggregation | Format |
| --- | --- | --- | --- |
| `selected` | `CASE WHEN behaviour = p_behaviour THEN 1 ELSE 0 END` | **None** (dimension/filter) | Number |
| `stores` | `CASE WHEN city IN ("Gurugram", "Hyderabad") THEN p_stores_gh ELSE p_stores_bm END` | **SUM** (reset from Auto if needed) | Number |
| `profit` | `SUM(orders_scaled * p_demand / 100 * (avg_net_revenue - p_rider_cost - packaging) - stores * 56 * p_store_cost)` | **Auto** (formula already aggregates with `SUM`) | Currency (INR ₹) |
| `orders_per_store_night` | `SUM(orders_scaled * p_demand / 100) / SUM(stores * 56)` | **Auto** (formula already aggregates) | Number (2 decimals) |
| `breakeven_orders` | `AVG(p_store_cost / (avg_net_revenue - p_rider_cost - packaging))` | **Auto** (formula already aggregates with `AVG`) | Number (2 decimals) |

> **Why `AVG` for `breakeven_orders`?** With `selected = 1`, each city has 1 row and very similar net revenue per order, so the unweighted city mean equals the network break-even within ~0.1 orders.

Click **Done**.

### Step C: Create the Required Chart Filter
1. Top menu **Resource → Manage filters → Add a filter**.
2. Name: `Selected behaviour only`.
3. Select **Include** → field `selected` → **Equal to (=)** → `1`.
4. Click **Save**.
5. **Apply this filter to every chart and scorecard on Page 3** (select chart → Setup → **Filter → Add a filter → Selected behaviour only**).

### Step D: Add Viewer Controls Bound to Parameters
- **Insert → Drop-down list** → Control field = `p_behaviour`.
- **Insert → Slider** (or **Input box**) for each of:
  - `p_stores_gh`
  - `p_stores_bm`
  - `p_store_cost`
  - `p_rider_cost`
  - `p_demand`

### Step E: Place Simulator Charts & Assumptions Banner
1. **Top Scorecards (filtered to `selected = 1`):**
   - `Total Network Profit (56 nights)` → metric `profit`
   - `Orders / Store-Night` → metric `orders_per_store_night`
   - `Break-even Orders / Store-Night` → metric `breakeven_orders`
2. **City Profit Bar Chart** (**Insert → Bar chart**, filtered to `selected = 1`):
   - Dimension: `city` | Metric: `profit` | Reference line at `y = 0`.
3. **City Table** (**Insert → Table**, filtered to `selected = 1`):
   - Dimension: `city` | Metrics: `stores`, `orders_per_store_night`, `breakeven_orders`, `profit`.
4. **Visible Assumptions Box** (**Insert → Text**):
   > Assumptions: 56-night window (28 Sep – 22 Nov 2026); `orders_scaled` scales each experiment arm to 100% of assigned customers in each city (42,000 total); closing stores keeps `p_demand`% of city night orders; constant rider cost & packaging (₹7/order); fixed cost per open store-night = `p_store_cost`; excludes refund deductions (see report for refund sensitivity).

### Checkpoint Verification (Page 3)

| City | Default (`control`, 4 stores all cities, ₹2,300, ₹58, 100%) | 2 Stores in GH (`p_stores_gh = 2`) |
| --- | ---: | ---: |
| Bengaluru | +₹75,430 (42.64 vs 37.20 BE) | +₹75,430 (42.64 vs 37.20 BE) |
| Mumbai | −₹6,086 (36.70 vs 37.14 BE) | −₹6,086 (36.70 vs 37.14 BE) |
| Gurugram | −₹226,502 (21.10 vs 37.66 BE) | **+₹31,098** (42.20 vs 37.66 BE) |
| Hyderabad | −₹210,871 (21.47 vs 36.35 BE) | **+₹46,729** (42.94 vs 36.35 BE) |
| **Total Network** | **−₹368,029** | **+₹147,171** |

---

## 4. Page 4: Forecast (`forecast.csv` — Bonus 7B)

Upload `dashboard/data/forecast.csv` via **Resource → Manage added data sources → Add a data source → File Upload** (no blending).
Columns: `date`, `city`, `actual`, `forecast`, `low`, `high`, `breakeven_orders` (all expressed **per night store per night** so every series shares the same axis as break-even ~47).

1. **City Filter Control:** **Insert → Drop-down list**, control field = `city`.
2. **Forecast Time Series Chart** (**Insert → Time series chart**):
   - Date Range Dimension / Dimension: `date`
   - Metrics (all aggregation `AVG` when filtering by 1 city, or `AVG` across selected cities): `actual` (solid charcoal), `forecast` (solid blue), `low` & `high` (dashed light blue), `breakeven_orders` (dashed red ~47).
3. **Visible Assumptions Banner** (**Insert → Text**):
   > Method: 4-week same-weekday average (forecast window 23 Nov – 20 Dec 2026). **Backtest (last 2 weeks held out):** overall MAPE **8.35%** vs **"repeat last week" baseline 8.10%** — the baseline wins slightly because novelty decay pushed volume down week-over-week. Range = ±1.645 × backtest residual std (~90%). Assumes current fee experiment and 4 night stores/city continue.

---

## 5. Sharing the Dashboard (Public View-Only Link)

1. Click **Share** (top right blue button).
2. Under **Link settings**, click the dropdown (default is *Off — only specific people can access*).
3. Select **Anyone on the internet with the link can view**.
4. Confirm the role on the right is **Viewer** (not Editor) so viewers can use filters and simulator sliders without altering the report.
5. Click **Copy link** → **Save**.
6. Test the copied link in an **Incognito / Private browser window** to confirm it opens with zero login prompt and that all 3 pages load cleanly.
