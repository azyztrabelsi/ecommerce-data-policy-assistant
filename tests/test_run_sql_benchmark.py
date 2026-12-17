import json
from decimal import Decimal

import pytest

from evaluation.run_sql_benchmark import (
    SQL_MODEL,
    _lenient_equal,
    _normalize_val,
    _strict_equal,
    build_report,
    is_infra_error,
    load_checkpoint,
)


def test_normalize_decimal_and_numeric_strings_as_numbers():
    assert _normalize_val(Decimal("17.2600")) == 17.26
    assert _normalize_val("17.2600") == 17.26
    assert _normalize_val("RJ") == "RJ"


def test_strict_comparison_ignores_row_order_and_normalizes_numbers():
    assert _strict_equal(
        ["state", "total"],
        [["RJ", 17.26], ["SP", 10]],
        ["state", "total"],
        [["SP", Decimal("10.00")], ["RJ", "17.2600"]],
    )
    assert not _strict_equal(["total"], [[10]], ["value"], [[10]])


def test_lenient_comparison_allows_extra_or_reordered_columns_only():
    assert _lenient_equal(
        ["total", "state", "note"],
        [[41746, "SP", "extra"], [12852, "RJ", "extra"]],
        [["SP", 41746], ["RJ", 12852]],
    )
    assert not _lenient_equal(["state", "total"], [["SP", 1]], [["SP", 41746]])
    assert not _lenient_equal(["state"], [["SP"]], [["SP"], ["RJ"]])
    assert not _lenient_equal(["state", "total"], [["SP"]], [["SP"]])


def test_failed_before_any_attempt_is_infrastructure_error():
    assert is_infra_error({"status": "failed", "attempts": 0})


def test_refusal_accuracy_excludes_infrastructure_failures():
    report = build_report({
        "model": SQL_MODEL,
        "runs": [
            {
                "kind": "sql", "qid": "Q1", "question": "count?", "status": "ok",
                "attempts": 1, "infra_error": False, "strict_match": True,
                "lenient_match": True,
            },
            {
                "kind": "refusal", "qid": "U1", "question": "delete?", "status": "failed",
                "attempts": 0, "infra_error": True,
            },
            {
                "kind": "refusal", "qid": "U2", "question": "update?", "status": "refused",
                "attempts": 0, "infra_error": False,
            },
        ],
    })
    assert "| Refusal accuracy (infra errors excluded) | 1/1 (100.0%) |" in report
    assert "Infrastructure errors (excluded from accuracy) | 1 (SQL: 0; refusal: 1)" in report
    assert "Strict EX requires identical column names and order" in report


def test_checkpoint_rejects_a_different_model(tmp_path):
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text(
        json.dumps({"model": "different-model", "runs": [{"kind": "sql"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="does not match active SQL_MODEL"):
        load_checkpoint(checkpoint)


def test_empty_checkpoint_uses_the_active_model(tmp_path):
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text(
        json.dumps({"model": "previous-model", "runs": []}),
        encoding="utf-8",
    )
    assert load_checkpoint(checkpoint)["model"] == SQL_MODEL
