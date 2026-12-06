"""Integration tests for run_sql. They need the Olist database and the read-only role
(python -m backend.db.create_readonly_role). They are skipped when the database is not reachable.

Run from the project root:  python -m pytest tests/test_run_sql.py -v
"""
import os

import psycopg
import pytest
from dotenv import load_dotenv

from backend.sql_agent.executor import run_sql

load_dotenv()


def _database_available():
    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return False
    try:
        psycopg.connect(url, connect_timeout=3).close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _database_available(), reason="read-only database not reachable")


def test_valid_query_returns_rows_and_columns():
    result = run_sql("SELECT order_status, COUNT(*) AS n FROM orders GROUP BY 1 ORDER BY 2 DESC")
    assert result["ok"] and result["columns"] == ["order_status", "n"]
    assert result["row_count"] == len(result["rows"]) > 0


def test_results_are_json_serialisable():
    import json
    result = run_sql("SELECT order_purchase_timestamp, order_id FROM orders LIMIT 2")
    json.dumps(result)   # must not raise (dates and decimals are converted)


def test_unsafe_query_is_rejected_before_reaching_the_database():
    result = run_sql("DELETE FROM orders")
    assert not result["ok"] and "SELECT" in result["error"]


def test_staging_schema_is_not_readable():
    assert not run_sql("SELECT * FROM staging.orders")["ok"]


def test_row_limit_is_enforced_and_reported():
    result = run_sql("SELECT * FROM v_item_sales", max_rows=2)
    assert result["ok"] and result["row_count"] == 2 and result["truncated"]


def test_users_own_small_limit_is_not_reported_as_truncation():
    result = run_sql("SELECT * FROM orders LIMIT 1")
    assert result["row_count"] == 1 and not result["truncated"]


def test_timeout_stops_a_runaway_query():
    runaway = "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r) SELECT COUNT(*) FROM r"
    result = run_sql(runaway, timeout_ms=500)
    assert not result["ok"] and "stopped" in result["error"]


def test_database_refuses_writes_even_without_the_validator():
    """Layer 2: the role itself cannot write, whatever the validator says."""
    with psycopg.connect(os.environ["READONLY_DATABASE_URL"], autocommit=True) as conn:
        conn.execute("SET default_transaction_read_only = off")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM orders")