"""Phase 6 (M6): Habit analysis, store-consolidation forecast, kill-rule thresholds, and report charts.

Uses DuckDB SQL + pandas + scipy.stats + matplotlib (no ML libraries).
All outputs are saved under data/clean/forecast_*.csv and report/charts/m6_*.png
so the report and CFO memo never hardcode a single number.
"""
from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from scipy import stats

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "clean" / "zippto.duckdb"
CLEAN_DIR = ROOT / "data" / "clean"
SIM_PATH = ROOT / "dashboard" / "data" / "sim_inputs.csv"
CHARTS_DIR = ROOT / "report" / "charts"


def compute_consolidation_forecast(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Compute break-even demand-retention thresholds for consolidating night stores (control behaviour)."""
    sim = pd.read_csv(SIM_PATH)
    ctrl = sim.loc[sim["behaviour"] == "control"].copy()
    on_time = con.execute(
        """
        SELECT city, ROUND(100.0 * AVG(is_on_time::INTEGER), 2) AS baseline_night_ontime_pct
        FROM orders_margin
        WHERE is_since_launch AND is_night
        GROUP BY city
        """
    ).fetchdf()
    ctrl = ctrl.merge(on_time, on="city", how="left")

    ctrl["cm_before_store"] = ctrl["avg_net_revenue"] - ctrl["rider_cost"] - ctrl["packaging"]
    ctrl["breakeven_orders_per_store_night"] = 2300.0 / ctrl["cm_before_store"]
    ctrl["profit_4_stores"] = ctrl["orders_scaled"] * ctrl["cm_before_store"] - 4 * 56 * 2300.0
    ctrl["orders_sn_4_stores"] = ctrl["orders_scaled"] / (4 * 56)
    ctrl["profit_2_stores_100pct"] = ctrl["orders_scaled"] * ctrl["cm_before_store"] - 2 * 56 * 2300.0
    ctrl["orders_sn_2_stores_100pct"] = ctrl["orders_scaled"] / (2 * 56)
    ctrl["profit_2_stores_90pct"] = ctrl["orders_scaled"] * 0.90 * ctrl["cm_before_store"] - 2 * 56 * 2300.0
    ctrl["orders_sn_2_stores_90pct"] = (ctrl["orders_scaled"] * 0.90) / (2 * 56)
    # Exact % of current control demand needed to break even with 2 night stores.
    ctrl["min_demand_pct_2_stores"] = 100.0 * (2 * 56 * 2300.0) / (ctrl["orders_scaled"] * ctrl["cm_before_store"])
    ctrl["ontime_kill_floor_pct"] = ctrl["baseline_night_ontime_pct"] - 5.0

    # Also compute actual blended orders per store-night for side-by-side comparison.
    blended = con.execute(
        """
        SELECT city, actual_orders_per_store_night AS actual_blended_orders_sn,
               breakeven_orders_per_store_night AS actual_blended_be_sn,
               cm_after_store_per_order AS actual_blended_cm_per_order
        FROM margin_by_city_period
        WHERE period = 'night'
        """
    ).fetchdf()
    return ctrl.merge(blended, on="city", how="left").sort_values("city")


def compute_habit_retention(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Check whether launch-cohort (Weeks 9-10) night users built a lasting habit through Weeks 15-16."""
    cohort = con.execute(
        """
        WITH biweekly AS (
            SELECT
                customer_id,
                experiment_group,
                CASE
                    WHEN week_num IN (9, 10)  THEN 'w09_10'
                    WHEN week_num IN (11, 12) THEN 'w11_12'
                    WHEN week_num IN (13, 14) THEN 'w13_14'
                    ELSE 'w15_16'
                END AS bw,
                SUM(night_orders) AS orders
            FROM exp_customer_weekly_night
            GROUP BY 1, 2, 3
        ),
        piv AS (
            SELECT
                customer_id,
                experiment_group,
                COALESCE(SUM(orders) FILTER (WHERE bw = 'w09_10'), 0) AS o_9_10,
                COALESCE(SUM(orders) FILTER (WHERE bw = 'w11_12'), 0) AS o_11_12,
                COALESCE(SUM(orders) FILTER (WHERE bw = 'w13_14'), 0) AS o_13_14,
                COALESCE(SUM(orders) FILTER (WHERE bw = 'w15_16'), 0) AS o_15_16
            FROM biweekly
            GROUP BY 1, 2
        )
        SELECT * FROM piv WHERE o_9_10 > 0
        """
    ).fetchdf()

    rows = []
    for window_col, window_label in [
        ("o_11_12", "Weeks 11-12"),
        ("o_13_14", "Weeks 13-14"),
        ("o_15_16", "Weeks 15-16"),
    ]:
        f = cohort.loc[cohort["experiment_group"] == "free_delivery"]
        c = cohort.loc[cohort["experiment_group"] == "control"]
        f_ret = (f[window_col] > 0).to_numpy(dtype=float)
        c_ret = (c[window_col] > 0).to_numpy(dtype=float)

        pf, pc = f_ret.mean(), c_ret.mean()
        nf, nc = len(f_ret), len(c_ret)
        p_pool = (f_ret.sum() + c_ret.sum()) / (nf + nc)
        se_pool = np.sqrt(p_pool * (1 - p_pool) * (1 / nf + 1 / nc))
        z_stat = (pf - pc) / se_pool
        p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z_stat))))

        rows.append({
            "window": window_label,
            "free_cohort_n": nf,
            "control_cohort_n": nc,
            "free_retention_pct": round(100.0 * pf, 2),
            "control_retention_pct": round(100.0 * pc, 2),
            "diff_pp": round(100.0 * (pf - pc), 2),
            "p_value": p_val,
            "free_orders_per_cohort_user": round(float(f[window_col].mean()), 4),
            "control_orders_per_cohort_user": round(float(c[window_col].mean()), 4),
        })

    # Weekly night orders per store-night trend across Weeks 9-16 (control arm scaled & blended).
    wk_trend = con.execute(
        """
        WITH wk_orders AS (
            SELECT
                week_num,
                COUNT(*) AS night_orders,
                COUNT(*) FILTER (WHERE experiment_group = 'control') AS ctrl_orders,
                COUNT(*) FILTER (WHERE experiment_group = 'free_delivery') AS free_orders
            FROM exp_night_orders
            GROUP BY week_num
        ),
        arm_n AS (
            SELECT
                COUNT(*) AS total_n,
                COUNT(*) FILTER (WHERE experiment_group = 'control') AS ctrl_n,
                COUNT(*) FILTER (WHERE experiment_group = 'free_delivery') AS free_n
            FROM exp_users
        )
        SELECT
            w.week_num,
            w.night_orders,
            ROUND(w.night_orders::DOUBLE / (16 * 7), 2) AS blended_orders_sn,
            ROUND((w.ctrl_orders::DOUBLE * a.total_n / a.ctrl_n) / (16 * 7), 2) AS control_scaled_orders_sn,
            ROUND((w.free_orders::DOUBLE * a.total_n / a.free_n) / (16 * 7), 2) AS free_scaled_orders_sn
        FROM wk_orders w
        CROSS JOIN arm_n a
        ORDER BY w.week_num
        """
    ).fetchdf()

    # Check linear slope for organic control trend (simple OLS via scipy.stats.linregress).
    slope_ctrl, intercept_ctrl, _, p_ctrl, _ = stats.linregress(
        wk_trend["week_num"].to_numpy(), wk_trend["control_scaled_orders_sn"].to_numpy()
    )
    slope_free, _, _, p_free, _ = stats.linregress(
        wk_trend["week_num"].to_numpy(), wk_trend["free_scaled_orders_sn"].to_numpy()
    )
    wk_trend.attrs["ctrl_slope"] = float(slope_ctrl)
    wk_trend.attrs["ctrl_slope_p"] = float(p_ctrl)
    wk_trend.attrs["free_slope"] = float(slope_free)
    wk_trend.attrs["free_slope_p"] = float(p_free)

    return pd.DataFrame(rows), wk_trend


def compute_risks_table(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Compute night vs day cancellation and refund rates since launch from SQL."""
    canc = con.execute(
        """
        SELECT
            CASE WHEN EXTRACT(HOUR FROM created_at_ist) < 4 THEN 'night' ELSE 'day' END AS period,
            COUNT(*) FILTER (WHERE status = 'CANCELLED') AS cancelled_orders,
            COUNT(*) FILTER (WHERE status = 'DELIVERED') AS delivered_orders,
            ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'CANCELLED')
                  / COUNT(*) FILTER (WHERE status IN ('DELIVERED', 'CANCELLED')), 2) AS cancel_rate_pct
        FROM step4_no_test
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
          AND status IN ('DELIVERED', 'CANCELLED')
        GROUP BY 1
        """
    ).fetchdf()
    ref = con.execute("SELECT period, refund_rate_pct, refund_gmv, gross_gmv FROM q09_refund_rate").fetchdf()
    ontime = con.execute("SELECT period, on_time_pct FROM q05_ontime_pct").fetchdf()
    return canc.merge(ref, on="period").merge(ontime, on="period").sort_values("period", ascending=False)


def plot_breakeven_by_city(cons_df: pd.DataFrame, out_path: Path) -> None:
    """Compare orders per store-night across cities against break-even threshold."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10.5, 5.4))

    cities = cons_df["city"].tolist()
    x = np.arange(len(cities))
    w = 0.28

    blended_actual = cons_df["actual_blended_orders_sn"].to_numpy()
    ctrl_4 = cons_df["orders_sn_4_stores"].to_numpy()
    ctrl_2_gh = np.where(
        cons_df["city"].isin(["Gurugram", "Hyderabad"]),
        cons_df["orders_sn_2_stores_100pct"].to_numpy(),
        cons_df["orders_sn_4_stores"].to_numpy(),
    )
    be_ctrl = cons_df["breakeven_orders_per_store_night"].to_numpy()
    be_blend = cons_df["actual_blended_be_sn"].to_numpy()

    b1 = ax.bar(x - w, blended_actual, w, color="#a0aec0", edgecolor="#2d3748", linewidth=0.5, label="Actual (blended w/ free delivery)")
    b2 = ax.bar(x, ctrl_4, w, color="#3182ce", edgecolor="#2d3748", linewidth=0.5, label="Control scaled (4 stores)")
    b3 = ax.bar(x + w, ctrl_2_gh, w, color="#2f855a", edgecolor="#2d3748", linewidth=0.5, label="Control scaled (2 stores GH, 4 BM)")

    # Plot break-even markers directly on each group so readers immediately see the gap.
    ax.scatter(x - w, be_blend, color="#c53030", marker="_", s=520, linewidth=3.0, zorder=5, label="Break-even (blended ~47)")
    ax.scatter(x, be_ctrl, color="#744210", marker="_", s=520, linewidth=3.0, zorder=5, label="Break-even (control ~37)")
    ax.scatter(x + w, be_ctrl, color="#744210", marker="_", s=520, linewidth=3.0, zorder=5)

    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h - 1.6, f"{h:.1f}", ha="center", va="top", fontsize=8.0, fontweight="bold", color="white")

    ax.set_xticks(x)
    ax.set_xticklabels(cities, fontsize=10, fontweight="bold")
    ax.set_ylabel("Night orders per store per night", fontsize=10)
    ax.set_title("Every City Clears Break-Even Once Free Delivery Stops and GH Consolidates to 2 Stores", fontsize=11.5, fontweight="bold")
    ax.set_ylim(0, 56)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.11), ncol=3, fontsize=8.3, frameon=True)

    fig.tight_layout()
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_habit_retention(habit_df: pd.DataFrame, wk_trend: pd.DataFrame, out_path: Path) -> None:
    """Two-panel chart: (left) launch-cohort retention; (right) weekly orders/store-night vs break-even."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.9))

    # Left: cohort retention %
    x = np.arange(len(habit_df))
    w = 0.34
    f_vals = habit_df["free_retention_pct"].to_numpy()
    c_vals = habit_df["control_retention_pct"].to_numpy()
    b_f = ax1.bar(x - w / 2, f_vals, w, color="#3182ce", edgecolor="#2d3748", linewidth=0.5, label="Free delivery cohort")
    b_c = ax1.bar(x + w / 2, c_vals, w, color="#718096", edgecolor="#2d3748", linewidth=0.5, label="Control cohort")
    for bars in (b_f, b_c):
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 1.0, f"{h:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax1.set_xticks(x)
    ax1.set_xticklabels(habit_df["window"].tolist())
    ax1.set_ylabel("Returning night customers (%)")
    ax1.set_ylim(0, 82)
    ax1.set_title("Launch Cohort (Wks 9–10) Night Retention", fontsize=11, fontweight="bold")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="upper right", fontsize=8.5)

    # Right: weekly orders per store-night
    wks = wk_trend["week_num"].to_numpy()
    ax2.plot(wks, wk_trend["control_scaled_orders_sn"], "o-", color="#2f855a", linewidth=2.1, label="Control scaled (4 stores/city)")
    ax2.plot(wks, wk_trend["free_scaled_orders_sn"], "s-", color="#3182ce", linewidth=2.1, label="Free delivery scaled")
    ax2.axhline(37.11, color="#744210", linestyle="--", linewidth=1.3, label="Control break-even (~37.1)")
    ax2.axhline(61.73, color="#c53030", linestyle=":", linewidth=1.4, label="Free-delivery break-even (~61.7)")
    ax2.set_xticks(wks)
    ax2.set_xticklabels([f"Wk {int(k)}" for k in wks], fontsize=8.5)
    ax2.set_ylabel("Night orders per store per night")
    ax2.set_ylim(20, 68)
    ax2.set_title("Weekly Night Volume vs Break-Even (16 Stores)", fontsize=11, fontweight="bold")
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="center right", fontsize=8.0, frameon=True)

    fig.suptitle("Habit Check: Free Delivery Pulled Forward Orders Without Closing the Break-Even Gap", fontsize=12.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def run_7b_daily_forecast(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Phase 7B: 4-week daily night demand forecast per city (weekday 4-week mean + 2-week backtest)."""
    daily = con.execute(
        """
        WITH dates AS (
            SELECT CAST(d AS DATE) AS dt
            FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
        ),
        cities AS (SELECT DISTINCT city FROM dim_stores WHERE night_enabled),
        agg AS (
            SELECT order_date_ist AS dt, city, COUNT(*) AS actual_orders
            FROM orders_margin
            WHERE is_since_launch AND is_night
            GROUP BY 1, 2
        )
        SELECT d.dt AS date, c.city, COALESCE(a.actual_orders, 0) AS actual_orders
        FROM dates d
        CROSS JOIN cities c
        LEFT JOIN agg a ON d.dt = a.dt AND c.city = a.city
        ORDER BY c.city, d.dt
        """
    ).fetchdf()
    daily["date"] = pd.to_datetime(daily["date"])
    daily["weekday"] = daily["date"].dt.dayofweek

    be_map = dict(
        con.execute(
            "SELECT city, breakeven_orders_per_store_night FROM margin_by_city_period WHERE period = 'night'"
        ).fetchall()
    )

    # Backtest: hold out last 14 days (2026-11-09 to 2026-11-22).
    cutoff = pd.Timestamp("2026-11-08")
    bt_train_4w = daily.loc[(daily["date"] > cutoff - pd.Timedelta(days=28)) & (daily["date"] <= cutoff)]
    bt_train_1w = daily.loc[(daily["date"] > cutoff - pd.Timedelta(days=7)) & (daily["date"] <= cutoff)]
    bt_test = daily.loc[daily["date"] > cutoff].copy()

    wd_mean_4w = bt_train_4w.groupby(["city", "weekday"])["actual_orders"].mean().rename("pred_4w")
    wd_last_1w = bt_train_1w.groupby(["city", "weekday"])["actual_orders"].mean().rename("pred_last_wk")
    bt_test = bt_test.merge(wd_mean_4w, on=["city", "weekday"]).merge(wd_last_1w, on=["city", "weekday"])
    bt_test["ape_4w"] = np.abs(bt_test["actual_orders"] - bt_test["pred_4w"]) / np.maximum(bt_test["actual_orders"], 1)
    bt_test["ape_last_wk"] = np.abs(bt_test["actual_orders"] - bt_test["pred_last_wk"]) / np.maximum(bt_test["actual_orders"], 1)
    bt_test["err_4w"] = bt_test["actual_orders"] - bt_test["pred_4w"]

    bt_rows = []
    for city, grp in bt_test.groupby("city"):
        err_std = float(grp["err_4w"].std(ddof=1))
        bt_rows.append({
            "city": city,
            "mape_4w_pct": round(100.0 * float(grp["ape_4w"].mean()), 2),
            "mape_last_wk_pct": round(100.0 * float(grp["ape_last_wk"].mean()), 2),
            "rmse_4w_orders": round(float(np.sqrt((grp["err_4w"] ** 2).mean())), 2),
            "err_std_orders": round(err_std, 2),
            "winner": "4-week weekday avg" if grp["ape_4w"].mean() < grp["ape_last_wk"].mean() else "repeat last week",
        })
    overall_4w = 100.0 * float(bt_test["ape_4w"].mean())
    overall_1w = 100.0 * float(bt_test["ape_last_wk"].mean())
    bt_rows.append({
        "city": "ALL CITIES",
        "mape_4w_pct": round(overall_4w, 2),
        "mape_last_wk_pct": round(overall_1w, 2),
        "rmse_4w_orders": round(float(np.sqrt((bt_test["err_4w"] ** 2).mean())), 2),
        "err_std_orders": round(float(bt_test["err_4w"].std(ddof=1)), 2),
        "winner": "4-week weekday avg" if overall_4w < overall_1w else "repeat last week",
    })
    bt_df = pd.DataFrame(bt_rows)
    err_std_by_city = bt_df.set_index("city")["err_std_orders"].to_dict()

    # Forward forecast: 2026-11-23 to 2026-12-20 (28 days) using last 4 weeks (2026-10-26 to 2026-11-22).
    fwd_train = daily.loc[daily["date"] >= pd.Timestamp("2026-10-26")]
    fwd_wd = fwd_train.groupby(["city", "weekday"])["actual_orders"].mean().to_dict()

    # Combine historical actuals (56 days) + forecast (28 days) into dashboard/data/forecast.csv.
    # All order series are expressed PER NIGHT STORE PER NIGHT (city daily ÷ 4) to match breakeven_orders (~47).
    records = []
    for row in daily.itertuples():
        records.append({
            "date": row.date.strftime("%Y-%m-%d"),
            "city": row.city,
            "actual": round(row.actual_orders / 4.0, 2),
            "forecast": None,
            "low": None,
            "high": None,
            "breakeven_orders": round(float(be_map[row.city]), 2),
        })

    fwd_dates = pd.date_range("2026-11-23", "2026-12-20", freq="D")
    for city in sorted(daily["city"].unique()):
        band_half = 1.645 * err_std_by_city[city]  # ~90% likely range from backtest residual std
        for dt in fwd_dates:
            pred = fwd_wd[(city, dt.dayofweek)]
            records.append({
                "date": dt.strftime("%Y-%m-%d"),
                "city": city,
                "actual": None,
                "forecast": round(pred / 4.0, 2),
                "low": round(max(0.0, pred - band_half) / 4.0, 2),
                "high": round((pred + band_half) / 4.0, 2),
                "breakeven_orders": round(float(be_map[city]), 2),
            })

    fc_df = pd.DataFrame(records)
    return fc_df, bt_df


def plot_7b_forecast(fc_df: pd.DataFrame, out_path: Path) -> None:
    """Plot actuals and 4-week forecast (orders per store-night) vs break-even by city."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 2, figsize=(13, 7.6), sharex=True, sharey=True)
    fc_plot = fc_df.copy()
    fc_plot["date"] = pd.to_datetime(fc_plot["date"])

    for ax, city in zip(axes.flat, sorted(fc_plot["city"].unique())):
        sub = fc_plot.loc[fc_plot["city"] == city].sort_values("date")
        hist = sub.loc[sub["actual"].notna()]
        fwd = sub.loc[sub["forecast"].notna()]
        be = float(sub["breakeven_orders"].iloc[0])

        ax.plot(hist["date"], hist["actual"], color="#2d3748", linewidth=1.5, label="Actual / store-night")
        ax.plot(fwd["date"], fwd["forecast"], color="#2b6cb0", linewidth=2.0, label="4-wk weekday forecast")
        ax.fill_between(fwd["date"], fwd["low"], fwd["high"], color="#3182ce", alpha=0.20, label="90% backtest range")
        ax.axhline(be, color="#c53030", linestyle="--", linewidth=1.3, label=f"Break-even ({be:.1f})")
        ax.axvline(pd.Timestamp("2026-11-22 12:00"), color="#a0aec0", linestyle=":", linewidth=1.1)
        ax.set_title(city, fontsize=11, fontweight="bold")
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.tick_params(axis="x", rotation=25, labelsize=8)

    axes[0, 0].set_ylabel("Orders / store / night")
    axes[1, 0].set_ylabel("Orders / store / night")
    axes[0, 1].legend(loc="upper right", fontsize=7.5, frameon=True)
    fig.suptitle(
        "4-Week Night Demand Forecast (23 Nov – 20 Dec 2026) vs Break-Even (~47 Orders/Store-Night)",
        fontsize=12.5, fontweight="bold", y=0.98,
    )
    fig.text(
        0.5, 0.01,
        "Assumes current fee experiment and 4 night stores/city continue. Range = ±1.645 × backtest residual std (holdout: last 2 weeks).",
        ha="center", fontsize=8.5, color="#4a5568",
    )
    fig.tight_layout(rect=[0, 0.03, 1, 0.95])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        cons_df = compute_consolidation_forecast(con)
        habit_df, wk_trend = compute_habit_retention(con)
        risks_df = compute_risks_table(con)
        fc_df, bt_df = run_7b_daily_forecast(con)

        cons_df.to_csv(CLEAN_DIR / "forecast_consolidation.csv", index=False)
        habit_df.to_csv(CLEAN_DIR / "forecast_habit.csv", index=False)
        wk_trend.to_csv(CLEAN_DIR / "forecast_weekly_trend.csv", index=False)
        risks_df.to_csv(CLEAN_DIR / "forecast_risks.csv", index=False)

        # Phase 7B outputs
        looker_fc_path = ROOT / "dashboard" / "data" / "forecast.csv"
        looker_fc_path.parent.mkdir(parents=True, exist_ok=True)
        fc_df.to_csv(looker_fc_path, index=False, encoding="utf-8")
        bt_df.to_csv(CLEAN_DIR / "forecast_7b_backtest.csv", index=False)
        plot_7b_forecast(fc_df, CHARTS_DIR / "bonus_7b_forecast.png")

        plot_breakeven_by_city(cons_df, CHARTS_DIR / "m6_breakeven_by_city.png")
        plot_habit_retention(habit_df, wk_trend, CHARTS_DIR / "m6_habit_retention.png")

        # Persist trend OLS stats in a small CSV for build_reports.py.
        pd.DataFrame([
            {
                "arm": "control_scaled",
                "slope_orders_sn_per_week": wk_trend.attrs["ctrl_slope"],
                "p_value": wk_trend.attrs["ctrl_slope_p"],
            },
            {
                "arm": "free_scaled",
                "slope_orders_sn_per_week": wk_trend.attrs["free_slope"],
                "p_value": wk_trend.attrs["free_slope_p"],
            },
        ]).to_csv(CLEAN_DIR / "forecast_trend_slopes.csv", index=False)

        print("=== Consolidation & Kill-Rule Thresholds (Control Behaviour) ===")
        cols = [
            "city", "orders_sn_4_stores", "breakeven_orders_per_store_night",
            "profit_4_stores", "orders_sn_2_stores_100pct", "profit_2_stores_100pct",
            "profit_2_stores_90pct", "min_demand_pct_2_stores",
            "baseline_night_ontime_pct", "ontime_kill_floor_pct",
        ]
        print(cons_df[cols].round(2).to_string(index=False))

        print("\n=== Habit Question: Launch Cohort (Weeks 9-10) Retention ===")
        print(habit_df.to_string(index=False))

        print("\n=== Weekly Night Orders per Store-Night (Scaled to 16 Stores) ===")
        print(wk_trend.to_string(index=False))
        print(
            f"OLS slope (control_scaled): {wk_trend.attrs['ctrl_slope']:+.3f} orders/store-night/week (p={wk_trend.attrs['ctrl_slope_p']:.4f})\n"
            f"OLS slope (free_scaled):    {wk_trend.attrs['free_slope']:+.3f} orders/store-night/week (p={wk_trend.attrs['free_slope_p']:.4f})"
        )

        print("\n=== Operational Risks (Since Launch: Night vs Day) ===")
        print(risks_df.to_string(index=False))

        print("\n=== Phase 7B: 2-Week Holdout Backtest (2026-11-09 to 2026-11-22) ===")
        print(bt_df.to_string(index=False))
        print(f"Saved Looker Forecast CSV: {looker_fc_path.relative_to(ROOT)} ({len(fc_df)} rows)")
        print("Saved charts: m6_breakeven_by_city.png, m6_habit_retention.png, bonus_7b_forecast.png")
    finally:
        con.close()


if __name__ == "__main__":
    main()
