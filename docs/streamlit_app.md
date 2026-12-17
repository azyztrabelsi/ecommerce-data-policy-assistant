# Local web interface

The Streamlit app provides an assistant chat and a policy-document upload page.

## Start the services

Run these commands from the repository root:

```powershell
docker compose up -d qdrant
python -m backend.rag.ingest
streamlit run frontend/app.py
```

The chat needs a Groq `GROQ_API_KEY` and the read-only database URL configured in
`.env`. `SQL_MODEL` is used by the SQL agent and, by default, the router and policy
answer model. Set `ROUTER_MODEL` or `ANSWER_MODEL` only if you want to override
those defaults. Policy retrieval and uploads also need Qdrant running. The app stores
uploaded PDFs and their metadata under `data/policies_uploaded/`; that local upload
directory is excluded from Git. Uploaded documents must be simulated capstone policies.

The Documents tab validates the PDF and metadata, saves the file, and indexes it
with the existing section-based ingestion pipeline. If indexing fails, the saved
PDF remains available locally so it can be retried.

## Lateness field change

The database view now exposes `v_order_summary.days_after_estimate`, which measures
actual delivery date minus estimated delivery date. `delivery_days` remains the
purchase-to-delivery duration and must not be used to calculate lateness.

The existing local view still needs the new column. Use
`backend/db/migrations/001_add_days_after_estimate.sql` as a schema-owner/admin,
after reviewing it. It only replaces the view and does not reload or rewrite data.
Do not use the full `backend/db/load_olist.py` loader for this update: it rebuilds
staging and core tables.
