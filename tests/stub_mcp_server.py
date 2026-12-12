"""A throwaway MCP server used only to test MCPToolClient (no database needed)."""
from mcp.server.mcpserver import MCPServer

server = MCPServer("stub")


@server.tool()
def run_sql(sql: str) -> dict:
    """Pretend to run SQL."""
    return {"ok": True, "echo": sql}


@server.tool()
def explain_schema(question: str = "") -> str:
    """Pretend schema."""
    return f"schema for: {question}"


@server.tool()
def boom() -> str:
    """Always fails."""
    raise ValueError("boom")


if __name__ == "__main__":
    server.run(transport="stdio")