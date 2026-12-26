-- Phase 4 (M4): Night free-delivery experiment analysis tables.
-- Unit of analysis is the assigned customer (42,000 rows), including zero-order users.
-- Uses contribution BEFORE store cost because fixed night store cost is shared across both groups.

-- Attach customer city and signup date to assignment table for balance checks.
CREATE OR REPLACE TABLE exp_users AS
SELECT
    ea.customer_id,
    ea.experiment_group,
    ea.assigned_at,
    c.city,
    CAST(c.signup_date AS DATE) AS signup_date
FROM experiment_assignment ea
JOIN read_csv_auto('data/raw/customers.csv') c
    ON ea.customer_id = c.customer_id;

-- Customer-level metrics across pre-launch (weeks 1-8) and post-launch (weeks 9-16).
CREATE OR REPLACE TABLE exp_customer_metrics AS
WITH pre_launch AS (
    SELECT
        customer_id,
        COUNT(*) AS pre_orders,
        SUM(gmv) AS pre_gmv,
        SUM(contribution_before_store) AS pre_cm_before_store
    FROM orders_margin
    WHERE NOT is_since_launch
    GROUP BY customer_id
),
post_launch AS (
    SELECT
        customer_id,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE is_night) AS night_orders,
        COUNT(*) FILTER (WHERE NOT is_night) AS day_orders,
        SUM(gmv) AS total_gmv,
        SUM(gmv) FILTER (WHERE is_night) AS night_gmv,
        SUM(contribution_before_store) AS total_cm_before_store,
        SUM(contribution_before_store) FILTER (WHERE is_night) AS night_cm_before_store,
        SUM(delivery_fee) FILTER (WHERE is_night) AS night_delivery_fee,
        COUNT(*) FILTER (WHERE is_night AND promo_code = 'NIGHT15') AS night15_orders,
        COUNT(*) FILTER (WHERE is_night AND promo_code = 'SAVE15') AS save15_night_orders
    FROM orders_margin
    WHERE is_since_launch
    GROUP BY customer_id
)
SELECT
    u.customer_id,
    u.experiment_group,
    u.city,
    u.signup_date,
    -- Pre-launch covariates (weeks 1-8)
    COALESCE(pre.pre_orders, 0) AS pre_orders,
    COALESCE(pre.pre_gmv, 0.0) AS pre_gmv,
    COALESCE(pre.pre_cm_before_store, 0.0) AS pre_cm_before_store,
    -- Post-launch outcomes (weeks 9-16)
    (COALESCE(post.night_orders, 0) > 0)::INTEGER AS night_converted,
    COALESCE(post.night_orders, 0) AS night_orders,
    COALESCE(post.day_orders, 0) AS day_orders,
    COALESCE(post.total_orders, 0) AS total_orders,
    COALESCE(post.night_gmv, 0.0) AS night_gmv,
    COALESCE(post.total_gmv, 0.0) AS total_gmv,
    COALESCE(post.night_cm_before_store, 0.0) AS night_cm_before_store,
    COALESCE(post.total_cm_before_store, 0.0) AS total_cm_before_store,
    COALESCE(post.night_delivery_fee, 0.0) AS night_delivery_fee,
    COALESCE(post.night15_orders, 0) AS night15_orders,
    COALESCE(post.save15_night_orders, 0) AS save15_night_orders
FROM exp_users u
LEFT JOIN pre_launch pre ON u.customer_id = pre.customer_id
LEFT JOIN post_launch post ON u.customer_id = post.customer_id;

-- Order-level night table with experiment group, used for NIGHT15 checks and break-even by arm.
CREATE OR REPLACE TABLE exp_night_orders AS
SELECT
    o.order_id,
    o.customer_id,
    u.experiment_group,
    o.city,
    o.order_date_ist,
    -- Week 1 starts Monday 2026-08-03; night launch is Monday 2026-09-28 (Week 9).
    CAST(FLOOR(DATEDIFF('day', DATE '2026-08-03', o.order_date_ist) / 7) + 1 AS INTEGER) AS week_num,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.contribution_before_store
FROM orders_margin o
JOIN exp_users u ON o.customer_id = u.customer_id
WHERE o.is_since_launch AND o.is_night;

-- Summary table by experiment group for quick inspection of order-level economics & break-even.
CREATE OR REPLACE TABLE exp_night_economics_by_group AS
SELECT
    experiment_group,
    COUNT(*) AS night_orders,
    ROUND(AVG(gmv), 2) AS avg_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(contribution_before_store), 2) AS cm_before_store_per_order,
    ROUND((SELECT night_store_cost FROM cost_params) / AVG(contribution_before_store), 2)
        AS implied_breakeven_orders_per_store_night,
    ROUND(100.0 * COUNT(*) FILTER (WHERE promo_code = 'NIGHT15') / COUNT(*), 2) AS night15_order_share_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE promo_code = 'SAVE15') / COUNT(*), 2) AS save15_order_share_pct
FROM exp_night_orders
GROUP BY experiment_group
ORDER BY experiment_group DESC;

-- Randomisation balance table: city counts by group.
CREATE OR REPLACE TABLE exp_city_balance AS
SELECT
    city,
    COUNT(*) FILTER (WHERE experiment_group = 'free_delivery') AS free_delivery,
    COUNT(*) FILTER (WHERE experiment_group = 'control') AS control,
    COUNT(*) AS total,
    ROUND(100.0 * COUNT(*) FILTER (WHERE experiment_group = 'free_delivery') / COUNT(*), 2) AS free_share_pct
FROM exp_users
GROUP BY city
ORDER BY city;

-- Weekly night orders per assigned user (all 42,000 users in denominator each week, weeks 9-16).
CREATE OR REPLACE TABLE exp_customer_weekly_night AS
WITH weeks AS (
    SELECT w AS week_num FROM generate_series(9, 16) AS t(w)
),
agg AS (
    SELECT customer_id, week_num, COUNT(*) AS night_orders
    FROM exp_night_orders
    GROUP BY customer_id, week_num
)
SELECT
    u.customer_id,
    u.experiment_group,
    w.week_num,
    COALESCE(a.night_orders, 0) AS night_orders
FROM exp_users u
CROSS JOIN weeks w
LEFT JOIN agg a
    ON u.customer_id = a.customer_id
   AND w.week_num = a.week_num;

-- Pooled-period night orders per assigned user: Weeks 9-10, 11-14, and 15-16.
CREATE OR REPLACE TABLE exp_customer_pooled_night AS
SELECT
    customer_id,
    experiment_group,
    CASE
        WHEN week_num BETWEEN 9 AND 10 THEN 'Weeks 9-10 (Launch)'
        WHEN week_num BETWEEN 11 AND 14 THEN 'Weeks 11-14 (Mid)'
        ELSE 'Weeks 15-16 (Steady)'
    END AS period_label,
    CASE
        WHEN week_num BETWEEN 9 AND 10 THEN 1
        WHEN week_num BETWEEN 11 AND 14 THEN 2
        ELSE 3
    END AS period_order,
    SUM(night_orders) AS night_orders
FROM exp_customer_weekly_night
GROUP BY 1, 2, 3, 4;

-- Sanity check: verify free_delivery really waived night delivery fees vs control.
CREATE OR REPLACE TABLE exp_delivery_fee_check AS
SELECT
    experiment_group,
    delivery_fee,
    COUNT(*) AS night_orders
FROM exp_night_orders
GROUP BY 1, 2
ORDER BY 1, 2;
