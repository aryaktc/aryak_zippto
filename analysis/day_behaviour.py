"""Phase 7A (Bonus): Day-orders comparison — night users vs others (observational) and free delivery (randomised).

All customer/weekly aggregations live in sql/05_day_behaviour.sql.
Python runs SQL, computes Welch t-test + 95% CI, saves summary CSV, and draws the weekly chart.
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
SQL_PATH = ROOT / "sql" / "05_day_behaviour.sql"
CLEAN_DIR = ROOT / "data" / "clean"
CHARTS_DIR = ROOT / "report" / "charts"


def welch_ci(a: np.ndarray, b: np.ndarray) -> dict:
    """Welch two-sample t-test and 95% CI for mean(a) - mean(b)."""
    ma, mb = float(a.mean()), float(b.mean())
    va, vb = float(a.var(ddof=1)), float(b.var(ddof=1))
    na, nb = len(a), len(b)
    diff = ma - mb
    se = np.sqrt(va / na + vb / nb)
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    t_stat, p_val = stats.ttest_ind(a, b, equal_var=False)
    t_crit = float(stats.t.ppf(0.975, df))
    return {
        "group_a_n": na,
        "group_b_n": nb,
        "mean_a": ma,
        "mean_b": mb,
        "diff": diff,
        "ci_low": diff - t_crit * se,
        "ci_high": diff + t_crit * se,
        "t_stat": float(t_stat),
        "p_value": float(p_val),
    }


def plot_weekly_day_orders(wk_df: pd.DataFrame, out_path: Path) -> None:
    """Plot weekly day orders per user for night users vs non-night users (Weeks 1-16)."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10.5, 5.2))

    night_u = wk_df.loc[wk_df["is_night_user"] == 1].sort_values("week_num")
    other_u = wk_df.loc[wk_df["is_night_user"] == 0].sort_values("week_num")

    ax.axvline(8.5, color="#c53030", linestyle="--", linewidth=1.3, label="Night delivery launch (28 Sep)")
    ax.plot(night_u["week_num"], night_u["day_orders_per_user"], "o-", color="#2b6cb0", linewidth=2.2, markersize=6, label=f"Night users (n={int(night_u['users'].iloc[0]):,})")
    ax.plot(other_u["week_num"], other_u["day_orders_per_user"], "s-", color="#718096", linewidth=2.0, markersize=5.5, label=f"Other users (n={int(other_u['users'].iloc[0]):,})")

    ax.set_xticks(range(1, 17))
    ax.set_xticklabels([f"Wk {w}" for w in range(1, 17)], fontsize=8.5)
    ax.set_ylabel("Day orders per assigned user (04:00–24:00 IST)", fontsize=10)
    ax.set_title("Observational Check: Day Orders per User Track Almost Identically Before & After Launch", fontsize=11.5, fontweight="bold")
    ax.set_ylim(0.32, 0.54)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", frameon=True, fontsize=9)

    fig.text(
        0.5, 0.01,
        "All 42,000 assigned users included (zeros kept). Night user = ≥1 night order since launch. Observational comparison — not causal.",
        ha="center", fontsize=8.3, color="#4a5568",
    )
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main() -> None:
    con = duckdb.connect(str(DB_PATH))
    try:
        con.execute(SQL_PATH.read_text(encoding="utf-8"))
        cust = con.execute("SELECT * FROM day_behaviour_customer").fetchdf()
        wk = con.execute("SELECT * FROM day_behaviour_weekly").fetchdf()
    finally:
        con.close()

    nu = cust.loc[cust["is_night_user"] == 1]
    ou = cust.loc[cust["is_night_user"] == 0]

    obs_delta = welch_ci(nu["delta_day_orders"].to_numpy(), ou["delta_day_orders"].to_numpy())
    obs_pre = welch_ci(nu["pre_day_orders"].to_numpy(), ou["pre_day_orders"].to_numpy())
    obs_post = welch_ci(nu["post_day_orders"].to_numpy(), ou["post_day_orders"].to_numpy())

    # Randomised experiment comparison on day orders per user (causal).
    free = cust.loc[cust["experiment_group"] == "free_delivery"]
    ctrl = cust.loc[cust["experiment_group"] == "control"]
    exp_day = welch_ci(free["post_day_orders"].to_numpy(), ctrl["post_day_orders"].to_numpy())

    summary = pd.DataFrame([
        {"comparison": "Observational: night_users vs others (post - pre day orders/user)", **obs_delta},
        {"comparison": "Observational: pre-launch day orders/user (Wks 1-8)", **obs_pre},
        {"comparison": "Observational: post-launch day orders/user (Wks 9-16)", **obs_post},
        {"comparison": "Randomised: free_delivery vs control (post day orders/user)", **exp_day},
    ])
    summary.to_csv(CLEAN_DIR / "bonus_7a_summary.csv", index=False)

    out_png = CHARTS_DIR / "bonus_7a_day_orders_weekly.png"
    plot_weekly_day_orders(wk, out_png)

    print("=== Phase 7A: Do Night Users Order More During the Day? ===")
    print(f"Night users: n={obs_delta['group_a_n']:,} | Other users: n={obs_delta['group_b_n']:,}")
    print(f"Pre day orders/user  (Wks 1-8):  night={obs_pre['mean_a']:.4f} vs other={obs_pre['mean_b']:.4f} (diff={obs_pre['diff']:+.4f}, p={obs_pre['p_value']:.4f})")
    print(f"Post day orders/user (Wks 9-16): night={obs_post['mean_a']:.4f} vs other={obs_post['mean_b']:.4f} (diff={obs_post['diff']:+.4f}, p={obs_post['p_value']:.4f})")
    print(
        f"Change (post - pre)  diff:       {obs_delta['diff']:+.4f} "
        f"(95% CI [{obs_delta['ci_low']:+.4f}, {obs_delta['ci_high']:+.4f}], p={obs_delta['p_value']:.4f})"
    )
    print(
        f"Randomised free-delivery effect on day orders/user: {exp_day['diff']:+.4f} "
        f"(free={exp_day['mean_a']:.4f} vs ctrl={exp_day['mean_b']:.4f}, "
        f"95% CI [{exp_day['ci_low']:+.4f}, {exp_day['ci_high']:+.4f}], p={exp_day['p_value']:.4f})"
    )
    print(f"\nSaved chart to {out_png.relative_to(ROOT)}")
    print("\nPlain answer: No clear evidence of day-order lift or cannibalisation. The observational")
    print("pre-to-post gap is tiny and statistically indistinguishable from zero (do NOT treat as causal),")
    print("and the randomised free-delivery experiment also shows no significant effect on day orders.")


if __name__ == "__main__":
    main()
