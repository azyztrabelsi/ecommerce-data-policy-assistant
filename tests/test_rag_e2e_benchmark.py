from evaluation.run_rag_e2e_benchmark import evaluate_case, redact_order_id, summarize


def test_evaluate_case_checks_route_status_citation_and_order_facts():
    case = {
        "expected_route": "hybrid",
        "expected_status": "ok",
        "expected_answerable": True,
        "expected_citation_ids": ["POL-DELIVERY-001-CH-004"],
        "expected_order": {
            "status": "delivered",
            "minimum_days_after_estimate": 8,
        },
    }
    result = {
        "route": "hybrid",
        "status": "ok",
        "citations": [{"chunk_id": "POL-DELIVERY-001-CH-004"}],
        "order": {"order_status": "delivered", "days_after_estimate": 188},
    }

    checks = evaluate_case(case, result)

    assert checks == {
        "route": True,
        "status": True,
        "answerability": True,
        "citation_hit": True,
        "order_status": True,
        "order_delay": True,
    }


def test_evaluate_case_fails_when_expected_citation_is_missing():
    case = {
        "expected_route": "policy",
        "expected_status": "ok",
        "expected_answerable": True,
        "expected_citation_ids": ["POL-RETURN-001-CH-003"],
    }
    result = {
        "route": "policy",
        "status": "ok",
        "citations": [{"chunk_id": "POL-RETURN-001-CH-002"}],
    }

    assert evaluate_case(case, result)["citation_hit"] is False


def test_summarize_averages_completed_checks():
    records = [
        {"passed": True, "checks": {"route": True, "status": True, "citation_hit": True}},
        {"passed": False, "checks": {"route": False, "status": True, "citation_hit": False}},
    ]

    assert summarize(records) == {
        "completed_cases": 2,
        "automated_passes": 1,
        "route_accuracy": 0.5,
        "status_accuracy": 1.0,
        "citation_hit_rate": 0.5,
    }


def test_redact_order_id_removes_it_from_nested_results():
    order_id = "1b3190b2dfa9d789e1f14c05b647a14a"
    result = {
        "question": f"Order {order_id} arrived late",
        "order": {"order_id": order_id},
        "answer": f"Order {order_id} was late",
    }

    redacted = redact_order_id(result, order_id)

    assert redacted == {
        "question": "Order <selected-order> arrived late",
        "order": {"order_id": "<selected-order>"},
        "answer": "Order <selected-order> was late",
    }
