"""Local HTTP API for the React dashboard."""
from contextlib import asynccontextmanager
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.assistant.assistant import Assistant
from backend.mcp_server.client import MCPToolClient
from backend.sql_agent.agent import SQL_MODEL, SqlAgent

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = PROJECT_ROOT / "frontend-react" / "dist"
SUPPORTED_YEARS = (2016, 2017, 2018)


class QuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class SupportRequest(QuestionRequest):
    order_id: str | None = Field(default=None, min_length=32, max_length=32)


def _year_filter(year: str) -> str:
    if year == "all":
        return ""
    try:
        selected = int(year)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Year must be all, 2016, 2017, or 2018.") from error
    if selected not in SUPPORTED_YEARS:
        raise HTTPException(status_code=422, detail="Year must be all, 2016, 2017, or 2018.")
    return f" AND EXTRACT(YEAR FROM order_purchase_timestamp) = {selected}"


def _run_sql(request: Request, sql: str) -> dict:
    result = request.app.state.tools.call("run_sql", {"sql": sql})
    if not result.get("ok"):
        raise HTTPException(status_code=503, detail=result.get("error", "Database query failed."))
    return result


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with MCPToolClient() as tools:
            app.state.tools = tools
            app.state.sql_agent = SqlAgent(tools, with_explanation=True)
            app.state.assistant = Assistant(tools, sql_agent=app.state.sql_agent)
            yield

    app = FastAPI(
        title="E-commerce Data & Policy Assistant API",
        version="1.0.0",
        description="Local, read-only API for historical Olist analytics and simulated support policies.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/health")
    def health():
        return {"status": "ok", "model": SQL_MODEL}

    @app.get("/api/dashboard")
    def dashboard(request: Request, year: str = "all"):
        selected_year = _year_filter(year)
        summary = _run_sql(
            request,
            "SELECT COUNT(*) AS total_orders, "
            "COUNT(*) FILTER (WHERE order_status = 'delivered') AS delivered_orders, "
            "ROUND(100.0 * COUNT(*) FILTER (WHERE order_status = 'canceled') "
            "/ NULLIF(COUNT(*), 0), 2) AS cancellation_rate "
            f"FROM v_order_summary WHERE TRUE{selected_year}",
        )
        sales = _run_sql(
            request,
            "SELECT ROUND(COALESCE(SUM(price), 0), 2) AS item_sales "
            f"FROM v_item_sales WHERE TRUE{selected_year}",
        )
        monthly = _run_sql(
            request,
            "SELECT TO_CHAR(DATE_TRUNC('month', order_purchase_timestamp), 'YYYY-MM') "
            "AS month, ROUND(SUM(price), 2) AS item_sales "
            f"FROM v_item_sales WHERE TRUE{selected_year} "
            "GROUP BY DATE_TRUNC('month', order_purchase_timestamp) "
            "ORDER BY DATE_TRUNC('month', order_purchase_timestamp)",
        )
        categories = _run_sql(
            request,
            "SELECT category, ROUND(SUM(price), 2) AS item_sales "
            f"FROM v_item_sales WHERE TRUE{selected_year} "
            "GROUP BY category ORDER BY SUM(price) DESC LIMIT 8",
        )
        statuses = _run_sql(
            request,
            "SELECT order_status, COUNT(*) AS orders FROM v_order_summary "
            f"WHERE TRUE{selected_year} GROUP BY order_status ORDER BY orders DESC",
        )

        total_orders, delivered_orders, cancellation_rate = summary["rows"][0]
        item_sales = sales["rows"][0][0]
        return {
            "year": year,
            "summary": {
                "total_orders": total_orders,
                "delivered_orders": delivered_orders,
                "item_sales": item_sales,
                "cancellation_rate": cancellation_rate or 0,
            },
            "monthly_sales": [
                {"month": row[0], "item_sales": row[1]} for row in monthly["rows"]
            ],
            "top_categories": [
                {"category": row[0], "item_sales": row[1]} for row in categories["rows"]
            ],
            "order_statuses": [
                {"status": row[0], "orders": row[1]} for row in statuses["rows"]
            ],
        }

    @app.post("/api/bi/ask")
    def ask_bi(payload: QuestionRequest, request: Request):
        return request.app.state.sql_agent.ask(payload.question.strip())

    @app.post("/api/support/ask")
    def ask_support(payload: SupportRequest, request: Request):
        order_id = (payload.order_id or "").strip()
        if order_id and not re.fullmatch(r"[0-9a-f]{32}", order_id, re.IGNORECASE):
            raise HTTPException(status_code=422, detail="Order ID must be 32 hexadecimal characters.")
        question = payload.question.strip()
        if order_id:
            question = f"{question}\nOrder ID: {order_id}"
        return request.app.state.assistant.ask(question)

    if FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    return app


app = create_app()
