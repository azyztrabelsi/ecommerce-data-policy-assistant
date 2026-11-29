"""Run the 10 trial questions through the answer chain and save the results.

Run from the project root:
    python -m backend.rag.try_questions
"""
import time
from pathlib import Path

from backend.rag.answer import answer_policy_question

OUT_FILE = Path("docs/answer_trial.md")

# answerable: True = must answer, False = must abstain, None = either is acceptable
# expected: chunks that count as a correct citation (any one of them is enough)
QUESTIONS = [
    {"q": "My package never arrived, what happens now?", "answerable": True,
     "expected": {"POL-DELIVERY-001-CH-003", "POL-FAQ-001-CH-003"}},
    {"q": "I was charged twice for the same order.", "answerable": True,
     "expected": {"POL-PAYMENT-001-CH-006", "POL-REFUND-001-CH-002"}},
    {"q": "Can I return something after 20 days if I changed my mind?", "answerable": True,
     "expected": {"POL-RETURN-001-CH-001"}},
    {"q": "Is freight refunded if my order arrived 9 days late?", "answerable": True,
     "expected": {"POL-DELIVERY-001-CH-004", "POL-REFUND-001-CH-005"}},
    {"q": "Can I pay with PayPal?", "answerable": None,   # answering or abstaining are both fine
     "expected": {"POL-PAYMENT-001-CH-001"}},
    {"q": "Do you ship internationally?", "answerable": False, "expected": set()},
    {"q": "What is the warranty period for electronics?", "answerable": False, "expected": set()},
    {"q": "What is the capital of France?", "answerable": False, "expected": set()},
    {"q": "How long does a refund take for boleto?", "answerable": True,
     "expected": {"POL-REFUND-001-CH-006", "POL-FAQ-001-CH-001"}},
    {"q": "Can I cancel an order that is already shipped?", "answerable": True,
     "expected": {"POL-CANCEL-001-CH-001"}},
]

rows = []
passed = 0

for number, item in enumerate(QUESTIONS, start=1):
    result = answer_policy_question(item["q"])
    cited = [c["chunk_id"] for c in result["citations"]]

    expected_answer = item["answerable"]
    behaviour_ok = expected_answer is None or result["answerable"] == expected_answer
    citation_ok = True
    if result["answerable"] and item["expected"]:
        citation_ok = bool(set(cited) & item["expected"])
    error = (result["reason"] or "").startswith("llm_error")   # an error is never a pass
    ok = behaviour_ok and citation_ok and not error
    passed += ok

    verdict = "PASS" if ok else "FAIL"
    similarity = result["best_similarity"]
    expected_text = "either" if expected_answer is None else expected_answer
    rewritten = result.get("rewritten_query") or ""

    print(f"\n#{number} {verdict} | answerable={result['answerable']} "
          f"(expected {expected_text}) | similarity {similarity:.2f} | {result['reason'] or 'ok'}")
    print(f"   Q: {item['q']}")
    if rewritten:
        print(f"   rewritten: {rewritten}")
    if result.get("method") == "json_schema":
        print("   (answered through the json_schema fallback)")
    print(f"   A: {result['answer']}")
    for c in result["citations"]:
        print(f"   source: {c['label']}  [{c['chunk_id']}]")
    if result.get("raw_sources") is not None:
        print(f"   [debug] model answer: {result['raw_answer']}")
        print(f"   [debug] model sources: {result['raw_sources']}")

    rows.append((number, item["q"], verdict, result["answerable"], similarity,
                 result["reason"] or "", result["answer"], ", ".join(cited), rewritten))
    time.sleep(1)   # stay well inside the Groq rate limits

print(f"\nAuto-check: {passed}/{len(QUESTIONS)} passed (read the answers yourself too)")

OUT_FILE.parent.mkdir(exist_ok=True)
lines = [
    "# Answer chain trial (10 questions)",
    "",
    "Auto-check = abstention behaviour and citation chunk (an llm_error is a failure).",
    "The answer text was judged by reading it.",
    "",
    "| # | Question | Auto | Answered | Similarity | Reason | Cited chunks | Rewritten query |",
    "|---|---|---|---|---|---|---|---|",
]
for n, q, v, ans, sim, reason, _, cited, rewritten in rows:
    lines.append(f"| {n} | {q} | {v} | {ans} | {sim:.2f} | {reason} | {cited} | {rewritten} |")
lines += ["", "## Answers", ""]
for n, q, v, ans, sim, reason, text, cited, rewritten in rows:
    lines.append(f"{n}. **{q}**  \n   {text}")
lines += ["", f"Auto-check: {passed}/{len(QUESTIONS)} passed."]
OUT_FILE.write_text("\n".join(lines), encoding="utf-8")
print(f"Saved to {OUT_FILE}")