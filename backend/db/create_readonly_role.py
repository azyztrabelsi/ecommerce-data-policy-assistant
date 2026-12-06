"""Create (or update) the read-only PostgreSQL role used by run_sql.

Needs two lines in .env:
    DATABASE_URL=postgresql://postgres:ADMIN_PASSWORD@localhost:5432/olist
    READONLY_DATABASE_URL=postgresql://olist_readonly:CHOOSE_A_PASSWORD@localhost:5432/olist

Run from the project root (it is safe to run again):
    python -m backend.db.create_readonly_role
"""
import os

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from backend.sql_agent.validator import ALLOWED_RELATIONS

load_dotenv()

admin_url = os.environ["DATABASE_URL"]
readonly_url = os.environ["READONLY_DATABASE_URL"]

target = conninfo_to_dict(readonly_url)
role, password, dbname = target["user"], target["password"], target["dbname"]

if role == conninfo_to_dict(admin_url)["user"]:
    raise SystemExit("READONLY_DATABASE_URL must use a different user than DATABASE_URL.")

role_id = sql.Identifier(role)

with psycopg.connect(admin_url, autocommit=True) as admin:
    cur = admin.cursor()

    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(sql.SQL(
        "{} ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
    ).format(sql.SQL(verb), role_id, sql.Literal(password)))
    print(("Created role " if verb == "CREATE" else "Updated role ") + role)

    # Start from nothing, then grant exactly the allow-list
    cur.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role_id))
    cur.execute(sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(role_id))
    cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(dbname), role_id))
    cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role_id))
    for relation in sorted(ALLOWED_RELATIONS):
        cur.execute(sql.SQL("GRANT SELECT ON TABLE public.{} TO {}").format(
            sql.Identifier(relation), role_id))

    # Settings that apply to every session of this role
    cur.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(role_id))
    cur.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role_id))
    cur.execute(sql.SQL("ALTER ROLE {} SET search_path = public").format(role_id))

print(f"SELECT granted on {len(ALLOWED_RELATIONS)} tables and views.")

# Self-check: log in as the new role and try things it must NOT be able to do
print("\nSelf-check as", role)
with psycopg.connect(readonly_url) as conn:
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM orders")
    print("  read orders         : OK,", cur.fetchone()[0], "rows")
    for label, statement in [
        ("write to orders     ", "INSERT INTO orders (order_id, customer_id, order_status) VALUES ('x','x','x')"),
        ("delete from orders  ", "DELETE FROM orders"),
        ("create a table      ", "CREATE TABLE hacked (id int)"),
        ("read staging data   ", "SELECT * FROM staging.orders"),
    ]:
        try:
            cur.execute(statement)
            print(f"  {label}: NOT BLOCKED  <-- problem")
        except Exception as e:
            print(f"  {label}: blocked ({str(e).splitlines()[0][:60]})")

    # Second layer: even with read-only mode switched off, the permissions refuse writes
    cur.execute("SET default_transaction_read_only = off")
    try:
        cur.execute("DELETE FROM orders")
        print("  delete, read-only off: NOT BLOCKED  <-- problem")
    except Exception as e:
        print(f"  delete, read-only off: blocked ({str(e).splitlines()[0][:60]})")