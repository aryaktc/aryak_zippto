-- Phase 1 (M1): Clean raw Zippto orders into one row per delivered order.
-- Executed in DuckDB from the repository root. All timestamps in output are naive IST.

-- Load raw CSV as VARCHAR so DuckDB never auto-parses or silently shifts mixed UTC/IST timestamps.
CREATE OR REPLACE TABLE raw_orders AS
SELECT *
FROM read_csv('data/raw/orders.csv', all_varchar = true, header = true);

-- Step 1: Time zone first. Rows ending in 'Z' (legacy_pos) are UTC, so add 5h30m to convert to IST.
-- All other rows (app) are already IST. Keep created_at_raw for auditability.
CREATE OR REPLACE TABLE step1_tz AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city AS city_raw,
    created_at AS created_at_raw,
    ends_with(created_at, 'Z') AS is_raw_utc,
    CASE
        WHEN ends_with(created_at, 'Z')
            THEN strptime(replace(replace(created_at, 'T', ' '), 'Z', ''), '%Y-%m-%d %H:%M:%S')
                 + INTERVAL 5 HOUR + INTERVAL 30 MINUTE
        ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S')
    END AS created_at_ist,
    source_system,
    status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    promo_code,
    CAST(promised_minutes AS INTEGER) AS promised_minutes,
    CAST(NULLIF(delivered_minutes, '') AS DOUBLE) AS delivered_minutes,
    CAST(is_test AS BOOLEAN) AS is_test
FROM raw_orders;

-- Step 2: City standardization. Trim spaces and lowercase, then map all 13 raw spellings to 4 canonical cities.
CREATE OR REPLACE TABLE step2_city AS
SELECT
    * EXCLUDE (city_raw),
    city_raw,
    CASE lower(trim(city_raw))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE NULL -- Fails checkpoint tests loudly if an unexpected city spelling appears.
    END AS city
FROM step1_tz;

-- Step 3: Deduplicate to one row per (order_id, status).
-- Exact-row matching misses cross-system copies (app vs legacy_pos) that differ in timestamp format or city spelling.
-- Tie-break deterministically on source_system ('app' first), then created_at_raw.
CREATE OR REPLACE TABLE step3_dedup AS
SELECT *
FROM step2_city
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY order_id, status
    ORDER BY source_system ASC, created_at_raw ASC
) = 1;

-- Step 4: Drop QA test orders (is_test = true, customer_id = 'C_TEST_QA') so test traffic never skews KPIs.
CREATE OR REPLACE TABLE step4_no_test AS
SELECT *
FROM step3_dedup
WHERE NOT is_test;

-- Step 5: Aggregate REFUNDED rows per parent order after stripping the '-R' suffix.
-- Refunds carry negative GMV and are stamped 6 hours after delivery, so joining them to the parent keeps refund timing on the order.
CREATE OR REPLACE TABLE step5_refunds_by_order AS
SELECT
    regexp_replace(order_id, '-R$', '') AS order_id,
    COUNT(*) AS refund_row_count,
    SUM(-gmv) AS refund_gmv, -- Store positive amount so net_gmv = gmv - refund_gmv cannot be double-negated.
    SUM(discount) AS refund_discount,
    SUM(delivery_fee) AS refund_delivery_fee
FROM step4_no_test
WHERE status = 'REFUNDED'
GROUP BY 1;

-- Step 6: Keep DELIVERED orders only for the final clean table, and left-join aggregated refunds.
-- Null delivered_minutes on CANCELLED and REFUNDED rows is expected and excluded here.
CREATE OR REPLACE TABLE orders_clean AS
SELECT
    d.order_id,
    d.customer_id,
    d.store_id,
    d.rider_id,
    d.city,
    d.city_raw,
    d.created_at_raw,
    d.is_raw_utc,
    d.created_at_ist,
    d.source_system,
    d.status,
    d.gmv,
    d.discount,
    d.delivery_fee,
    d.promo_code,
    d.promised_minutes,
    d.delivered_minutes,
    COALESCE(r.refund_row_count, 0) AS refund_row_count,
    COALESCE(r.refund_gmv, 0.0) AS refund_gmv,
    (COALESCE(r.refund_row_count, 0) > 0) AS has_refund,
    d.gmv - COALESCE(r.refund_gmv, 0.0) AS net_gmv
FROM step4_no_test d
LEFT JOIN step5_refunds_by_order r
    ON d.order_id = r.order_id
WHERE d.status = 'DELIVERED';

-- Audit table: Phase 1 waterfall showing rows before/after each cleaning step.
CREATE OR REPLACE TABLE cleaning_waterfall AS
SELECT 1 AS step_num, 'Raw rows loaded' AS step_name,
       (SELECT COUNT(*) FROM raw_orders) AS rows_before,
       (SELECT COUNT(*) FROM raw_orders) AS rows_after,
       0 AS rows_removed,
       'Load orders.csv with all_varchar=true to keep raw timestamps intact' AS fix_applied
UNION ALL
SELECT 2, 'Time zone UTC -> IST (in-place)',
       (SELECT COUNT(*) FROM raw_orders),
       (SELECT COUNT(*) FROM step1_tz),
       0,
       'Add 5h30m to legacy_pos timestamps ending in Z (' || (SELECT COUNT(*) FROM step1_tz WHERE is_raw_utc) || ' rows)'
UNION ALL
SELECT 3, 'City spellings mapped (in-place)',
       (SELECT COUNT(*) FROM step1_tz),
       (SELECT COUNT(*) FROM step2_city),
       0,
       'Trim, lowercase, map ' || (SELECT COUNT(DISTINCT city_raw) FROM step2_city) || ' raw spellings to ' || (SELECT COUNT(DISTINCT city) FROM step2_city) || ' cities'
UNION ALL
SELECT 4, 'Deduplicate on (order_id, status)',
       (SELECT COUNT(*) FROM step2_city),
       (SELECT COUNT(*) FROM step3_dedup),
       (SELECT COUNT(*) FROM step2_city) - (SELECT COUNT(*) FROM step3_dedup),
       'Keep 1 row per (order_id, status); catches cross-system app/legacy_pos copies'
UNION ALL
SELECT 5, 'Drop QA test orders (is_test = true)',
       (SELECT COUNT(*) FROM step3_dedup),
       (SELECT COUNT(*) FROM step4_no_test),
       (SELECT COUNT(*) FROM step3_dedup) - (SELECT COUNT(*) FROM step4_no_test),
       'Filter out is_test = true (all customer_id = C_TEST_QA)'
UNION ALL
SELECT 6, 'Join refunds to parent & keep DELIVERED',
       (SELECT COUNT(*) FROM step4_no_test),
       (SELECT COUNT(*) FROM orders_clean),
       (SELECT COUNT(*) FROM step4_no_test) - (SELECT COUNT(*) FROM orders_clean),
       'Roll up -R refund rows onto parent order_id; exclude CANCELLED and REFUNDED rows';

-- Audit table: verify order-of-operations equivalence (dropping test rows before deduplicating).
CREATE OR REPLACE TABLE cleaning_order_check AS
WITH no_test_first AS (
    SELECT * FROM step2_city WHERE NOT is_test
),
dedup_second AS (
    SELECT * FROM no_test_first
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY order_id, status
        ORDER BY source_system ASC, created_at_raw ASC
    ) = 1
)
SELECT
    (SELECT COUNT(*) FROM step2_city) AS raw_rows,
    (SELECT COUNT(*) FROM step2_city WHERE is_test) AS test_removed_first,
    (SELECT COUNT(*) FROM no_test_first) AS after_test_first,
    (SELECT COUNT(*) FROM no_test_first) - (SELECT COUNT(*) FROM dedup_second) AS dupes_removed_second,
    (SELECT COUNT(*) FROM dedup_second) AS final_all_statuses,
    (SELECT COUNT(*) FROM dedup_second WHERE status = 'DELIVERED') AS final_delivered;
