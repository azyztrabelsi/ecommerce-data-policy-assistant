"""Tests of get_order_details. The database is replaced by a stand-in, except for the last test,
which runs on the real database when it is reachable.

Run from the project root:  python -m pytest tests/test_order_lookup.py -v
"""
import datetime
import decimal
import os
import types

import psycopg
import pytest
from dotenv import load_dotenv

from backend.sql_agent.order_lookup import QUERY, lookup_order

load_dotenv()

ORDER_ID = "e481f51cbdc54678b7cc49136f2d6af7"
COLUMNS = ["order_id", "order_status", "order_purchase_timestamp", "order_estimated_delivery_date",
           "order_delivered_customer_date", "days_after_estimate", "item_count", "items_total",
           "freight_total", "payment_total", "review_score", "customer_state", "payment_types"]
ROW = (ORDER_ID, "delivered", datetime.datetime(2017, 10, 2, 10, 56), datetime.datetime(2017, 10, 18),
       datetime.datetime(2017, 10, 10, 10, 0), -8, 1, decimal.Decimal("29.99"),
       decimal.Decimal("8.72"), decimal.Decimal("38.71"), 4, "SP", "credit_card")


class FakeCursor:
    description = [types.SimpleNamespace(name=n) for n in COLUMNS]

    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row, error=None):
        self.row, self.error, self.executed = row, error, None

    def __enter__(self):
        if self.error:
            raise self.error
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params):
        self.executed = (query, params)
        return FakeCursor(self.row)


def use_fake_database(monkeypatch, row=ROW, error=None):
    connection = FakeConnection(row, error)
    monkeypatch.setenv("READONLY_DATABASE_URL", "postgresql://fake")
    monkeypatch.setattr("backend.sql_agent.order_lookup.psycopg.connect", lambda url, **kw: connection)
    return connection


@pytest.mark.parametrize("bad", ["", None, "abc", "x" * 32, ORDER_ID[:-1], ORDER_ID + "0", "'; DROP TABLE orders; --"])
def test_malformed_ids_are_rejected_before_any_query(bad):
    result = lookup_order(bad)
    assert result["ok"] is False and "32 characters" in result["error"] and result["order"] is None


def test_a_valid_id_returns_json_safe_facts(monkeypatch):
    connection = use_fake_database(monkeypatch)
    result = lookup_order(ORDER_ID.upper())               # upper case is accepted
    assert result["ok"] and result["order"]["order_status"] == "delivered"
    assert result["order"]["items_total"] == 29.99 and isinstance(result["order"]["items_total"], float)
    assert result["order"]["order_purchase_timestamp"] == "2017-10-02T10:56:00"
    assert result["order"]["days_after_estimate"] == -8
    assert connection.executed[1] == (ORDER_ID,)           # the ID is a query parameter


def test_the_result_has_no_customer_identifier():
    assert "customer_unique_id" not in QUERY and "customer_id" not in QUERY
    assert "customer_state" in QUERY


def test_order_lookup_uses_the_canonical_lateness_field():
    assert "o.days_after_estimate" in QUERY
    assert "order_delivered_customer_date::date - o.order_estimated_delivery_date::date" not in QUERY


def test_an_unknown_id_is_reported(monkeypatch):
    use_fake_database(monkeypatch, row=None)
    result = lookup_order(ORDER_ID)
    assert not result["ok"] and "No order" in result["error"]


def test_a_database_error_is_reported_without_a_crash(monkeypatch):
    use_fake_database(monkeypatch, error=RuntimeError("connection refused"))
    result = lookup_order(ORDER_ID)
    assert not result["ok"] and "connection refused" in result["error"]


def test_a_missing_database_setting_is_reported(monkeypatch):
    monkeypatch.delenv("READONLY_DATABASE_URL", raising=False)
    assert "READONLY_DATABASE_URL" in lookup_order(ORDER_ID)["error"]


def _database_available():
    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return False
    try:
        psycopg.connect(url, connect_timeout=3).close()
        return True
    except Exception:
        return False


def _lateness_column_available():
    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return False
    try:
        with psycopg.connect(url, connect_timeout=3) as conn:
            conn.execute("SELECT days_after_estimate FROM v_order_summary LIMIT 0")
        return True
    except psycopg.Error:
        return False


@pytest.mark.skipif(
    not _database_available() or not _lateness_column_available(),
    reason="read-only database unavailable or schema has not been rebuilt for days_after_estimate",
)
def test_real_database_returns_a_known_order():
    with psycopg.connect(os.environ["READONLY_DATABASE_URL"]) as conn:
        order_id = conn.execute(
            "SELECT order_id FROM orders WHERE order_status = 'delivered' LIMIT 1").fetchone()[0]
    result = lookup_order(order_id)
    assert result["ok"] and result["order"]["order_id"] == order_id
    assert result["order"]["order_status"] == "delivered"
    assert set(result["order"]) == set(COLUMNS)