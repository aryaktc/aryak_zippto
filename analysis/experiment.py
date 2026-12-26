"""Phase 4 (M4): Statistical tests, CIs, novelty curves, and charts for the night free-delivery experiment.

All business aggregations live in sql/04_experiment.sql.
Python runs SQL, computes statistical tests (chi-square, Welch t, two-proportion z,
customer-clustered bootstrap), saves CSV outputs under data/clean/, and draws charts.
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
SQL_PATH = ROOT / "sql" / "04_experiment.sql"
OUT_DIR = ROOT / "data" / "clean"
CHARTS_DIR = ROOT / "report" / "charts"
SEED = 42
N_BOOT = 4000


def run_srm_and_balance(con: duckdb.DuckDBPyConnection) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Check 50/50 sample ratio mismatch, city balance, and pre-launch covariate balance."""
    df = con.execute("SELECT * FROM exp_customer_metrics").fetchdf()
    free = df.loc[df["experiment_group"] == "free_delivery"]
    ctrl = df.loc[df["experiment_group"] == "control"]

    n_free, n_ctrl = len(free), len(ctrl)
    chi2_srm, p_srm = stats.chisquare([n_free, n_ctrl])
    srm = {"n_free": n_free, "n_ctrl": n_ctrl, "total": n_free + n_ctrl, "chi2": chi2_srm, "p_value": p_srm}

    city_df = con.execute("SELECT * FROM exp_city_balance ORDER BY city").fetchdf()
    contingency = city_df[["free_delivery", "control"]].to_numpy()
    chi2_city, p_city, _, _ = stats.chi2_contingency(contingency)
    city_df.attrs["chi2"] = chi2_city
    city_df.attrs["p_value"] = p_city

    cov_rows = []
    for col, label in [
        ("pre_orders", "Pre-launch orders per user (Wks 1-8)"),
        ("pre_gmv", "Pre-launch GMV per user (INR, Wks 1-8)"),
        ("pre_cm_before_store", "Pre-launch CM before store/user (INR)"),
    ]:
        cov_rows.append(welch_row(label, free[col].to_numpy(), ctrl[col].to_numpy()))
    return srm, city_df, pd.DataFrame(cov_rows)


def welch_row(metric: str, free_vals: np.ndarray, ctrl_vals: np.ndarray) -> dict:
    """Compute Welch two-sample t-test, absolute difference, % lift, and 95% CIs."""
    m_f, m_c = float(free_vals.mean()), float(ctrl_vals.mean())
    v_f, v_c = float(free_vals.var(ddof=1)), float(ctrl_vals.var(ddof=1))
    n_f, n_c = len(free_vals), len(ctrl_vals)

    diff = m_f - m_c
    se_diff = np.sqrt(v_f / n_f + v_c / n_c)
    df_welch = (v_f / n_f + v_c / n_c) ** 2 / (
        (v_f / n_f) ** 2 / (n_f - 1) + (v_c / n_c) ** 2 / (n_c - 1)
    )
    t_stat, p_val = stats.ttest_ind(free_vals, ctrl_vals, equal_var=False)
    t_crit = float(stats.t.ppf(0.975, df_welch))
    ci_lo, ci_hi = diff - t_crit * se_diff, diff + t_crit * se_diff

    # Delta-method 95% CI for relative lift (m_f / m_c - 1).
    lift_pct = 100.0 * (m_f / m_c - 1.0) if m_c != 0 else np.nan
    se_ratio = np.sqrt((v_f / n_f) / (m_c ** 2) + (m_f ** 2) * (v_c / n_c) / (m_c ** 4))
    lift_lo = lift_pct - 100.0 * 1.96 * se_ratio
    lift_hi = lift_pct + 100.0 * 1.96 * se_ratio

    return {
        "metric": metric,
        "free_mean": m_f,
        "control_mean": m_c,
        "diff": diff,
        "diff_ci_low": ci_lo,
        "diff_ci_high": ci_hi,
        "lift_pct": lift_pct,
        "lift_ci_low": lift_lo,
        "lift_ci_high": lift_hi,
        "t_or_z": float(t_stat),
        "p_value": float(p_val),
        "method": "Welch t-test",
    }


def proportion_z_row(metric: str, free_bin: np.ndarray, ctrl_bin: np.ndarray) -> dict:
    """Two-proportion z-test (pooled SE for p-value, unpooled Wald SE for CI)."""
    n_f, n_c = len(free_bin), len(ctrl_bin)
    x_f, x_c = float(free_bin.sum()), float(ctrl_bin.sum())
    p_f, p_c = x_f / n_f, x_c / n_c
    diff = p_f - p_c

    p_pool = (x_f + x_c) / (n_f + n_c)
    se_pool = np.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n_f + 1.0 / n_c))
    z_stat = diff / se_pool
    p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z_stat))))

    se_unpooled = np.sqrt(p_f * (1.0 - p_f) / n_f + p_c * (1.0 - p_c) / n_c)
    ci_lo, ci_hi = diff - 1.96 * se_unpooled, diff + 1.96 * se_unpooled

    lift_pct = 100.0 * (p_f / p_c - 1.0)
    se_ratio = np.sqrt((p_f * (1 - p_f) / n_f) / (p_c ** 2) + (p_f ** 2) * (p_c * (1 - p_c) / n_c) / (p_c ** 4))
    return {
        "metric": metric,
        "free_mean": p_f,
        "control_mean": p_c,
        "diff": diff,
        "diff_ci_low": ci_lo,
        "diff_ci_high": ci_hi,
        "lift_pct": lift_pct,
        "lift_ci_low": lift_pct - 100.0 * 1.96 * se_ratio,
        "lift_ci_high": lift_pct + 100.0 * 1.96 * se_ratio,
        "t_or_z": float(z_stat),
        "p_value": p_val,
        "method": "Two-prop z-test",
    }


def cluster_bootstrap_aov(df_cust: pd.DataFrame) -> dict:
    """Bootstrap night AOV by resampling CUSTOMERS (not orders) to respect repeat orders."""
    rng = np.random.default_rng(SEED)
    free = df_cust.loc[(df_cust["experiment_group"] == "free_delivery") & (df_cust["night_orders"] > 0)]
    ctrl = df_cust.loc[(df_cust["experiment_group"] == "control") & (df_cust["night_orders"] > 0)]

    f_gmv, f_cnt = free["night_gmv"].to_numpy(), free["night_orders"].to_numpy()
    c_gmv, c_cnt = ctrl["night_gmv"].to_numpy(), ctrl["night_orders"].to_numpy()

    obs_f = f_gmv.sum() / f_cnt.sum()
    obs_c = c_gmv.sum() / c_cnt.sum()
    obs_diff = obs_f - obs_c
    obs_lift = 100.0 * (obs_f / obs_c - 1.0)

    boot_diffs = np.empty(N_BOOT)
    boot_lifts = np.empty(N_BOOT)
    n_f, n_c = len(f_gmv), len(c_gmv)
    for i in range(N_BOOT):
        idx_f = rng.integers(0, n_f, size=n_f)
        idx_c = rng.integers(0, n_c, size=n_c)
        mf = f_gmv[idx_f].sum() / f_cnt[idx_f].sum()
        mc = c_gmv[idx_c].sum() / c_cnt[idx_c].sum()
        boot_diffs[i] = mf - mc
        boot_lifts[i] = 100.0 * (mf / mc - 1.0)

    se_diff = float(boot_diffs.std(ddof=1))
    z_approx = obs_diff / se_diff if se_diff > 0 else 0.0
    p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z_approx))))

    return {
        "metric": "Night AOV (INR, customer-clustered)",
        "free_mean": float(obs_f),
        "control_mean": float(obs_c),
        "diff": float(obs_diff),
        "diff_ci_low": float(np.percentile(boot_diffs, 2.5)),
        "diff_ci_high": float(np.percentile(boot_diffs, 97.5)),
        "lift_pct": float(obs_lift),
        "lift_ci_low": float(np.percentile(boot_lifts, 2.5)),
        "lift_ci_high": float(np.percentile(boot_lifts, 97.5)),
        "t_or_z": float(z_approx),
        "p_value": p_val,
        "method": f"Cluster bootstrap ({N_BOOT})",
    }


def run_treatment_effects(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Compute all primary/secondary experiment effects on the 42,000 assigned users."""
    df = con.execute("SELECT * FROM exp_customer_metrics").fetchdf()
    free = df.loc[df["experiment_group"] == "free_delivery"]
    ctrl = df.loc[df["experiment_group"] == "control"]

    rows = [
        proportion_z_row("Night conversion (share >=1 order)", free["night_converted"].to_numpy(), ctrl["night_converted"].to_numpy()),
        welch_row("Night orders per assigned user", free["night_orders"].to_numpy(), ctrl["night_orders"].to_numpy()),
        welch_row("Day orders per assigned user", free["day_orders"].to_numpy(), ctrl["day_orders"].to_numpy()),
        welch_row("Total orders per assigned user", free["total_orders"].to_numpy(), ctrl["total_orders"].to_numpy()),
        cluster_bootstrap_aov(df),
        welch_row("Night CM before store / user (INR)", free["night_cm_before_store"].to_numpy(), ctrl["night_cm_before_store"].to_numpy()),
        welch_row("Total CM before store / user (INR)", free["total_cm_before_store"].to_numpy(), ctrl["total_cm_before_store"].to_numpy()),
    ]
    return pd.DataFrame(rows)


def run_novelty_analysis(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute weekly lift (weeks 9-16) and pooled-window lift (9-10, 11-14, 15-16)."""
    wk_df = con.execute("SELECT * FROM exp_customer_weekly_night").fetchdf()
    wk_rows = []
    for wk in sorted(wk_df["week_num"].unique()):
        sub = wk_df.loc[wk_df["week_num"] == wk]
        f = sub.loc[sub["experiment_group"] == "free_delivery", "night_orders"].to_numpy()
        c = sub.loc[sub["experiment_group"] == "control", "night_orders"].to_numpy()
        r = welch_row(f"Week {wk}", f, c)
        r["week_num"] = int(wk)
        wk_rows.append(r)

    pool_df = con.execute("SELECT * FROM exp_customer_pooled_night").fetchdf()
    pool_rows = []
    for po, label in pool_df[["period_order", "period_label"]].drop_duplicates().sort_values("period_order").itertuples(index=False):
        sub = pool_df.loc[pool_df["period_order"] == po]
        f = sub.loc[sub["experiment_group"] == "free_delivery", "night_orders"].to_numpy()
        c = sub.loc[sub["experiment_group"] == "control", "night_orders"].to_numpy()
        r = welch_row(label, f, c)
        r["period_order"] = int(po)
        pool_rows.append(r)

    return pd.DataFrame(wk_rows), pd.DataFrame(pool_rows)


def run_night15_check(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, dict]:
    """Check NIGHT15 promo balance across treatment and control at order and customer level."""
    econ = con.execute("SELECT * FROM exp_night_economics_by_group").fetchdf()
    n_df = con.execute(
        """
        SELECT experiment_group,
               COUNT(*) AS total_night_orders,
               COUNT(*) FILTER (WHERE promo_code = 'NIGHT15') AS night15_orders
        FROM exp_night_orders
        GROUP BY 1
        ORDER BY 1 DESC
        """
    ).fetchdf()
    f_row = n_df.loc[n_df["experiment_group"] == "free_delivery"].iloc[0]
    c_row = n_df.loc[n_df["experiment_group"] == "control"].iloc[0]
    table = [
        [int(f_row["night15_orders"]), int(f_row["total_night_orders"] - f_row["night15_orders"])],
        [int(c_row["night15_orders"]), int(c_row["total_night_orders"] - c_row["night15_orders"])],
    ]
    chi2, p_val, _, _ = stats.chi2_contingency(table)

    # Also check customer-level NIGHT15 rate among all assigned users.
    cm_df = con.execute("SELECT experiment_group, night15_orders FROM exp_customer_metrics").fetchdf()
    f_u = cm_df.loc[cm_df["experiment_group"] == "free_delivery", "night15_orders"].to_numpy()
    c_u = cm_df.loc[cm_df["experiment_group"] == "control", "night15_orders"].to_numpy()
    cust_test = welch_row("NIGHT15 orders per assigned user", f_u, c_u)

    return econ, {
        "order_level_free_pct": 100.0 * f_row["night15_orders"] / f_row["total_night_orders"],
        "order_level_ctrl_pct": 100.0 * c_row["night15_orders"] / c_row["total_night_orders"],
        "order_chi2": float(chi2),
        "order_p_value": float(p_val),
        "cust_free_mean": cust_test["free_mean"],
        "cust_ctrl_mean": cust_test["control_mean"],
        "cust_p_value": cust_test["p_value"],
    }


def plot_novelty_curve(wk_df: pd.DataFrame, econ_df: pd.DataFrame, out_path: Path) -> None:
    """Draw weekly lift % in night orders per user with 95% CI error bars."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 5.5))

    x = wk_df["week_num"].to_numpy()
    y = wk_df["lift_pct"].to_numpy()
    y_err_low = y - wk_df["lift_ci_low"].to_numpy()
    y_err_high = wk_df["lift_ci_high"].to_numpy() - y

    ax.axhline(0, color="#2d3748", linewidth=1.0, linestyle="--", label="No effect (0% lift)")
    ax.fill_between(x, wk_df["lift_ci_low"], wk_df["lift_ci_high"], color="#3182ce", alpha=0.15, label="95% CI")
    ax.errorbar(
        x, y, yerr=[y_err_low, y_err_high],
        fmt="o-", color="#2b6cb0", linewidth=2.2, markersize=7, capsize=4, label="Weekly lift (%)",
    )

    for xi, yi, y_hi in zip(x, y, wk_df["lift_ci_high"].to_numpy()):
        label = "0.0%" if abs(yi) < 0.05 else f"{yi:+.1f}%"
        ax.text(xi, y_hi + 1.6, label, ha="center", va="bottom", fontsize=9, fontweight="bold", color="#1a365d")

    f_be = float(econ_df.loc[econ_df["experiment_group"] == "free_delivery", "implied_breakeven_orders_per_store_night"].iloc[0])
    c_be = float(econ_df.loc[econ_df["experiment_group"] == "control", "implied_breakeven_orders_per_store_night"].iloc[0])

    ax.set_xticks(x)
    ax.set_xticklabels([f"Wk {int(w)}" for w in x])
    ax.set_ylabel("Lift in night orders per assigned user (%)", fontsize=10)
    ax.set_title("Novelty Decay: Free-Delivery Night Order Lift Fades from Launch to ~0%", fontsize=12.5, fontweight="bold")
    ax.set_ylim(-15, 58)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper right", frameon=True)

    fig.text(
        0.5,
        0.01,
        f"Intent-to-treat (n = 42,000 assigned users). Break-even impact: free delivery raises required volume from {c_be:.1f} to {f_be:.1f} orders/store/night (+{100*(f_be/c_be-1):.0f}%).",
        ha="center",
        fontsize=8.5,
        color="#4a5568",
    )
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main() -> None:
    con = duckdb.connect(str(DB_PATH))
    try:
        con.execute(SQL_PATH.read_text(encoding="utf-8"))

        srm, city_df, cov_df = run_srm_and_balance(con)
        effects_df = run_treatment_effects(con)
        wk_df, pool_df = run_novelty_analysis(con)
        econ_df, n15 = run_night15_check(con)
        fee_df = con.execute("SELECT * FROM exp_delivery_fee_check").fetchdf()

        # Persist summary tables for downstream report/dashboard exports.
        effects_df.to_csv(OUT_DIR / "exp_effects.csv", index=False)
        wk_df.to_csv(OUT_DIR / "exp_weekly_novelty.csv", index=False)
        pool_df.to_csv(OUT_DIR / "exp_pooled_novelty.csv", index=False)
        econ_df.to_csv(OUT_DIR / "exp_night_economics.csv", index=False)

        print("\n=== 1. Randomisation & Balance Checks ===")
        print(f"SRM (50/50 split): free_delivery={srm['n_free']:,}, control={srm['n_ctrl']:,}, total={srm['total']:,}, chi2={srm['chi2']:.4f}, p={srm['p_value']:.4f}")
        print(f"\nCity balance (chi2={city_df.attrs['chi2']:.4f}, p={city_df.attrs['p_value']:.4f}):")
        print(city_df.to_string(index=False))
        print("\nPre-launch covariates (Weeks 1-8):")
        print(cov_df[["metric", "free_mean", "control_mean", "diff", "lift_pct", "p_value"]].to_string(index=False))

        print("\n=== 2. Treatment Effects (n = 42,000 assigned users, pre-store-cost) ===")
        cols = ["metric", "free_mean", "control_mean", "diff", "lift_pct", "lift_ci_low", "lift_ci_high", "p_value", "method"]
        print(effects_df[cols].to_string(index=False))

        print("\n=== 2b. Night Order-Level Economics & Implied Break-Even by Arm ===")
        print(econ_df.to_string(index=False))

        print("\n=== 2c. Delivery Fee Check (Treatment Compliance) ===")
        print(fee_df.to_string(index=False))

        print("\n=== 3. Novelty Check: Weekly Lift (Weeks 9-16) ===")
        wk_cols = ["week_num", "free_mean", "control_mean", "lift_pct", "lift_ci_low", "lift_ci_high", "p_value"]
        print(wk_df[wk_cols].to_string(index=False))

        print("\n=== 3b. Novelty Check: Pooled Windows ===")
        print(pool_df[["metric", "free_mean", "control_mean", "lift_pct", "lift_ci_low", "lift_ci_high", "p_value"]].to_string(index=False))

        print("\n=== 4. NIGHT15 Promo Usage Check ===")
        print(
            f"Order share using NIGHT15: free={n15['order_level_free_pct']:.2f}%, control={n15['order_level_ctrl_pct']:.2f}% "
            f"(chi2={n15['order_chi2']:.4f}, p={n15['order_p_value']:.4f})"
        )
        print(
            f"NIGHT15 orders/assigned user: free={n15['cust_free_mean']:.4f}, control={n15['cust_ctrl_mean']:.4f} "
            f"(p={n15['cust_p_value']:.4f})"
        )

        print("\n=== 5. Experiment Limits ===")
        print("- Shared stores and riders across both groups (SUTVA spillover / interference risk).")
        print("- Multiple metrics tested across overall and weekly slices (multiplicity / false-positive risk).")
        print("- Short 8-week post-launch window; steady-state retention and order frequency may still evolve.")

        chart_path = CHARTS_DIR / "m4_novelty_curve.png"
        plot_novelty_curve(wk_df, econ_df, chart_path)
        print(f"\nSaved novelty chart to {chart_path.relative_to(ROOT)}")
    finally:
        con.close()


if __name__ == "__main__":
    main()
