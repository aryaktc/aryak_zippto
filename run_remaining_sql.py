from pathlib import Path
import duckdb

con = duckdb.connect("data/zippto.duckdb")

sql_files = [
    "sql/01_clean.sql",
    "sql/02_margin.sql",
    "sql/04_experiment.sql",
    "sql/05_day_behaviour.sql",
]

for path in sql_files:
    print(f"Running {path}...")
    con.execute(Path(path).read_text(encoding="utf-8"))

tables_by_file = {
    "01_clean.sql": [
        "cleaning_waterfall",
        "cleaning_order_check",
    ],
    "02_margin.sql": [
        "cost_params",
        "store_cost_audit",
        "margin_by_hour_band",
        "margin_by_city_period",
        "gmv_waterfall_night_vs_day",
        "margin_refund_sensitivity",
        "breakeven_summary",
    ],
    "04_experiment.sql": [
        "exp_city_balance",
        "exp_delivery_fee_check",
        "exp_night_economics_by_group",
    ],
    "05_day_behaviour.sql": [
        "day_behaviour_weekly",
    ],
}

lines = ["# Zippto Night Owl — Remaining SQL Outputs (M1, M2, M4, Bonus 7A)\n"]

for script_name, tables in tables_by_file.items():
    lines.append(f"# {script_name}\n")
    for tbl in tables:
        df = con.execute(f"SELECT * FROM {tbl}").df()
        print(f"\n=== {tbl} ===")
        print(df.to_string(index=False))

        lines.append(f"## {tbl}\n")
        try:
            lines.append(df.to_markdown(index=False))
        except ImportError:
            lines.append("```\n" + df.to_string(index=False) + "\n```")
        lines.append("")

# Optional compact summary of customer-level table in 05_day_behaviour.sql
day_summary = con.execute("""
    SELECT
        is_night_user,
        COUNT(*) AS users,
        ROUND(AVG(pre_day_orders), 3) AS avg_pre_day_orders,
        ROUND(AVG(post_day_orders), 3) AS avg_post_day_orders,
        ROUND(AVG(delta_day_orders), 3) AS avg_delta_day_orders
    FROM day_behaviour_customer
    GROUP BY is_night_user
    ORDER BY is_night_user DESC
""").df()
lines.append("# 05_day_behaviour.sql (summary)\n## day_behaviour_customer_summary\n")
try:
    lines.append(day_summary.to_markdown(index=False))
except ImportError:
    lines.append("```\n" + day_summary.to_string(index=False) + "\n```")

Path("sql/other_sql_outputs.md").write_text("\n".join(lines), encoding="utf-8")
print("\nSaved all remaining SQL outputs to sql/other_sql_outputs.md")
