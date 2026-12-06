"""run_sql: validate a query, then run it on a read-only connection.

Protections, in order:
1. validate_sql(): one SELECT, allow-listed tables, no dangerous functions, row limit
2. a database role that can only SELECT from the allow-listed tables (READONLY_DATABASE_URL)
3. a read-only transaction and a statement timeout on every connection
"""
import datetime
import decimal
import os

import psycopg
from dotenv import load_dotenv

from backend.sql_agent.validator import MAX_ROWS, validate_sql

load_dotenv()

TIMEOUT_MS = 5000


def _jsonable(value):
    """Make a database value safe to send as JSON (needed by the MCP tool)."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _failure(error, sql=None):
    return {"ok": False, "error": error, "sql": sql, "columns": [], "rows": [],
            "row_count": 0, "truncated": False}


def run_sql(sql, max_rows=MAX_ROWS, timeout_ms=TIMEOUT_MS):
    check = validate_sql(sql, max_rows=max_rows)
    if not check.ok:
        return _failure(check.reason)

    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return _failure("READONLY_DATABASE_URL is not set in .env.", check.sql)

    try:
        with psycopg.connect(
            url,
            connect_timeout=5,
            options=f"-c statement_timeout={int(timeout_ms)} -c default_transaction_read_only=on",
        ) as conn:
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute(check.sql)
                columns = [d.name for d in cur.description]
                rows = cur.fetchmany(max_rows)
    except psycopg.errors.QueryCanceled:
        return _failure(f"The query took longer than {timeout_ms / 1000:g} s and was stopped.",
                        check.sql)
    except psycopg.errors.InsufficientPrivilege as e:
        return _failure(f"Permission denied: {str(e).splitlines()[0]}", check.sql)
    except Exception as e:
        return _failure(f"Database error: {str(e).splitlines()[0][:300]}", check.sql)

    return {
        "ok": True,
        "error": None,
        "sql": check.sql,
        "columns": columns,
        "rows": [[_jsonable(v) for v in row] for row in rows],
        "row_count": len(rows),
        # True only when the system applied the limit and the result reached it
        "truncated": check.limited_by_system and len(rows) >= max_rows,
    }