"""Demo client: starts the MCP server and calls every tool, like an AI agent would.

Run from the project root:
    python -m backend.mcp_server.demo_client
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# The server starts in the project root, so it finds .env (database and Qdrant settings)
SERVER = StdioServerParameters(
    command=sys.executable,
    args=["-m", "backend.mcp_server.server"],
    cwd=PROJECT_ROOT,
)


def payload(result):
    """The tool result as a Python value (dicts come back as JSON text)."""
    text = result.content[0].text if result.content else ""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def heading(title):
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


async def main():
    async with Client(SERVER) as client:
        heading("1. Tools offered by the server")
        for tool in (await client.list_tools()).tools:
            print(f"- {tool.name}: {tool.description.strip().splitlines()[0]}")

        heading("2. explain_schema(question='average review score by category')")
        schema = payload(await client.call_tool(
            "explain_schema", {"question": "average review score by category"}))
        print(schema[:900], "\n[...]")

        heading("3. run_sql: a valid query")
        sql = "SELECT order_status, COUNT(*) AS orders FROM orders GROUP BY 1 ORDER BY 2 DESC"
        result = payload(await client.call_tool("run_sql", {"sql": sql}))
        print("ok:", result["ok"], "| rows:", result["row_count"], "| truncated:", result["truncated"])
        if not result["ok"]:
            print("error:", result["error"])
        print("executed:", result["sql"])
        print(result["columns"])
        for row in result["rows"][:5]:
            print(row)

        heading("4. run_sql: unsafe queries are refused")
        for bad in ["DELETE FROM orders", "SELECT * FROM staging.orders", "SELECT pg_sleep(10)",
                    "SELECT 1; DROP TABLE orders"]:
            result = payload(await client.call_tool("run_sql", {"sql": bad}))
            print(f"{bad!r:38} -> ok={result['ok']} | {result['error'][:70]}")

        heading("5. validate_sql: check without running")
        result = payload(await client.call_tool(
            "validate_sql", {"sql": "SELECT * FROM v_item_sales WHERE price > 100"}))
        print(result)

        heading("6. search_policies('How long does a refund take for boleto?')")
        result = payload(await client.call_tool(
            "search_policies", {"query": "How long does a refund take for boleto?", "k": 3}))
        print("ok:", result["ok"], "| best similarity:", result.get("best_similarity"))
        if not result["ok"]:
            print("error:", result["error"])
        for passage in result["passages"]:
            print(f"- [{passage['chunk_id']}] {passage['citation']}")

        heading("7. search_policies with a wrong category")
        result = payload(await client.call_tool(
            "search_policies", {"query": "refund", "category": "Shipping"}))
        print(result)


if __name__ == "__main__":
    asyncio.run(main())