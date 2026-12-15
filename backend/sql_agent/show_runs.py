"""Show every run of one benchmark question next to the reference result.

Run from the project root (PostgreSQL is needed, Groq is not):
    python -m backend.sql_agent.show_runs Q6 --file evaluation/results/q6_check.jsonl
"""
import argparse
import json
from pathlib import Path

from backend.sql_agent.benchmark import RESULTS_FILE, load_reference_sql, normalise_rows


def show(rows, limit=20):
    for row in rows[:limit]:
        print("   ", list(row))
    if len(rows) > limit:
        print(f"    ... ({len(rows)} rows)")


def main():
    from backend.sql_agent.executor import run_sql

    parser = argparse.ArgumentParser(description="Compare the runs of one question with the reference.")
    parser.add_argument("question_id", help="for example Q6")
    parser.add_argument("--file", default=str(RESULTS_FILE), help="the .jsonl file of the runs")
    args = parser.parse_args()

    reference = run_sql(load_reference_sql()[args.question_id])
    if not reference["ok"]:
        raise SystemExit(f"The reference query failed: {reference['error']}")
    wanted = normalise_rows(reference["rows"])

    print(f"REFERENCE {args.question_id}: {reference['row_count']} rows, columns {reference['columns']}")
    show(reference["rows"])

    lines = Path(args.file).read_text(encoding="utf-8").splitlines()
    runs = [r for r in map(json.loads, (line for line in lines if line)) if r["id"] == args.question_id]
    if not runs:
        raise SystemExit(f"No run of {args.question_id} in {args.file}")

    for r in runs:
        print(f"\n=== run {r['run']}: strict={r['strict']} status={r['status']} attempts={r['attempts']}")
        print("SQL:", r["sql"])
        got = normalise_rows(r["rows_preview"])
        only_agent = [row for row in got if row not in wanted]
        only_reference = [row for row in wanted if row not in got]
        print(f"rows only in the agent's result ({len(only_agent)}):")
        show(only_agent)
        print(f"rows only in the reference ({len(only_reference)}):")
        show(only_reference)


if __name__ == "__main__":
    main()