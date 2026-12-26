"""Phase 5 (M5): Export UTF-8 CSV data sources for Looker Studio (Data Studio).

Creates four standalone files under dashboard/data/ (each under 100 MB, no blending needed):
  - looker_orders.csv       (316,981 delivered orders with SQL-computed margin & flags)
  - sim_inputs.csv          (8 rows: 4 cities x 2 behaviours, scaled to all assigned users)
  - experiment_results.csv  (7 customer-level ITT metrics with 95% CIs and p-values)
  - experiment_weekly.csv   (weeks 9-16 lift % with 95% CIs)
"""
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "clean" / "zippto.duckdb"
CLEAN_DIR = ROOT / "data" / "clean"
OUT_DIR = ROOT / "dashboard" / "data"
MAX_BYTES = 100 * 1024 * 1024  # Looker Studio File Upload limit (100 MB)


def export_looker_orders(con: duckdb.DuckDBPyConnection, out_path: Path) -> None:
    """Export one row per cleaned delivered order with YYYY-MM-DD dates and 0/1 flags."""
    query = """
    WITH night_repeat AS (
        SELECT
            customer_id,
            1 AS night_repeat_customer
        FROM orders_margin
        WHERE is_since_launch AND is_night
        GROUP BY customer_id
        HAVING COUNT(*) >= 2
    )
    SELECT
        m.order_id,
        m.customer_id,
        m.store_id,
        m.city,
        strftime(m.order_date_ist, '%Y-%m-%d') AS order_date,
        -- Week 1 starts Monday 2026-08-03; night launch is Week 9 (2026-09-28).
        CAST(FLOOR(DATEDIFF('day', DATE '2026-08-03', m.order_date_ist) / 7) + 1 AS INTEGER) AS week,
        m.is_since_launch::INTEGER AS since_launch,
        m.hour_ist AS hour,
        m.hour_band,
        m.is_night::INTEGER AS night_flag,
        ea.experiment_group,
        ROUND(m.gmv, 2) AS gmv,
        ROUND(m.discount, 2) AS discount,
        ROUND(m.delivery_fee, 2) AS delivery_fee,
        ROUND(m.refund_gmv, 2) AS refund,
        ROUND(m.net_revenue, 6) AS net_revenue,
        ROUND(m.rider_cost, 2) AS rider_cost,
        ROUND(m.packaging_cost, 2) AS packaging,
        -- Keep 6 decimals on allocated store_cost & contribution so totals match SQL ₹2,060,800 with no rounding drift.
        ROUND(m.store_cost, 6) AS store_cost,
        ROUND(m.contribution, 6) AS contribution,
        m.is_on_time::INTEGER AS on_time,
        COALESCE(nr.night_repeat_customer, 0) AS night_repeat_customer
    FROM orders_margin m
    JOIN experiment_assignment ea ON m.customer_id = ea.customer_id
    LEFT JOIN night_repeat nr ON m.customer_id = nr.customer_id
    ORDER BY m.created_at_ist, m.order_id
    """
    con.execute(f"COPY ({query}) TO '{out_path.as_posix()}' (HEADER, DELIMITER ',')")


def export_sim_inputs(con: duckdb.DuckDBPyConnection, out_path: Path) -> pd.DataFrame:
    """Export one row per (city, behaviour) for night orders since launch, scaled to all assigned users."""
    query = """
    WITH city_totals AS (
        SELECT
            city,
            COUNT(*) AS total_assigned_users
        FROM exp_users
        GROUP BY city
    ),
    city_arm_users AS (
        SELECT
            city,
            experiment_group AS behaviour,
            COUNT(*) AS arm_assigned_users
        FROM exp_users
        GROUP BY city, experiment_group
    ),
    city_arm_orders AS (
        SELECT
            o.city,
            u.experiment_group AS behaviour,
            COUNT(*) AS observed_night_orders,
            AVG(o.net_revenue) AS avg_net_revenue,
            AVG(o.rider_cost) AS rider_cost,
            AVG(o.packaging_cost) AS packaging
        FROM orders_margin o
        JOIN exp_users u ON o.customer_id = u.customer_id
        WHERE o.is_since_launch AND o.is_night
        GROUP BY o.city, u.experiment_group
    )
    SELECT
        a.city,
        a.behaviour,
        -- Scale each arm's night orders to 100% of assigned customers in the city for apples-to-apples simulation.
        ROUND(o.observed_night_orders::DOUBLE * ct.total_assigned_users / a.arm_assigned_users, 2) AS orders_scaled,
        ROUND(o.avg_net_revenue, 4) AS avg_net_revenue,
        ROUND(o.rider_cost, 2) AS rider_cost,
        ROUND(o.packaging, 2) AS packaging
    FROM city_arm_users a
    JOIN city_totals ct ON a.city = ct.city
    JOIN city_arm_orders o ON a.city = o.city AND a.behaviour = o.behaviour
    ORDER BY a.city, a.behaviour
    """
    df = con.execute(query).fetchdf()
    df.to_csv(out_path, index=False, encoding="utf-8")
    return df


def export_experiment_csvs(results_path: Path, weekly_path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Export experiment_results.csv and experiment_weekly.csv from Phase 4 outputs."""
    eff = pd.read_csv(CLEAN_DIR / "exp_effects.csv")
    res = pd.DataFrame({
        "metric": eff["metric"],
        "control": eff["control_mean"].round(6),
        "free": eff["free_mean"].round(6),
        "difference": eff["diff"].round(6),
        "ci_low": eff["diff_ci_low"].round(6),
        "ci_high": eff["diff_ci_high"].round(6),
        "p_value": eff["p_value"],
    })
    res.to_csv(results_path, index=False, encoding="utf-8")

    wk = pd.read_csv(CLEAN_DIR / "exp_weekly_novelty.csv")
    wk_out = pd.DataFrame({
        "week": wk["week_num"].astype(int),
        "lift": wk["lift_pct"].round(4),
        "ci_low": wk["lift_ci_low"].round(4),
        "ci_high": wk["lift_ci_high"].round(4),
    })
    wk_out.to_csv(weekly_path, index=False, encoding="utf-8")
    return res, wk_out


def verify_exports(sim_df: pd.DataFrame, paths: list[Path]) -> None:
    """Print file sizes, Checkpoints for Overview slice, and Simulator defaults / 2-store checks."""
    print("=== Looker Studio CSV Sizes ===")
    for p in paths:
        size_mb = p.stat().st_size / (1024 * 1024)
        assert p.stat().st_size < MAX_BYTES, f"{p.name} exceeds 100 MB Looker limit!"
        print(f"  {p.name:25s} {size_mb:6.2f} MB")

    con = duckdb.connect()
    lo_path = (OUT_DIR / "looker_orders.csv").as_posix()
    overview = con.execute(
        f"""
        SELECT
            COUNT(*) AS orders,
            ROUND(SUM(gmv) / COUNT(order_id), 2) AS aov,
            ROUND(SUM(contribution) / COUNT(order_id), 2) AS margin_per_order,
            ROUND(100.0 * AVG(on_time), 2) AS on_time_pct,
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN night_repeat_customer = 1 THEN customer_id END)
                  / COUNT(DISTINCT customer_id), 2) AS repeat_rate_pct
        FROM read_csv_auto('{lo_path}')
        WHERE since_launch = 1 AND hour_band = 'Night 00-04'
        """
    ).fetchdf()
    print("\n=== Overview Scorecard Check (since_launch=1, hour_band='Night 00-04') ===")
    print(overview.to_string(index=False))

    print("\n=== Simulator Check (control, store_cost=2300, rider_cost=58, demand=100%) ===")
    ctrl = sim_df.loc[sim_df["behaviour"] == "control"].copy()
    for label, stores_gh in [("4 stores everywhere (default)", 4), ("2 stores in GH, 4 in BM", 2)]:
        tmp = ctrl.copy()
        tmp["stores"] = tmp["city"].apply(lambda c: stores_gh if c in ("Gurugram", "Hyderabad") else 4)
        tmp["cm_before_store"] = tmp["avg_net_revenue"] - 58.0 - tmp["packaging"]
        tmp["profit"] = tmp["orders_scaled"] * tmp["cm_before_store"] - tmp["stores"] * 56 * 2300.0
        tmp["orders_per_store_night"] = tmp["orders_scaled"] / (tmp["stores"] * 56)
        tmp["breakeven_orders"] = 2300.0 / tmp["cm_before_store"]
        print(f"\n  [{label}]")
        print(tmp[["city", "stores", "orders_scaled", "orders_per_store_night", "breakeven_orders", "profit"]].round(2).to_string(index=False))
        print(f"  TOTAL PROFIT: INR {tmp['profit'].sum():,.2f}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        orders_path = OUT_DIR / "looker_orders.csv"
        sim_path = OUT_DIR / "sim_inputs.csv"
        exp_res_path = OUT_DIR / "experiment_results.csv"
        exp_wk_path = OUT_DIR / "experiment_weekly.csv"

        export_looker_orders(con, orders_path)
        sim_df = export_sim_inputs(con, sim_path)
        export_experiment_csvs(exp_res_path, exp_wk_path)
        # Export answer_table.csv so the Streamlit chat app answers Q10/Q11 without data/raw/.
        ans_path = CLEAN_DIR / "answer_table.csv"
        con.execute(f"COPY answer_table TO '{ans_path.as_posix()}' (HEADER, DELIMITER ',')")

        verify_exports(sim_df, [orders_path, sim_path, exp_res_path, exp_wk_path])
    finally:
        con.close()


if __name__ == "__main__":
    main()
