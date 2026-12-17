"""Safe local storage and metadata validation for uploaded policy PDFs."""
import json
import re
from pathlib import Path

UPLOAD_DIR = Path("data/policies_uploaded")
ALLOWED_CATEGORIES = {"Refund", "Return", "Delivery", "Cancellation", "Payment", "FAQ"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
DOCUMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def validate_metadata(document_id, title, category, version):
    document_id = (document_id or "").strip()
    title = (title or "").strip()
    category = (category or "").strip()
    version = (version or "").strip()

    if not DOCUMENT_ID.fullmatch(document_id):
        raise ValueError("Document ID must be 1-64 letters, digits, underscores, or hyphens.")
    if not title or len(title) > 200:
        raise ValueError("Title must contain 1-200 characters.")
    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"Category must be one of: {', '.join(sorted(ALLOWED_CATEGORIES))}.")
    if not version or len(version) > 32:
        raise ValueError("Version must contain 1-32 characters.")

    return {
        "document_id": document_id,
        "title": title,
        "category": category,
        "version": version,
        "source_label": "Synthetic capstone policy",
    }


def save_uploaded_pdf(content, document_id, title, category, version, upload_dir=UPLOAD_DIR):
    """Validate and persist a PDF and its metadata sidecar under a fixed local directory."""
    metadata = validate_metadata(document_id, title, category, version)
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("PDF must be between 1 byte and 20 MB.")
    if b"%PDF-" not in content[:1024]:
        raise ValueError("The uploaded file does not have a valid PDF header.")

    upload_dir = Path(upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = upload_dir / f"{metadata['document_id']}.pdf"
    metadata_path = pdf_path.with_suffix(".json")
    pdf_temp = pdf_path.with_suffix(".pdf.tmp")
    metadata_temp = metadata_path.with_suffix(".json.tmp")

    try:
        pdf_temp.write_bytes(content)
        metadata_temp.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        pdf_temp.replace(pdf_path)
        metadata_temp.replace(metadata_path)
    finally:
        pdf_temp.unlink(missing_ok=True)
        metadata_temp.unlink(missing_ok=True)

    return pdf_path, metadata


def read_uploaded_metadata(pdf_path, upload_dir=UPLOAD_DIR):
    """Read and validate the metadata sidecar for an app-uploaded PDF."""
    pdf_path = Path(pdf_path)
    if pdf_path.parent.resolve() != Path(upload_dir).resolve():
        return None

    sidecar = pdf_path.with_suffix(".json")
    if not sidecar.is_file():
        raise ValueError(f"Missing metadata sidecar for uploaded PDF: {pdf_path.name}")
    raw = json.loads(sidecar.read_text(encoding="utf-8"))
    return validate_metadata(
        raw.get("document_id"), raw.get("title"), raw.get("category"), raw.get("version")
    )
