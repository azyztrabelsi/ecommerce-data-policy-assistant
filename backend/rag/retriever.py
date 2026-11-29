"""Policy retrieval, shared by the answer chain and (later) the search_policies MCP tool."""
import os

from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_qdrant import FastEmbedSparse, QdrantVectorStore, RetrievalMode
from qdrant_client.models import FieldCondition, Filter, MatchValue

load_dotenv()

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "policies"

dense_embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)
sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")


def _open_store(mode):
    return QdrantVectorStore.from_existing_collection(
        embedding=dense_embeddings,
        sparse_embedding=sparse_embeddings,
        retrieval_mode=mode,
        url=QDRANT_URL,
        collection_name=COLLECTION_NAME,
    )


# Two views of the same collection:
# - hybrid (dense + BM25) decides WHICH passages come back and in what order
# - dense gives a real cosine similarity, used to decide whether to answer at all
hybrid_store = _open_store(RetrievalMode.HYBRID)
dense_store = _open_store(RetrievalMode.DENSE)


def make_citation(metadata):
    """One readable citation label built from the chunk metadata."""
    label = f"{metadata['title']} v{metadata['version']}"
    if metadata.get("section"):
        label += f", section {metadata['section']} ({metadata['section_title']})"
    label += f", page {metadata['page_number']}"
    return label


def search_policies(query, k=5, category=None):
    """Return the top-k passages and the best dense similarity for the query.

    category: optional metadata filter, e.g. "Refund" or "Delivery".
    """
    flt = None
    if category:
        flt = Filter(must=[
            FieldCondition(key="metadata.category", match=MatchValue(value=category))
        ])

    documents = hybrid_store.similarity_search(query, k=k, filter=flt)
    scored = dense_store.similarity_search_with_score(query, k=1, filter=flt)
    best_similarity = scored[0][1] if scored else 0.0

    passages = []
    for doc in documents:
        m = doc.metadata
        passages.append({
            "chunk_id": m["chunk_id"],
            "text": doc.page_content,
            "document_id": m["document_id"],
            "title": m["title"],
            "category": m["category"],
            "version": m["version"],
            "section": m.get("section"),
            "section_title": m.get("section_title"),
            "page_number": m["page_number"],
            "source_label": m["source_label"],
            "citation": make_citation(m),
        })

    return {"best_similarity": best_similarity, "passages": passages}