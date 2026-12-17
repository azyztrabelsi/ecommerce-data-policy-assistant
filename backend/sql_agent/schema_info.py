"""explain_schema: the curated data dictionary of the Olist database.

Descriptions come from the profiling report and the KPI dictionary. Column names and
types are read live from the database (as the read-only role), so they cannot drift from
the real schema. Given a question, only the relevant tables are returned.
"""
import os
import re

import psycopg
from dotenv import load_dotenv

from backend.sql_agent.validator import ALLOWED_RELATIONS

load_dotenv()

HEADER = (
    "Database: historical Olist e-commerce data (orders from 2016-09-04 to 2018-10-17), "
    "PostgreSQL dialect, amounts in Brazilian reais. Not a live store."
)

RELATIONS = {
    "v_order_summary": {
        "kind": "view",
        "grain": "one row per order",
        "description": "Best starting point for order-level questions: status, delivery "
                       "performance, order value and review score, already aggregated "
                       "so joins cannot inflate totals. Contains ALL order statuses.",
        "keywords": ["order", "orders", "status", "delivery", "delivered", "late", "delay",
                     "days", "state", "customer", "review", "score", "rating", "satisfaction",
                     "payment", "total", "value", "cancel", "canceled", "items"],
        "columns": {
            "order_id": "Order identifier.",
            "customer_unique_id": "The real customer (one person can have several orders). Count customers with this.",
            "customer_state": "Brazilian state of the customer (2 letters, for example SP).",
            "order_status": "created, approved, invoiced, processing, shipped, delivered, canceled or unavailable.",
            "order_purchase_timestamp": "When the order was placed.",
            "order_delivered_customer_date": "When the customer received it (NULL if not delivered).",
            "order_estimated_delivery_date": "Delivery date promised at purchase.",
            "delivery_days": "Days between purchase and delivery (NULL if not delivered); this is not lateness.",
            "days_after_estimate": "Days from estimated to actual delivery: positive is late, negative is early; NULL if either date is missing.",
            "is_late": "True if delivered after the estimated date, NULL if not delivered.",
            "item_count": "Number of items in the order (NULL if the order has no items).",
            "items_total": "Sum of item prices of the order, without freight.",
            "freight_total": "Sum of freight values of the order.",
            "payment_total": "Sum of all payment rows of the order. Differs from items_total + freight_total.",
            "review_score": "Average review score (1 to 5) of the order, NULL if never reviewed.",
        },
    },
    "v_item_sales": {
        "kind": "view",
        "grain": "one row per order item",
        "description": "Best starting point for sales by product category, seller, state or "
                       "month. Category is already translated to English. Contains VALID "
                       "orders only: canceled and unavailable orders are already excluded.",
        "keywords": ["sales", "sale", "revenue", "category", "categories", "product", "products",
                     "item", "items", "price", "freight", "month", "monthly", "seller", "sellers",
                     "best", "top", "selling", "sold"],
        "columns": {
            "order_id": "Order identifier.",
            "order_item_id": "Position of the item inside its order (1, 2, 3...).",
            "product_id": "Product identifier.",
            "category": "Product category in English (Portuguese name if no translation, 'unknown' if none).",
            "seller_id": "Seller who fulfilled the item.",
            "seller_state": "State of the seller.",
            "price": "Item price, without freight.",
            "freight_value": "Freight charged for this item.",
            "order_status": "Status of the parent order (never canceled or unavailable in this view).",
            "order_purchase_timestamp": "When the order was placed.",
            "purchase_month": "Purchase month as text YYYY-MM.",
        },
    },
    "v_seller_performance": {
        "kind": "view",
        "grain": "one row per seller",
        "description": "Seller totals over VALID orders only (canceled and unavailable "
                       "orders are excluded): orders, items and revenue.",
        "keywords": ["seller", "sellers", "vendor", "performance", "volume", "orders", "revenue",
                     "top", "best"],
        "columns": {
            "seller_id": "Seller identifier.",
            "seller_state": "State of the seller.",
            "order_count": "Distinct orders containing at least one item of the seller.",
            "items_sold": "Number of items sold.",
            "items_revenue": "Sum of item prices (without freight).",
            "freight_total": "Sum of freight values.",
        },
    },
    "orders": {
        "kind": "table",
        "grain": "one row per order",
        "description": "Central order record with status and timestamps.",
        "keywords": ["order", "orders", "status", "purchase", "timestamp", "date", "approved",
                     "carrier", "delivered", "estimated", "cancel", "canceled", "count"],
        "columns": {
            "order_id": "Primary key.",
            "customer_id": "Per-order customer key (NOT the person). Join to customers.customer_id.",
            "order_status": "created, approved, invoiced, processing, shipped, delivered, canceled or unavailable.",
            "order_purchase_timestamp": "When the order was placed.",
            "order_approved_at": "When payment was approved (NULL for a few orders).",
            "order_delivered_carrier_date": "When the carrier received it (NULL if not shipped).",
            "order_delivered_customer_date": "When the customer received it (NULL if not delivered).",
            "order_estimated_delivery_date": "Delivery date promised at purchase.",
        },
    },
    "order_items": {
        "kind": "table",
        "grain": "one row per item of an order (key: order_id + order_item_id)",
        "description": "Line items. An order can have several items, each possibly from a "
                       "different seller. About 775 orders have no items.",
        "keywords": ["item", "items", "price", "freight", "product", "seller", "line"],
        "columns": {
            "order_id": "Order identifier.",
            "order_item_id": "Position of the item in the order.",
            "product_id": "Join to products.product_id.",
            "seller_id": "Join to sellers.seller_id.",
            "shipping_limit_date": "Seller's deadline to hand the item to the carrier.",
            "price": "Item price, without freight.",
            "freight_value": "Freight for this item.",
        },
    },
    "order_payments": {
        "kind": "table",
        "grain": "one row per payment of an order (key: order_id + payment_sequential)",
        "description": "Payments. An order can have several payment rows (for example card "
                       "plus voucher). Payment value includes freight and installment interest.",
        "keywords": ["payment", "payments", "pay", "paid", "installment", "installments",
                     "credit", "card", "boleto", "voucher", "debit", "method", "type"],
        "columns": {
            "order_id": "Order identifier.",
            "payment_sequential": "Order of the payment within the order.",
            "payment_type": "credit_card, boleto, voucher, debit_card or not_defined (3 rows, value 0).",
            "payment_installments": "Number of installments chosen.",
            "payment_value": "Amount paid in this payment row.",
        },
    },
    "order_reviews": {
        "kind": "table",
        "grain": "one row per review (review_id is NOT unique)",
        "description": "Customer reviews. Some orders have several reviews, about 770 have "
                       "none. For one score per order use v_order_summary.review_score.",
        "keywords": ["review", "reviews", "score", "rating", "comment", "satisfaction", "stars"],
        "columns": {
            "review_row_id": "Surrogate primary key.",
            "review_id": "Review identifier (repeated for some rows).",
            "order_id": "Order identifier.",
            "review_score": "Score from 1 to 5.",
            "review_comment_title": "Optional title (mostly empty).",
            "review_comment_message": "Optional comment text (about 59% empty).",
            "review_creation_date": "When the review survey was sent.",
            "review_answer_timestamp": "When the customer answered.",
        },
    },
    "customers": {
        "kind": "table",
        "grain": "one row per order-customer key (customer_id)",
        "description": "Customer location. customer_id is created per order; "
                       "customer_unique_id identifies the person.",
        "keywords": ["customer", "customers", "unique", "repeat", "city", "state", "zip", "region"],
        "columns": {
            "customer_id": "Per-order key. Join to orders.customer_id.",
            "customer_unique_id": "The real customer. COUNT(DISTINCT customer_unique_id) = number of customers.",
            "customer_zip_code_prefix": "First digits of the zip code.",
            "customer_city": "City.",
            "customer_state": "State (2 letters).",
        },
    },
    "products": {
        "kind": "table",
        "grain": "one row per product",
        "description": "Product attributes. About 1.8% of products have no category.",
        "keywords": ["product", "products", "category", "weight", "size", "photos", "dimension"],
        "columns": {
            "product_id": "Primary key.",
            "product_category_name": "Category in Portuguese. Translate through category_translation.",
            "product_name_lenght": "Length of the product name (column name misspelled in the source data).",
            "product_description_lenght": "Length of the description (misspelled in the source data).",
            "product_photos_qty": "Number of photos.",
            "product_weight_g": "Weight in grams.",
            "product_length_cm": "Length in cm.",
            "product_height_cm": "Height in cm.",
            "product_width_cm": "Width in cm.",
        },
    },
    "sellers": {
        "kind": "table",
        "grain": "one row per seller",
        "description": "Seller location.",
        "keywords": ["seller", "sellers", "vendor", "city", "state", "zip"],
        "columns": {
            "seller_id": "Primary key.",
            "seller_zip_code_prefix": "First digits of the zip code.",
            "seller_city": "City.",
            "seller_state": "State (2 letters).",
        },
    },
    "category_translation": {
        "kind": "table",
        "grain": "one row per Portuguese category name",
        "description": "Portuguese to English category names. Not every category has a "
                       "translation: use a LEFT JOIN.",
        "keywords": ["category", "categories", "translation", "english", "portuguese"],
        "columns": {
            "product_category_name": "Portuguese name.",
            "product_category_name_english": "English name.",
        },
    },
    "geolocation_clean": {
        "kind": "table",
        "grain": "one row per zip code prefix",
        "description": "Cleaned geolocation: the raw file has about 1 million rows with "
                       "duplicates, so coordinates are averaged per prefix.",
        "keywords": ["geolocation", "location", "latitude", "longitude", "map", "zip", "coordinates"],
        "columns": {
            "zip_code_prefix": "Primary key. Join from customers or sellers zip code prefix.",
            "lat": "Average latitude.",
            "lng": "Average longitude.",
            "city": "Most common city for the prefix.",
            "state": "Most common state for the prefix.",
            "source_rows": "Raw rows merged into this one.",
        },
    },
}

RELATIONSHIPS = [
    "orders.customer_id = customers.customer_id",
    "order_items.order_id = orders.order_id  (one order has many items)",
    "order_items.product_id = products.product_id",
    "order_items.seller_id = sellers.seller_id",
    "order_payments.order_id = orders.order_id  (one order has many payment rows)",
    "order_reviews.order_id = orders.order_id  (an order can have several reviews or none)",
    "products.product_category_name = category_translation.product_category_name  (LEFT JOIN)",
    "customers.customer_zip_code_prefix / sellers.seller_zip_code_prefix = geolocation_clean.zip_code_prefix",
]

RULES = [
    "Sales amounts (item sales, revenue, freight) and rankings of sellers or categories use "
    "valid orders only. v_item_sales and v_seller_performance already exclude canceled and "
    "unavailable orders; if you use order_items or orders directly, add order_status NOT IN "
    "('canceled', 'unavailable'). Plain order counts ('how many orders') include all statuses.",
    "When ranking groups by an average or a rate (for example average review score by "
    "category), only count the rows that enter the average: for review scores, filter "
    "review_score IS NOT NULL BEFORE counting, so the group size is the number of reviewed "
    "orders. Keep only groups with at least 30 orders (HAVING COUNT(*) >= 30), rank by the "
    "exact unrounded average (not the rounded display alias), and break ties with the group "
    "key ascending.",
    "Count customers with COUNT(DISTINCT customer_unique_id), never customer_id.",
    "price, freight_value and payment_value are different amounts: never add them together.",
    "Items, payments and reviews are one-to-many with orders. Aggregate them per order BEFORE "
    "joining, or use the views, otherwise totals are multiplied.",
    "Late delivery rate: only delivered orders that have a delivery date "
    "(order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL), using "
    "v_order_summary.is_late.",
    "For how many days an order was late or early, use v_order_summary.days_after_estimate "
    "(actual delivery date minus estimated date). Never use delivery_days for lateness: "
    "delivery_days measures purchase-to-delivery time. For a threshold such as more than "
    "7 days late, filter days_after_estimate > 7 and include only delivered orders.",
    "For average review score by product category, first select DISTINCT order_id, category "
    "and review_score from v_item_sales joined to v_order_summary, then average the resulting "
    "one-row-per-order/category scores. COUNT(DISTINCT order_id) alone does not prevent "
    "multiple items in a category from weighting an average more heavily.",
    "Product category in English: v_item_sales.category.",
    "Only SELECT queries on the tables and views listed here; at most 1000 rows; 5 s timeout.",
]

# Every relation described here must be one run_sql is allowed to query
assert set(RELATIONS) == ALLOWED_RELATIONS, "schema_info and the validator allow-list differ"


def _tokens(text):
    words = re.findall(r"[a-z]+", text.lower())
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if len(w) > 2}


def select_relations(question, limit=4):
    """Rank the relations by how well they match the question (simple keyword scoring)."""
    wanted = _tokens(question)
    if not wanted:
        return []
    scored = []
    for name, info in RELATIONS.items():
        keywords = set().union(*(_tokens(k) for k in info["keywords"]))
        column_words = set().union(*(_tokens(c.replace("_", " ")) for c in info["columns"]))
        score = 2 * len(wanted & keywords) + len(wanted & column_words)
        if score:
            if info["kind"] == "view":
                score += 1   # views are safer: prefer them when scores are close
            scored.append((score, name))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [name for _, name in scored[:limit]]


def _live_columns(names):
    url = os.getenv("READONLY_DATABASE_URL")
    if not url:
        return {}
    try:
        with psycopg.connect(url, connect_timeout=3) as conn:
            rows = conn.execute(
                "SELECT table_name, column_name, data_type, is_nullable "
                "FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = ANY(%s) "
                "ORDER BY table_name, ordinal_position",
                (list(names),),
            ).fetchall()
    except Exception:
        return {}
    live = {}
    for table, column, data_type, nullable in rows:
        live.setdefault(table, []).append((column, data_type, nullable == "YES"))
    return live


def _format_relation(name, live):
    info = RELATIONS[name]
    lines = [f"{info['kind'].upper()} {name}  ({info['grain']})", f"  {info['description']}"]
    columns = live.get(name) or [(c, "?", True) for c in info["columns"]]
    for column, data_type, nullable in columns:
        description = info["columns"].get(column, "")
        null_note = ", may be NULL" if (nullable and info["kind"] == "table") else ""
        lines.append(f"  - {column} ({data_type}{null_note}): {description}".rstrip(": "))
    return "\n".join(lines)


def explain_schema(question="", table=""):
    """Return the approved schema as text: tables, columns, relationships and KPI rules."""
    table = (table or "").strip().lower()
    question = (question or "").strip()

    if table:
        if table not in RELATIONS:
            return (f"Unknown table or view '{table}'. Available: "
                    f"{', '.join(sorted(RELATIONS))}.")
        names = [table]
    else:
        names = select_relations(question)

    if not names:
        # No question, or nothing matched: give the short overview of everything
        overview = [HEADER, "", "Available tables and views:"]
        for name, info in RELATIONS.items():
            overview.append(f"- {name} ({info['kind']}, {info['grain']}): {info['description']}")
        overview += ["", "Relationships:"] + [f"- {r}" for r in RELATIONSHIPS]
        overview += ["", "Rules:"] + [f"- {r}" for r in RULES]
        overview += ["", "Call explain_schema again with a question or a table name for the columns."]
        return "\n".join(overview)

    live = _live_columns(names)
    parts = [HEADER, ""]
    parts += [_format_relation(n, live) + "\n" for n in names]
    parts += ["Relationships:"] + [f"- {r}" for r in RELATIONSHIPS]
    parts += ["", "Rules:"] + [f"- {r}" for r in RULES]
    return "\n".join(parts)