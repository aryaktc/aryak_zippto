"""Run the DuckDB SQL pipeline (M1-M3), export Parquet, draw M2 chart, and print audit tables.

All cleaning, margin, break-even, and Q1-Q12 logic lives inside sql/*.sql.
Python only executes SQL, prints tables, exports data, and draws charts.
"""
from pathlib import Path

import duckdb
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
CLEAN_DIR = ROOT / "data" / "clean"
CHARTS_DIR = ROOT / "report" / "charts"
DB_PATH = CLEAN_DIR / "zippto.duckdb"
PARQUET_PATH = CLEAN_DIR / "orders.parquet"
WATERFALL_PNG = CHARTS_DIR / "m2_gmv_waterfall_night_vs_day.png"


def run_sql_file(con: duckdb.DuckDBPyConnection, sql_path: Path) -> None:
    """Execute a SQL file against the given DuckDB connection."""
    con.execute(sql_path.read_text(encoding="utf-8"))


def export_clean_parquet(con: duckdb.DuckDBPyConnection) -> None:
    """Write the cleaned + margin-enriched delivered-orders table to Parquet."""
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY orders_margin TO '{PARQUET_PATH.as_posix()}' (FORMAT PARQUET)")


def print_table(con: duckdb.DuckDBPyConnection, title: str, query: str) -> pd.DataFrame:
    """Execute a query, print it cleanly, and return the DataFrame."""
    df = con.execute(query).fetchdf()
    print(f"\n=== {title} ===")
    print(df.to_string(index=False))
    return df


def plot_gmv_waterfall(df: pd.DataFrame, out_path: Path) -> None:
    """Draw side-by-side per-order GMV-to-contribution waterfalls for Night vs Day."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(14, 6), sharey=True)

    labels = [
        "GMV",
        "Discount",
        "COGS\n(78%)",
        "Delivery\nFee",
        "Rider\nCost",
        "Packaging",
        "Store\nCost",
        "Contribution",
    ]

    for ax, period in zip(axes, ["night", "day"]):
        row = df.loc[df["period"] == period].iloc[0]
        steps = [
            float(row["gmv_per_order"]),
            float(row["discount_per_order"]),
            float(row["cogs_per_order"]),
            float(row["delivery_fee_per_order"]),
            float(row["rider_cost_per_order"]),
            float(row["packaging_per_order"]),
            float(row["store_cost_per_order"]),
            float(row["contribution_per_order"]),
        ]

        # Build floating bar bottoms and heights so totals stay anchored at zero.
        bottoms, heights, colors = [], [], []
        running = 0.0
        for i, val in enumerate(steps):
            if i == 0:
                bottoms.append(0.0)
                heights.append(val)
                colors.append("#2b6cb0")
                running = val
            elif i == len(steps) - 1:
                bottoms.append(min(0.0, val))
                heights.append(abs(val))
                colors.append("#2f855a" if val >= 0 else "#c53030")
            else:
                if val >= 0:
                    bottoms.append(running)
                    heights.append(val)
                    colors.append("#38a169")
                else:
                    bottoms.append(running + val)
                    heights.append(abs(val))
                    colors.append("#e53e3e")
                running += val

        x = range(len(labels))
        ax.bar(x, heights, bottom=bottoms, color=colors, width=0.65, edgecolor="#2d3748", linewidth=0.5)
        ax.axhline(0, color="#2d3748", linewidth=0.9)

        # Annotate each bar with its rupee value.
        for i, (b, h, val) in enumerate(zip(bottoms, heights, steps)):
            if i == 0 or i == len(steps) - 1:
                y_text = (b + h + 10) if val >= 0 else (b - 28)
                text = f"₹{val:,.2f}"
            else:
                y_text = b + h + 8 if val >= 0 else b - 24
                if val == 0:
                    text = "₹0.00"
                else:
                    sign = "+" if val > 0 else "−"
                    text = f"{sign}₹{abs(val):.2f}"
            ax.text(i, y_text, text, ha="center", va="bottom", fontsize=8.5, fontweight="bold")

        title_period = "Night (00–04 IST)" if period == "night" else "Day (04–24 IST)"
        n_orders = int(row["orders"])
        ax.set_title(f"{title_period} — {n_orders:,} orders", fontsize=11, fontweight="bold")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    axes[0].set_ylabel("₹ per delivered order (since launch)", fontsize=10)
    axes[0].set_ylim(-90, 680)
    fig.suptitle(
        "Zippto Unit Economics: GMV to Contribution Waterfall (Since Launch, 28 Sep – 22 Nov 2026)",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "Source: sql/02_margin.sql (gmv_waterfall_night_vs_day). Primary cost-sheet basis (excludes refunds); includes all 16×56 = 896 night store-nights (₹2,300/night).",
        ha="center",
        fontsize=8.5,
        color="#4a5568",
    )
    fig.tight_layout(rect=[0, 0.03, 1, 0.94])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def print_phase1_diagnostics(con: duckdb.DuckDBPyConnection) -> None:
    """Print key Phase 1 checks alongside the waterfall table."""
    raw_utc = con.execute("SELECT COUNT(*) FROM step1_tz WHERE is_raw_utc").fetchone()[0]
    exact_dupes = con.execute(
        """
        SELECT COUNT(*) - COUNT(DISTINCT (
            order_id, customer_id, store_id, rider_id, city, created_at,
            source_system, status, gmv, discount, delivery_fee, promo_code,
            promised_minutes, delivered_minutes, is_test
        )) FROM raw_orders
        """
    ).fetchone()[0]
    clean_rows = con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0]
    print(f"\nRaw UTC rows: {raw_utc:,} | Exact full-row dupes: {exact_dupes:,} | Clean delivered: {clean_rows:,}")


def main() -> None:
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    try:
        for sql_name in ("01_clean.sql", "02_margin.sql", "03_questions.sql", "04_experiment.sql"):
            run_sql_file(con, SQL_DIR / sql_name)

        export_clean_parquet(con)

        print_table(con, "Phase 1 Cleaning Waterfall", "SELECT * FROM cleaning_waterfall ORDER BY step_num")
        print_phase1_diagnostics(con)
        print_table(con, "Phase 2 Store-Night Cost Audit", "SELECT * FROM store_cost_audit")
        print_table(con, "Phase 2 Margin by Hour Band (Since Launch)", "SELECT * FROM margin_by_hour_band ORDER BY hour_band_order")
        print_table(con, "Phase 2 Margin by City & Period (Since Launch)", "SELECT * FROM margin_by_city_period ORDER BY city, period")
        print_table(con, "Phase 2 Break-Even Orders per Store per Night", "SELECT * FROM breakeven_summary")
        wf_df = print_table(con, "Phase 2 GMV-to-Contribution Waterfall (Night vs Day)", "SELECT * FROM gmv_waterfall_night_vs_day")
        print_table(con, "Phase 2 Refund Sensitivity Table (Since Launch)", "SELECT * FROM margin_refund_sensitivity")
        print_table(con, "Phase 3 Answer Table (12 Business Questions)", "SELECT * FROM answer_table ORDER BY question_num")

        plot_gmv_waterfall(wf_df, WATERFALL_PNG)
        print(f"\nSaved waterfall chart to {WATERFALL_PNG.relative_to(ROOT)}")
        print(f"Saved clean Parquet to {PARQUET_PATH.relative_to(ROOT)}")
    finally:
        con.close()


if __name__ == "__main__":
    main()
