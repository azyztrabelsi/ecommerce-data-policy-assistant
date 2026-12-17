# Assistant end-to-end benchmark

## Scope

The eight cases in `evaluation/rag_e2e_cases.json` exercise policy routing, retrieval and
generation, policy abstention, an unrelated question, order lookup, an order-plus-policy
hybrid answer, and read-only mutation refusal. The SQL business-query route is not covered.

The run used the live assistant, local MCP server, Qdrant policy search, configured router
and answer models, and the read-only database role. A late delivered order was selected by
a read-only query; its ID is redacted from the saved results. No database or Qdrant writes
were performed.

## Results

- Automated route checks: 8/8
- Automated status checks: 8/8
- Policy citation hit rate: 4/4 answerable policy/hybrid cases
- Answerability checks: 4/4
- Order fact checks: 2/2
- Write request: refused before tool calls

Manual review found the main policy conclusions and citations correct. In the initial
run, the damaged-perishable answer also added the general 14-/30-day return window. The
policy does not clearly state how that return window applies to this scenario, so this
was treated as an answer-scope issue rather than a policy change.

The hybrid case selected a delivered order eight days after its estimate. The assistant
combined its order facts with Delivery Policy section 4 and Refund Policy section 5 and
correctly said the freight was refundable.

## Prompt follow-up

The answer prompt was tightened to apply rules only within their stated policy scope and
to say when cross-policy interactions are unspecified. A targeted live rerun of case E02
then returned: "Yes, damaged perishable food can be refunded after delivery," citing
`POL-REFUND-001-CH-003` without adding a return-window deadline.

The original eight-case results file records dataset version 1, before this prompt change.
The cases are now version 2 with the new scope check. Only E02 was rerun after the prompt
change; the full eight-case benchmark was not repeated.

## Limitations

This is a small eight-case integration check, not a statistically representative final
benchmark. It reuses some retrieval-only holdout topics, so it is exploratory rather than
an independent final test. It also does not evaluate SQL accuracy or the UI. The policy
still does not define whether a separate return-window deadline applies to damaged
perishable refunds; the tightened prompt avoids inventing one. Prepare a fresh end-to-end
set before final grading.

The full machine-readable output is in `evaluation/rag_e2e_results.json`. Run the check
again with:

```powershell
.\.venv\Scripts\python.exe -m evaluation.run_rag_e2e_benchmark
```
