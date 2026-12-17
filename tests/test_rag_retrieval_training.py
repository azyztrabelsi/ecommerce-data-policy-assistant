from types import SimpleNamespace

import pytest

from training.train_policy_embeddings import validate_training_pairs


def _chunk(chunk_id):
    return SimpleNamespace(
        metadata={"chunk_id": chunk_id},
        page_content=f"Policy text for {chunk_id}",
    )


def test_validate_training_pairs_resolves_positive_text():
    pairs = [{"positive_chunk_id": "chunk-a"}]

    text_by_id = validate_training_pairs(pairs, [_chunk("chunk-a")], set())

    assert text_by_id == {"chunk-a": "Policy text for chunk-a"}


def test_validate_training_pairs_rejects_holdout_overlap():
    pairs = [{"positive_chunk_id": "chunk-a"}]

    with pytest.raises(ValueError, match="overlap held-out chunks"):
        validate_training_pairs(pairs, [_chunk("chunk-a")], {"chunk-a"})


def test_validate_training_pairs_rejects_repeated_targets():
    pairs = [
        {"positive_chunk_id": "chunk-a"},
        {"positive_chunk_id": "chunk-a"},
    ]

    with pytest.raises(ValueError, match="distinct chunk"):
        validate_training_pairs(pairs, [_chunk("chunk-a")], set())
