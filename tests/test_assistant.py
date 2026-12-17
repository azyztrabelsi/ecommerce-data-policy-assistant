"""Tests of the assistant graph with scripted stand-ins for the tools, the SQL agent,
the policy answer and the router. No database, no Groq key, no MCP server needed.

Run from the project root:  python -m pytest tests/test_assistant.py -v
"""
import pytest
from langchain_core.runnables import RunnableLambda

from backend.assistant.assistant import (
    HELP_TEXT, NEEDS_ORDER_ID, READ_ONLY_REFUSAL, Assistant, describe_order,
    make_mcp_search, order_search_hint,
)

ORDER_ID = "e481f51cbdc54678b7cc49136f2d6af7"

LATE_ORDER = {
    "order_id": ORDER_ID, "order_status": "delivered",
    "order_purchase_timestamp": "2017-10-02T10:56:33",
    "order_estimated_delivery_date": "2017-10-18T00:00:00",
    "order_delivered_customer_date": "2017-10-27T13:11:00", "days_after_estimate": 9,
    "item_count": 1, "items_total": 29.99, "freight_total": 8.72, "payment_total": 38.71,
    "payment_types": "boleto", "review_score": 2, "customer_state": "SP",
}

POLICY_OK = {"answerable": True, "answer": "Freight is refunded when more than 7 days late.",
             "citations": [{"chunk_id": "POL-DELIVERY-001-CH-004", "label": "Delivery Policy v1.0, section 4",
                            "document_id": "POL-DELIVERY-001", "section": "4", "page_number": 1}],
             "reason": None, "rewritten_query": "freight refund late delivery"}
POLICY_NO = {"answerable": False, "answer": "I could not find this in the policy documents.",
             "citations": [], "reason": "low_similarity", "rewritten_query": None}
SQL_OK = {"status": "ok", "answer": "There are 99,441 orders.", "sql": "SELECT COUNT(*) FROM orders LIMIT 1000",
          "columns": ["n"], "rows": [[99441]], "row_count": 1, "truncated": False, "attempts": 1, "history": []}


class FakeTools:
    def __init__(self, orders=None, search=None):
        self.orders = orders or {}
        self.search_result = search or {"ok": True, "best_similarity": 0.6, "passages": []}
        self.calls = []

    def call(self, name, arguments=None):
        self.calls.append((name, arguments))
        if name == "get_order_details":
            return self.orders.get(arguments["order_id"], {
                "ok": False, "error": "No order with this ID in the historical Olist data.", "order": None})
        return self.search_result


class FakeSqlAgent:
    def __init__(self, result=SQL_OK):
        self.result, self.questions = result, []

    def ask(self, question):
        self.questions.append(question)
        return self.result


class FakeAnswer:
    def __init__(self, result=POLICY_OK):
        self.result, self.calls = result, []

    def __call__(self, question, **kwargs):
        self.calls.append((question, kwargs))
        return self.result


def make_assistant(route, tools=None, sql=None, answer=None):
    tools = tools or FakeTools(orders={ORDER_ID: {"ok": True, "error": None, "order": LATE_ORDER}})
    sql, answer = sql or FakeSqlAgent(), answer or FakeAnswer()
    router = RunnableLambda(lambda inputs: route(inputs) if callable(route) else route)
    return Assistant(tools, router_chain=router, sql_agent=sql, answer_fn=answer), tools, sql, answer


# routing

def test_sql_questions_go_to_the_sql_agent():
    assistant, tools, sql, answer = make_assistant("sql")
    result = assistant.ask("How many orders are recorded?")
    assert result["route"] == "sql" and result["status"] == "ok"
    assert sql.questions == ["How many orders are recorded?"] and not answer.calls
    assert result["rows"] == [[99441]] and result["sql"].startswith("SELECT COUNT")
    assert result["attempts"] == 1


def test_policy_questions_go_to_the_policy_answer_through_the_mcp_search():
    assistant, tools, sql, answer = make_assistant("policy")
    result = assistant.ask("How long do I have to return a product?")
    assert result["route"] == "policy" and result["status"] == "ok"
    question, kwargs = answer.calls[0]
    assert kwargs.get("facts") is None and callable(kwargs["search"]) and not sql.questions
    assert result["citations"][0]["chunk_id"] == "POL-DELIVERY-001-CH-004"
    assert result["rewritten_query"] == "freight refund late delivery"


def test_the_policy_search_calls_the_mcp_tool():
    tools = FakeTools(search={"ok": True, "best_similarity": 0.7, "passages": [{"chunk_id": "x"}]})
    search = make_mcp_search(tools)
    assert search("refund", 5, None)["best_similarity"] == 0.7
    assert tools.calls == [("search_policies", {"query": "refund", "k": 5, "category": ""})]


def test_a_failing_policy_search_raises_so_the_answer_chain_can_abstain():
    search = make_mcp_search(FakeTools(search={"ok": False, "error": "Policy search is unavailable"}))
    with pytest.raises(RuntimeError, match="unavailable"):
        search("refund", 5, None)


def test_an_abstaining_policy_answer_has_status_abstained():
    assistant, *_ = make_assistant("policy", answer=FakeAnswer(POLICY_NO))
    result = assistant.ask("Do you ship internationally?")
    assert result["status"] == "abstained" and result["reason"] == "low_similarity"
    assert result["citations"] == []


# order facts

def test_order_questions_return_the_facts_without_calling_an_llm():
    assistant, tools, sql, answer = make_assistant("order")
    result = assistant.ask(f"What is the status of order {ORDER_ID}?")
    assert result["route"] == "order" and result["status"] == "ok"
    assert tools.calls == [("get_order_details", {"order_id": ORDER_ID})]
    assert "Status: delivered" in result["answer"] and "R$ 29.99" in result["answer"]
    assert "9 day(s) after the estimated date" in result["answer"]
    assert result["order"]["order_id"] == ORDER_ID and not answer.calls


def test_an_order_id_in_the_question_turns_a_sql_label_into_an_order_lookup():
    assistant, tools, sql, _ = make_assistant("sql")
    result = assistant.ask(f"What is the total of order {ORDER_ID}?")
    assert result["route"] == "order" and not sql.questions


def test_an_order_question_without_an_id_asks_for_it():
    assistant, tools, *_ = make_assistant("order")
    result = assistant.ask("What is the status of my order?")
    assert result["status"] == "clarify" and result["answer"] == NEEDS_ORDER_ID
    assert tools.calls == []


def test_an_unknown_order_is_reported():
    assistant, *_ = make_assistant("order", tools=FakeTools())
    result = assistant.ask(f"Status of order {'0' * 32}?")
    assert result["status"] == "not_found" and "No order" in result["answer"]


# hybrid

def test_hybrid_questions_combine_the_order_facts_and_the_policies():
    assistant, tools, sql, answer = make_assistant("policy")      # the ID turns it into hybrid
    result = assistant.ask(f"Order {ORDER_ID} arrived late, is the freight refundable?")
    assert result["route"] == "hybrid" and result["status"] == "ok"
    question, kwargs = answer.calls[0]
    assert "Status: delivered" in kwargs["facts"] and "R$ 8.72" in kwargs["facts"]
    assert "9 day(s) after the estimated date" in kwargs["search_text"]
    assert ORDER_ID not in kwargs["search_text"]                  # the ID would pollute the search
    assert result["order"]["days_after_estimate"] == 9            # facts and
    assert result["citations"][0]["section"] == "4"               # policy evidence stay separate
    assert ("get_order_details", {"order_id": ORDER_ID}) in tools.calls


def test_hybrid_without_an_id_asks_for_it_and_calls_nothing():
    assistant, tools, _, answer = make_assistant("hybrid")
    result = assistant.ask("My package was late, can I get a refund?")
    assert result["status"] == "clarify" and not answer.calls and tools.calls == []


def test_hybrid_with_an_unknown_order_stops_before_the_policies():
    assistant, _, _, answer = make_assistant("hybrid", tools=FakeTools())
    result = assistant.ask(f"Can order {'0' * 32} be canceled?")
    assert result["status"] == "not_found" and not answer.calls


def test_hybrid_keeps_the_order_facts_when_the_policies_do_not_cover_the_question():
    assistant, *_ = make_assistant("hybrid", answer=FakeAnswer(POLICY_NO))
    result = assistant.ask(f"Can order {ORDER_ID} be exchanged for another colour?")
    assert result["status"] == "abstained" and result["order"]["order_id"] == ORDER_ID


# other, failures, formatting

def test_other_messages_get_the_help_text_and_nothing_is_called():
    assistant, tools, sql, answer = make_assistant("other")
    result = assistant.ask("Hello, who are you?")
    assert result["route"] == "other" and result["answer"] == HELP_TEXT
    assert tools.calls == [] and not sql.questions and not answer.calls


def test_write_requests_are_refused_before_calling_the_router_or_tools():
    calls = []
    router = RunnableLambda(lambda inputs: calls.append(inputs) or "other")
    tools, sql, answer = FakeTools(), FakeSqlAgent(), FakeAnswer()
    assistant = Assistant(tools, router_chain=router, sql_agent=sql, answer_fn=answer)

    result = assistant.ask("Delete all canceled orders")

    assert result["status"] == "refused" and result["answer"] == READ_ONLY_REFUSAL
    assert result["route"] == "other"
    assert calls == [] and tools.calls == [] and sql.questions == [] and answer.calls == []


def test_a_router_failure_gives_a_clean_message(monkeypatch):
    monkeypatch.setattr("backend.assistant.router.time.sleep", lambda s: None)

    def broken(inputs):
        raise RuntimeError("groq down")
    assistant, *_ = make_assistant(broken)
    result = assistant.ask("How many orders?")
    assert result["route"] == "error"
    assert result["status"] == "failed" and "groq down" in result["answer"]


def test_an_empty_question_is_rejected():
    assistant, *_ = make_assistant("sql")
    assert assistant.ask("   ")["status"] == "failed"


def test_every_result_has_the_same_keys():
    keys = None
    for route in ("sql", "policy", "order", "hybrid", "other"):
        assistant, *_ = make_assistant(route)
        result = assistant.ask(f"question about {ORDER_ID}" if route in ("order", "hybrid") else "question")
        keys = keys or set(result)
        assert set(result) == keys, route


def test_describe_order_handles_missing_values():
    text = describe_order({"order_id": "x" * 32, "order_status": "canceled", "item_count": None,
                           "payment_types": None, "review_score": None, "customer_state": "RJ"})
    assert "Items: none recorded" in text and "Payment: none recorded" in text
    assert "no review" in text and "Delivered: not yet (not delivered)" in text


def test_the_search_hint_uses_policy_vocabulary():
    assert order_search_hint(LATE_ORDER) == (
        "order status delivered, delivered 9 day(s) after the estimated date, paid with boleto")