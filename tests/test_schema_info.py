"""Tests for explain_schema (the data dictionary). They need no database:
column types are read live when the database is reachable and skipped otherwise.

Run from the project root:  python -m pytest tests/test_schema_info.py -v
"""
from pathlib import Path

import pytest

from backend.sql_agent.schema_info import (
    RELATIONS, RULES, explain_schema, select_relations,
)
from backend.sql_agent.validator import ALLOWED_RELATIONS

SCHEMA_FILE = Path(__file__).resolve().parents[1] / "backend" / "db" / "schema_core.sql"
MIGRATION_FILE = (
    Path(__file__).resolve().parents[1]
    / "backend"
    / "db"
    / "migrations"
    / "001_add_days_after_estimate.sql"
)


def test_dictionary_covers_exactly_the_allow_list():
    assert set(RELATIONS) == ALLOWED_RELATIONS


def test_every_relation_has_grain_description_and_columns():
    for name, info in RELATIONS.items():
        assert info["grain"] and info["description"] and info["columns"], name


@pytest.mark.parametrize("question, expected", [
    ("Which sellers have the highest order volume?", "v_seller_performance"),
    ("What percentage of delivered orders arrived late?", "v_order_summary"),
    ("Top product categories by sales", "v_item_sales"),
    ("What is the average review score by category?", "order_reviews"),
    ("Which payment type is the most used?", "order_payments"),
    ("How many customers ordered more than once?", "customers"),
])
def test_relevant_relation_is_selected(question, expected):
    assert expected in select_relations(question)


def test_unrelated_question_selects_nothing():
    assert select_relations("hello there") == []
    assert select_relations("") == []


def test_question_returns_relevant_tables_relationships_and_rules():
    text = explain_schema(question="average delivery time of delivered orders")
    assert "v_order_summary" in text and "delivery_days" in text
    assert "days_after_estimate" in text
    assert "Relationships:" in text and "Rules:" in text
    assert "customer_unique_id" in text   # the KPI rule about counting customers


def test_lateness_rules_distinguish_delivery_duration_from_days_late():
    joined = " ".join(RULES)
    assert "days_after_estimate" in joined
    assert "Never use delivery_days for lateness" in joined


def test_order_summary_view_calculates_days_after_estimate():
    schema = SCHEMA_FILE.read_text(encoding="utf-8")
    assert (
        "(o.order_delivered_customer_date::date - o.order_estimated_delivery_date::date)"
        in schema
    )
    assert "AS days_after_estimate" in schema


def test_safe_view_migration_appends_days_after_estimate_without_rebuilding_tables():
    migration = MIGRATION_FILE.read_text(encoding="utf-8")
    select_list = migration.split("AS\nSELECT", 1)[1].split("\nFROM", 1)[0].strip()

    assert "CREATE OR REPLACE VIEW public.v_order_summary" in migration
    assert select_list.endswith("AS days_after_estimate")
    assert "DROP TABLE" not in migration and "TRUNCATE" not in migration


def test_table_argument_returns_its_columns():
    text = explain_schema(table="order_payments")
    assert "payment_installments" in text and "payment_type" in text


def test_unknown_table_lists_the_valid_names():
    text = explain_schema(table="staging.orders")
    assert "Unknown" in text and "v_order_summary" in text


def test_no_arguments_returns_the_overview_of_everything():
    text = explain_schema()
    assert all(name in text for name in RELATIONS)
    assert "historical" in text.lower()


def test_rules_mention_the_main_data_traps():
    joined = " ".join(RULES)
    assert "canceled" in joined and "customer_unique_id" in joined and "never add" in joined


def test_rules_state_the_valid_orders_default_and_the_minimum_group_size():
    joined = " ".join(RULES)
    assert "valid orders only" in joined and "at least 30 orders" in joined
    assert "include all statuses" in joined   # plain order counts are not filtered


def test_rules_define_the_group_size_as_the_rows_that_enter_the_average():
    joined = " ".join(RULES)
    assert "review_score IS NOT NULL" in joined and "exact unrounded average" in joined


def test_category_review_averages_deduplicate_order_category_rows():
    joined = " ".join(RULES)
    assert "DISTINCT order_id, category and review_score" in joined
    assert "one-row-per-order/category" in joined
    assert "COUNT(DISTINCT order_id) alone does not prevent" in joined
    assert "exact unrounded average (not the rounded display alias)" in joined
    assert "group key ascending" in joined