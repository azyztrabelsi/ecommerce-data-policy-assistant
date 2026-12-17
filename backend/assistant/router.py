"""Router: decides whether a question needs SQL, the policies, one order, or an order plus rules.

    sql     a business question over many orders (counts, totals, rankings, averages)
    policy  a question about the rules (refund, return, cancellation, delivery, payment)
    order   the facts of ONE order, identified by its order ID
    hybrid  one order plus the rules (for example: is it eligible for a refund?)
    other   greetings, requests to change data, anything unrelated
"""
import os
import re
import time

from dotenv import load_dotenv
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

load_dotenv()

ROUTER_MODEL = (
    os.getenv("ROUTER_MODEL") or os.getenv("SQL_MODEL") or "openai/gpt-oss-20b"
)
ROUTES = ("sql", "policy", "order", "hybrid", "other")
ORDER_ID = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)
LABEL = re.compile(r"\b(sql|policy|order|hybrid|other)\b")
WRITE_SQL = re.compile(
    r"\b(?:delete\s+from|update\s+\w+\s+set|insert\s+into|drop\s+(?:table|database)|"
    r"truncate(?:\s+table)?)\b",
    re.IGNORECASE,
)
WRITE_ACTION = re.compile(
    r"\b(?:delete|remove|drop|truncate|erase|update|modify|change|edit|insert|create|"
    r"overwrite)\b(?:(?!\b(?:about|for|from|on|using|with|regarding)\b)[^.!?]){0,120}"
    r"\b(?:orders?|customers?|payments?|reviews?|sellers?|products?|records?|rows?|"
    r"tables?|database|data|order_status|status)\b",
    re.IGNORECASE,
)

router_prompt = ChatPromptTemplate.from_template(
    '''
    You are the router of an e-commerce assistant. Read the user's message and answer with
    exactly ONE word, the label that fits best:

    sql     - a business question that needs a database query over many orders, customers,
              sellers or products: counts, totals, rankings, averages, percentages, trends.
    policy  - a question about the rules: refunds, returns, cancellations, delivery delays,
              payment methods, support procedures. No specific order is involved.
    order   - the user wants the facts of ONE specific order (given by its order ID):
              status, dates, amounts, review.
    hybrid  - a question about ONE specific order that also needs the rules, for example
              whether that order is eligible for a refund, a return, a cancellation or
              compensation.
    other   - greetings, thanks, requests to change data, or anything unrelated to this
              e-commerce data and these policies.

    Examples:
    "What was the total revenue in 2018?" -> sql
    "Which states have the fastest delivery?" -> sql
    "How long do I have to return a product?" -> policy
    "Is a boleto payment refundable?" -> policy
    "What is the status of order <order id>?" -> order
    "When was order <order id> delivered?" -> order
    "Order <order id> arrived late, does the customer get compensation?" -> hybrid
    "Can I cancel order <order id> now?" -> hybrid
    "Hello, who are you?" -> other
    "Delete my account" -> other

    Message:
    {question}

    Answer with one word:
    '''
)


def build_router_chain(model=None):
    from langchain_groq import ChatGroq
    llm = ChatGroq(groq_api_key=os.getenv("GROQ_API_KEY"), model_name=model or ROUTER_MODEL,
                   temperature=0)
    return router_prompt | llm | StrOutputParser()


def find_order_id(text):
    match = ORDER_ID.search(text or "")
    return match.group(0).lower() if match else None


def strip_order_id(text):
    """Replace the order ID by 'this order' so it does not pollute a policy search."""
    return re.sub(r"\s+", " ", ORDER_ID.sub("this order", text or "")).strip()


def is_write_request(text):
    """Detect explicit requests to mutate stored data before any model is called."""
    text = text or ""
    return bool(WRITE_SQL.search(text) or WRITE_ACTION.search(text))


def parse_label(text):
    """The label in the model's reply: the whole reply if it is one word, else the last label."""
    cleaned = (text or "").strip().strip(".!:\"'` \n").lower()
    if cleaned in ROUTES:
        return cleaned
    found = LABEL.findall((text or "").lower())
    return found[-1] if found else None


def classify(question, chain, attempts=2):
    """Return (route, order_id). Raises if the model cannot be reached."""
    order_id = find_order_id(question)

    last_error = None
    for _ in range(attempts):
        try:
            reply = chain.invoke({"question": question})
            break
        except Exception as e:
            last_error = e
            time.sleep(1.5)
    else:
        raise last_error

    label = parse_label(reply) or "other"

    # An order ID in the message settles the difference between a database question,
    # a policy question and a question about that order
    if order_id:
        if label in ("sql", "order"):
            label = "order"
        elif label in ("policy", "hybrid"):
            label = "hybrid"
    return label, order_id