"""The assistant: one entry point that routes every question (LangGraph).

question -> router -> sql     the Text-to-SQL agent                         (business questions)
                   -> policy  policy search (MCP) + cited answer            (rules)
                   -> order   order facts (MCP)                             (one order)
                   -> hybrid  order facts + policy search + cited answer    (one order + rules)
                   -> other   a short help message

Every tool call goes through the MCP server:
    with MCPToolClient() as tools:
        assistant = Assistant(tools)
        result = assistant.ask("How many orders are recorded?")
"""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from backend.assistant.router import (
    build_router_chain, classify, is_write_request, strip_order_id,
)

HELP_TEXT = (
    "I can answer three kinds of questions: business questions about the historical Olist "
    "data (for example 'Which categories have the highest sales?'), questions about the "
    "support policies (refunds, returns, delivery, cancellation, payment), and questions "
    "about one order if you give me its 32-character order ID. I cannot change any data."
)

NEEDS_ORDER_ID = (
    "To answer this I need the order ID: 32 characters (digits 0-9 and letters a-f). "
    "Please include it in your question."
)
READ_ONLY_REFUSAL = (
    "I can't modify, create, or delete database records. This assistant is read-only."
)


class AssistantState(TypedDict, total=False):
    question: str
    route: str
    order_id: str
    result: dict


# 1. Helpers

def make_result(question, route, status, answer, **extra):
    result = {
        "question": question, "route": route, "status": status, "answer": answer,
        "citations": [], "order": None, "sql": "", "columns": [], "rows": [],
        "row_count": 0, "truncated": False, "attempts": 0, "rewritten_query": None,
        "reason": None,
    }
    result.update(extra)
    return result


def make_mcp_search(tools):
    """A search function for the policy answer chain that calls the MCP tool search_policies."""
    def search(query, k=5, category=None):
        found = tools.call("search_policies",
                           {"query": query, "k": k, "category": category or ""})
        if not found.get("ok"):
            raise RuntimeError(found.get("error", "policy search failed"))
        return found
    return search


def money(value):
    return "n/a" if value is None else f"R$ {value:,.2f}"


def day(value):
    return str(value)[:10] if value else "not yet"


def delay_text(order):
    if not order.get("order_delivered_customer_date"):
        return "not delivered"
    delta = order.get("days_after_estimate")
    if delta is None:
        return "delivered"
    if delta > 0:
        return f"delivered {delta} day(s) after the estimated date"
    if delta < 0:
        return f"delivered {-delta} day(s) before the estimated date"
    return "delivered on the estimated date"


def describe_order(order):
    """The facts of an order as short lines of text (shown to the user and given to the LLM)."""
    items = order.get("item_count")
    lines = [
        f"Order ID: {order['order_id']}",
        f"Status: {order['order_status']}",
        f"Purchased: {day(order.get('order_purchase_timestamp'))}",
        f"Estimated delivery: {day(order.get('order_estimated_delivery_date'))}",
        f"Delivered: {day(order.get('order_delivered_customer_date'))} ({delay_text(order)})",
        (f"Items: {items} (item total {money(order.get('items_total'))}, "
         f"freight {money(order.get('freight_total'))})") if items else "Items: none recorded",
        (f"Payment: {order['payment_types']}, total {money(order.get('payment_total'))}")
        if order.get("payment_types") else "Payment: none recorded",
        f"Review score: {order['review_score']}" if order.get("review_score") is not None
        else "Review score: no review",
        f"Customer state: {order.get('customer_state') or 'n/a'}",
    ]
    return "\n".join(lines)


def order_search_hint(order):
    """A short sentence in policy vocabulary that helps the policy search find the right rule."""
    parts = [f"order status {order['order_status']}", delay_text(order)]
    if order.get("payment_types"):
        parts.append(f"paid with {order['payment_types']}")
    return ", ".join(parts)


def policy_result(question, route, policy, order=None):
    return make_result(
        question, route, "ok" if policy["answerable"] else "abstained", policy["answer"],
        citations=policy["citations"], order=order,
        rewritten_query=policy.get("rewritten_query"), reason=policy.get("reason"),
    )


# 2. The assistant

class Assistant:
    def __init__(self, tools, router_chain=None, sql_agent=None, answer_fn=None):
        # The real components are created only when none is given (tests pass their own)
        if answer_fn is None:
            from backend.rag.answer import answer_policy_question
            answer_fn = answer_policy_question
        if sql_agent is None:
            from backend.sql_agent.agent import SqlAgent
            sql_agent = SqlAgent(tools)

        self.tools = tools
        self.search = make_mcp_search(tools)
        self.router_chain = router_chain or build_router_chain()
        self.sql_agent = sql_agent
        self.answer_fn = answer_fn
        self.graph = self._build_graph()

    # nodes

    def classify_node(self, state):
        try:
            route, order_id = classify(state["question"], self.router_chain)
        except Exception as e:
            return {"route": "error", "result": make_result(
                state["question"], "error", "failed",
                f"I could not understand the question (service error: {str(e)[:120]}).")}
        update = {"route": route}
        if order_id:
            update["order_id"] = order_id
        return update

    def sql_path(self, state):
        question = state["question"]
        r = self.sql_agent.ask(question)
        return {"result": make_result(
            question, "sql", r["status"], r["answer"], sql=r["sql"], columns=r["columns"],
            rows=r["rows"], row_count=r["row_count"], truncated=r["truncated"],
            attempts=r["attempts"])}

    def policy_path(self, state):
        question = state["question"]
        policy = self.answer_fn(question, search=self.search)
        return {"result": policy_result(question, "policy", policy)}

    def _fetch_order(self, state):
        """Return (order, early_result). One of them is None."""
        question = state["question"]
        if not state.get("order_id"):
            return None, make_result(question, state["route"], "clarify", NEEDS_ORDER_ID)
        lookup = self.tools.call("get_order_details", {"order_id": state["order_id"]})
        if not lookup.get("ok"):
            return None, make_result(question, state["route"], "not_found", lookup["error"])
        return lookup["order"], None

    def order_path(self, state):
        order, early = self._fetch_order(state)
        if early:
            return {"result": early}
        return {"result": make_result(
            state["question"], "order", "ok", describe_order(order), order=order)}

    def hybrid_path(self, state):
        question = state["question"]
        order, early = self._fetch_order(state)
        if early:
            return {"result": early}

        clean_question = strip_order_id(question)
        policy = self.answer_fn(
            question, search=self.search, facts=describe_order(order),
            search_text=f"{clean_question}. {order_search_hint(order)}",
        )
        return {"result": policy_result(question, "hybrid", policy, order=order)}

    def other_path(self, state):
        return {"result": make_result(state["question"], "other", "ok", HELP_TEXT)}

    def route_after_classify(self, state):
        return state["route"]

    def _build_graph(self):
        graph = StateGraph(AssistantState)
        graph.add_node("classify", self.classify_node)
        graph.add_node("sql_path", self.sql_path)
        graph.add_node("policy_path", self.policy_path)
        graph.add_node("order_path", self.order_path)
        graph.add_node("hybrid_path", self.hybrid_path)
        graph.add_node("other_path", self.other_path)

        graph.add_edge(START, "classify")
        graph.add_conditional_edges("classify", self.route_after_classify, {
            "sql": "sql_path", "policy": "policy_path", "order": "order_path",
            "hybrid": "hybrid_path", "other": "other_path", "error": END,
        })
        for name in ("sql_path", "policy_path", "order_path", "hybrid_path", "other_path"):
            graph.add_edge(name, END)
        return graph.compile()

    # public API

    def ask(self, question):
        question = (question or "").strip()
        if not question:
            return make_result("", "other", "failed", "Please type a question.")
        if is_write_request(question):
            return make_result(question, "other", "refused", READ_ONLY_REFUSAL)
        try:
            state = self.graph.invoke({"question": question})
        except Exception as e:
            return make_result(question, "other", "failed",
                               f"Something went wrong while answering: {str(e)[:200]}")
        return state["result"]