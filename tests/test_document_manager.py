import json
from io import BytesIO

import pytest
from langchain_text_splitters import RecursiveCharacterTextSplitter
from reportlab.pdfgen import canvas

from backend.rag.document_manager import read_uploaded_metadata, save_uploaded_pdf
from backend.rag.ingest import load_policy


def test_uploaded_pdf_and_metadata_are_saved_under_the_document_id(tmp_path):
    pdf_path, metadata = save_uploaded_pdf(
        b"%PDF-1.7\nsynthetic test document",
        document_id="POL-TEST-001",
        title="Test Return Policy",
        category="Return",
        version="2.0",
        upload_dir=tmp_path,
    )

    assert pdf_path == tmp_path / "POL-TEST-001.pdf"
    assert pdf_path.read_bytes().startswith(b"%PDF-")
    assert read_uploaded_metadata(pdf_path, upload_dir=tmp_path) == metadata
    assert json.loads(pdf_path.with_suffix(".json").read_text(encoding="utf-8")) == metadata


@pytest.mark.parametrize("document_id", ["../outside", "bad/id", ""])
def test_upload_rejects_unsafe_document_ids(tmp_path, document_id):
    with pytest.raises(ValueError, match="Document ID"):
        save_uploaded_pdf(
            b"%PDF-1.7\ntest",
            document_id=document_id,
            title="A policy",
            category="FAQ",
            version="1.0",
            upload_dir=tmp_path,
        )


def test_upload_rejects_non_pdf_content(tmp_path):
    with pytest.raises(ValueError, match="PDF header"):
        save_uploaded_pdf(
            b"not a PDF",
            document_id="POL-TEST-001",
            title="A policy",
            category="FAQ",
            version="1.0",
            upload_dir=tmp_path,
        )


def test_upload_rejects_unknown_categories(tmp_path):
    with pytest.raises(ValueError, match="Category"):
        save_uploaded_pdf(
            b"%PDF-1.7\ntest",
            document_id="POL-TEST-001",
            title="A policy",
            category="Shipping",
            version="1.0",
            upload_dir=tmp_path,
        )


def test_uploaded_metadata_is_used_when_policy_chunks_are_built(tmp_path):
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 750, "1. Return window")
    pdf.drawString(72, 725, "Customers may return eligible items within 30 days.")
    pdf.save()

    pdf_path, metadata = save_uploaded_pdf(
        buffer.getvalue(),
        document_id="POL-TEST-002",
        title="Uploaded Return Policy",
        category="Return",
        version="1.0",
        upload_dir=tmp_path,
    )
    chunks, _ = load_policy(
        pdf_path,
        "test-hash",
        RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=80),
        metadata_overrides=metadata,
    )

    assert len(chunks) == 1
    assert chunks[0].metadata["document_id"] == "POL-TEST-002"
    assert chunks[0].metadata["category"] == "Return"
    assert chunks[0].metadata["is_simulated"] is True
