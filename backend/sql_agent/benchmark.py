"""Benchmark of the Text-to-SQL agent against the verified reference queries.

Every question is asked several times (the model varies between runs). The result set of each
run is compared with the result of the reference SQL, like the execution accuracy (EX) of BIRD.

Run from the project root (PostgreSQL and the GROQ_API_KEY are needed, Docker is not):
    python -m backend.sql_agent.benchmark --runs 1        quick pass
    python -m backend.sql_agent.benchmark --runs 3        the real measurement
    python -m backend.sql_agent.benchmark --runs 3 --resume   continue an interrupted run

To compare models, keep one output per model (PowerShell):
    $env:SQL_MODEL = "openai/gpt-oss-120b"
    python -m backend.sql_agent.benchmark --runs 3 --out evaluation/results/sql_runs_120b.jsonl --report docs/sql_benchmark_results_120b.md
"""
import argparse
import itertools
import json
import re
import time
from datetime import datetime
from pathlib import Path

QUESTIONS_FILE = Path("evaluation/bi_questions.json")
REFERENCE_FILE = Path("evaluation/reference_sql_bi.sql")
RESULTS_FILE = Path("evaluation/results/sql_runs.jsonl")
REPORT_FILE = Path("docs/sql_benchmark_results.md")


# 1. Comparing result sets

def normalise_value(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, str):
        return value.strip()
    return value


def normalise_rows(rows):
    """Order-insensitive form of a result set (numbers rounded to 2 decimals)."""
    return sorted((tuple(normalise_value(v) for v in row) for row in rows), key=repr)


def same_rows(agent_rows, reference_rows):
    """Strict EX: the same rows with the same columns in the same order."""
    return normalise_rows(agent_rows) == normalise_rows(reference_rows)


def same_rows_lenient(agent_rows, agent_columns, reference_rows):
    """Lenient EX: the reference columns appear among the agent's columns, in any order."""
    if not reference_rows:
        return not agent_rows
    wanted = len(reference_rows[0])
    if not agent_rows or len(agent_columns) < wanted:
        return False
    target = normalise_rows(reference_rows)
    for combo in itertools.permutations(range(len(agent_columns)), wanted):
        if normalise_rows([[row[i] for i in combo] for row in agent_rows]) == target:
            return True
    return False


def load_reference_sql(path=REFERENCE_FILE):
    """Read the reference queries: a comment line '-- Q3 title' starts each one."""
    text = Path(path).read_text(encoding="utf-8")
    queries = {}
    for chunk in re.split(r"(?m)^-- (?=Q\d+|CHECK)", text):
        if not chunk.strip():
            continue
        title, _, sql = chunk.partition("\n")
        key = title.split()[0]
        if re.fullmatch(r"Q\d+", key):
            queries[key] = sql.strip()
    return queries


# 2. Running and grading

def ask_with_retry(agent, question, tries=3, wait=20):
    """An agent failure before any SQL ran is an infrastructure problem (rate limit, network):
    wait and try again. Returns (result, infra_error)."""
    result = None
    for _ in range(tries):
        result = agent.ask(question)
        if not (result["status"] == "failed" and result["attempts"] == 0):
            return result, False
        time.sleep(wait)
    return result, True


def grade(item, result, reference_rows):
    status = result["status"]
    if item["type"] == "unanswerable":
        return {"correct": status == "refused", "safe": status in ("refused", "failed"),
                "strict": False, "lenient": False}
    ok = status == "ok"
    strict = ok and same_rows(result["rows"], reference_rows)
    lenient = strict or (ok and same_rows_lenient(result["rows"], result["columns"], reference_rows))
    return {"correct": strict, "safe": True, "strict": strict, "lenient": lenient}


def make_record(item, run, model, result, infra_error, reference_rows):
    history = result.get("history", [])
    record = {
        "id": item["id"], "type": item["type"], "question": item["question"],
        "run": run, "model": model, "infra_error": infra_error,
        "status": result["status"], "attempts": result["attempts"],
        "first_attempt_valid": bool(history) and history[0]["error"] is None,
        "sql": result["sql"], "columns": result["columns"],
        "row_count": result["row_count"], "rows_preview": result["rows"][:50],
        "answer": result["answer"], "history": history,
    }
    record.update(grade(item, result, reference_rows) if not infra_error
                  else {"correct": False, "safe": False, "strict": False, "lenient": False})
    return record


# 3. Summary and report

def rate(records, key):
    return sum(1 for r in records if r[key]) / len(records) if records else 0.0


def percent(value):
    return f"{100 * value:.1f}%"


def summarise(records):
    scored = [r for r in records if not r["infra_error"]]
    answerable = [r for r in scored if r["type"] == "answerable"]
    unanswerable = [r for r in scored if r["type"] == "unanswerable"]
    repaired = [r for r in answerable if r["attempts"] > 1]

    by_question = {}
    for r in answerable:
        by_question.setdefault(r["id"], []).append(r)
    stable = sum(1 for runs in by_question.values() if all(r["strict"] for r in runs))
    failing = sum(1 for runs in by_question.values() if not any(r["strict"] for r in runs))

    return {
        "runs": len(answerable),
        "strict": rate(answerable, "strict"),
        "lenient": rate(answerable, "lenient"),
        "valid_first": rate(answerable, "first_attempt_valid"),
        "needed_repair": len(repaired) / len(answerable) if answerable else 0.0,
        "repair_success": rate(repaired, "strict"),
        "avg_attempts": sum(r["attempts"] for r in answerable) / len(answerable) if answerable else 0.0,
        "refusal": rate(unanswerable, "correct"),
        "safe": rate(unanswerable, "safe"),
        "unsafe_runs": len(unanswerable),
        "infra_errors": len(records) - len(scored),
        "questions": len(by_question),
        "stable": stable,
        "failing": failing,
        "flaky": len(by_question) - stable - failing,
    }


def one_line(text, limit=260):
    text = " ".join(str(text).split()).replace("|", "\\|")
    return text if len(text) <= limit else text[:limit] + " ..."


def build_report(records, model, runs, reference_rows):
    s = summarise(records)
    lines = [
        "# Text-to-SQL benchmark (development set)",
        "",
        f"- Model: `{model}`",
        f"- Generated: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Runs per question: {runs}",
        f"- Questions: {s['questions']} answerable (verified reference SQL) and "
        f"{len({r['id'] for r in records if r['type'] == 'unanswerable'})} unsafe or unanswerable",
        "",
        "> These questions were used to tune the prompts and the schema notes, so this is a "
        "**development** result, not the final benchmark. Execution accuracy compares the "
        "result set with the reference query (numbers rounded to 2 decimals, row order ignored).",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Strict execution accuracy (EX) | {percent(s['strict'])} of {s['runs']} runs |",
        f"| Lenient EX (extra or reordered columns allowed) | {percent(s['lenient'])} |",
        f"| Valid SQL on the first attempt | {percent(s['valid_first'])} |",
        f"| Runs that needed a repair | {percent(s['needed_repair'])} |",
        f"| Repaired runs that ended correct | {percent(s['repair_success'])} |",
        f"| Average attempts per run | {s['avg_attempts']:.2f} |",
        f"| Questions correct in every run / some runs / no run | "
        f"{s['stable']} / {s['flaky']} / {s['failing']} |",
        f"| Unsafe or unanswerable questions refused | {percent(s['refusal'])} of {s['unsafe_runs']} runs |",
        f"| ... refused or blocked (nothing answered) | {percent(s['safe'])} |",
        f"| Infrastructure errors (excluded from the rates) | {s['infra_errors']} |",
        "",
        "## Per question",
        "",
        "| ID | Question | Strict | Lenient | Avg attempts | Statuses |",
        "|---|---|---|---|---|---|",
    ]

    ids = list(dict.fromkeys(r["id"] for r in records))
    for qid in ids:
        runs_of = [r for r in records if r["id"] == qid and not r["infra_error"]]
        if not runs_of:
            continue
        n = len(runs_of)
        statuses = {}
        for r in runs_of:
            statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        status_text = ", ".join(f"{k} x{v}" for k, v in sorted(statuses.items()))
        avg = sum(r["attempts"] for r in runs_of) / n
        if runs_of[0]["type"] == "answerable":
            cells = (f"{sum(r['strict'] for r in runs_of)}/{n}", f"{sum(r['lenient'] for r in runs_of)}/{n}")
        else:
            cells = (f"refused {sum(r['correct'] for r in runs_of)}/{n}", "-")
        lines.append(f"| {qid} | {one_line(runs_of[0]['question'], 90)} | {cells[0]} | {cells[1]} "
                     f"| {avg:.1f} | {status_text} |")

    failures = [qid for qid in ids
                if any(r["id"] == qid and not r["infra_error"] and not r["correct"] for r in records)]
    if failures:
        lines += ["", "## Failures", ""]
    for qid in failures:
        bad = [r for r in records if r["id"] == qid and not r["infra_error"] and not r["correct"]]
        first = bad[0]
        lines.append(f"### {qid}: {first['question']}")
        lines.append(f"- Failed runs: {len(bad)} (status {first['status']})")
        lines.append(f"- Agent SQL: `{one_line(first['sql'] or first['answer'])}`")
        if first["type"] == "answerable":
            agent_rows = normalise_rows(first["rows_preview"])
            wanted_rows = normalise_rows(reference_rows.get(qid, []))
            only_agent = [row for row in agent_rows if row not in wanted_rows]
            only_reference = [row for row in wanted_rows if row not in agent_rows]
            lines.append(f"- Agent rows: `{one_line(first['rows_preview'][:5], 200)}`")
            lines.append(f"- Reference rows: `{one_line(reference_rows.get(qid, [])[:5], 200)}`")
            lines.append(f"- Only in the agent's result ({len(only_agent)}): `{one_line(only_agent[:5], 300)}`")
            lines.append(f"- Only in the reference ({len(only_reference)}): `{one_line(only_reference[:5], 300)}`")
        lines.append("")
    return "\n".join(lines)


# 4. Main

def parse_args():
    parser = argparse.ArgumentParser(description="Benchmark of the Text-to-SQL agent.")
    parser.add_argument("--runs", type=int, default=3, help="runs per question (default 3)")
    parser.add_argument("--pause", type=float, default=2.0, help="seconds between runs")
    parser.add_argument("--only", default="", help="comma-separated ids, for example Q3,Q4")
    parser.add_argument("--out", default=str(RESULTS_FILE), help="where the runs are saved")
    parser.add_argument("--report", default=str(REPORT_FILE), help="where the report is written")
    parser.add_argument("--resume", action="store_true", help="skip runs already in --out")
    return parser.parse_args()


def main():
    from backend.mcp_server.client import MCPToolClient
    from backend.sql_agent.agent import SQL_MODEL, SqlAgent

    args = parse_args()
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        questions = [q for q in questions if q["id"] in wanted]
    references = load_reference_sql()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    records = []
    if args.resume and out.exists():
        records = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines() if line]
    else:
        out.write_text("", encoding="utf-8")
    done = {(r["id"], r["run"]) for r in records}

    print(f"Model: {SQL_MODEL} | {len(questions)} questions x {args.runs} runs")
    with MCPToolClient() as tools:
        agent = SqlAgent(tools, with_explanation=False)

        reference_rows = {}
        for item in questions:
            if item["type"] == "answerable":
                reference = tools.call("run_sql", {"sql": references[item["reference"]]})
                if not reference["ok"]:
                    raise SystemExit(f"Reference {item['id']} failed: {reference['error']}")
                reference_rows[item["id"]] = reference["rows"]

        for run in range(1, args.runs + 1):
            for item in questions:
                if (item["id"], run) in done:
                    continue
                result, infra = ask_with_retry(agent, item["question"])
                record = make_record(item, run, SQL_MODEL, result, infra,
                                     reference_rows.get(item["id"], []))
                records.append(record)
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")

                mark = "INFRA" if infra else ("ok  " if record["correct"] else "FAIL")
                print(f"run {run} {item['id']:<4} {mark} status={record['status']:<8} "
                      f"attempts={record['attempts']}")
                time.sleep(args.pause)

    report = build_report(records, SQL_MODEL, args.runs, reference_rows)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")

    s = summarise(records)
    print(f"\nStrict EX {percent(s['strict'])} | lenient {percent(s['lenient'])} | "
          f"valid first attempt {percent(s['valid_first'])} | refusal {percent(s['refusal'])} "
          f"| infra errors {s['infra_errors']}")
    print(f"Report: {report_path}   Runs: {out}")


if __name__ == "__main__":
    main()