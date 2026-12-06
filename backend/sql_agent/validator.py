"""SQL safety validator used by run_sql.

A query is accepted only if it is ONE read-only SELECT over allow-listed tables and views.
The validator parses the query (sqlglot), checks it, and returns the SQL that will really
be executed, with a row limit enforced. It is the first of two protections: the database
role used by run_sql is the second one (it can only SELECT from the same allow-list).
"""
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

MAX_ROWS = 1000
MAX_SQL_CHARS = 5000

ALLOWED_RELATIONS = {
    # core tables
    "customers", "geolocation_clean", "orders", "order_items", "order_payments",
    "order_reviews", "products", "sellers", "category_translation",
    # BI views
    "v_order_summary", "v_item_sales", "v_seller_performance",
}

# Statement types that must never appear anywhere in the query (not even inside a CTE).
# Looked up by name so the module still loads if a sqlglot version lacks one of them.
_FORBIDDEN_NAMES = [
    "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable",
    "Command", "Set", "Copy", "TruncateTable", "Grant", "Revoke", "Transaction",
    "Commit", "Rollback", "Use", "Pragma", "Analyze", "Kill", "Execute",
]
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NAMES if hasattr(exp, n))

_SET_OPERATION = getattr(exp, "SetOperation", None)
ROOT_TYPES = (exp.Select,) + (
    (_SET_OPERATION,) if _SET_OPERATION else (exp.Union, exp.Intersect, exp.Except)
)

DENIED_FUNCTIONS = {"set_config", "current_setting", "dblink", "version"}
DENIED_PREFIXES = ("pg_", "lo_", "dblink")


@dataclass
class ValidationResult:
    ok: bool
    sql: str | None = None          # the SQL to execute (normalised, row limit enforced)
    reason: str | None = None       # why it was rejected (written to help a repair step)
    tables: list = field(default_factory=list)
    limited_by_system: bool = False  # True if we added or lowered the LIMIT


def _reject(reason):
    return ValidationResult(ok=False, reason=reason)


def _function_name(fn):
    return (fn.name if isinstance(fn, exp.Anonymous) else fn.sql_name()).lower()


def _enforce_limit(tree, max_rows):
    """Keep an existing integer LIMIT up to max_rows, otherwise set LIMIT max_rows.

    Returns (tree, applied) where applied is True when the system set or lowered the limit.
    """
    limit = tree.args.get("limit")
    if limit is not None:
        value = limit.args.get("expression")
        if isinstance(value, exp.Literal) and value.is_int and int(value.this) <= max_rows:
            return tree, False
    return tree.limit(max_rows), True


def validate_sql(sql, max_rows=MAX_ROWS):
    if not isinstance(sql, str) or not sql.strip():
        return _reject("The query is empty.")
    if len(sql) > MAX_SQL_CHARS:
        return _reject(f"The query is longer than {MAX_SQL_CHARS} characters.")

    # 1. Parse: exactly one statement
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except Exception as e:
        return _reject(f"The SQL could not be parsed: {str(e)[:200]}")

    if not statements:
        return _reject("The query is empty.")
    if len(statements) > 1:
        return _reject("Only one statement is allowed (found several separated by ';').")

    tree = statements[0]

    # 2. The statement must be a SELECT (or a UNION/INTERSECT/EXCEPT of SELECTs)
    if not isinstance(tree, ROOT_TYPES):
        return _reject(
            f"Only SELECT queries are allowed (got {type(tree).__name__.upper()})."
        )

    # 3. Nothing that writes, locks or changes the session may appear anywhere
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return _reject(
                f"{type(node).__name__.upper()} is not allowed: the database is read-only."
            )
    for select in tree.find_all(exp.Select):
        if select.args.get("into"):
            return _reject("SELECT ... INTO is not allowed: it creates a table.")
        if select.args.get("locks"):
            return _reject("Row locking (FOR UPDATE / FOR SHARE) is not allowed.")

    # 4. Only allow-listed tables and views
    cte_names = {cte.alias.lower() for cte in tree.find_all(exp.CTE) if cte.alias}
    tables = []
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            return _reject("Table functions (for example generate_series) are not allowed.")
        raw_name = table.name
        if raw_name != raw_name.lower() and table.this.args.get("quoted"):
            return _reject(
                f"The quoted name \"{raw_name}\" is not allowed: table names are lowercase."
            )
        name = raw_name.lower()
        schema = (table.db or "").lower()
        if table.catalog or (schema and schema != "public"):
            return _reject(
                f"Schema '{table.db}' is not allowed. Use only the tables and views of the "
                "public schema."
            )
        if name in cte_names and not schema:
            continue
        if name not in ALLOWED_RELATIONS:
            return _reject(
                f"Table '{name}' is not allowed. Allowed tables and views: "
                f"{', '.join(sorted(ALLOWED_RELATIONS))}."
            )
        if name not in tables:
            tables.append(name)

    # 5. No dangerous functions
    for fn in tree.find_all(exp.Func):
        name = _function_name(fn)
        if name in DENIED_FUNCTIONS or name.startswith(DENIED_PREFIXES) or "_to_xml" in name:
            return _reject(f"The function {name}() is not allowed.")

    # 6. Enforce the row limit and return the SQL that will be executed
    safe_tree, applied = _enforce_limit(tree.copy(), max_rows)
    return ValidationResult(
        ok=True,
        sql=safe_tree.sql(dialect="postgres", comments=False),
        tables=tables,
        limited_by_system=applied,
    )