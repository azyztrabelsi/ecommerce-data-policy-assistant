"""Index the simulated policy PDFs into Qdrant (dense + BM25 hybrid).

Chunking follows the structure of the policies: one chunk per numbered
section ("6. Refund method and time"), with the document title and section
number added at the top of the chunk text so the embedding knows where it comes from.

- unchanged file (same SHA-256)   -> skipped
- known document, changed file    -> old chunks deleted, new ones indexed
- new document                    -> indexed

Run from the project root:
    python backend/rag/ingest.py            index new or changed files
    python backend/rag/ingest.py --preview  print the chunks, index nothing
    python backend/rag/ingest.py --rebuild  delete the collection, index everything again
"""
import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_qdrant import FastEmbedSparse, QdrantVectorStore, RetrievalMode
from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

from backend.rag.document_manager import UPLOAD_DIR, read_uploaded_metadata

load_dotenv()

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "policies"
PDF_DIR = Path("data/policies_pdf")
MAX_SECTION_CHARS = 900   # a section longer than this is split again

# Header fields printed on page 1 of every policy PDF
HEADER_FIELDS = {
    "document_id": "Document ID",
    "category": "Category",
    "version": "Version",
    "language": "Language",
    "source_label": "Source",
    "created_at": "Created",
    "updated_at": "Updated",
}

# A section heading is a line like "6. Refund method and time".
# Items like "6.2 Processing time" do not match because "." is followed by a digit.
HEADING = re.compile(r"^(\d+)\.\s+(\S.*)$", re.MULTILINE)
SECTION_SPLIT = re.compile(r"^(?=\d+\.\s+\S)", re.MULTILINE)
ITEM = re.compile(r"^(\d+\.\d+)\s", re.MULTILINE)

# Footer drawn on every page by build_policy_pdfs.py
FOOTER = re.compile(r"^.*SIMULATED capstone policy(\s+Page \d+)?\s*$")
PAGE_NUMBER = re.compile(r"^Page \d+$")


# 1. Helpers

def calculate_file_hash(file_path):
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as f:
        while chunk := f.read(8192):
            sha256.update(chunk)

    return sha256.hexdigest()


def clean_text(text):
    """Remove the page footer lines so they do not pollute the chunks."""
    lines = [
        line for line in text.splitlines()
        if not FOOTER.match(line.strip()) and not PAGE_NUMBER.match(line.strip())
    ]
    return "\n".join(lines).strip()


def parse_header(first_page_text, fallback_name):
    """Read the metadata header of page 1. Falls back to defaults for other PDFs."""
    meta = {}
    for key, label in HEADER_FIELDS.items():
        match = re.search(rf"^{label}:\s*(.+)$", first_page_text, re.MULTILINE)
        meta[key] = match.group(1).strip() if match else None

    lines = [line for line in first_page_text.splitlines() if line.strip()]
    meta["title"] = lines[0].strip() if lines else fallback_name
    meta["document_id"] = meta["document_id"] or fallback_name
    meta["version"] = meta["version"] or "unknown"
    meta["source_label"] = meta["source_label"] or "Uploaded document"
    return meta


def get_indexed_hash(client, document_id):
    """Return the file hash stored in Qdrant for this document, or None."""
    if not client.collection_exists(COLLECTION_NAME):
        return None

    points, _ = client.scroll(
        collection_name=COLLECTION_NAME,
        scroll_filter=Filter(must=[
            FieldCondition(key="metadata.document_id", match=MatchValue(value=document_id))
        ]),
        limit=1,
        with_payload=True,
    )
    return points[0].payload["metadata"]["file_hash"] if points else None


def delete_document(client, document_id):
    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=FilterSelector(filter=Filter(must=[
            FieldCondition(key="metadata.document_id", match=MatchValue(value=document_id))
        ])),
    )


# 2. Load one PDF and cut it into one chunk per section

def build_chunks(pages, meta, file_hash, source_file, splitter):
    chunks = []
    section, section_title = None, None   # carried over when a section continues on the next page

    for page_index, page in enumerate(pages):
        text = page.page_content

        # On page 1, drop the title block (metadata header): it is stored as metadata instead
        if page_index == 0:
            first_heading = HEADING.search(text)
            if first_heading:
                text = text[first_heading.start():]

        for block in SECTION_SPLIT.split(text):
            block = block.strip()
            if not block:
                continue

            heading = HEADING.match(block)
            if heading:
                section, section_title = heading.group(1), heading.group(2).strip()

            items = ITEM.findall(block)
            item_range = None
            if items:
                item_range = items[0] if len(items) == 1 else f"{items[0]}-{items[-1]}"

            parts = splitter.split_text(block) if len(block) > MAX_SECTION_CHARS else [block]

            for part in parts:
                prefix = f"{meta['title']} ({meta['document_id']})"
                if section:
                    prefix += f", section {section}"

                chunk_number = len(chunks) + 1
                chunks.append(Document(
                    page_content=f"{prefix}\n{part}",
                    metadata={
                        "source": page.metadata.get("source"),   # file path (PyPDFLoader key)
                        "page": page.metadata.get("page"),       # 0-based, as PyPDFLoader gives it
                        "page_number": page.metadata.get("page", 0) + 1,
                        **meta,
                        "section": section,
                        "section_title": section_title,
                        "items": item_range,
                        "chunk_id": f"{meta['document_id']}-CH-{chunk_number:03d}",
                        "file_hash": file_hash,
                        "source_file": source_file,
                        "is_simulated": meta["source_label"].lower().startswith("synthetic"),
                    },
                ))

    ids = [str(uuid.uuid5(uuid.NAMESPACE_URL, c.metadata["chunk_id"])) for c in chunks]
    return chunks, ids


def load_policy(pdf_path, file_hash, splitter, metadata_overrides=None):
    pages = PyPDFLoader(str(pdf_path)).load()
    if not pages:
        raise ValueError(f"No readable pages in {pdf_path.name}.")
    for page in pages:
        page.page_content = clean_text(page.page_content)

    meta = parse_header(pages[0].page_content, pdf_path.stem)
    if metadata_overrides:
        meta.update(metadata_overrides)
    return build_chunks(pages, meta, file_hash, str(pdf_path), splitter)


def policy_pdfs():
    """Return repository policies and app uploads in a stable order."""
    return sorted(
        [*PDF_DIR.glob("*.pdf"), *UPLOAD_DIR.glob("*.pdf")],
        key=lambda path: (path.parent.as_posix(), path.name.lower()),
    )


def metadata_for_pdf(pdf_path):
    if Path(pdf_path).parent.resolve() == UPLOAD_DIR.resolve():
        return read_uploaded_metadata(pdf_path)
    return None


def index_policy_pdf(pdf_path, metadata_overrides=None, client=None,
                     dense_embeddings=None, sparse_embeddings=None):
    """Index one policy PDF, replacing older chunks for the same document ID."""
    pdf_path = Path(pdf_path)
    metadata_overrides = metadata_overrides or metadata_for_pdf(pdf_path)
    file_hash = calculate_file_hash(pdf_path)
    if metadata_overrides:
        metadata_hash = json.dumps(metadata_overrides, sort_keys=True, ensure_ascii=False)
        file_hash = hashlib.sha256(f"{file_hash}:{metadata_hash}".encode("utf-8")).hexdigest()

    splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=80)
    chunks, ids = load_policy(
        pdf_path, file_hash, splitter, metadata_overrides=metadata_overrides
    )
    if not chunks:
        raise ValueError(f"No policy sections found in {pdf_path.name}.")

    required = ("document_id", "title", "category", "version", "source_label")
    missing = [key for key in required if not chunks[0].metadata.get(key)]
    if missing:
        raise ValueError(f"{pdf_path.name} is missing policy metadata: {', '.join(missing)}.")

    client = client or QdrantClient(url=QDRANT_URL)
    document_id = chunks[0].metadata["document_id"]
    indexed_hash = get_indexed_hash(client, document_id)
    if indexed_hash == file_hash:
        return {"status": "skipped", "document_id": document_id, "chunks": len(chunks)}

    if indexed_hash is not None:
        delete_document(client, document_id)

    dense_embeddings = dense_embeddings or HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    sparse_embeddings = sparse_embeddings or FastEmbedSparse(model_name="Qdrant/bm25")

    if client.collection_exists(COLLECTION_NAME):
        vector_store = QdrantVectorStore.from_existing_collection(
            embedding=dense_embeddings,
            sparse_embedding=sparse_embeddings,
            retrieval_mode=RetrievalMode.HYBRID,
            url=QDRANT_URL,
            collection_name=COLLECTION_NAME,
        )
        vector_store.add_documents(chunks, ids=ids)
    else:
        QdrantVectorStore.from_documents(
            documents=chunks,
            embedding=dense_embeddings,
            sparse_embedding=sparse_embeddings,
            retrieval_mode=RetrievalMode.HYBRID,
            url=QDRANT_URL,
            collection_name=COLLECTION_NAME,
            ids=ids,
        )

    return {"status": "indexed", "document_id": document_id, "chunks": len(chunks)}


# 3. Main

def main():
    preview = "--preview" in sys.argv
    rebuild = "--rebuild" in sys.argv

    splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=80)

    if preview:
        for pdf_path in policy_pdfs():
            file_hash = calculate_file_hash(pdf_path)
            overrides = metadata_for_pdf(pdf_path)
            if overrides:
                file_hash = hashlib.sha256(
                    f"{file_hash}:{json.dumps(overrides, sort_keys=True, ensure_ascii=False)}"
                    .encode("utf-8")
                ).hexdigest()
            chunks, _ = load_policy(
                pdf_path, file_hash, splitter, metadata_overrides=overrides
            )
            print(f"\n=== {pdf_path.name}: {len(chunks)} chunks")
            for c in chunks:
                m = c.metadata
                print(f"{m['chunk_id']} | page {m['page_number']} | section {m['section']} "
                      f"({m['section_title']}) | items {m['items']} | {len(c.page_content)} chars")
        return

    dense_embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

    client = QdrantClient(url=QDRANT_URL)

    if rebuild and client.collection_exists(COLLECTION_NAME):
        client.delete_collection(COLLECTION_NAME)
        print(f"Deleted collection '{COLLECTION_NAME}'")

    for pdf_path in policy_pdfs():
        overrides = metadata_for_pdf(pdf_path)
        result = index_policy_pdf(
            pdf_path,
            metadata_overrides=overrides,
            client=client,
            dense_embeddings=dense_embeddings,
            sparse_embeddings=sparse_embeddings,
        )
        if result["status"] == "skipped":
            print(f"Skipping already indexed: {pdf_path.name}")
        else:
            print(f"Indexed {result['document_id']}: {result['chunks']} chunks")

    print(f"\nTotal chunks in '{COLLECTION_NAME}': {client.count(COLLECTION_NAME).count}")


if __name__ == "__main__":
    main()