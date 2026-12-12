"""Tests of MCPToolClient against a throwaway stub server (no database needed).

Run from the project root:  python -m pytest tests/test_mcp_client.py -v
"""
import sys
import threading
from pathlib import Path

import pytest
from mcp import StdioServerParameters

from backend.mcp_server.client import MCPToolClient

STUB = StdioServerParameters(
    command=sys.executable,
    args=[str(Path(__file__).with_name("stub_mcp_server.py"))],
)


@pytest.fixture(scope="module")
def tools():
    with MCPToolClient(STUB) as client:
        yield client


def test_calls_return_python_values(tools):
    assert tools.call("run_sql", {"sql": "SELECT 1"}) == {"ok": True, "echo": "SELECT 1"}
    assert tools.call("explain_schema", {"question": "orders"}) == "schema for: orders"


def test_one_server_serves_many_calls(tools):
    for i in range(5):
        assert tools.call("run_sql", {"sql": f"SELECT {i}"})["echo"] == f"SELECT {i}"


def test_calls_from_several_threads(tools):
    results = []

    def worker(n):
        results.append(tools.call("run_sql", {"sql": f"SELECT {n}"})["echo"])

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == sorted(f"SELECT {n}" for n in range(6))


def test_a_failing_tool_does_not_break_the_client(tools):
    result = tools.call("boom")
    assert "boom" in str(result)                       # the error text comes back
    assert tools.call("run_sql", {"sql": "SELECT 1"})["ok"]   # and the client still works


def test_server_that_cannot_start_raises_a_clear_error():
    bad = StdioServerParameters(command=sys.executable, args=["-c", "raise SystemExit(1)"])
    with pytest.raises(RuntimeError):
        MCPToolClient(bad, startup_timeout=15)