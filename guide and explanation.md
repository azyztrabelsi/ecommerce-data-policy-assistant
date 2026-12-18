# Project Presentation and Explanation Guide

This guide helps you prepare, run, demonstrate, and explain the **Commerce Intelligence
Assistant** to your teacher. It includes a short presentation script, a live-demo plan, the
commands to run, the main technical concepts, and the project's current limitations.

> **Important:** The project uses historical Olist data and simulated capstone policies. It is
> a local educational prototype, not a live store system or official customer-support service.

## 1. The project in one minute

The Commerce Intelligence Assistant is a local application for exploring historical Brazilian
e-commerce data and answering customer-support questions. A user can:

1. Explore order and sales metrics in an interactive dashboard.
2. Ask a business question in plain language and see the answer, result table, and SQL.
3. Ask a policy question and receive an answer grounded in retrieved policy passages with
   citations.
4. Provide one historical order ID to combine the order's database facts with a policy rule.

The dashboard uses React and TypeScript. A Python FastAPI service connects it to the existing
assistant, database tools, and policy search. Business data comes from PostgreSQL; policy
documents are indexed in Qdrant. The SQL route is read-only.

## 2. A short script you can say to your teacher

You can adapt this introduction:

> “My project is a local commerce-intelligence assistant built around the public Olist
> Brazilian e-commerce dataset. It combines an interactive dashboard, natural-language
> business questions, and a policy-based support assistant. For business questions, the system
> generates SQL, checks that the query is safe, and runs it with a restricted read-only
> database account. For support questions, it searches simulated policy documents and returns
> citations; when an order ID is supplied, it can also look up that order's historical facts.
> The data covers 2016 to 2018, so it is not live order tracking. I tested the Python suite and
> built the React application, and I also evaluated SQL and support behavior. The evaluation
> is still a development evaluation, not a final test on a fresh independent question set.”

Do not describe the policy PDFs as real company policies, the Olist data as live, or the SQL
benchmark as a final unbiased accuracy score.

## 3. What the completed project contains

- **React dashboard:** year filter, KPI cards, monthly valid item sales, status chart, and top
  product categories.
- **Business-intelligence page:** plain-language question input, answer, results, generated SQL,
  and query status.
- **Customer-support page:** policy answers and citations, optional order ID, order facts, and
  hybrid order-plus-policy answers.
- **FastAPI adapter:** local HTTP endpoints connecting the React interface to Python services.
- **Assistant router:** chooses between business SQL, policy search, an order lookup, a
  combined order/policy question, or a general help response.
- **Text-to-SQL agent:** asks for the relevant schema, generates a query, validates and runs it,
  and can retry a failed query with feedback.
- **Policy RAG pipeline:** chunks policy PDFs, indexes them in Qdrant, retrieves passages, and
  asks the language model for a grounded answer with valid citations or an abstention.
- **MCP tools:** provide a consistent interface to schema information, SQL validation and
  execution, order lookup, and policy search.
- **Streamlit fallback:** the original assistant interface, including policy document
  management, remains available.
- **Tests and evaluation reports:** unit/integration tests and development benchmark results.

## 4. Architecture at a glance

```text
Browser
  React + TypeScript + Vite (normally http://localhost:5173)
                │ /api requests
                ▼
  FastAPI (normally http://127.0.0.1:8000)
                │
        LangGraph assistant
          ├── business question ──> Text-to-SQL agent
          ├── policy question ─────> policy retrieval + grounded answer
          ├── order question ──────> order lookup
          └── hybrid question ─────> order lookup + policy retrieval
                │
             MCP tools
          ├── PostgreSQL (read-only)
          └── Qdrant (policy chunks)
```

### Request flows

**Business question**

```text
Question → router → schema lookup → SQL generation → SQL safety checks
         → read-only database query → result table and explanation
```

**Policy question**

```text
Question → router → policy retrieval → relevant passages
         → grounded answer → citations (or abstention)
```

**Question about one order and its eligibility**

```text
Question + order ID → router → historical order facts
                    → search relevant policy passages
                    → apply the stated rule to those facts → answer + citations
```

The browser does not connect directly to PostgreSQL or Qdrant. The Python API and MCP tools
form the service boundary between the interface and the data systems.

## 5. How to prepare and run the live demo

### Before presentation day

Do these setup steps only if the corresponding service is not already configured:

1. Install Python 3.11+, Node.js 22+, npm, PostgreSQL, and Docker Desktop.
2. Create the virtual environment if it does not exist yet:

   ```powershell
   py -3.11 -m venv .venv
   ```

   Activate it and install project dependencies:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python -m pip install -r requirements-api.txt
   npm --prefix frontend-react install
   ```

3. Create a local `.env` from `.env.example`, then configure the Groq API key, PostgreSQL
   database URLs, and any model settings. Keep `.env` private; never show or send its secrets.
4. If loading a new database, create an empty PostgreSQL database for the project, download
   the Olist CSV data into `data/raw/`, and set the database URLs in `.env` to that database.
   Then run:

   ```powershell
   python -m backend.db.load_olist
   python -m backend.db.create_readonly_role
   ```

   **Warning:** `load_olist` drops and rebuilds the project's staging and core database
   objects. Do not run it against a database containing data you need to keep.
5. Start Qdrant and index policies the first time, or after adding/changing policy documents:

   ```powershell
   docker compose up -d qdrant
   python -m backend.rag.ingest
   ```

   Do not rebuild the Qdrant collection for an ordinary demo. The first run may download
   embedding models and take longer.

### Start the application for a demo

Run these commands from the repository root. Keep both terminals open.

**Terminal 1 — start the API**

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — start the React interface**

```powershell
npm --prefix frontend-react run dev
```

Open the Vite URL printed in Terminal 2, normally:

```text
http://localhost:5173
```

Check that the API is responding at:

```text
http://127.0.0.1:8000/api/health
```

The interactive API documentation is at `http://127.0.0.1:8000/docs`.

If PowerShell does not allow environment activation, you can still use the virtual environment's
Python executable directly as in the API command above. Do not change system execution policy
just for this demo.

### Simple live-demo sequence

Aim for a 4–6 minute demonstration:

1. **Overview:** show the dashboard, explain the year selector, and point out that these are
   historical Olist metrics.
2. **Filter:** choose 2018 and show the dashboard values/charts changing.
3. **Business question:** open Business Intelligence and ask:

   ```text
   How many orders are recorded?
   ```

   Show that the answer includes the SQL and the returned result. Explain that the database
   route is read-only.
4. **Support question:** open Customer Support, enter this historical order ID, and ask whether
   freight is refundable because delivery was late:

   ```text
   Order ID: 1b3190b2dfa9d789e1f14c05b647a14a
   Question: Is the freight refundable because the delivery was late?
   ```

   Show the retrieved order facts and the policy citations. It demonstrates the hybrid route:
   order facts plus policy rules.
5. **Safety and honesty:** optionally ask whether a product can be exchanged for a different
   color. Explain that the assistant should abstain if the simulated documents do not cover the
   question. You can also ask to delete records and show that the assistant refuses write
   requests.
6. **Close:** state the limitations: historical data, simulated policy content, local
   development setup, and development-only benchmark results.

Do not rely on an exact response latency during the presentation. The first support request may
take longer while embedding models or the language model are initializing. Start the services
before the teacher arrives and, if possible, try one support query in advance.

## 6. Important concepts, in plain language

### Frontend and API

- **React:** a JavaScript library used here to build the interactive pages from reusable
  components.
- **TypeScript:** JavaScript with static types. It helps catch incorrect data shapes and
  component usage before running the application.
- **Vite:** the development server and build tool for the React interface. In development it
  serves the UI and forwards `/api` requests to FastAPI.
- **FastAPI:** a Python framework that exposes HTTP endpoints. It lets the browser call Python
  assistant code without connecting to the database directly.
- **REST endpoint:** a URL and HTTP method representing an operation. This project exposes
  dashboard data, BI questions, support questions, and health status.

API endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Check API status |
| `GET` | `/api/dashboard?year=all` | Load dashboard metrics and chart series |
| `POST` | `/api/bi/ask` | Ask a business question |
| `POST` | `/api/support/ask` | Ask a policy/support question, optionally with an order ID |

### Relational data and SQL

- **PostgreSQL:** a relational database. Data is organized into tables (such as orders,
  customers, products, and payments) with relationships between rows.
- **SQL:** the language used to request data from relational databases.
- **Database view:** a saved query that presents data in a useful shape. The project has views
  such as `v_order_summary` and `v_item_sales` so common measures use consistent definitions.
- **Text-to-SQL:** the model translates a user's question into SQL. The generated SQL is
  displayed so the result can be inspected.
- **KPI:** a key performance indicator, such as order count or cancellation rate. A KPI needs
  a precise definition; otherwise two queries may calculate different things while using the
  same label.

Examples of this project's data rules:

- “Total orders” includes every recorded order status.
- Valid-order sales exclude canceled and unavailable orders.
- Item price, freight, and payment value are different amounts; they are not added together as
  if they were the same measure.
- Customer totals use the unique customer identifier, not the per-order customer identifier.

### Language models and workflow

- **Large language model (LLM):** a model that interprets and generates text. This project uses
  a Groq-hosted model for routing, SQL generation, and answer generation. It needs a private API
  key in `.env`.
- **Router:** classifies a question into SQL, policy, order, hybrid, or other. This avoids
  sending every type of question through the same process.
- **LangGraph:** a library for representing an AI workflow as a graph. Nodes perform steps;
  conditional edges choose the next step. The SQL agent can return to SQL generation with
  feedback when a query fails.
- **MCP (Model Context Protocol):** a tool interface between the assistant and capabilities
  such as schema lookup, safe SQL execution, order lookup, and policy search. In this project
  the Python MCP server uses standard input/output transport, and the client manages its
  lifetime.

### RAG and policy search

- **RAG (Retrieval-Augmented Generation):** the system first retrieves relevant source material,
  then asks the language model to answer using that material. The model is not expected to
  answer policy questions from memory alone.
- **Chunk:** a manageable piece of a source document. Policy PDFs are split around numbered
  sections, with metadata such as title, section, version, and page stored with each chunk.
- **Embedding:** a numeric representation of text. Similar meanings can be close in embedding
  space even when they use different words.
- **Dense search:** finds passages using embedding similarity, useful for semantically similar
  wording.
- **BM25 search:** a keyword-based ranking method, useful when important words overlap exactly.
- **Hybrid retrieval:** combines dense and BM25 search so retrieval can use both meaning and
  exact terms.
- **Qdrant:** the vector database used to store and retrieve policy chunks and their metadata.
- **Citation:** a reference to the actual retrieved document, version, section, and page. The
  application checks that a cited chunk was among the retrieved passages.
- **Abstention:** choosing not to answer when the documents do not provide enough evidence.
  This is safer than inventing a policy rule.

### Safety and reliability

The SQL safety design uses multiple layers:

1. A SQL parser checks that a query is a single `SELECT`.
2. Only approved tables and views are allowed; dangerous statements and functions are rejected.
3. A maximum of 1,000 returned rows is enforced.
4. The database query has a five-second timeout and runs in read-only mode.
5. The application's PostgreSQL role receives `SELECT` permission only on approved relations.

This is **defense in depth**: if one protection is misconfigured, another layer can still block
an unsafe write. It does not make the entire prototype production-secure. The API has no user
authentication and is intended to bind to the local machine, not be exposed publicly.

## 7. Data, policy scope, and honest limitations

- The Olist dataset is public historical data covering order purchases from September 2016 to
  October 2018. It is not connected to a live store.
- The raw CSV data is not committed to the repository.
- Policy documents are simulated educational material. They are not official Olist policies.
- An order lookup returns historical order facts, not current tracking. It does not return
  customer names, addresses, or personal identifiers.
- The project is intended for local development and does not include user authentication or
  production deployment configuration.
- Language-model answers can still be wrong. SQL validation limits database access, while
  policy citations and abstention improve traceability but do not guarantee perfect answers.
- First-time Qdrant/model initialization may require downloads and network access.

## 8. Testing and evaluation: what you can report

The checked-in Python suite was run with:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
```

The result was **236 passed**. The React app was also type-checked and production-built with:

```powershell
npm --prefix frontend-react run build
```

The saved text-to-SQL benchmark used 15 development questions:

- **Strict execution accuracy:** 4/15 (26.7%).
- **Lenient execution accuracy:** 15/15 (100%).
- **First-attempt valid and successful queries:** 15/15.
- **Refusal checks:** 7/7.

Strict scoring requires an exact match to the reference output structure and values. Lenient
scoring accepts equivalent results when columns are reordered or extra columns are present,
while still checking the returned data. These are development-set results, not proof of
performance on unseen questions. The next evaluation step is to prepare a fresh, held-out set
and review every result.

The saved support end-to-end report covers eight exploratory cases, including policy answers,
citations, order facts, abstention, and write refusal. It also notes that the full eight-case
run was not repeated after a later prompt adjustment. Do not present it as a final independent
evaluation.

For detailed results, see:

- [SQL benchmark results](./docs/sql_benchmark_results.md)
- [Support end-to-end benchmark](./docs/rag_e2e_benchmark.md)
- [KPI dictionary](./docs/kpi_dictionary.md)

## 9. Questions your teacher may ask

### “Why use both a database and a vector database?”

PostgreSQL stores structured facts such as orders, item amounts, and dates. Qdrant stores
policy-document chunks for similarity search. SQL is suited to counts and calculations;
document retrieval is suited to finding relevant passages in policy text.

### “How do you stop the model changing the database?”

The assistant refuses explicit write requests, the SQL validator accepts only approved
read-only query shapes, and the database account is restricted to `SELECT`. The query is also
limited by row count and execution time.

### “How do you reduce unsupported policy answers?”

The system retrieves policy passages, supplies those passages as answer context, requires
citations to retrieved chunk IDs, and abstains when it cannot find evidence or the model says
the policy does not cover the question.

### “What does ‘hybrid’ mean here?”

There are two related uses of the word. A **hybrid support route** combines one order's database
facts with policy rules. **Hybrid retrieval** combines embedding-based semantic search with
BM25 keyword search.

### “Is it a production customer-support bot?”

No. It is a local capstone prototype using historical data and simulated policy documents. It
has no authentication and must not be exposed as a public service or used to make real
customer decisions.

### “What would you improve next?”

1. Run a fresh held-out SQL and support evaluation, then analyze failures.
2. Improve strict SQL result matching and add questions for edge cases.
3. Add authentication, deployment hardening, monitoring, and rate limiting before any public
   deployment.
4. Improve frontend error handling and accessibility based on teacher/user feedback.
5. Keep real policy documents separate from simulated examples and require an authorized
   review before any real-world use.

## 10. Helpful project files

- [Main README](./README.md) — installation, setup, run commands, and repository map.
- [React frontend](./frontend-react/) — primary dashboard and user interface.
- [FastAPI adapter](./backend/api/app.py) — routes used by React.
- [Assistant router](./backend/assistant/router.py) — question categories and routing rules.
- [Assistant workflow](./backend/assistant/assistant.py) — order, policy, SQL, and hybrid flows.
- [SQL agent](./backend/sql_agent/agent.py) — schema-aware text-to-SQL workflow.
- [SQL validator](./backend/sql_agent/validator.py) — SQL safety rules.
- [SQL executor](./backend/sql_agent/executor.py) — read-only database execution and limits.
- [MCP tools](./backend/mcp_server/server.py) — exposed database and policy capabilities.
- [Policy answer flow](./backend/rag/answer.py) — grounded answers, citations, and abstentions.
- [Policy retriever](./backend/rag/retriever.py) — dense and BM25-backed Qdrant search.
- [Database KPI views](./backend/db/schema_core.sql) — core tables and business views.
- [Python tests](./tests/) — automated project checks.

## Final reminder

Start the services before the presentation, verify `/api/health`, and use the React URL printed
by Vite. Explain what the project does, show one BI question and one cited support example, and
be transparent that the data and policies are simulated/historical and that held-out evaluation
is still future work.
