-- Phase 7A (Bonus): Do night users order more during the day?
-- Observational difference-in-differences style comparison across all 42,000 assigned users.
-- Pre = 2026-08-03 to 2026-09-27 (Weeks 1-8); Post = 2026-09-28 to 2026-11-22 (Weeks 9-16).
-- Note: Night-user status is defined on post-launch behaviour (self-selected), so NOT causal.

CREATE OR REPLACE TABLE day_behaviour_customer AS
WITH night_users AS (
    SELECT DISTINCT customer_id
    FROM orders_margin
    WHERE is_since_launch AND is_night
),
day_agg AS (
    SELECT
        customer_id,
        COUNT(*) FILTER (WHERE NOT is_since_launch AND NOT is_night) AS pre_day_orders,
        COUNT(*) FILTER (WHERE is_since_launch AND NOT is_night) AS post_day_orders
    FROM orders_margin
    GROUP BY customer_id
)
SELECT
    u.customer_id,
    u.experiment_group,
    u.city,
    -- Include every assigned customer with zero-order defaults.
    (nu.customer_id IS NOT NULL)::INTEGER AS is_night_user,
    COALESCE(d.pre_day_orders, 0) AS pre_day_orders,
    COALESCE(d.post_day_orders, 0) AS post_day_orders,
    COALESCE(d.post_day_orders, 0) - COALESCE(d.pre_day_orders, 0) AS delta_day_orders
FROM exp_users u
LEFT JOIN night_users nu ON u.customer_id = nu.customer_id
LEFT JOIN day_agg d ON u.customer_id = d.customer_id;

-- Weekly day orders per user across Weeks 1-16 for night users vs other users.
-- Aggregated in SQL so Python only plots.
CREATE OR REPLACE TABLE day_behaviour_weekly AS
WITH group_counts AS (
    SELECT is_night_user, COUNT(*) AS users
    FROM day_behaviour_customer
    GROUP BY is_night_user
),
weeks AS (
    SELECT w AS week_num FROM generate_series(1, 16) AS t(w)
),
wk_orders AS (
    SELECT
        CAST(FLOOR(DATEDIFF('day', DATE '2026-08-03', o.order_date_ist) / 7) + 1 AS INTEGER) AS week_num,
        c.is_night_user,
        COUNT(*) AS day_orders
    FROM orders_margin o
    JOIN day_behaviour_customer c ON o.customer_id = c.customer_id
    WHERE NOT o.is_night
    GROUP BY 1, 2
)
SELECT
    w.week_num,
    g.is_night_user,
    g.users,
    COALESCE(o.day_orders, 0) AS day_orders,
    COALESCE(o.day_orders, 0)::DOUBLE / g.users AS day_orders_per_user
FROM weeks w
CROSS JOIN group_counts g
LEFT JOIN wk_orders o
    ON w.week_num = o.week_num
   AND g.is_night_user = o.is_night_user
ORDER BY w.week_num, g.is_night_user DESC;
