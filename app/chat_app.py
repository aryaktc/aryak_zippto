"""Phase 7C (Bonus): One-page Streamlit 'Ask the Data' chat app for Zippto Night Shift P&L.

Uses ONLY committed files under data/clean/ and dashboard/data/ so it deploys cleanly
on Streamlit Community Cloud with no raw data and no viewer login.
Safety layers:
  - Exactly one SELECT (or WITH ... SELECT) statement
  - Mutating/DDL/file-access keywords rejected
  - DuckDB enable_external_access = false + lock_configuration = true
  - 200-row result cap
  - 5-second query timeout via conn.interrupt()
  - 15 questions per browser session
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import duckdb
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
ORDERS_PARQUET = ROOT / "data" / "clean" / "orders.parquet"
EXP_RESULTS_CSV = ROOT / "dashboard" / "data" / "experiment_results.csv"
EXP_WEEKLY_CSV = ROOT / "dashboard" / "data" / "experiment_weekly.csv"
SIM_INPUTS_CSV = ROOT / "dashboard" / "data" / "sim_inputs.csv"
FORECAST_CSV = ROOT / "dashboard" / "data" / "forecast.csv"
ANSWER_TABLE_CSV = ROOT / "data" / "clean" / "answer_table.csv"

ROW_CAP = 200
QUERY_TIMEOUT_SEC = 5.0
MAX_QUESTIONS_PER_SESSION = 15

# Blocked keywords (word-boundary matched, case-insensitive) to forbid mutation or file access.
FORBIDDEN_PATTERN = re.compile(
    r"\b("
    r"insert|update|delete|drop|alter|create|replace|truncate|merge|"
    r"copy|attach|detach|pragma|set|reset|load|install|export|import|"
    r"call|system|describe|show|summarize|read_csv|read_csv_auto|"
    r"read_parquet|read_json|read_json_auto|read_text|read_blob|glob|"
    r"sqlite_scan|postgres_scan|iceberg_scan|delta_scan"
    r")\b",
    re.IGNORECASE,
)

EXAMPLES: list[dict[str, str]] = [
    {
        "label": "Which city loses the most per night order?",
        "sql": (
            "SELECT city, COUNT(*) AS night_orders, "
            "ROUND(AVG(contribution_before_store), 2) AS cm_before_store, "
            "ROUND(SUM(contribution) / COUNT(*), 2) AS cm_after_store, "
            "ROUND(2300.0 / AVG(contribution_before_store), 2) AS breakeven_orders_sn "
            "FROM orders WHERE is_since_launch AND is_night "
            "GROUP BY city ORDER BY cm_after_store ASC"
        ),
    },
    {
        "label": "Night vs day AOV, on-time %, and refund rate since launch?",
        "sql": (
            "SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period, "
            "COUNT(*) AS orders, "
            "ROUND(AVG(gmv), 2) AS avg_gmv, "
            "ROUND(100.0 * AVG(is_on_time::INT), 2) AS on_time_pct, "
            "ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct "
            "FROM orders WHERE is_since_launch "
            "GROUP BY is_night ORDER BY period DESC"
        ),
    },
    {
        "label": "Delivered orders and net GMV by city since launch?",
        "sql": (
            "SELECT city, COUNT(*) AS delivered_orders, "
            "ROUND(SUM(net_gmv), 2) AS net_gmv "
            "FROM orders WHERE is_since_launch "
            "GROUP BY city ORDER BY net_gmv DESC"
        ),
    },
    {
        "label": "What is the night repeat rate since launch?",
        "sql": (
            "WITH per_cust AS ("
            "  SELECT customer_id, COUNT(*) AS night_orders "
            "  FROM orders WHERE is_since_launch AND is_night "
            "  GROUP BY customer_id"
            ") "
            "SELECT COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers, "
            "COUNT(*) AS total_night_customers, "
            "ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS repeat_rate_pct "
            "FROM per_cust"
        ),
    },
    {
        "label": "How did free delivery perform week by week?",
        "sql": (
            "SELECT week, lift AS lift_pct, ci_low, ci_high "
            "FROM experiment_weekly ORDER BY week"
        ),
    },
]

SCHEMA_PROMPT = """You are a DuckDB SQL assistant for Zippto Night Shift P&L.
Return ONLY a single read-only SELECT query (no markdown fences, no commentary, no semicolon needed).

Available tables (all pre-cleaned, external file access is disabled):
1. orders (316,981 delivered orders across 16 weeks, 2026-08-03 to 2026-11-22 IST):
   - order_id VARCHAR, customer_id VARCHAR, store_id VARCHAR, rider_id VARCHAR, city VARCHAR
   - created_at_ist TIMESTAMP, order_date_ist DATE, hour_ist INT (0-23), hour_band VARCHAR
   - is_night BOOLEAN (hours 00:00-03:59 IST), is_since_launch BOOLEAN (>= 2026-09-28)
   - is_raw_utc BOOLEAN (true for raw UTC legacy_pos rows), night_enabled BOOLEAN
   - gmv DOUBLE, discount DOUBLE, delivery_fee DOUBLE, promo_code VARCHAR
   - promised_minutes INT, delivered_minutes DOUBLE, is_on_time BOOLEAN
   - refund_gmv DOUBLE (positive amount), has_refund BOOLEAN, net_gmv DOUBLE (= gmv - refund_gmv)
   - net_revenue DOUBLE (= 0.22*(gmv-discount)+delivery_fee), rider_cost DOUBLE, packaging_cost DOUBLE
   - store_cost DOUBLE (allocated fixed 2300/store-night across night orders), contribution_before_store DOUBLE, contribution DOUBLE
2. experiment_results (metric, control, free, difference, ci_low, ci_high, p_value)
3. experiment_weekly (week, lift, ci_low, ci_high)
4. sim_inputs (city, behaviour, orders_scaled, avg_net_revenue, rider_cost, packaging)
5. forecast (date, city, actual, forecast, low, high, breakeven_orders)  -- per store per night
6. answer_table (question_num, question, answer, query_name)  -- official Q1-Q12 checkpoints including dupes removed (Q10) and raw UTC rows (Q11)

Metric rules:
- Night = is_night = true (00:00-04:00 IST); Since launch = is_since_launch = true (>= 2026-09-28).
- Refund rate = 100.0 * SUM(refund_gmv) / SUM(gmv).
- For Q10 (duplicates removed) or Q11 (raw UTC rows), query answer_table where question_num IN (10, 11).
- Never use file readers (read_csv, read_parquet, etc.), DDL, DML, PRAGMA, or multiple statements.
"""


def build_readonly_con() -> duckdb.DuckDBPyConnection:
    """Load committed clean data into an in-memory DuckDB and disable external file access."""
    con = duckdb.connect(":memory:")
    con.execute(f"CREATE TABLE orders AS SELECT * FROM read_parquet('{ORDERS_PARQUET.as_posix()}')")
    con.execute(f"CREATE TABLE experiment_results AS SELECT * FROM read_csv_auto('{EXP_RESULTS_CSV.as_posix()}')")
    con.execute(f"CREATE TABLE experiment_weekly AS SELECT * FROM read_csv_auto('{EXP_WEEKLY_CSV.as_posix()}')")
    con.execute(f"CREATE TABLE sim_inputs AS SELECT * FROM read_csv_auto('{SIM_INPUTS_CSV.as_posix()}')")
    con.execute(f"CREATE TABLE forecast AS SELECT * FROM read_csv_auto('{FORECAST_CSV.as_posix()}')")
    if ANSWER_TABLE_CSV.exists():
        con.execute(f"CREATE TABLE answer_table AS SELECT * FROM read_csv_auto('{ANSWER_TABLE_CSV.as_posix()}')")
    # Lock down DuckDB so no query can read host files, URLs, or change settings.
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def validate_sql(raw_sql: str) -> tuple[bool, str]:
    """Validate that input is strictly ONE read-only SELECT (or WITH...SELECT) query."""
    if not raw_sql or not raw_sql.strip():
        return False, "Empty SQL query."
    sql = raw_sql.strip()
    # Allow a single optional trailing semicolon; reject any other semicolons.
    if sql.endswith(";"):
        sql = sql[:-1].strip()
    if ";" in sql:
        return False, "Blocked: multiple SQL statements are not allowed."
    if "--" in sql or "/*" in sql or "*/" in sql:
        return False, "Blocked: SQL comments are not allowed."
    first_word = sql.split(None, 1)[0].upper()
    if first_word not in ("SELECT", "WITH"):
        return False, f"Blocked: only SELECT queries are allowed (got {first_word})."
    # Reject URL/protocol references and forbidden keywords outside single-quoted string literals.
    stripped_strings = re.sub(r"'(?:''|[^'])*'", "''", sql)
    if re.search(r"(https?://|s3://|file://)", stripped_strings, re.IGNORECASE):
        return False, "Blocked: external URLs are not allowed."
    bad = FORBIDDEN_PATTERN.search(stripped_strings)
    if bad:
        return False, f"Blocked: forbidden keyword '{bad.group(0)}' is not allowed."
    return True, sql


def run_safe_sql(
    con: duckdb.DuckDBPyConnection,
    raw_sql: str,
    row_cap: int = ROW_CAP,
    timeout_sec: float = QUERY_TIMEOUT_SEC,
) -> tuple[pd.DataFrame | None, str | None, bool]:
    """Validate and execute SQL with a row cap and timeout. Returns (df, error, truncated)."""
    ok, cleaned_or_err = validate_sql(raw_sql)
    if not ok:
        return None, cleaned_or_err, False

    wrapped = f"SELECT * FROM ({cleaned_or_err}) AS _zippto_q LIMIT {row_cap + 1}"
    result_box: dict = {"df": None, "err": None}

    def _exec() -> None:
        try:
            result_box["df"] = con.execute(wrapped).fetchdf()
        except Exception as exc:  # Surface DuckDB errors cleanly without crashing UI.
            result_box["err"] = str(exc)

    thread = threading.Thread(target=_exec, daemon=True)
    thread.start()
    thread.join(timeout=timeout_sec)
    if thread.is_alive():
        con.interrupt()
        thread.join(timeout=1.0)
        return None, f"Query exceeded the {timeout_sec:.0f}-second time limit and was cancelled.", False
    if result_box["err"] is not None:
        return None, result_box["err"], False

    df = result_box["df"]
    truncated = len(df) > row_cap
    if truncated:
        df = df.iloc[:row_cap].copy()
    return df, None, truncated


def generate_sql_with_llm(question: str, api_key: str, model: str = "gpt-4o-mini") -> tuple[str | None, str | None]:
    """Translate a natural-language question to DuckDB SQL using OpenAI Chat Completions API."""
    try:
        resp = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": SCHEMA_PROMPT},
                    {"role": "user", "content": question},
                ],
            },
            timeout=15,
        )
        if resp.status_code != 200:
            return None, f"LLM API returned HTTP {resp.status_code}. Try the saved example buttons below."
        text = resp.json()["choices"][0]["message"]["content"].strip()
        # Strip accidental markdown code fences if the model includes them.
        text = re.sub(r"^```(?:sql)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
        return text, None
    except Exception as exc:
        return None, f"Could not reach LLM service ({exc}). Use the saved example buttons below."


def summarize_result(df: pd.DataFrame) -> str:
    """Build a crisp plain-English summary line from the query result."""
    if df.empty:
        return "Query returned 0 rows."
    if len(df) == 1:
        parts = [f"**{col}:** {val}" for col, val in df.iloc[0].items()]
        return " · ".join(parts)
    return f"Returned **{len(df):,} rows** across **{len(df.columns)} columns**."


def render_app() -> None:
    """Streamlit UI entrypoint (imported only when run via `streamlit run`)."""
    import streamlit as st

    st.set_page_config(page_title="Zippto Night Shift P&L — Ask the Data", layout="centered")
    st.title("Zippto Night Shift P&L — Ask the Data")
    st.caption(
        "Read-only DuckDB SQL chat over cleaned Zippto data (316,981 delivered orders). "
        "Safety: 1 SELECT only, external files disabled, 200-row cap, 5s timeout, 15 questions/session."
    )

    @st.cache_resource
    def get_con() -> duckdb.DuckDBPyConnection:
        return build_readonly_con()

    con = get_con()
    st.session_state.setdefault("questions_used", 0)
    st.session_state.setdefault("history", [])

    # Read API key only from Streamlit secrets or environment variable (never hardcoded).
    api_key = ""
    try:
        api_key = st.secrets.get("OPENAI_API_KEY", "")
    except Exception:
        api_key = ""
    api_key = api_key or os.getenv("OPENAI_API_KEY", "")

    st.subheader("Quick Example Questions (Saved SQL — always work offline)")
    cols = st.columns(2)
    for i, ex in enumerate(EXAMPLES):
        if cols[i % 2].button(ex["label"], key=f"ex_{i}", use_container_width=True):
            df, err, trunc = run_safe_sql(con, ex["sql"])
            st.session_state["history"].insert(0, {
                "question": ex["label"], "sql": ex["sql"], "df": df, "err": err, "trunc": trunc, "source": "Saved SQL",
            })

    st.divider()
    remaining = max(0, MAX_QUESTIONS_PER_SESSION - st.session_state["questions_used"])
    st.caption(f"Custom LLM questions remaining this session: **{remaining} / {MAX_QUESTIONS_PER_SESSION}**")

    user_q = st.text_input("Ask a question about Zippto Night Shift P&L:")
    if st.button("Ask", type="primary", disabled=(remaining == 0)):
        if not user_q.strip():
            st.warning("Enter a question or click an example button above.")
        elif not api_key:
            st.info("No LLM API key configured in Streamlit secrets. Use any of the 5 saved example buttons above.")
        else:
            st.session_state["questions_used"] += 1
            sql, llm_err = generate_sql_with_llm(user_q, api_key)
            if llm_err:
                st.error(llm_err)
            else:
                df, run_err, trunc = run_safe_sql(con, sql or "")
                st.session_state["history"].insert(0, {
                    "question": user_q, "sql": sql, "df": df, "err": run_err, "trunc": trunc, "source": "LLM SQL",
                })

    for item in st.session_state["history"][:5]:
        with st.container(border=True):
            st.markdown(f"**Q:** {item['question']}  `({item['source']})`")
            if item["err"]:
                st.error(item["err"])
            else:
                st.markdown(summarize_result(item["df"]))
                if item["trunc"]:
                    st.warning(f"Showing first {ROW_CAP} rows (result capped).")
                st.dataframe(item["df"], use_container_width=True, hide_index=True)
            if item["sql"]:
                with st.expander("View SQL"):
                    st.code(item["sql"], language="sql")


if __name__ == "__main__":
    render_app()
