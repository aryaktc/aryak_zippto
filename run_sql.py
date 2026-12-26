from pathlib import Path
import duckdb

con = duckdb.connect("data/zippto.duckdb")

for sql_file in ["sql/01_clean.sql", "sql/02_margin.sql", "sql/03_questions.sql"]:
    print(f"Running {sql_file}...")
    con.execute(Path(sql_file).read_text(encoding="utf-8"))

lines = ["# Zippto Night Owl — SQL Query Outputs (Q1–Q12)\n"]

for i in range(1, 13):
    views = [
        row[0]
        for row in con.execute(
            "SELECT table_name FROM information_schema.views WHERE table_name LIKE ? ORDER BY table_name",
            [f"q{i:02d}%"],
        ).fetchall()
    ]
    for view in views:
        df = con.execute(f"SELECT * FROM {view}").df()
        print(f"\n=== {view} ===")
        print(df.to_string(index=False))

        lines.append(f"## {view}\n")
        try:
            lines.append(df.to_markdown(index=False))
        except ImportError:
            lines.append("```\n" + df.to_string(index=False) + "\n```")
        lines.append("\n")

Path("sql/03_questions_output.md").write_text("\n".join(lines), encoding="utf-8")
print("\nSaved all outputs to sql/03_questions_output.md")
