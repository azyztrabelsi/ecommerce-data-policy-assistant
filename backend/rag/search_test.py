"""Quick retrieval check: ask a question, print the top chunks with their citations."""
import os

from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_qdrant import FastEmbedSparse, QdrantVectorStore, RetrievalMode

load_dotenv()

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "policies"

dense_embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)
sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

vector_store = QdrantVectorStore.from_existing_collection(
    embedding=dense_embeddings,
    sparse_embedding=sparse_embeddings,
    retrieval_mode=RetrievalMode.HYBRID,
    url=QDRANT_URL,
    collection_name=COLLECTION_NAME,
)


def citation(doc):
    m = doc.metadata
    section = f", section {m['section']}" if m.get("section") else ""
    return f"{m['title']} v{m['version']} ({m['document_id']}), page {m['page_number']}{section}"


while True:
    question = input("\nQuestion (/bye to quit): ")
    if question.lower() == "/bye":
        break

    results = vector_store.similarity_search_with_score(question, k=5)

    for rank, (doc, score) in enumerate(results, start=1):
        print(f"\n--- {rank} | score {score:.3f} | {doc.metadata['chunk_id']}")
        print("Citation:", citation(doc))
        print(doc.page_content[:300].replace("\n", " "))