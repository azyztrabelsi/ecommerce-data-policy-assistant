from fastapi.testclient import TestClient

from backend.api import app as api_module


class FakeTools:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        sql = arguments["sql"]
        if "AS total_orders" in sql:
            return {"ok": True, "rows": [[100, 80, 2.5]]}
        if "AS item_sales" in sql and "GROUP BY" not in sql:
            return {"ok": True, "rows": [[1250.75]]}
        if "AS month" in sql:
            return {"ok": True, "rows": [["2018-01", 100.5]]}
        if "AS category" in sql:
            return {"ok": True, "rows": [["health_beauty", 500.0]]}
        return {"ok": True, "rows": [["delivered", 80]]}


class FakeSqlAgent:
    def ask(self, question):
        return {"status": "ok", "route": "sql", "answer": question}


class FakeAssistant:
    def ask(self, question):
        return {"status": "ok", "route": "support", "answer": question}


def client(monkeypatch):
    tools = FakeTools()
    monkeypatch.setattr(api_module, "MCPToolClient", lambda: tools)
    monkeypatch.setattr(api_module, "SqlAgent", lambda tools, with_explanation: FakeSqlAgent())
    monkeypatch.setattr(
        api_module,
        "Assistant",
        lambda tools, sql_agent: FakeAssistant(),
    )
    return TestClient(api_module.create_app()), tools


def test_health_endpoint_reports_service_ready(monkeypatch):
    test_client, _ = client(monkeypatch)
    with test_client:
        response = test_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_dashboard_returns_summary_and_chart_data(monkeypatch):
    test_client, tools = client(monkeypatch)
    with test_client:
        response = test_client.get("/api/dashboard?year=2018")
    assert response.status_code == 200
    assert response.json()["summary"] == {
        "total_orders": 100,
        "delivered_orders": 80,
        "item_sales": 1250.75,
        "cancellation_rate": 2.5,
    }
    assert response.json()["monthly_sales"] == [{"month": "2018-01", "item_sales": 100.5}]
    assert len(tools.calls) == 5
    assert all("2018" in call[1]["sql"] for call in tools.calls)


def test_dashboard_rejects_unsupported_year(monkeypatch):
    test_client, tools = client(monkeypatch)
    with test_client:
        response = test_client.get("/api/dashboard?year=2020")
    assert response.status_code == 422
    assert tools.calls == []


def test_bi_and_support_questions_reach_existing_assistants(monkeypatch):
    test_client, _ = client(monkeypatch)
    with test_client:
        bi = test_client.post("/api/bi/ask", json={"question": "How many orders?"})
        support = test_client.post(
            "/api/support/ask",
            json={
                "question": "Is it refundable?",
                "order_id": "1b3190b2dfa9d789e1f14c05b647a14a",
            },
        )
    assert bi.status_code == 200 and bi.json()["answer"] == "How many orders?"
    assert support.status_code == 200
    assert "Order ID: 1b3190b2dfa9d789e1f14c05b647a14a" in support.json()["answer"]


def test_support_endpoint_rejects_malformed_order_ids(monkeypatch):
    test_client, _ = client(monkeypatch)
    with test_client:
        response = test_client.post(
            "/api/support/ask",
            json={"question": "Check delivery", "order_id": "not-an-order"},
        )
    assert response.status_code == 422
