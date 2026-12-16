"""Tests of the MCP server through a real MCP client (the server runs as a subprocess).
Database and Qdrant are not required: the tests only use tools and inputs that do not need them,
except the one marked as needing the read-only database.

Run from the project root:  python -m pytest tests/test_mcp_server.py -v
"""
import asyncio
import json
import os
import sys
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv
from mcp import Client, StdioServerParameters

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVER = StdioServerParameters(
    command=sys.executable, args=["-m", "backend.mcp_server.server"], cwd=PROJECT_ROOT
)
EXPECTED_TOOLS = {"explain_schema", "validate_sql", "run_sql", "search_policies","get_order_details"}


def payload(result):
    text = result.content[0].text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def call(tool, arguments):
    async def run():
        async with Client(SERVER) as client:
            return payload(await client.call_tool(tool, arguments))
    return asyncio.run(run())


def _database_available():
    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return False
    try:
        psycopg.connect(url, connect_timeout=3).close()
        return True
    except Exception:
        return False


def test_server_offers_the_expected_tools_with_descriptions():
    async def run():
        async with Client(SERVER) as client:
            return (await client.list_tools()).tools
    tools = asyncio.run(run())
    assert {t.name for t in tools} == EXPECTED_TOOLS
    assert all(t.description and len(t.description) > 40 for t in tools)


def test_explain_schema_tool():
    text = call("explain_schema", {"question": "top sellers by order volume"})
    assert "v_seller_performance" in text


def test_run_sql_tool_refuses_unsafe_queries():
    for bad in ["DELETE FROM orders", "SELECT * FROM staging.orders", "SELECT 1; DROP TABLE orders"]:
        result = call("run_sql", {"sql": bad})
        assert result["ok"] is False and result["error"], bad


def test_validate_sql_tool():
    ok = call("validate_sql", {"sql": "SELECT * FROM orders"})
    assert ok["ok"] and ok["sql"].endswith("LIMIT 1000")
    bad = call("validate_sql", {"sql": "DROP TABLE orders"})
    assert not bad["ok"] and "SELECT" in bad["reason"]


def test_search_policies_validates_its_arguments():
    assert not call("search_policies", {"query": "   "})["ok"]
    assert not call("search_policies", {"query": "refund", "k": 99})["ok"]
    assert not call("search_policies", {"query": "refund", "category": "Shipping"})["ok"]


@pytest.mark.skipif(not _database_available(), reason="read-only database not reachable")
def test_run_sql_tool_returns_rows_from_the_database():
    result = call("run_sql", {"sql": "SELECT COUNT(*) AS n FROM orders"})
    assert result["ok"] and result["columns"] == ["n"] and result["rows"][0][0] > 0