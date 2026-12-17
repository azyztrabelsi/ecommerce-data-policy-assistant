"""Local Streamlit interface for the e-commerce data and policy assistant."""
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.assistant.assistant import Assistant
from backend.mcp_server.client import MCPToolClient
from backend.rag.document_manager import UPLOAD_DIR, save_uploaded_pdf

POLICY_PDF_DIR = PROJECT_ROOT / "data" / "policies_pdf"
UPLOAD_PDF_DIR = PROJECT_ROOT / UPLOAD_DIR

st.set_page_config(page_title="E-commerce Data & Policy Assistant", layout="wide")
st.title("E-commerce Data & Policy Assistant")
st.caption("Historical Olist data (2016-2018) and simulated capstone policies.")


def _show_result(result):
    st.caption(f"Route: {result.get('route', 'unknown')} · Status: {result.get('status', 'unknown')}")
    st.write(result.get("answer") or "No answer was returned.")

    rows = result.get("rows") or []
    columns = result.get("columns") or []
    if rows and columns:
        frame = pd.DataFrame(rows, columns=columns)
        st.dataframe(frame, use_container_width=True, hide_index=True)

        numeric_columns = list(frame.select_dtypes(include="number").columns)
        if len(frame) > 1 and numeric_columns:
            category_columns = [column for column in frame.columns if column not in numeric_columns]
            if category_columns:
                chart = frame.set_index(category_columns[0])[numeric_columns]
            else:
                chart = frame[numeric_columns].reset_index(names="row")
                chart = chart.set_index("row")
            st.bar_chart(chart)

    order = result.get("order")
    citations = result.get("citations") or []
    if order or citations:
        facts_column, sources_column = st.columns(2)
        with facts_column:
            if order:
                st.markdown("**Order facts**")
                st.json(order)
        with sources_column:
            if citations:
                st.markdown("**Policy sources**")
                for citation in citations:
                    st.markdown(f"- {citation.get('label', citation.get('chunk_id', 'Source'))}")

    sql = result.get("sql")
    if sql:
        with st.expander("SQL used"):
            st.code(sql, language="sql")
            st.caption(f"{result.get('attempts', 0)} attempt(s)")


def _render_assistant():
    if "messages" not in st.session_state:
        st.session_state.messages = []

    prompt = st.chat_input("Ask about orders, business metrics, or policy documents")
    if prompt:
        with st.spinner("Routing your question and gathering evidence..."):
            try:
                with MCPToolClient() as tools:
                    result = Assistant(tools).ask(prompt)
            except (OSError, RuntimeError, ValueError) as error:
                result = {
                    "route": "error",
                    "status": "failed",
                    "answer": f"The assistant could not start: {error}",
                }
        st.session_state.messages.append({"role": "user", "content": prompt})
        st.session_state.messages.append({"role": "assistant", "result": result})

    if not st.session_state.messages:
        st.info(
            "Try a business question, a policy question, or an order question with its "
            "32-character order ID."
        )

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.write(message["content"])
            else:
                _show_result(message["result"])


def _render_documents():
    st.subheader("Policy document management")
    st.caption(
        "Upload simulated capstone policy PDFs only. Files and metadata stay on this "
        "machine; indexing requires the local Qdrant service."
    )

    with st.form("policy_upload_form", clear_on_submit=False):
        uploaded = st.file_uploader("Policy PDF", type=["pdf"])
        document_id = st.text_input("Document ID", placeholder="POL-RETURNS-002")
        title = st.text_input("Document title")
        category = st.selectbox(
            "Category", ["Refund", "Return", "Delivery", "Cancellation", "Payment", "FAQ"]
        )
        version = st.text_input("Version", value="1.0")
        submitted = st.form_submit_button("Save and index PDF")

    if submitted:
        if uploaded is None:
            st.error("Choose a PDF before submitting.")
        else:
            try:
                pdf_path, metadata = save_uploaded_pdf(
                    uploaded.getvalue(),
                    document_id=document_id,
                    title=title,
                    category=category,
                    version=version,
                    upload_dir=UPLOAD_PDF_DIR,
                )
                from backend.rag.ingest import index_policy_pdf

                with st.spinner("Extracting, chunking, and indexing the PDF..."):
                    indexed = index_policy_pdf(pdf_path, metadata_overrides=metadata)
                st.success(
                    f"{indexed['status'].capitalize()} {indexed['document_id']} "
                    f"({indexed['chunks']} section chunk(s))."
                )
            except (OSError, RuntimeError, ValueError) as error:
                st.error(f"Could not save or index the PDF: {error}")

    st.markdown("**Local policy PDFs**")
    pdf_paths = sorted(
        [*POLICY_PDF_DIR.glob("*.pdf"), *UPLOAD_PDF_DIR.glob("*.pdf")],
        key=lambda path: path.name.lower(),
    )
    if pdf_paths:
        st.dataframe(
            pd.DataFrame([
                {
                    "File": path.name,
                    "Source": "Uploaded" if path.parent == UPLOAD_PDF_DIR else "Project",
                }
                for path in pdf_paths
            ]),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No policy PDFs are available locally yet.")


assistant_tab, documents_tab = st.tabs(["Assistant", "Documents"])
with assistant_tab:
    _render_assistant()
with documents_tab:
    _render_documents()
