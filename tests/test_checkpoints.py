"""Checkpoint tests for Phase 1 (M1), Phase 2 (M2), and Phase 3 (M3)."""
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "clean" / "zippto.duckdb"
PARQUET_PATH = ROOT / "data" / "clean" / "orders.parquet"
WATERFALL_PNG = ROOT / "report" / "charts" / "m2_gmv_waterfall_night_vs_day.png"


@pytest.fixture(scope="module")
def con():
    assert DB_PATH.exists(), f"Missing {DB_PATH}; run python analysis/run_pipeline.py first."
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    yield conn
    conn.close()


# --- Phase 1 (M1): Cleaning ---

def test_raw_and_utc_counts(con):
    raw_rows = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
    raw_utc = con.execute("SELECT COUNT(*) FROM step1_tz WHERE is_raw_utc").fetchone()[0]
    assert raw_rows == 340_249
    assert raw_utc == 102_224


def test_utc_flag_matches_legacy_pos(con):
    mismatch = con.execute(
        "SELECT COUNT(*) FROM step1_tz WHERE is_raw_utc != (source_system = 'legacy_pos')"
    ).fetchone()[0]
    assert mismatch == 0


def test_city_mapping_complete_and_matches_stores(con):
    null_cities = con.execute("SELECT COUNT(*) FROM step2_city WHERE city IS NULL").fetchone()[0]
    distinct_raw = con.execute("SELECT COUNT(DISTINCT city_raw) FROM step2_city").fetchone()[0]
    distinct_clean = con.execute("SELECT COUNT(DISTINCT city) FROM step2_city").fetchone()[0]
    store_mismatch = con.execute(
        """
        SELECT COUNT(*)
        FROM orders_clean o
        JOIN dim_stores s ON o.store_id = s.store_id
        WHERE o.city != s.city
        """
    ).fetchone()[0]
    assert null_cities == 0
    assert distinct_raw == 13
    assert distinct_clean == 4
    assert store_mismatch == 0


def test_dedup_and_test_removal_checkpoints(con):
    after_dedup = con.execute("SELECT COUNT(*) FROM step3_dedup").fetchone()[0]
    after_test = con.execute("SELECT COUNT(*) FROM step4_no_test").fetchone()[0]
    assert 340_249 - after_dedup == 3_702
    assert after_dedup - after_test == 900
    assert after_test == 335_647


def test_duplicate_pairs_identical_after_tz_and_city_fix(con):
    diff_pairs = con.execute(
        """
        SELECT COUNT(*)
        FROM (
            SELECT order_id, status
            FROM step2_city
            GROUP BY order_id, status
            HAVING COUNT(*) > 1
               AND (
                   COUNT(DISTINCT created_at_ist) > 1
                   OR COUNT(DISTINCT city) > 1
                   OR COUNT(DISTINCT gmv) > 1
                   OR COUNT(DISTINCT discount) > 1
                   OR COUNT(DISTINCT delivery_fee) > 1
                   OR COUNT(DISTINCT is_test) > 1
               )
        )
        """
    ).fetchone()[0]
    assert diff_pairs == 0


def test_status_breakdown_after_dedup_and_test(con):
    counts = dict(con.execute("SELECT status, COUNT(*) FROM step4_no_test GROUP BY status").fetchall())
    assert counts == {"DELIVERED": 316_981, "CANCELLED": 8_661, "REFUNDED": 10_005}


def test_order_of_operations_equivalence(con):
    row = con.execute("SELECT * FROM cleaning_order_check").fetchone()
    assert row == (340_249, 917, 339_332, 3_685, 335_647, 316_981)


def test_refund_join_preserves_every_refund_without_duplication(con):
    clean_rows = con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0]
    distinct_orders = con.execute("SELECT COUNT(DISTINCT order_id) FROM orders_clean").fetchone()[0]
    orphan_refunds = con.execute(
        """
        SELECT COUNT(*)
        FROM step5_refunds_by_order r
        LEFT JOIN orders_clean d ON r.order_id = d.order_id
        WHERE d.order_id IS NULL
        """
    ).fetchone()[0]
    raw_ref_sum = con.execute(
        "SELECT ROUND(SUM(-gmv), 2) FROM step4_no_test WHERE status = 'REFUNDED'"
    ).fetchone()[0]
    clean_ref_sum = con.execute("SELECT ROUND(SUM(refund_gmv), 2) FROM orders_clean").fetchone()[0]
    assert clean_rows == 316_981
    assert distinct_orders == 316_981
    assert orphan_refunds == 0
    assert clean_ref_sum == raw_ref_sum


def test_no_unexpected_nulls_in_clean_delivered_orders(con):
    nulls = con.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE delivered_minutes IS NULL),
            COUNT(*) FILTER (WHERE created_at_ist IS NULL),
            COUNT(*) FILTER (WHERE city IS NULL)
        FROM orders_clean
        """
    ).fetchone()
    assert nulls == (0, 0, 0)


def test_parquet_matches_duckdb_table(con):
    assert PARQUET_PATH.exists()
    pq_rows = con.execute(f"SELECT COUNT(*) FROM read_parquet('{PARQUET_PATH.as_posix()}')").fetchone()[0]
    assert pq_rows == 316_981


# --- Phase 2 (M2): Margin & Store-Night Calendar ---

def test_store_night_calendar_and_total_cost(con):
    row = con.execute("SELECT * FROM store_cost_audit").fetchone()
    store_nights, _, _, allocated, unallocated, total = row
    assert store_nights == 16 * 56 == 896
    assert allocated + unallocated == pytest.approx(2_060_800.0, abs=0.01)
    assert total == pytest.approx(2_060_800.0, abs=0.01)


def test_no_night_orders_on_non_night_enabled_stores(con):
    bad = con.execute(
        """
        SELECT COUNT(*) FROM orders_margin
        WHERE is_since_launch AND is_night AND NOT night_enabled
        """
    ).fetchone()[0]
    assert bad == 0


def test_margin_row_count_and_waterfall_chart_exists(con):
    rows = con.execute("SELECT COUNT(*) FROM orders_margin").fetchone()[0]
    assert rows == 316_981
    assert WATERFALL_PNG.exists()


def test_gmv_waterfall_reconciles(con):
    rows = con.execute("SELECT * FROM gmv_waterfall_night_vs_day").fetchall()
    for row in rows:
        _, _, gmv, disc, _, cogs, fee, net_rev, rider, pkg, cm_before, store, contrib = row
        assert gmv + disc + cogs + fee == pytest.approx(net_rev, abs=0.05)
        assert net_rev + rider + pkg == pytest.approx(cm_before, abs=0.05)
        assert cm_before + store == pytest.approx(contrib, abs=0.05)


# --- Phase 3 (M3): 12 Business Questions ---

def test_q01_delivered_orders(con):
    assert con.execute("SELECT delivered_orders FROM q01_delivered_orders").fetchone()[0] == 316_981


def test_q02_net_gmv_by_city(con):
    rows = dict(con.execute("SELECT city, ROUND(net_gmv) FROM q02_net_gmv_by_city").fetchall())
    assert rows == {
        "Bengaluru": 32_123_772,
        "Mumbai": 29_164_027,
        "Gurugram": 17_017_373,
        "Hyderabad": 16_815_853,
    }


def test_q03_night_share_pct(con):
    assert con.execute("SELECT night_share_pct FROM q03_night_order_share").fetchone()[0] == pytest.approx(16.89, abs=0.01)


def test_q04_aov(con):
    rows = dict(con.execute("SELECT period, avg_gmv FROM q04_aov_night_vs_day").fetchall())
    assert rows["night"] == pytest.approx(475.08, abs=0.01)
    assert rows["day"] == pytest.approx(575.30, abs=0.01)


def test_q05_ontime_pct(con):
    rows = dict(con.execute("SELECT period, on_time_pct FROM q05_ontime_pct").fetchall())
    assert rows["night"] == pytest.approx(80.31, abs=0.01)
    assert rows["day"] == pytest.approx(66.58, abs=0.01)


def test_q06_cm_per_order(con):
    rows = dict(con.execute("SELECT period, cm_per_order FROM q06_cm_per_order").fetchall())
    assert rows["night"] == pytest.approx(-21.52, abs=0.01)
    assert rows["day"] == pytest.approx(97.17, abs=0.01)


def test_q07_worst_city_night_cm(con):
    rows = dict(con.execute("SELECT city, night_cm_per_order FROM q07_worst_city_night_cm").fetchall())
    worst = con.execute("SELECT city, night_cm_per_order FROM q07_worst_city_night_cm LIMIT 1").fetchone()
    assert worst[0] == "Hyderabad"
    assert rows["Hyderabad"] == pytest.approx(-52.14, abs=0.01)
    assert rows["Gurugram"] == pytest.approx(-50.65, abs=0.01)


def test_q08_night_repeat_rate(con):
    rep, total, pct = con.execute("SELECT * FROM q08_night_repeat_rate").fetchone()
    assert rep == 7_687
    assert total == 8_968
    assert pct == pytest.approx(85.72, abs=0.01)


def test_q09_refund_rate(con):
    rows = dict(con.execute("SELECT period, refund_rate_pct FROM q09_refund_rate").fetchall())
    assert rows["night"] == pytest.approx(2.72, abs=0.01)
    assert rows["day"] == pytest.approx(1.81, abs=0.01)


def test_q10_duplicates_removed(con):
    assert con.execute("SELECT duplicates_removed FROM q10_duplicates_removed").fetchone()[0] == 3_702


def test_q11_raw_utc_rows(con):
    assert con.execute("SELECT raw_utc_rows FROM q11_raw_utc_rows").fetchone()[0] == 102_224


def test_q12_experiment_lift(con):
    free_rate, ctrl_rate, lift_pct = con.execute(
        "SELECT free_delivery_rate, control_rate, lift_pct FROM q12_experiment_lift"
    ).fetchone()
    assert free_rate == pytest.approx(0.7467, abs=0.0001)
    assert ctrl_rate == pytest.approx(0.6501, abs=0.0001)
    assert lift_pct == pytest.approx(14.85, abs=0.01)


# --- Phase 4 (M4): Experiment ---

def test_exp_assigned_users_and_split(con):
    counts = dict(
        con.execute("SELECT experiment_group, COUNT(*) FROM exp_customer_metrics GROUP BY 1").fetchall()
    )
    assert counts == {"free_delivery": 21_098, "control": 20_902}
    assert sum(counts.values()) == 42_000


def test_exp_night_economics_per_order_before_store(con):
    rows = dict(
        con.execute("SELECT experiment_group, cm_before_store_per_order FROM exp_night_economics_by_group").fetchall()
    )
    assert rows["free_delivery"] == pytest.approx(37.26, abs=0.02)
    assert rows["control"] == pytest.approx(61.99, abs=0.02)


def test_exp_effects_csv_and_novelty_chart():
    effects_path = ROOT / "data" / "clean" / "exp_effects.csv"
    weekly_path = ROOT / "data" / "clean" / "exp_weekly_novelty.csv"
    chart_path = ROOT / "report" / "charts" / "m4_novelty_curve.png"
    assert effects_path.exists()
    assert weekly_path.exists()
    assert chart_path.exists()

    import pandas as pd
    eff = pd.read_csv(effects_path).set_index("metric")
    wk = pd.read_csv(weekly_path).set_index("week_num")

    conv = eff.loc["Night conversion (share >=1 order)"]
    assert conv["free_mean"] == pytest.approx(0.2153, abs=0.001)
    assert conv["control_mean"] == pytest.approx(0.2118, abs=0.001)
    assert conv["p_value"] > 0.05

    no_u = eff.loc["Night orders per assigned user"]
    assert 9.5 <= no_u["lift_ci_low"] <= 11.5
    assert 18.0 <= no_u["lift_ci_high"] <= 20.5

    ncm = eff.loc["Night CM before store / user (INR)"]
    assert ncm["lift_pct"] == pytest.approx(-31.0, abs=1.0)

    tcm = eff.loc["Total CM before store / user (INR)"]
    assert tcm["lift_pct"] == pytest.approx(-2.0, abs=0.4)
    assert tcm["p_value"] < 0.05

    assert wk.loc[9, "lift_pct"] == pytest.approx(36.6, abs=0.5)
    assert abs(wk.loc[16, "lift_pct"]) < 4.0


# --- Phase 5 (M5): Looker Studio Exports ---

def test_looker_csv_files_exist_and_under_100mb():
    dash_dir = ROOT / "dashboard" / "data"
    expected = [
        "looker_orders.csv",
        "sim_inputs.csv",
        "experiment_results.csv",
        "experiment_weekly.csv",
    ]
    for name in expected:
        p = dash_dir / name
        assert p.exists(), f"Missing {p}; run python analysis/export_looker.py"
        assert p.stat().st_size < 100 * 1024 * 1024


def test_looker_orders_matches_sql_checkpoints(con):
    lo_path = (ROOT / "dashboard" / "data" / "looker_orders.csv").as_posix()
    total_rows = con.execute(f"SELECT COUNT(*) FROM read_csv_auto('{lo_path}')").fetchone()[0]
    assert total_rows == 316_981

    sql_totals = con.execute(
        "SELECT ROUND(SUM(gmv), 2), ROUND(SUM(net_revenue), 2), ROUND(SUM(store_cost), 2), ROUND(SUM(contribution), 2) FROM orders_margin"
    ).fetchone()
    csv_totals = con.execute(
        f"SELECT ROUND(SUM(gmv), 2), ROUND(SUM(net_revenue), 2), ROUND(SUM(store_cost), 2), ROUND(SUM(contribution), 2) FROM read_csv_auto('{lo_path}')"
    ).fetchone()
    for csv_val, sql_val in zip(csv_totals, sql_totals):
        assert csv_val == pytest.approx(sql_val, abs=0.05)

    aov, cm, on_time_pct, repeat_pct = con.execute(
        f"""
        SELECT
            ROUND(SUM(gmv) / COUNT(order_id), 2),
            ROUND(SUM(contribution) / COUNT(order_id), 2),
            ROUND(100.0 * AVG(on_time), 2),
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN night_repeat_customer = 1 THEN customer_id END)
                  / COUNT(DISTINCT customer_id), 2)
        FROM read_csv_auto('{lo_path}')
        WHERE since_launch = 1 AND hour_band = 'Night 00-04'
        """
    ).fetchone()
    assert aov == pytest.approx(475.08, abs=0.01)
    assert cm == pytest.approx(-21.52, abs=0.01)
    assert on_time_pct == pytest.approx(80.31, abs=0.01)
    assert repeat_pct == pytest.approx(85.72, abs=0.01)


def test_looker_sim_inputs_checkpoints():
    import pandas as pd

    sim = pd.read_csv(ROOT / "dashboard" / "data" / "sim_inputs.csv")
    assert len(sim) == 8
    ctrl = sim.loc[sim["behaviour"] == "control"].set_index("city")

    # Default: 4 stores everywhere
    cm_unit = ctrl["avg_net_revenue"] - 58.0 - ctrl["packaging"]
    prof_4 = ctrl["orders_scaled"] * cm_unit - 4 * 56 * 2300.0
    assert prof_4["Bengaluru"] == pytest.approx(75_430, abs=500)
    assert prof_4["Mumbai"] == pytest.approx(-6_086, abs=500)
    assert prof_4["Gurugram"] == pytest.approx(-226_502, abs=500)
    assert prof_4["Hyderabad"] == pytest.approx(-210_871, abs=500)

    # 2 stores in Gurugram and Hyderabad
    prof_2_gh = ctrl["orders_scaled"] * cm_unit - 2 * 56 * 2300.0
    assert prof_2_gh["Gurugram"] == pytest.approx(31_098, abs=500)
    assert prof_2_gh["Hyderabad"] == pytest.approx(46_729, abs=500)


def test_looker_experiment_csv_schemas():
    import pandas as pd

    res = pd.read_csv(ROOT / "dashboard" / "data" / "experiment_results.csv")
    wk = pd.read_csv(ROOT / "dashboard" / "data" / "experiment_weekly.csv")
    assert list(res.columns) == ["metric", "control", "free", "difference", "ci_low", "ci_high", "p_value"]
    assert list(wk.columns) == ["week", "lift", "ci_low", "ci_high"]
    assert len(res) == 7
    assert list(wk["week"]) == list(range(9, 17))
