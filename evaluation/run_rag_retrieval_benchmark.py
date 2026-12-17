"""Evaluate dense policy retrieval on the locked holdout set.

Run from the project root:
    python -m evaluation.run_rag_retrieval_benchmark
    python -m evaluation.run_rag_retrieval_benchmark --model training/policy-embedding

This evaluates dense cosine ranking over the repository's policy PDF chunks. It does
not query or modify Qdrant, and the holdout must not be used to train or tune a model.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sentence_transformers import SentenceTransformer

from backend.rag.ingest import PDF_DIR, calculate_file_hash, load_policy

load_dotenv()

HOLDOUT_FILE = Path("evaluation/rag_retrieval_holdout.json")
BASELINE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
TOP_KS = (1, 3, 5)


def score_ranking(ranked_chunk_ids, relevant_chunk_ids):
    """Return per-query recall and reciprocal-rank metrics."""
    relevant = set(relevant_chunk_ids)
    if not relevant:
        raise ValueError("Each benchmark question must have a relevant chunk label.")

    first_rank = next(
        (rank for rank, chunk_id in enumerate(ranked_chunk_ids, start=1)
         if chunk_id in relevant),
        None,
    )
    result = {"first_relevant_rank": first_rank}
    for k in TOP_KS:
        retrieved = set(ranked_chunk_ids[:k])
        result[f"recall@{k}"] = len(retrieved & relevant) / len(relevant)
        result[f"mrr@{k}"] = (
            1 / first_rank if first_rank is not None and first_rank <= k else 0.0
        )
    return result


def load_policy_chunks():
    splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=80)
    chunks = []
    for pdf_path in sorted(PDF_DIR.glob("*.pdf"), key=lambda path: path.name.lower()):
        file_hash = calculate_file_hash(pdf_path)
        policy_chunks, _ = load_policy(pdf_path, file_hash, splitter)
        chunks.extend(policy_chunks)
    if not chunks:
        raise ValueError(f"No policy PDF chunks found in {PDF_DIR}.")
    return chunks


def load_holdout():
    dataset = json.loads(HOLDOUT_FILE.read_text(encoding="utf-8"))
    questions = dataset["questions"]
    if not questions:
        raise ValueError(f"No questions found in {HOLDOUT_FILE}.")
    return dataset, questions


def evaluate(model_name):
    dataset, questions = load_holdout()
    chunks = load_policy_chunks()
    chunk_ids = [chunk.metadata["chunk_id"] for chunk in chunks]
    available_chunk_ids = set(chunk_ids)
    missing = {
        chunk_id
        for question in questions
        for chunk_id in question["relevant_chunk_ids"]
        if chunk_id not in available_chunk_ids
    }
    if missing:
        raise ValueError(f"Holdout labels do not exist in policy PDFs: {sorted(missing)}")

    model = SentenceTransformer(model_name)
    chunk_embeddings = model.encode(
        [chunk.page_content for chunk in chunks],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    query_embeddings = model.encode(
        [question["question"] for question in questions],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    similarities = np.matmul(query_embeddings, chunk_embeddings.T)

    per_question = []
    for question, scores in zip(questions, similarities):
        order = np.argsort(-scores, kind="stable")
        ranked_ids = [chunk_ids[index] for index in order[:max(TOP_KS)]]
        result = score_ranking(ranked_ids, question["relevant_chunk_ids"])
        per_question.append({
            "id": question["id"],
            "question": question["question"],
            "relevant_chunk_ids": question["relevant_chunk_ids"],
            "top_5_chunk_ids": ranked_ids,
            **result,
        })

    metrics = {
        f"{metric}@{k}": sum(row[f"{metric}@{k}"] for row in per_question)
        / len(per_question)
        for k in TOP_KS
        for metric in ("recall", "mrr")
    }
    return {
        "dataset": dataset["dataset_version"],
        "split": dataset["split"],
        "model": model_name,
        "retrieval": "dense cosine similarity over repository policy PDF chunks",
        "query_count": len(per_question),
        "chunk_count": len(chunks),
        "metrics": metrics,
        "per_question": per_question,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=BASELINE_MODEL, help="SentenceTransformer model name or path")
    parser.add_argument("--output", type=Path, help="Optional JSON file for the measured results")
    args = parser.parse_args()

    results = evaluate(args.model)
    print(f"Model: {results['model']}")
    print(f"Queries: {results['query_count']} | policy chunks: {results['chunk_count']}")
    for name, value in results["metrics"].items():
        print(f"{name}: {value:.3f}")

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"Saved results to {args.output}")


if __name__ == "__main__":
    main()
