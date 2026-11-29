"""Run probe questions against the policies collection and print a compact table.

In-domain questions have labelled relevant chunks (any of them counts as a hit).
Out-of-domain questions have none: they show how similar unrelated questions look.
"""
import os

from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_qdrant import FastEmbedSparse, QdrantVectorStore, RetrievalMode

load_dotenv()

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "policies"
K = 5

IN_DOMAIN = {
    "How long does a refund take for boleto?":
        {"POL-REFUND-001-CH-006", "POL-FAQ-001-CH-001"},
    "Can I cancel an order that is already shipped?":
        {"POL-CANCEL-001-CH-001"},
    "How many installments can I choose?":
        {"POL-PAYMENT-001-CH-002"},
    "What does the status unavailable mean?":
        {"POL-FAQ-001-CH-002", "POL-DELIVERY-001-CH-002"},
    "What is the return window for a defective item?":
        {"POL-RETURN-001-CH-001", "POL-FAQ-001-CH-004"},
    "When is the freight value refunded?":
        {"POL-REFUND-001-CH-005", "POL-DELIVERY-001-CH-004"},
    "How many delivery attempts does the carrier make?":
        {"POL-DELIVERY-001-CH-005"},
    "What happens to an unpaid boleto?":
        {"POL-PAYMENT-001-CH-003", "POL-CANCEL-001-CH-003"},
    "Can I change the delivery address after ordering?":
        {"POL-FAQ-001-CH-005"},
    "Who handles a case the agent cannot resolve?":
        {"POL-FAQ-001-CH-006", "POL-REFUND-001-CH-007"},
}

OUT_OF_DOMAIN = [
    "What is the capital of France?",
    "How do I bake a chocolate cake?",
    "What is the CEO's salary?",
    "Do you sell iPhones?",
    "Who won the football world cup?",
]

dense_embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)
sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

stores = {
    mode: QdrantVectorStore.from_existing_collection(
        embedding=dense_embeddings,
        sparse_embedding=sparse_embeddings,
        retrieval_mode=mode,
        url=QDRANT_URL,
        collection_name=COLLECTION_NAME,
    )
    for mode in [RetrievalMode.DENSE, RetrievalMode.HYBRID]
}


def probe(question):
    hybrid = stores[RetrievalMode.HYBRID].similarity_search(question, k=K)
    ids = [doc.metadata["chunk_id"] for doc in hybrid]
    best_doc, best_score = stores[RetrievalMode.DENSE].similarity_search_with_score(question, k=1)[0]
    return ids, best_doc.metadata["chunk_id"], best_score


print(f"{'#':>2}  {'rank':>4}  {'dense':>5}  {'hybrid top-1':<24} question")

ranks = []
in_scores = []
for number, (question, expected) in enumerate(IN_DOMAIN.items(), start=1):
    ids, _, score = probe(question)
    rank = next((i for i, chunk_id in enumerate(ids, start=1) if chunk_id in expected), None)
    ranks.append(rank)
    in_scores.append(score)
    print(f"{number:>2}  {str(rank or '-'):>4}  {score:5.3f}  {ids[0]:<24} {question}")

out_scores = []
for number, question in enumerate(OUT_OF_DOMAIN, start=len(IN_DOMAIN) + 1):
    ids, _, score = probe(question)
    out_scores.append(score)
    print(f"{number:>2}  {'n/a':>4}  {score:5.3f}  {ids[0]:<24} {question}")

hits = sum(1 for r in ranks if r)
mrr = sum(1 / r for r in ranks if r) / len(ranks)
print(f"\nIn-domain: hit@{K} = {hits}/{len(ranks)}, rank-1 = {sum(1 for r in ranks if r == 1)}/{len(ranks)}, MRR = {mrr:.3f}")
print(f"Dense similarity: lowest in-domain = {min(in_scores):.3f}, highest out-of-domain = {max(out_scores):.3f}")