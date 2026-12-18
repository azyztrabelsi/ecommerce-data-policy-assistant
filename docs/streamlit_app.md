# Local web interfaces

The primary analytics and customer-support interface is the React dashboard in
`frontend-react/`. The Streamlit app remains available as a fallback and provides the
policy-document upload page.

## React dashboard

Install the API dependency and frontend packages once:

```powershell
python -m pip install -r requirements-api.txt
npm --prefix frontend-react install
```

Start the services in separate terminals from the repository root:

```powershell
docker compose up -d qdrant
python -m backend.rag.ingest
python -m uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
```

```powershell
npm --prefix frontend-react run dev
```

Open the Vite URL (normally `http://localhost:5173`). The local API is documented at
`http://127.0.0.1:8000/docs`.

The API and support chat need a Groq `GROQ_API_KEY` and the read-only database URL configured
in `.env`. Policy retrieval also needs Qdrant running with the policies collection indexed.

## Streamlit fallback and document management

```powershell
streamlit run frontend/app.py
```

The Streamlit app provides the original assistant and a Documents tab. The Documents tab
validates the PDF and metadata, saves the file, and indexes it with the existing section-based
ingestion pipeline. Uploaded PDFs and metadata stay under `data/policies_uploaded/`, which is
excluded from Git. If indexing fails, the saved PDF remains available locally so it can be
retried. Uploaded documents must be simulated capstone policies.

## Lateness field change

The database view now exposes `v_order_summary.days_after_estimate`, which measures
actual delivery date minus estimated delivery date. `delivery_days` remains the
purchase-to-delivery duration and must not be used to calculate lateness.

The existing local view still needs the new column. Use
`backend/db/migrations/001_add_days_after_estimate.sql` as a schema-owner/admin,
after reviewing it. It only replaces the view and does not reload or rewrite data.
Do not use the full `backend/db/load_olist.py` loader for this update: it rebuilds
staging and core tables.
