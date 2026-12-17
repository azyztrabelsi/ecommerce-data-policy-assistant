import pytest

from evaluation.run_rag_retrieval_benchmark import score_ranking


def test_score_ranking_calculates_recall_and_reciprocal_rank():
    result = score_ranking(
        ["unrelated", "relevant-a", "other", "relevant-b", "last"],
        {"relevant-a", "relevant-b"},
    )

    assert result == {
        "first_relevant_rank": 2,
        "recall@1": 0.0,
        "mrr@1": 0.0,
        "recall@3": 0.5,
        "mrr@3": 0.5,
        "recall@5": 1.0,
        "mrr@5": 0.5,
    }


def test_score_ranking_returns_zero_when_no_relevant_chunk_is_retrieved():
    result = score_ranking(["a", "b", "c", "d", "e"], {"missing"})

    assert result["first_relevant_rank"] is None
    assert result["recall@5"] == 0.0
    assert result["mrr@5"] == 0.0


def test_score_ranking_requires_relevant_chunk_labels():
    with pytest.raises(ValueError, match="relevant chunk label"):
        score_ranking(["a", "b"], set())
