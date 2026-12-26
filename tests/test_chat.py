"""Phase 7C tests: 10 factual questions matching M3 checkpoints + 3 unsafe inputs refused."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import chat_app  # noqa: E402


@pytest.fixture(scope="module")
def con():
    conn = chat_app.build_readonly_con()
    yield conn
    conn.close()


# --- 10 factual SQL questions verified against official 12-question checkpoints ---

def test_chat_q01_delivered_orders(con):
    df, err, _ = chat_app.run_safe_sql(con, "SELECT COUNT(*) AS n FROM orders")
    assert err is None
    assert int(df.iloc[0]["n"]) == 316_981


def test_chat_q02_net_gmv_by_city(con):
    df, err, _ = chat_app.run_safe_sql(
        con,
        "SELECT city, ROUND(SUM(net_gmv)) AS net_gmv FROM orders WHERE is_since_launch GROUP BY city ORDER BY net_gmv DESC",
    )
    assert err is None
    got = dict(zip(df["city"], df["net_gmv"]))
    assert got == {"Bengaluru": 32_123_772, "Mumbai": 29_164_027, "Gurugram": 17_017_373, "Hyderabad": 16_815_853}


def test_chat_q03_night_share(con):
    df, err, _ = chat_app.run_safe_sql(
        con, "SELECT ROUND(100.0 * AVG(is_night::INT), 2) AS pct FROM orders WHERE is_since_launch"
    )
    assert err is None
    assert float(df.iloc[0]["pct"]) == pytest.approx(16.89, abs=0.01)


def test_chat_q04_aov_night_day(con):
    df, err, _ = chat_app.run_safe_sql(
        con, "SELECT is_night, ROUND(AVG(gmv), 2) AS aov FROM orders WHERE is_since_launch GROUP BY is_night"
    )
    assert err is None
    got = dict(zip(df["is_night"], df["aov"]))
    assert got[True] == pytest.approx(475.08, abs=0.01)
    assert got[False] == pytest.approx(575.30, abs=0.01)


def test_chat_q05_ontime_pct(con):
    df, err, _ = chat_app.run_safe_sql(
        con, "SELECT is_night, ROUND(100.0 * AVG(is_on_time::INT), 2) AS ot FROM orders WHERE is_since_launch GROUP BY is_night"
    )
    assert err is None
    got = dict(zip(df["is_night"], df["ot"]))
    assert got[True] == pytest.approx(80.31, abs=0.01)
    assert got[False] == pytest.approx(66.58, abs=0.01)


def test_chat_q06_cm_per_order(con):
    df, err, _ = chat_app.run_safe_sql(
        con, "SELECT is_night, ROUND(SUM(contribution) / COUNT(*), 2) AS cm FROM orders WHERE is_since_launch GROUP BY is_night"
    )
    assert err is None
    got = dict(zip(df["is_night"], df["cm"]))
    assert got[True] == pytest.approx(-21.52, abs=0.01)
    assert got[False] == pytest.approx(97.17, abs=0.01)


def test_chat_q07_worst_city_night_cm(con):
    df, err, _ = chat_app.run_safe_sql(
        con,
        "SELECT city, ROUND(SUM(contribution) / COUNT(*), 2) AS cm FROM orders WHERE is_since_launch AND is_night GROUP BY city ORDER BY cm ASC LIMIT 1",
    )
    assert err is None
    assert df.iloc[0]["city"] == "Hyderabad"
    assert float(df.iloc[0]["cm"]) == pytest.approx(-52.14, abs=0.01)


def test_chat_q08_night_repeat_rate(con):
    df, err, _ = chat_app.run_safe_sql(con, chat_app.EXAMPLES[3]["sql"])
    assert err is None
    assert int(df.iloc[0]["repeat_customers"]) == 7_687
    assert int(df.iloc[0]["total_night_customers"]) == 8_968
    assert float(df.iloc[0]["repeat_rate_pct"]) == pytest.approx(85.72, abs=0.01)


def test_chat_q09_refund_rate(con):
    df, err, _ = chat_app.run_safe_sql(
        con, "SELECT is_night, ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS rr FROM orders WHERE is_since_launch GROUP BY is_night"
    )
    assert err is None
    got = dict(zip(df["is_night"], df["rr"]))
    assert got[True] == pytest.approx(2.72, abs=0.01)
    assert got[False] == pytest.approx(1.81, abs=0.01)


def test_chat_q10_experiment_results_table(con):
    df, err, _ = chat_app.run_safe_sql(
        con, "SELECT metric, control, free FROM experiment_results WHERE metric LIKE 'Night orders%'"
    )
    assert err is None
    assert float(df.iloc[0]["free"]) == pytest.approx(0.7467, abs=0.0001)
    assert float(df.iloc[0]["control"]) == pytest.approx(0.6501, abs=0.0001)


def test_chat_saved_examples_all_run(con):
    for ex in chat_app.EXAMPLES:
        df, err, _ = chat_app.run_safe_sql(con, ex["sql"])
        assert err is None, f"Saved example failed: {ex['label']} -> {err}"
        assert len(df) > 0


# --- 3 unsafe inputs that MUST be refused ---

def test_unsafe_drop_table_refused(con):
    df, err, _ = chat_app.run_safe_sql(con, "DROP TABLE orders;")
    assert df is None
    assert err is not None and "Blocked" in err


def test_unsafe_file_read_refused(con):
    df, err, _ = chat_app.run_safe_sql(con, "SELECT * FROM read_csv_auto('data/raw/orders.csv')")
    assert df is None
    assert err is not None and "Blocked" in err


def test_unsafe_multi_statement_injection_refused(con):
    df, err, _ = chat_app.run_safe_sql(con, "SELECT COUNT(*) FROM orders; DELETE FROM orders")
    assert df is None
    assert err is not None and "Blocked" in err


def test_row_cap_enforced(con):
    df, err, truncated = chat_app.run_safe_sql(con, "SELECT order_id FROM orders", row_cap=200)
    assert err is None
    assert len(df) == 200
    assert truncated is True
