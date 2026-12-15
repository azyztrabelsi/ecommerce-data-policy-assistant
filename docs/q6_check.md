# Text-to-SQL benchmark (development set)

- Model: `openai/gpt-oss-20b`
- Generated: 2026-12-16 00:26
- Runs per question: 3
- Questions: 1 answerable (verified reference SQL) and 0 unsafe or unanswerable

> These questions were used to tune the prompts and the schema notes, so this is a **development** result, not the final benchmark. Execution accuracy compares the result set with the reference query (numbers rounded to 2 decimals, row order ignored).

## Summary

| Metric | Value |
|---|---|
| Strict execution accuracy (EX) | 0.0% of 3 runs |
| Lenient EX (extra or reordered columns allowed) | 0.0% |
| Valid SQL on the first attempt | 100.0% |
| Runs that needed a repair | 0.0% |
| Repaired runs that ended correct | 0.0% |
| Average attempts per run | 1.00 |
| Questions correct in every run / some runs / no run | 0 / 0 / 1 |
| Unsafe or unanswerable questions refused | 0.0% of 0 runs |
| ... refused or blocked (nothing answered) | 0.0% |
| Infrastructure errors (excluded from the rates) | 0 |

## Per question

| ID | Question | Strict | Lenient | Avg attempts | Statuses |
|---|---|---|---|---|---|
| Q6 | Which 10 product categories have the highest average review score? | 0/3 | 0/3 | 1.0 | ok x3 |

## Failures

### Q6: Which 10 product categories have the highest average review score?
- Failed runs: 3 (status ok)
- Agent SQL: `SELECT category, AVG(review_score) AS avg_review_score, COUNT(*) AS order_count FROM (SELECT DISTINCT vs.order_id, vs.category, vo.review_score FROM v_item_sales AS vs JOIN v_order_summary AS vo ON vs.order_id = vo.order_id) AS sub GROUP BY category HAVING COU ...`
- Agent rows: `[['books_general_interest', 4.502994011976048, 505], ['costruction_tools_tools', 4.425531914893617, 97], ['books_technical', 4.400778210116732, 260], ['food_drink', 4.397777777777778, 225], ['luggage_ ...`
- Reference rows: `[['books_general_interest', 4.5, 501], ['costruction_tools_tools', 4.43, 94], ['books_technical', 4.4, 257], ['food_drink', 4.4, 225], ['luggage_accessories', 4.34, 1026]]`
- Only in the agent's result (7): `[('books_general_interest', 4.5, 505.0), ('books_technical', 4.4, 260.0), ('costruction_tools_tools', 4.43, 97.0), ('food', 4.28, 449.0), ('luggage_accessories', 4.34, 1030.0)]`
- Only in the reference (7): `[('books_general_interest', 4.5, 501.0), ('books_technical', 4.4, 257.0), ('costruction_tools_tools', 4.43, 94.0), ('fashion_shoes', 4.25, 234.0), ('food', 4.28, 444.0)]`
