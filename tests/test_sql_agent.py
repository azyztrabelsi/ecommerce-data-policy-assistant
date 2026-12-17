"""Tests of the Text-to-SQL agent with scripted stand-ins for the tools and the LLM.
They need no database, no Groq key and no MCP server.

Run from the project root:  python -m pytest tests/test_sql_agent.py -v
"""
from langchain_core.runnables import RunnableLambda

from backend.sql_agent.agent import SqlAgent, extract_sql, format_rows

OK_ROWS = {"ok": True, "error": None, "sql": "SELECT COUNT(*) AS n FROM orders LIMIT 1000",
           "columns": ["n"], "rows": [[99441]], "row_count": 1, "truncated": False}
NO_ROWS = {**OK_ROWS, "columns": ["n"], "rows": [], "row_count": 0}
BAD_TABLE = {"ok": False, "error": "Table 'sales' is not allowed. Allowed tables and views: orders, v_item_sales.",
             "sql": None, "columns": [], "rows": [], "row_count": 0, "truncated": False}


class FakeTools:
    """Stands in for the MCP client: returns the scripted run_sql results one by one."""
    def __init__(self, run_results, schema_error=False):
        self.run_results = list(run_results)
        self.calls = []
        self.schema_error = schema_error

    def call(self, name, arguments=None):
        self.calls.append((name, arguments))
        if name == "explain_schema":
            if self.schema_error:
                raise RuntimeError("server down")
            return "SCHEMA: orders(order_id, order_status), v_item_sales(price)"
        return self.run_results.pop(0)


class FakeLLM:
    """Returns the scripted replies one by one and records every prompt it receives."""
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def runnable(self):
        def respond(prompt_value):
            self.prompts.append(prompt_value.to_string())
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return RunnableLambda(respond)


def make_agent(run_results, replies, **kwargs):
    tools, llm = FakeTools(run_results, kwargs.pop("schema_error", False)), FakeLLM(replies)
    return SqlAgent(tools, llm=llm.runnable(), **kwargs), tools, llm


# extract_sql

def test_extract_plain_sql():
    assert extract_sql("SELECT 1") == ("sql", "SELECT 1")


def test_extract_sql_from_markdown_fence():
    assert extract_sql("```sql\nSELECT 1;\n```") == ("sql", "SELECT 1;")
    assert extract_sql("Here you go:\n```\nSELECT 2\n```") == ("sql", "SELECT 2")


def test_extract_unanswerable():
    kind, reason = extract_sql("UNANSWERABLE: the data has no salaries")
    assert kind == "unanswerable" and "salaries" in reason
    assert extract_sql("unanswerable")[0] == "unanswerable"


def test_format_rows_limits_the_preview():
    text = format_rows(["a", "b"], [[i, i * 2] for i in range(50)], limit=3)
    assert text.splitlines() == ["a | b", "0 | 0", "1 | 2", "2 | 4"]


# the graph

def test_success_on_the_first_attempt():
    agent, tools, llm = make_agent([OK_ROWS], ["SELECT COUNT(*) AS n FROM orders", "There are 99441 orders."])
    result = agent.ask("How many orders are recorded?")
    assert result["status"] == "ok" and result["attempts"] == 1
    assert result["answer"] == "There are 99441 orders."
    assert result["rows"] == [[99441]] and result["columns"] == ["n"]
    assert [name for name, _ in tools.calls] == ["explain_schema", "run_sql"]


def test_the_question_goes_to_explain_schema():
    agent, tools, _ = make_agent([OK_ROWS], ["SELECT 1", "ok"])
    agent.ask("How many orders are recorded?")
    assert tools.calls[0] == ("explain_schema", {"question": "How many orders are recorded?"})


def test_repair_feeds_the_error_back_to_the_model():
    agent, tools, llm = make_agent(
        [BAD_TABLE, OK_ROWS],
        ["SELECT * FROM sales", "SELECT COUNT(*) AS n FROM orders", "There are 99441 orders."],
    )
    result = agent.ask("How many orders?")
    assert result["status"] == "ok" and result["attempts"] == 2
    second_prompt = llm.prompts[1]
    assert "SELECT * FROM sales" in second_prompt          # the failed SQL
    assert "Table 'sales' is not allowed" in second_prompt  # the validator's message
    assert result["history"][0]["error"] and result["history"][1]["error"] is None


def test_gives_up_after_three_attempts():
    agent, tools, llm = make_agent([BAD_TABLE] * 3, ["SELECT * FROM sales"] * 3)
    result = agent.ask("How many orders?")
    assert result["status"] == "failed" and result["attempts"] == 3
    assert "3 attempts" in result["answer"] and "not allowed" in result["answer"]
    assert len(llm.prompts) == 3 and len(llm.replies) == 0   # no explanation call
    assert len([c for c in tools.calls if c[0] == "run_sql"]) == 3


def test_max_attempts_can_be_changed():
    agent, tools, _ = make_agent([BAD_TABLE] * 2, ["SELECT * FROM sales"] * 2, max_attempts=2)
    assert agent.ask("x")["attempts"] == 2


def test_unanswerable_request_is_refused_without_running_anything():
    agent, tools, llm = make_agent([], ["UNANSWERABLE: this would modify data"])
    result = agent.ask("Delete all canceled orders")
    assert result["status"] == "refused" and "modify data" in result["answer"]
    assert result["attempts"] == 0 and not [c for c in tools.calls if c[0] == "run_sql"]


def test_empty_result_is_retried_once_then_succeeds():
    agent, tools, llm = make_agent(
        [NO_ROWS, OK_ROWS],
        ["SELECT * FROM orders WHERE order_status = 'Delivered'", "SELECT COUNT(*) AS n FROM orders WHERE order_status = 'delivered'", "99441."],
    )
    result = agent.ask("How many delivered orders?")
    assert result["status"] == "ok" and result["attempts"] == 2
    assert "returned no rows" in llm.prompts[1]


def test_empty_result_twice_is_reported_honestly_without_calling_the_explainer():
    agent, tools, llm = make_agent([NO_ROWS, NO_ROWS], ["SELECT 1 WHERE false", "SELECT 2 WHERE false"])
    result = agent.ask("Orders from the year 1990?")
    assert result["status"] == "empty" and result["attempts"] == 2
    assert "no rows" in result["answer"] and len(llm.replies) == 0


def test_a_failing_explainer_falls_back_to_a_plain_message():
    agent, tools, llm = make_agent([OK_ROWS], ["SELECT COUNT(*) AS n FROM orders", RuntimeError("rate limit")])
    result = agent.ask("How many orders?")
    assert result["status"] == "ok" and "1 row" in result["answer"]


def test_markdown_fenced_sql_is_cleaned_before_running():
    agent, tools, _ = make_agent([OK_ROWS], ["```sql\nSELECT COUNT(*) AS n FROM orders;\n```", "ok"])
    agent.ask("How many orders?")
    assert tools.calls[1] == ("run_sql", {"sql": "SELECT COUNT(*) AS n FROM orders;"})


def test_tool_server_down_gives_a_clean_failure():
    agent, tools, _ = make_agent([], [], schema_error=True)
    result = agent.ask("How many orders?")
    assert result["status"] == "failed" and "server down" in result["answer"]


def test_llm_failure_gives_a_clean_failure(monkeypatch):
    monkeypatch.setattr("backend.sql_agent.agent.time.sleep", lambda s: None)
    agent, tools, _ = make_agent([], [RuntimeError("groq down"), RuntimeError("groq down")])
    result = agent.ask("How many orders?")
    assert result["status"] == "failed" and "groq down" in result["answer"]


def test_empty_question_is_rejected():
    agent, _, _ = make_agent([], [])
    assert agent.ask("   ")["status"] == "failed"


def test_explainer_is_told_how_many_rows_it_can_see_and_the_currency():
    big = {**OK_ROWS, "columns": ["n"], "rows": [[i] for i in range(74)], "row_count": 74}
    agent, _, llm = make_agent([big], ["SELECT n FROM orders", "summary"])
    agent.ask("list the numbers")
    explainer_prompt = llm.prompts[-1]
    assert "first 20 of 74 rows" in explainer_prompt
    assert "R$" in explainer_prompt


def test_sql_prompt_reminds_the_model_of_the_kpi_rules():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT 1", "ok"])
    agent.ask("How many orders?")
    assert "KPI rules" in llm.prompts[0] and "minimum group size" in llm.prompts[0]


def test_sql_prompt_prevents_item_rows_from_weighting_order_level_averages():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT 1", "ok"])
    agent.ask("What are the top product categories by average review score?")
    assert "deduplicate to one row per order" in llm.prompts[0]
    assert "COUNT(DISTINCT order_id) alone does not prevent" in llm.prompts[0]


def test_sql_prompt_ranks_top_n_by_unrounded_metric_with_a_tie_breaker():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT 1", "ok"])
    agent.ask("What are the top 10 categories by average review score?")
    prompt = " ".join(llm.prompts[0].split())
    assert "unrounded metric rather than its rounded display alias" in prompt
    assert "group key ascending as a deterministic tie-breaker" in prompt


def test_sql_prompt_distinguishes_delivery_duration_from_lateness():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT 1", "ok"])
    agent.ask("Which orders arrived more than 7 days late?")
    assert "days_after_estimate > 7" in llm.prompts[0]
    assert "never delivery_days" in llm.prompts[0]


def test_sql_prompt_asks_for_a_default_limit_on_ranking_questions():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT 1", "ok"])
    agent.ask("Which sellers have the highest order volume?")
    assert "or 10 if none is given" in llm.prompts[0]


def test_explainer_may_only_mention_filters_that_are_in_the_sql():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT COUNT(*) AS n FROM orders", "ok"])
    agent.ask("How many orders?")
    explainer_prompt = llm.prompts[-1]
    assert "WHERE or HAVING clause" in explainer_prompt
    assert "exactly as they appear" in explainer_prompt
    # the old examples made the model claim filters that were not there
    assert "valid orders only, a minimum" not in explainer_prompt


def test_the_explanation_can_be_switched_off():
    agent, _, llm = make_agent([OK_ROWS], ["SELECT COUNT(*) AS n FROM orders"], with_explanation=False)
    result = agent.ask("How many orders?")
    assert result["status"] == "ok" and result["rows"] == [[99441]]
    assert len(llm.prompts) == 1          # only the SQL was generated
    assert "row(s) returned" in result["answer"]