"""get_order_details: the facts of ONE historical order, for the support module.

Only the fields a support agent needs are returned: no customer identifier and no address.
The query is parameterised and runs with the read-only role.
"""
import os
import re

import psycopg
from dotenv import load_dotenv

from backend.sql_agent.executor import _jsonable

load_dotenv()

ORDER_ID = re.compile(r"[0-9a-f]{32}")

QUERY = """
SELECT o.order_id,
       o.order_status,
       o.order_purchase_timestamp,
       o.order_estimated_delivery_date,
       o.order_delivered_customer_date,
       (o.order_delivered_customer_date::date - o.order_estimated_delivery_date::date)
           AS days_after_estimate,
       o.item_count,
       o.items_total,
       o.freight_total,
       o.payment_total,
       o.review_score,
       o.customer_state,
       (SELECT string_agg(DISTINCT p.payment_type, ', ' ORDER BY p.payment_type)
        FROM order_payments p WHERE p.order_id = o.order_id) AS payment_types
FROM v_order_summary o
WHERE o.order_id = %s
"""


def _result(ok, error=None, order=None):
    return {"ok": ok, "error": error, "order": order}


def lookup_order(order_id, timeout_ms=5000):
    order_id = (order_id or "").strip().lower()
    if not ORDER_ID.fullmatch(order_id):
        return _result(False, "An order ID has 32 characters: digits 0-9 and letters a-f.")

    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return _result(False, "READONLY_DATABASE_URL is not set in .env.")

    try:
        with psycopg.connect(
            url,
            connect_timeout=5,
            options=f"-c statement_timeout={int(timeout_ms)} -c default_transaction_read_only=on",
        ) as conn:
            cursor = conn.execute(QUERY, (order_id,))
            row = cursor.fetchone()
            columns = [d.name for d in cursor.description]
    except Exception as e:
        return _result(False, f"Database error: {str(e).splitlines()[0][:200]}")

    if row is None:
        return _result(False, "No order with this ID in the historical Olist data.")
    return _result(True, order={c: _jsonable(v) for c, v in zip(columns, row)})