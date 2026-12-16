"""Ask the assistant from the terminal. Docker must be running (policy search).

    python -m backend.assistant.chat
"""
from backend.assistant.assistant import Assistant, describe_order
from backend.mcp_server.client import MCPToolClient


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
        assistant = Assistant(tools)
        print("Ready. Historical Olist data (2016-2018) and SIMULATED policies. /bye to quit.")

        while True:
            try:
                question = input("\nQuestion: ")
            except (EOFError, KeyboardInterrupt):
                break
            if question.strip().lower() in {"/bye", "/exit", "exit", "quit", "bye"}:
                break

            result = assistant.ask(question)
            print(f"\n[route: {result['route']} | status: {result['status']}]")
            if result["order"] and result["route"] == "hybrid":
                print("\nOrder facts (database):")
                print("  " + describe_order(result["order"]).replace("\n", "\n  "))
                print("\nAnswer (policies applied to the order):")
            print(("\nAI: " if not result["order"] or result["route"] != "hybrid" else "") + result["answer"])

            for citation in result["citations"]:
                print("  source:", citation["label"])
            if result["sql"]:
                print(f"\nSQL (attempt {result['attempts']}): {result['sql']}")
                print_table(result["columns"], result["rows"])
                if result["truncated"]:
                    print("  (row limit reached: there may be more rows)")
            if result["reason"]:
                print(f"  (reason: {result['reason']})")


if __name__ == "__main__":
    main()