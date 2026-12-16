"""MCP server of the E-Commerce Data and Policy Assistant.

Tools:
- explain_schema   : approved database schema, column descriptions, relationships, KPI rules
- validate_sql     : check a query for safety without running it
- run_sql          : validate, then run a read-only SELECT (allow-list, row limit, timeout)
- get_order_details: the facts of one historical order (no customer identifier)
- search_policies  : retrieve policy passages with citations (simulated policies)

Run it (normally a client starts it for you):
    python -m backend.mcp_server.server

It talks over stdin/stdout, so nothing in this file may print to stdout.
"""
from mcp.server.mcpserver import MCPServer

from backend.sql_agent.executor import run_sql as execute_sql
from backend.sql_agent.order_lookup import lookup_order
from backend.sql_agent.schema_info import explain_schema as describe_schema
from backend.sql_agent.validator import validate_sql as check_sql

CATEGORIES = ["Refund", "Return", "Delivery", "Cancellation", "Payment", "FAQ"]
MAX_K = 10

server = MCPServer(
    "ecommerce-assistant",
    instructions=(
        "Tools for answering questions about an e-commerce business. "
        "Use explain_schema and run_sql for questions about historical order data (Olist, "
        "2016-2018). Use get_order_details for the facts of one specific order. Use "
        "search_policies for questions about refund, return, delivery, cancellation and "
        "payment rules (simulated policies, not real company policies)."
    ),
)


@server.tool()
def explain_schema(question: str = "", table: str = "") -> str:
    """Describe the approved database schema: tables, columns, relationships and KPI rules.

    Call this BEFORE writing SQL. Pass the user's question to get only the relevant tables,
    or a table name to get its columns. With no arguments it returns an overview of all
    tables and views. The data is historical Olist data (2016-2018), not a live store.
    """
    return describe_schema(question=question, table=table)


@server.tool()
def validate_sql(sql: str) -> dict:
    """Check whether a SQL query is safe to run, without running it.

    Only a single SELECT over the approved tables and views is accepted. Returns ok, the
    SQL that would be executed (with a row limit), the tables used, or the reason for the
    rejection.
    """
    result = check_sql(sql)
    return {"ok": result.ok, "sql": result.sql, "reason": result.reason, "tables": result.tables}


@server.tool()
def run_sql(sql: str) -> dict:
    """Run a read-only SQL SELECT on the Olist database and return the rows.

    The query is validated first: one SELECT only, approved tables and views only, at most
    1000 rows, 5 second timeout. Returns ok, columns, rows, row_count, truncated (true if the
    row limit was reached), the SQL that was executed, or an error message that explains how
    to fix the query. Call explain_schema first to learn the tables and columns.
    """
    return execute_sql(sql)


@server.tool()
def get_order_details(order_id: str) -> dict:
    """Get the facts of ONE historical order from its order ID (32 characters, 0-9 and a-f).

    Returns status, purchase, estimated and delivery dates, days_after_estimate (positive
    means delivered late, negative means early), item count, item total, freight total,
    payment total and payment types, review score and customer state. Customer names,
    identifiers and addresses are never returned. The data is historical (2016-2018), not
    live tracking. Returns ok false with an error message when the ID is malformed or unknown.
    """
    return lookup_order(order_id)


@server.tool()
def search_policies(query: str, k: int = 5, category: str = "") -> dict:
    """Search the company policy documents and return the most relevant passages.

    Use it for questions about refunds, returns, delivery delays, cancellations, payments and
    common support questions. Each passage has a citation (document title, version, section,
    page). The policies are SIMULATED capstone material, not real company policies.
    Optional category filter: Refund, Return, Delivery, Cancellation, Payment or FAQ.
    best_similarity is a 0 to 1 score of how close the best passage is to the query; a low
    value (below about 0.25) means the policies probably do not cover the question.
    """
    query = (query or "").strip()
    if not query:
        return {"ok": False, "error": "query is empty.", "passages": []}
    if not 1 <= k <= MAX_K:
        return {"ok": False, "error": f"k must be between 1 and {MAX_K}.", "passages": []}
    if category and category not in CATEGORIES:
        return {"ok": False, "error": f"category must be one of: {', '.join(CATEGORIES)}.",
                "passages": []}

    try:
        # Imported here so the SQL tools keep working when Qdrant or the models are unavailable
        from backend.rag.retriever import search_policies as retrieve
        found = retrieve(query, k=k, category=category or None)
    except Exception as e:
        return {"ok": False, "error": f"Policy search is unavailable: {str(e)[:200]}",
                "passages": []}

    return {
        "ok": True,
        "best_similarity": round(found["best_similarity"], 3),
        "passages": found["passages"],
        "note": "Policies are simulated capstone material, not real company policies.",
    }


if __name__ == "__main__":
    server.run(transport="stdio")