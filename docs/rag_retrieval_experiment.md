# Policy retrieval embedding experiment

## Purpose and data split

This experiment fine-tunes the current `sentence-transformers/all-MiniLM-L6-v2`
embedding model on policy query/chunk pairs. The 20-question holdout was created and
measured with the baseline before training. Its queries and labels are not included in
the training pairs and must not be used for training or tuning.

The training set has 21 manually written query/chunk pairs. Its 21 target chunk IDs are
distinct and disjoint from the holdout's labeled chunk IDs. Both sets use chunks parsed
from the six repository policy PDFs; the benchmark corpus contains 34 chunks.

## Method

- Objective: `MultipleNegativesRankingLoss`
- Training: 5 epochs, batch size 3, learning rate `2e-5`, seed 17
- Runtime: CPU
- Evaluation: dense cosine similarity over the same 34 policy chunks for both models
- Metrics: macro Recall@k and MRR@k for k = 1, 3, and 5
- Qdrant and the running assistant index were not changed

This isolates the dense embedding model. It is not an end-to-end evaluation of the
production hybrid dense + BM25 retriever.

## Results

| Metric | Baseline | Fine-tuned |
|---|---:|---:|
| Recall@1 | 0.900 | 0.800 |
| Recall@3 | 0.900 | 0.900 |
| Recall@5 | 0.950 | 1.000 |
| MRR@5 | 0.910 | 0.856 |

The trained model retrieves every labeled chunk within the top five, including the
previously missed undelivered-return query (rank 4). However, two queries that ranked
their relevant chunk first with the baseline moved to rank 3. Top-1 recall and MRR@5
both decreased.

## Decision and limitations

Keep `all-MiniLM-L6-v2` as the assistant's current embedding model. The fine-tuned model
is a completed training experiment, not a production replacement. The data is small and
synthetic, and this is one training run and one dense-only benchmark; the result does not
establish that fine-tuning improves the deployed hybrid retriever.

The local model artifact is written to the ignored `training/output/` directory. The
training data, scripts, holdout, and measured JSON results are retained in the repository
so the experiment can be reproduced without adding model weights to Git.

## Reproduction

Run these commands from the repository root with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m training.train_policy_embeddings --validate-only
.\.venv\Scripts\python.exe -m training.train_policy_embeddings
.\.venv\Scripts\python.exe -m evaluation.run_rag_retrieval_benchmark --output evaluation/rag_retrieval_baseline.json
.\.venv\Scripts\python.exe -m evaluation.run_rag_retrieval_benchmark --model training/output/policy-embedding-v1 --output evaluation/rag_retrieval_trained.json
```
