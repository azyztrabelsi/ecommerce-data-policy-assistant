"""Ask the Text-to-SQL agent from the terminal.

Run from the project root (Docker is not needed for SQL questions):
    python -m backend.sql_agent.chat
"""
from backend.mcp_server.client import MCPToolClient
from backend.sql_agent.agent import SQL_MODEL, SqlAgent


def print_table(columns, rows, limit=10):
    if not rows:
        return
    print("\n  " + " | ".join(columns))
    for row in rows[:limit]:
        print("  " + " | ".join(str(value) for value in row))
    if len(rows) > limit:
        print(f"  ... ({len(rows)} rows in total)")


def main():
    print("Starting the MCP server...")
    with MCPToolClient() as tools:
        agent = SqlAgent(tools)
        print(f"Ready. Model: {SQL_MODEL}. Historical Olist data, 2016-2018. /bye to quit.")

        while True:
            try:
                question = input("\nQuestion: ")
            except (EOFError, KeyboardInterrupt):
                break
            if question.strip().lower() in {"/bye", "/exit", "exit", "quit", "bye"}:
                break

            result = agent.ask(question)

            print(f"\nAI [{result['status']}]: {result['answer']}")
            if result["sql"]:
                print(f"\nSQL (attempt {result['attempts']}): {result['sql']}")
            print_table(result["columns"], result["rows"])
            if result["truncated"]:
                print("  (row limit reached: there may be more rows)")

            if len(result["history"]) > 1:
                print("\nRepair history:")
                for number, step in enumerate(result["history"], start=1):
                    outcome = f"error: {step['error'][:110]}" if step["error"] else \
                        f"{step['row_count']} row(s)"
                    print(f"  {number}. {step['sql'][:90]}  ->  {outcome}")


if __name__ == "__main__":
    main()