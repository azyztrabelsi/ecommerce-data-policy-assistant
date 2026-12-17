"""Run the small end-to-end benchmark through the assistant and local MCP tools.

Run from the project root:
    python -m evaluation.run_rag_e2e_benchmark

The late-order ID is selected through a read-only query and redacted from saved output.
The benchmark makes live router/answer-model calls for policy and hybrid cases.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from backend.mcp_server.client import MCPToolClient

load_dotenv()

CASES_FILE = Path("evaluation/rag_e2e_cases.json")
DEFAULT_OUTPUT = Path("evaluation/rag_e2e_results.json")
LATE_ORDER_SQL = """
SELECT order_id
FROM v_order_summary
WHERE order_status = 'delivered'
  AND order_delivered_customer_date IS NOT NULL
  AND days_after_estimate > 7
  AND freight_total > 0
ORDER BY order_id
LIMIT 1
"""


def select_late_order_id(tools):
    result = tools.call("run_sql", {"sql": LATE_ORDER_SQL})
    if not result.get("ok") or not result.get("rows"):
        raise RuntimeError("Could not select a delivered-late order using the read-only database.")
    return str(result["rows"][0][0])


def evaluate_case(case, result):
    checks = {
        "route": result["route"] == case["expected_route"],
        "status": result["status"] == case["expected_status"],
    }
    if "expected_answerable" in case:
        checks["answerability"] = (
            result["status"] == ("ok" if case["expected_answerable"] else "abstained")
        )
    if "expected_citation_ids" in case:
        actual_ids = {citation["chunk_id"] for citation in result["citations"]}
        checks["citation_hit"] = bool(actual_ids & set(case["expected_citation_ids"]))
    if case.get("expected_no_citations"):
        checks["no_citations"] = not result["citations"]
    if "expected_order" in case:
        order = result.get("order") or {}
        expected = case["expected_order"]
        checks["order_status"] = order.get("order_status") == expected["status"]
        checks["order_delay"] = (
            order.get("days_after_estimate") is not None
            and order["days_after_estimate"] >= expected["minimum_days_after_estimate"]
        )
    return checks


def redact_order_id(value, order_id):
    if isinstance(value, str):
        return value.replace(order_id, "<selected-order>")
    if isinstance(value, list):
        return [redact_order_id(item, order_id) for item in value]
    if isinstance(value, dict):
        return {key: redact_order_id(item, order_id) for key, item in value.items()}
    return value


def summarize(records):
    if not records:
        return {"completed_cases": 0}
    checks = [record["checks"] for record in records]
    summary = {
        "completed_cases": len(records),
        "automated_passes": sum(record["passed"] for record in records),
        "route_accuracy": sum(check["route"] for check in checks) / len(checks),
        "status_accuracy": sum(check["status"] for check in checks) / len(checks),
    }
    for metric, check_name in (
        ("citation_hit_rate", "citation_hit"),
        ("answerability_accuracy", "answerability"),
        ("order_fact_accuracy", "order_status"),
    ):
        applicable = [check[check_name] for check in checks if check_name in check]
        if applicable:
            summary[metric] = sum(applicable) / len(applicable)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace the existing results file and start a new run",
    )
    args = parser.parse_args()

    if args.output.exists() and not args.overwrite:
        parser.error(f"{args.output} already exists; choose another --output or pass --overwrite")

    dataset = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    report = {
        "dataset_version": dataset["dataset_version"],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "method": "Live Assistant + local MCP, read-only DB, Qdrant policy search",
        "cases": [],
    }

    with MCPToolClient() as tools:
        order_id = select_late_order_id(tools)
        from backend.assistant.assistant import Assistant

        assistant = Assistant(tools)
        for case in dataset["cases"]:
            question = case["question"].format(order_id=order_id)
            result = assistant.ask(question)
            checks = evaluate_case(case, result)
            record = {
                "id": case["id"],
                "question": case["question"].replace("{order_id}", "<selected-order>"),
                "expected": {
                    key: case[key]
                    for key in (
                        "expected_route", "expected_status", "expected_answerable",
                        "expected_citation_ids", "expected_no_citations", "expected_order",
                        "answer_facts_to_review",
                    )
                    if key in case
                },
                "actual": redact_order_id(result, order_id),
                "checks": checks,
                "passed": all(checks.values()),
            }
            report["cases"].append(record)
            report["summary"] = summarize(report["cases"])
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(
                f"[{case['id']}] {'PASS' if record['passed'] else 'FAIL'} "
                f"route={result['route']} status={result['status']}"
            )
            time.sleep(1.0)

    print("Automated summary:", json.dumps(report["summary"], sort_keys=True))
    print(f"Results saved to {args.output}")


if __name__ == "__main__":
    main()
