"""Tests of the router with a scripted stand-in for the LLM (no Groq key needed).

Run from the project root:  python -m pytest tests/test_router.py -v
"""
import pytest
from langchain_core.runnables import RunnableLambda

from backend.assistant.router import (
    ROUTES, classify, find_order_id, is_write_request, parse_label, router_prompt,
    strip_order_id,
)

ORDER_ID = "e481f51cbdc54678b7cc49136f2d6af7"


def fake_chain(*replies):
    queue = list(replies)

    def respond(inputs):
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    return RunnableLambda(respond)


# order IDs

def test_find_order_id_extracts_a_32_character_id_in_lowercase():
    assert find_order_id(f"Status of order {ORDER_ID.upper()} please") == ORDER_ID
    assert find_order_id("no id here") is None
    assert find_order_id("e481f51cbdc54678b7cc49136f2d6af") is None   # 31 characters


def test_strip_order_id_replaces_the_id():
    assert strip_order_id(f"Can order {ORDER_ID} be refunded?") == "Can order this order be refunded?"


@pytest.mark.parametrize("text", [
    "Delete all canceled orders",
    "Update order_status to delivered for all orders",
    "DROP TABLE orders",
    "Can you remove all customer records?",
])
def test_write_requests_are_detected(text):
    assert is_write_request(text)


@pytest.mark.parametrize("text", [
    "How many canceled orders are there?",
    "What is the cancellation policy?",
    "Can I cancel an order?",
    "Create a report about customer order trends",
])
def test_questions_about_cancellation_are_not_write_requests(text):
    assert not is_write_request(text)


# parsing the model's reply

@pytest.mark.parametrize("reply, expected", [
    ("sql", "sql"), ("Policy.", "policy"), ("  HYBRID\n", "hybrid"), ('"order"', "order"),
    ("The label is: other", "other"),
    ("This concerns an order, but it also needs the rules.\nhybrid", "hybrid"),
    ("I am not sure", None), ("", None),
])
def test_parse_label(reply, expected):
    assert parse_label(reply) == expected


# classify

@pytest.mark.parametrize("label", ROUTES)
def test_every_label_without_an_order_id_is_kept(label):
    assert classify("some question", fake_chain(label)) == (label, None)


def test_an_order_id_turns_a_database_question_into_an_order_lookup():
    assert classify(f"What is the total of order {ORDER_ID}?", fake_chain("sql")) == ("order", ORDER_ID)


def test_an_order_id_turns_a_policy_question_into_a_hybrid_question():
    assert classify(f"Can order {ORDER_ID} be refunded?", fake_chain("policy")) == ("hybrid", ORDER_ID)


def test_other_stays_other_even_with_an_order_id():
    assert classify(f"thanks for order {ORDER_ID}", fake_chain("other")) == ("other", ORDER_ID)


def test_an_unreadable_reply_becomes_other():
    assert classify("???", fake_chain("I cannot say"))[0] == "other"


def test_a_failing_model_is_retried(monkeypatch):
    monkeypatch.setattr("backend.assistant.router.time.sleep", lambda s: None)
    assert classify("q", fake_chain(RuntimeError("rate limit"), "sql"))[0] == "sql"


def test_a_model_that_keeps_failing_raises(monkeypatch):
    monkeypatch.setattr("backend.assistant.router.time.sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        classify("q", fake_chain(RuntimeError("down"), RuntimeError("down")))


def test_the_prompt_defines_every_label():
    text = router_prompt.format(question="hello")
    assert all(label in text for label in ROUTES)