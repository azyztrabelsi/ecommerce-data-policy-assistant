"""Unit tests for the SQL validator (no database needed).

Run from the project root:  python -m pytest tests/test_sql_validator.py -v
"""
from pathlib import Path

import pytest
import sqlglot

from backend.sql_agent.validator import ALLOWED_RELATIONS, MAX_ROWS, validate_sql

REFERENCE_FILE = Path("evaluation/reference_sql_bi.sql")


# 1. Safe queries are accepted

@pytest.mark.parametrize("sql", [
    "SELECT * FROM orders",
    "select count(*) from orders;",
    "SELECT * FROM public.orders",
    "SELECT order_status, COUNT(*) FROM orders GROUP BY 1 ORDER BY 2 DESC",
    "WITH x AS (SELECT * FROM orders) SELECT * FROM x",
    "SELECT * FROM orders UNION SELECT * FROM orders",
    "SELECT COUNT(*) FILTER (WHERE order_status = 'delivered') FROM orders",
    "SELECT order_id::text FROM order_items",
    "SELECT * FROM orders WHERE order_status = 'a; DROP TABLE orders'",
    "SELECT * FROM v_order_summary o JOIN customers c ON c.customer_unique_id = o.customer_unique_id",
])
def test_safe_queries_are_accepted(sql):
    result = validate_sql(sql)
    assert result.ok, result.reason


def test_every_reference_query_is_accepted():
    statements = [s for s in sqlglot.parse(REFERENCE_FILE.read_text(), read="postgres") if s]
    assert len(statements) >= 16
    for statement in statements:
        result = validate_sql(statement.sql(dialect="postgres"))
        assert result.ok, f"{statement.sql()[:60]} -> {result.reason}"


# 2. Unsafe queries are rejected

@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "DELETE FROM orders",
    "INSERT INTO orders VALUES (1)",
    "UPDATE orders SET order_status = 'x'",
    "TRUNCATE orders",
    "CREATE TABLE x AS SELECT * FROM orders",
    "ALTER TABLE orders ADD COLUMN x int",
    "COPY orders TO '/tmp/x'",
    "PRAGMA table_info(orders)",
    "SET ROLE postgres",
    "EXPLAIN SELECT * FROM orders",
    "VALUES (1)",
])
def test_non_select_statements_are_rejected(sql):
    assert not validate_sql(sql).ok


def test_multiple_statements_are_rejected():
    result = validate_sql("SELECT 1; DROP TABLE orders")
    assert not result.ok and "one statement" in result.reason.lower()


def test_data_modifying_cte_is_rejected():
    assert not validate_sql("WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d").ok


@pytest.mark.parametrize("sql", [
    "SELECT * INTO newtable FROM orders",
    "SELECT * FROM orders FOR UPDATE",
])
def test_select_into_and_locks_are_rejected(sql):
    assert not validate_sql(sql).ok


# 3. Allow-list of tables

@pytest.mark.parametrize("sql", [
    "SELECT * FROM staging.orders",
    "SELECT * FROM pg_user",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM unknown_table",
    "SELECT * FROM orders o, pg_user u",
    "SELECT (SELECT passwd FROM pg_shadow)",
    "SELECT * FROM orders WHERE order_id IN (SELECT order_id FROM staging.orders)",
    'SELECT * FROM "Orders"',
    "SELECT * FROM generate_series(1, 100000000)",
])
def test_tables_outside_the_allow_list_are_rejected(sql):
    assert not validate_sql(sql).ok


def test_rejection_reason_lists_allowed_tables():
    result = validate_sql("SELECT * FROM unknown_table")
    assert "orders" in result.reason and "v_order_summary" in result.reason


def test_cte_names_are_not_mistaken_for_tables():
    assert validate_sql("WITH recent AS (SELECT * FROM orders) SELECT * FROM recent").ok


# 4. Dangerous functions

@pytest.mark.parametrize("sql", [
    "SELECT pg_sleep(10)",
    "SELECT pg_catalog.pg_sleep(1)",
    'SELECT "pg_sleep"(1)',
    "SELECT (SELECT pg_sleep(1))",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT lo_import('/etc/passwd')",
    "SELECT current_setting('is_superuser')",
    "SELECT query_to_xml('select 1', true, true, '')",
])
def test_dangerous_functions_are_rejected(sql):
    assert not validate_sql(sql).ok


def test_function_name_inside_a_string_is_fine():
    assert validate_sql("SELECT 'pg_sleep(1)' AS s FROM orders").ok


# 5. Row limit and output

def test_limit_is_added_when_missing():
    result = validate_sql("SELECT * FROM orders")
    assert result.sql.endswith(f"LIMIT {MAX_ROWS}") and result.limited_by_system


def test_small_limit_is_kept_and_not_reported_as_system_limit():
    result = validate_sql("SELECT * FROM orders LIMIT 5")
    assert result.sql.endswith("LIMIT 5") and not result.limited_by_system


def test_large_limit_is_lowered():
    result = validate_sql("SELECT * FROM orders LIMIT 999999")
    assert result.sql.endswith(f"LIMIT {MAX_ROWS}") and result.limited_by_system


def test_custom_max_rows():
    assert validate_sql("SELECT * FROM orders", max_rows=50).sql.endswith("LIMIT 50")


def test_comments_are_removed_from_executed_sql():
    result = validate_sql("SELECT * FROM orders -- comment */ DROP TABLE orders")
    assert result.ok and "comment" not in result.sql and "DROP" not in result.sql


def test_tables_used_are_reported():
    result = validate_sql("SELECT * FROM orders o JOIN customers c ON c.customer_id = o.customer_id")
    assert set(result.tables) == {"orders", "customers"}


# 6. Bad input

@pytest.mark.parametrize("sql", ["", "   ", None, "SELEC * FROM orders", "x" * 6000])
def test_empty_broken_or_huge_input_is_rejected(sql):
    assert not validate_sql(sql).ok


def test_allow_list_contains_the_core_tables_and_views():
    assert {"orders", "order_items", "v_order_summary", "v_item_sales"} <= ALLOWED_RELATIONS