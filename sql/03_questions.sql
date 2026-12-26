-- Phase 3 (M3): The 12 Zippto Night Owl business questions.
-- One named query (view q01..q12) per question, assembled into answer_table.
-- Definitions: Night = 00:00-03:59:59 IST; Since launch = 2026-09-28 00:00:00 IST onward.

-- Load experiment assignment table once so Q12 includes assigned users with zero night orders.
CREATE OR REPLACE TABLE experiment_assignment AS
SELECT
    customer_id,
    experiment_group,
    CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv_auto('data/raw/experiment_assignment.csv');

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
CREATE OR REPLACE VIEW q01_delivered_orders AS
SELECT COUNT(*) AS delivered_orders
FROM orders_clean;

-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
CREATE OR REPLACE VIEW q02_net_gmv_by_city AS
SELECT
    ROW_NUMBER() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM orders_margin
WHERE is_since_launch
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3: What share of orders since launch are night orders (%)?
CREATE OR REPLACE VIEW q03_night_order_share AS
SELECT
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) AS night_share_pct,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) AS total_orders
FROM orders_margin
WHERE is_since_launch;

-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
CREATE OR REPLACE VIEW q04_aov_night_vs_day AS
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(AVG(gmv), 2) AS avg_gmv
FROM orders_margin
WHERE is_since_launch
GROUP BY is_night
ORDER BY period DESC;

-- Q5: What is the on-time % (delivered within promised minutes) for night and day since launch?
CREATE OR REPLACE VIEW q05_ontime_pct AS
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_on_time) / COUNT(*), 2) AS on_time_pct
FROM orders_margin
WHERE is_since_launch
GROUP BY is_night
ORDER BY period DESC;

-- Q6: Contribution margin per order for night and day since launch (including empty store-nights).
CREATE OR REPLACE VIEW q06_cm_per_order AS
WITH cal AS (
    SELECT SUM(fixed_store_cost) AS total_store_cost FROM store_night_calendar
)
SELECT
    CASE WHEN m.is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(
        (SUM(m.contribution_before_store) - CASE WHEN m.is_night THEN MAX(cal.total_store_cost) ELSE 0.0 END)
        / COUNT(*),
        2
    ) AS cm_per_order
FROM orders_margin m
CROSS JOIN cal
WHERE m.is_since_launch
GROUP BY m.is_night
ORDER BY period DESC;

-- Q7: Which city has the most negative contribution margin per night order?
CREATE OR REPLACE VIEW q07_worst_city_night_cm AS
SELECT
    city,
    cm_after_store_per_order AS night_cm_per_order
FROM margin_by_city_period
WHERE period = 'night'
ORDER BY cm_after_store_per_order ASC;

-- Q8: Night repeat rate: of customers with >= 1 night order since launch, what % placed 2+?
CREATE OR REPLACE VIEW q08_night_repeat_rate AS
WITH per_customer AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_margin
    WHERE is_since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    COUNT(*) AS total_night_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS repeat_rate_pct
FROM per_customer;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
CREATE OR REPLACE VIEW q09_refund_rate AS
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(SUM(gmv), 2) AS gross_gmv
FROM orders_margin
WHERE is_since_launch
GROUP BY is_night
ORDER BY period DESC;

-- Q10: How many duplicate order rows did you remove?
CREATE OR REPLACE VIEW q10_duplicates_removed AS
SELECT
    (SELECT COUNT(*) FROM step2_city) - (SELECT COUNT(*) FROM step3_dedup) AS duplicates_removed;

-- Q11: How many raw rows have timestamps stamped in UTC?
CREATE OR REPLACE VIEW q11_raw_utc_rows AS
SELECT COUNT(*) AS raw_utc_rows
FROM step1_tz
WHERE is_raw_utc;

-- Q12: Experiment night orders per assigned user (free_delivery vs control) and % lift since launch.
-- Denominator is ALL assigned users (intent-to-treat), not just users who placed an order.
CREATE OR REPLACE VIEW q12_experiment_lift AS
WITH night_by_cust AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_margin
    WHERE is_since_launch AND is_night
    GROUP BY customer_id
),
by_group AS (
    SELECT
        ea.experiment_group,
        COUNT(*) AS assigned_users,
        SUM(COALESCE(nc.night_orders, 0)) AS night_orders,
        SUM(COALESCE(nc.night_orders, 0))::DOUBLE / COUNT(*) AS orders_per_user
    FROM experiment_assignment ea
    LEFT JOIN night_by_cust nc ON ea.customer_id = nc.customer_id
    GROUP BY ea.experiment_group
)
SELECT
    MAX(orders_per_user) FILTER (WHERE experiment_group = 'free_delivery') AS free_delivery_rate,
    MAX(orders_per_user) FILTER (WHERE experiment_group = 'control') AS control_rate,
    100.0 * (
        MAX(orders_per_user) FILTER (WHERE experiment_group = 'free_delivery')
        / MAX(orders_per_user) FILTER (WHERE experiment_group = 'control')
        - 1.0
    ) AS lift_pct,
    MAX(assigned_users) FILTER (WHERE experiment_group = 'free_delivery') AS free_delivery_users,
    MAX(assigned_users) FILTER (WHERE experiment_group = 'control') AS control_users,
    MAX(night_orders) FILTER (WHERE experiment_group = 'free_delivery') AS free_delivery_orders,
    MAX(night_orders) FILTER (WHERE experiment_group = 'control') AS control_orders
FROM by_group;

-- Unified answer table: question, computed answer, and named SQL query/view.
CREATE OR REPLACE TABLE answer_table AS
SELECT 1 AS question_num,
       'How many delivered orders are there after cleaning (all 16 weeks)?' AS question,
       printf('%,d', (SELECT delivered_orders FROM q01_delivered_orders)) AS answer,
       'q01_delivered_orders' AS query_name
UNION ALL
SELECT 2,
       'What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.',
       (SELECT string_agg(city_rank || '. ' || city || ' ₹' || printf('%,.0f', ROUND(net_gmv, 0)), '; ' ORDER BY city_rank)
        FROM q02_net_gmv_by_city),
       'q02_net_gmv_by_city'
UNION ALL
SELECT 3,
       'What share of orders since launch are night orders (%)?',
       (SELECT printf('%.2f%%', night_share_pct) FROM q03_night_order_share),
       'q03_night_order_share'
UNION ALL
SELECT 4,
       'What is the average order value (GMV) of night and day orders since launch?',
       (SELECT string_agg(period || ' ₹' || printf('%.2f', avg_gmv), '; ' ORDER BY period DESC)
        FROM q04_aov_night_vs_day),
       'q04_aov_night_vs_day'
UNION ALL
SELECT 5,
       'What is the on-time % (delivered within promised minutes) for night and day since launch?',
       (SELECT string_agg(period || ' ' || printf('%.2f%%', on_time_pct), '; ' ORDER BY period DESC)
        FROM q05_ontime_pct),
       'q05_ontime_pct'
UNION ALL
SELECT 6,
       'Contribution margin per order for night and day since launch (including empty store-nights)?',
       (SELECT string_agg(period || ' ' || CASE WHEN cm_per_order < 0 THEN '-₹' ELSE '₹' END || printf('%.2f', ABS(cm_per_order)), '; ' ORDER BY period DESC)
        FROM q06_cm_per_order),
       'q06_cm_per_order'
UNION ALL
SELECT 7,
       'Which city has the most negative contribution margin per night order?',
       (SELECT city || ' -₹' || printf('%.2f', ABS(night_cm_per_order))
        FROM q07_worst_city_night_cm LIMIT 1),
       'q07_worst_city_night_cm'
UNION ALL
SELECT 8,
       'Night repeat rate (% of night customers since launch with 2+ night orders)?',
       (SELECT printf('%.2f%% (%,d of %,d)', repeat_rate_pct, repeat_customers, total_night_customers)
        FROM q08_night_repeat_rate),
       'q08_night_repeat_rate'
UNION ALL
SELECT 9,
       'Refund rate (refunded GMV as % of GMV) for night and day orders since launch?',
       (SELECT string_agg(period || ' ' || printf('%.2f%%', refund_rate_pct), '; ' ORDER BY period DESC)
        FROM q09_refund_rate),
       'q09_refund_rate'
UNION ALL
SELECT 10,
       'How many duplicate order rows did you remove?',
       printf('%,d', (SELECT duplicates_removed FROM q10_duplicates_removed)),
       'q10_duplicates_removed'
UNION ALL
SELECT 11,
       'How many raw rows have timestamps stamped in UTC?',
       printf('%,d', (SELECT raw_utc_rows FROM q11_raw_utc_rows)),
       'q11_raw_utc_rows'
UNION ALL
SELECT 12,
       'Experiment: night orders per assigned user (free_delivery vs control) and % lift?',
       (SELECT printf('free %.4f; control %.4f; lift %.2f%%', free_delivery_rate, control_rate, lift_pct)
        FROM q12_experiment_lift),
       'q12_experiment_lift';
