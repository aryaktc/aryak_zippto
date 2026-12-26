-- Phase 2 (M2): Unit economics, store-night calendar, hour-band/city margins,
-- break-even orders per store per night, and refund sensitivity.
-- Reads cost parameters directly from data/raw/cost_sheet.json and cost_rider_by_hour.csv.

-- Load cost parameters so no cost constant is hardcoded in formulas.
CREATE OR REPLACE TABLE cost_params AS
SELECT
    CAST(gross_margin_on_goods AS DOUBLE) AS gross_margin_rate,
    CAST(packaging_cost_per_order AS DOUBLE) AS packaging_cost,
    CAST(night_store_cost_per_store_per_night_inr AS DOUBLE) AS night_store_cost
FROM read_json_auto('data/raw/cost_sheet.json');

-- Load hourly rider cost schedule keyed by IST hour (0-23).
CREATE OR REPLACE TABLE rider_cost_by_hour AS
SELECT
    CAST(hour AS INTEGER) AS hour_ist,
    CAST(rider_cost_per_order AS DOUBLE) AS rider_cost
FROM read_csv_auto('data/raw/cost_rider_by_hour.csv');

-- Load store dimension (28 stores: 16 night-enabled, 12 day-only).
CREATE OR REPLACE TABLE dim_stores AS
SELECT
    store_id,
    city,
    CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv_auto('data/raw/stores.csv');

-- Build full store x night calendar: 16 night-enabled stores x 56 nights (2026-09-28 to 2026-11-22).
-- Empty store-nights still incur fixed night store cost (INR 2,300), so we must not rely on orders alone.
CREATE OR REPLACE TABLE store_night_calendar AS
WITH nights AS (
    SELECT CAST(d AS DATE) AS order_date_ist
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
night_orders_agg AS (
    SELECT
        store_id,
        CAST(created_at_ist AS DATE) AS order_date_ist,
        COUNT(*) AS night_orders
    FROM orders_clean
    WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) < 4
    GROUP BY 1, 2
)
SELECT
    s.store_id,
    s.city,
    n.order_date_ist,
    COALESCE(o.night_orders, 0) AS night_orders,
    cp.night_store_cost AS fixed_store_cost,
    -- Allocate fixed cost to orders when the store-night had demand; leave unallocated when orders = 0.
    CASE WHEN COALESCE(o.night_orders, 0) > 0 THEN cp.night_store_cost ELSE 0.0 END AS allocated_store_cost,
    CASE WHEN COALESCE(o.night_orders, 0) = 0 THEN cp.night_store_cost ELSE 0.0 END AS unallocated_store_cost,
    CASE WHEN COALESCE(o.night_orders, 0) > 0 THEN cp.night_store_cost / o.night_orders ELSE NULL END AS store_cost_per_order
FROM dim_stores s
CROSS JOIN nights n
CROSS JOIN cost_params cp
LEFT JOIN night_orders_agg o
    ON s.store_id = o.store_id
   AND n.order_date_ist = o.order_date_ist
WHERE s.night_enabled;

-- Per-order margin table covering all 316,981 cleaned delivered orders.
-- Definitions: Night = 00:00-03:59:59 IST; Since launch = 2026-09-28 00:00:00 IST onward.
CREATE OR REPLACE TABLE orders_margin AS
WITH enriched AS (
    SELECT
        o.*,
        CAST(o.created_at_ist AS DATE) AS order_date_ist,
        CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) AS hour_ist,
        (o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS is_since_launch,
        (CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) < 4) AS is_night,
        CASE
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 4  THEN 'Night 00-04'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 10 THEN 'Early 04-10'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 17 THEN 'Day 10-17'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 22 THEN 'Evening 17-22'
            ELSE 'Late 22-24'
        END AS hour_band,
        CASE
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 4  THEN 1
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 10 THEN 2
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 17 THEN 3
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 22 THEN 4
            ELSE 5
        END AS hour_band_order,
        (o.delivered_minutes <= o.promised_minutes) AS is_on_time,
        s.night_enabled,
        cp.gross_margin_rate,
        cp.packaging_cost,
        rc.rider_cost
    FROM orders_clean o
    JOIN dim_stores s ON o.store_id = s.store_id
    CROSS JOIN cost_params cp
    JOIN rider_cost_by_hour rc ON CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) = rc.hour_ist
)
SELECT
    e.*,
    -- Net revenue follows cost_sheet.json: 22% of (GMV - discount) + delivery fee.
    e.gross_margin_rate * (e.gmv - e.discount) + e.delivery_fee AS net_revenue,
    -- Store cost applies only to night orders on night-enabled stores since launch.
    COALESCE(
        CASE WHEN e.is_night AND e.is_since_launch THEN cal.store_cost_per_order ELSE 0.0 END,
        0.0
    ) AS store_cost,
    (e.gross_margin_rate * (e.gmv - e.discount) + e.delivery_fee)
        - e.rider_cost - e.packaging_cost AS contribution_before_store,
    (e.gross_margin_rate * (e.gmv - e.discount) + e.delivery_fee)
        - e.rider_cost - e.packaging_cost
        - COALESCE(CASE WHEN e.is_night AND e.is_since_launch THEN cal.store_cost_per_order ELSE 0.0 END, 0.0)
        AS contribution
FROM enriched e
LEFT JOIN store_night_calendar cal
    ON e.store_id = cal.store_id
   AND e.order_date_ist = cal.order_date_ist;

-- Audit check: allocated + unallocated fixed night store cost must equal 16 * 56 * 2,300 = 2,060,800.
CREATE OR REPLACE TABLE store_cost_audit AS
SELECT
    COUNT(*) AS store_nights,
    COUNT(*) FILTER (WHERE night_orders = 0) AS empty_store_nights,
    SUM(night_orders) AS total_night_orders_on_calendar,
    SUM(allocated_store_cost) AS allocated_store_cost,
    SUM(unallocated_store_cost) AS unallocated_store_cost,
    SUM(allocated_store_cost) + SUM(unallocated_store_cost) AS total_store_cost
FROM store_night_calendar;

-- Summary since launch by hour band (before and after store cost, plus unallocated empty-night cost).
CREATE OR REPLACE TABLE margin_by_hour_band AS
WITH unalloc AS (
    SELECT SUM(unallocated_store_cost) AS unalloc_cost FROM store_night_calendar
)
SELECT
    m.hour_band_order,
    m.hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(m.gmv), 2) AS avg_gmv,
    ROUND(AVG(m.discount), 2) AS avg_discount,
    ROUND(AVG(m.delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(m.net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(m.rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(m.packaging_cost), 2) AS avg_packaging,
    ROUND(AVG(m.contribution_before_store), 2) AS cm_before_store_per_order,
    ROUND(SUM(m.store_cost), 2) AS allocated_store_cost,
    ROUND(CASE WHEN m.hour_band = 'Night 00-04' THEN MAX(u.unalloc_cost) ELSE 0.0 END, 2) AS unallocated_store_cost,
    ROUND(
        (SUM(m.contribution) - CASE WHEN m.hour_band = 'Night 00-04' THEN MAX(u.unalloc_cost) ELSE 0.0 END)
        / COUNT(*),
        2
    ) AS cm_after_store_per_order,
    ROUND(SUM(m.contribution_before_store), 2) AS total_cm_before_store,
    ROUND(
        SUM(m.contribution) - CASE WHEN m.hour_band = 'Night 00-04' THEN MAX(u.unalloc_cost) ELSE 0.0 END,
        2
    ) AS total_cm_after_store
FROM orders_margin m
CROSS JOIN unalloc u
WHERE m.is_since_launch
GROUP BY m.hour_band_order, m.hour_band
ORDER BY m.hour_band_order;

-- Summary since launch by city and night/day, including empty store-nights and break-even orders/store/night.
CREATE OR REPLACE TABLE margin_by_city_period AS
WITH city_cal AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        COUNT(*) FILTER (WHERE night_orders = 0) AS empty_store_nights,
        SUM(allocated_store_cost) AS allocated_store_cost,
        SUM(unallocated_store_cost) AS unallocated_store_cost,
        SUM(fixed_store_cost) AS total_store_cost
    FROM store_night_calendar
    GROUP BY city
)
SELECT
    m.city,
    CASE WHEN m.is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(m.gmv), 2) AS avg_gmv,
    ROUND(AVG(m.net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(m.rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(m.contribution_before_store), 2) AS cm_before_store_per_order,
    ROUND(CASE WHEN m.is_night THEN MAX(c.total_store_cost) ELSE 0.0 END, 2) AS total_store_cost,
    ROUND(CASE WHEN m.is_night THEN MAX(c.empty_store_nights) ELSE 0 END, 0) AS empty_store_nights,
    ROUND(
        (SUM(m.contribution_before_store) - CASE WHEN m.is_night THEN MAX(c.total_store_cost) ELSE 0.0 END)
        / COUNT(*),
        2
    ) AS cm_after_store_per_order,
    ROUND(
        SUM(m.contribution_before_store) - CASE WHEN m.is_night THEN MAX(c.total_store_cost) ELSE 0.0 END,
        2
    ) AS total_cm_after_store,
    -- Core competition metric: orders per store per night needed to cover INR 2,300 fixed cost.
    ROUND(
        CASE WHEN m.is_night THEN COUNT(*)::DOUBLE / MAX(c.store_nights) ELSE NULL END,
        2
    ) AS actual_orders_per_store_night,
    ROUND(
        CASE
            WHEN m.is_night AND AVG(m.contribution_before_store) > 0
                THEN (SELECT night_store_cost FROM cost_params) / AVG(m.contribution_before_store)
            ELSE NULL
        END,
        2
    ) AS breakeven_orders_per_store_night
FROM orders_margin m
LEFT JOIN city_cal c ON m.city = c.city
WHERE m.is_since_launch
GROUP BY m.city, m.is_night
ORDER BY m.city, period;

-- GMV-to-contribution waterfall since launch (night vs day, per order), for charts and audit.
CREATE OR REPLACE TABLE gmv_waterfall_night_vs_day AS
WITH cal AS (
    SELECT SUM(fixed_store_cost) AS total_store_cost FROM store_night_calendar
)
SELECT
    CASE WHEN m.is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(m.gmv), 2) AS gmv_per_order,
    ROUND(-AVG(m.discount), 2) AS discount_per_order,
    ROUND(AVG(m.gmv - m.discount), 2) AS net_gmv_after_disc_per_order,
    ROUND(-AVG((1.0 - m.gross_margin_rate) * (m.gmv - m.discount)), 2) AS cogs_per_order,
    ROUND(AVG(m.delivery_fee), 2) AS delivery_fee_per_order,
    ROUND(AVG(m.net_revenue), 2) AS net_revenue_per_order,
    ROUND(-AVG(m.rider_cost), 2) AS rider_cost_per_order,
    ROUND(-AVG(m.packaging_cost), 2) AS packaging_per_order,
    ROUND(AVG(m.contribution_before_store), 2) AS cm_before_store_per_order,
    ROUND(
        -CASE WHEN m.is_night THEN MAX(cal.total_store_cost) / COUNT(*) ELSE 0.0 END,
        2
    ) AS store_cost_per_order,
    ROUND(
        (SUM(m.contribution_before_store) - CASE WHEN m.is_night THEN MAX(cal.total_store_cost) ELSE 0.0 END)
        / COUNT(*),
        2
    ) AS contribution_per_order
FROM orders_margin m
CROSS JOIN cal
WHERE m.is_since_launch
GROUP BY m.is_night
ORDER BY period DESC;

-- Refund sensitivity table since launch: primary (no refunds), (a) lose 22% margin, (b) lose 100% refunded GMV.
CREATE OR REPLACE TABLE margin_refund_sensitivity AS
WITH cal AS (
    SELECT
        COUNT(*) AS store_nights,
        SUM(fixed_store_cost) AS total_store_cost
    FROM store_night_calendar
),
base AS (
    SELECT
        CASE WHEN m.is_night THEN 'night' ELSE 'day' END AS period,
        m.is_night,
        COUNT(*) AS orders,
        SUM(m.contribution_before_store) AS total_cm_before_store,
        SUM(m.refund_gmv) AS total_refund_gmv,
        MAX(m.gross_margin_rate) AS gm_rate,
        CASE WHEN m.is_night THEN MAX(cal.total_store_cost) ELSE 0.0 END AS total_store_cost,
        MAX(cal.store_nights) AS store_nights
    FROM orders_margin m
    CROSS JOIN cal
    WHERE m.is_since_launch
    GROUP BY m.is_night
),
scenarios AS (
    SELECT
        period, is_night, orders, total_store_cost, store_nights,
        'Primary (cost sheet: no refund deduction)' AS scenario,
        1 AS scenario_order,
        total_cm_before_store AS adj_cm_before_store,
        0.0 AS refund_impact
    FROM base
    UNION ALL
    SELECT
        period, is_night, orders, total_store_cost, store_nights,
        'Sensitivity (a): lose 22% margin on refunded GMV',
        2,
        total_cm_before_store - gm_rate * total_refund_gmv,
        -gm_rate * total_refund_gmv
    FROM base
    UNION ALL
    SELECT
        period, is_night, orders, total_store_cost, store_nights,
        'Sensitivity (b): lose 100% of refunded GMV',
        3,
        total_cm_before_store - total_refund_gmv,
        -total_refund_gmv
    FROM base
)
SELECT
    scenario_order,
    scenario,
    period,
    orders,
    ROUND(refund_impact / orders, 2) AS refund_impact_per_order,
    ROUND(adj_cm_before_store / orders, 2) AS cm_before_store_per_order,
    ROUND((adj_cm_before_store - total_store_cost) / orders, 2) AS cm_after_store_per_order,
    ROUND(adj_cm_before_store - total_store_cost, 2) AS total_cm_after_store,
    ROUND(
        CASE WHEN is_night THEN orders::DOUBLE / store_nights ELSE NULL END,
        2
    ) AS actual_orders_per_store_night,
    ROUND(
        CASE
            WHEN is_night AND (adj_cm_before_store / orders) > 0
                THEN (SELECT night_store_cost FROM cost_params) / (adj_cm_before_store / orders)
            ELSE NULL
        END,
        2
    ) AS breakeven_orders_per_store_night
FROM scenarios
ORDER BY period DESC, scenario_order;

-- Break-even summary across all night-enabled stores since launch (plus per-city view).
CREATE OR REPLACE TABLE breakeven_summary AS
SELECT
    'ALL CITIES' AS city,
    (SELECT COUNT(*) FROM store_night_calendar) AS store_nights,
    (SELECT SUM(orders) FROM margin_by_city_period WHERE period = 'night') AS night_orders,
    ROUND((SELECT SUM(orders)::DOUBLE FROM margin_by_city_period WHERE period = 'night')
          / (SELECT COUNT(*) FROM store_night_calendar), 2) AS actual_orders_per_store_night,
    ROUND(AVG(contribution_before_store), 2) AS cm_before_store_per_order,
    ROUND((SELECT night_store_cost FROM cost_params) / AVG(contribution_before_store), 2) AS breakeven_orders_per_store_night,
    ROUND(
        ((SELECT SUM(orders)::DOUBLE FROM margin_by_city_period WHERE period = 'night')
         / (SELECT COUNT(*) FROM store_night_calendar))
        - ((SELECT night_store_cost FROM cost_params) / AVG(contribution_before_store)),
        2
    ) AS gap_orders_per_store_night
FROM orders_margin
WHERE is_since_launch AND is_night
UNION ALL
SELECT
    city,
    (SELECT COUNT(*) FROM store_night_calendar c WHERE c.city = m.city) AS store_nights,
    orders AS night_orders,
    actual_orders_per_store_night,
    cm_before_store_per_order,
    breakeven_orders_per_store_night,
    ROUND(actual_orders_per_store_night - breakeven_orders_per_store_night, 2) AS gap_orders_per_store_night
FROM margin_by_city_period m
WHERE period = 'night'
ORDER BY CASE WHEN city = 'ALL CITIES' THEN 0 ELSE 1 END, gap_orders_per_store_night DESC;
