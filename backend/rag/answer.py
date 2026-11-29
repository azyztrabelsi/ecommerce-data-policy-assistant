"""Answer policy questions with citations, or abstain.

Run from the project root:
    python -m backend.rag.answer
"""
import os
import time
from itertools import zip_longest

from dotenv import load_dotenv
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

from backend.rag.retriever import search_policies

load_dotenv()

MODEL = "openai/gpt-oss-20b"

# Only removes clearly off-topic questions. Measured similarities of the best chunk:
#   off-topic probes   <= 0.18  (France 0.07, cake 0.01, iPhones 0.18)
#   paraphrased in-domain >= 0.30  (PayPal 0.30, package never arrived 0.44)
# Near-domain questions that are not covered (shipping 0.32, warranty 0.37) sit in the
# same range as covered ones, so the LLM and the citation check decide those.
# The check always uses the ORIGINAL question, never the rewritten one.
SIMILARITY_THRESHOLD = 0.25

NOT_FOUND = "I could not find this in the policy documents."


class PolicyAnswer(BaseModel):
    answerable: bool = Field(
        description="True only if the passages contain the information needed to answer"
    )
    answer: str = Field(
        description="Short answer based only on the passages. If answerable is false, "
                    "say that the policies do not cover the question."
    )
    sources: list[str] = Field(
        description="chunk_id of every passage used, copied exactly, without square "
                    "brackets, for example POL-REFUND-001-CH-006. "
                    "Empty only if answerable is false."
    )


llm = ChatGroq(
    groq_api_key=os.getenv("GROQ_API_KEY"),
    model_name=MODEL,
    temperature=0,
)

# 1. Query rewriting: customers do not use the vocabulary of the policies

rewrite_prompt = ChatPromptTemplate.from_template(
    '''
    Rewrite the customer question as a short search query for a database of
    e-commerce customer-support policies (refund, return, cancellation, delivery,
    payment, FAQ).
    Use the vocabulary of such policies, for example: order status, delivery,
    estimated delivery date, delay, refund, return, cancellation, payment method.
    Keep every detail of the question (numbers, days, payment types).
    Return only the query, nothing else.

    question:
    {question}
    '''
)

rewrite_chain = rewrite_prompt | llm | StrOutputParser()

# 2. Grounded answer with citations

prompt = ChatPromptTemplate.from_template(
    '''
    You are a customer support assistant.
    Answer the question using ONLY the policy passages below.
    These policies are simulated capstone material, not real company policies.

    Rules:
    - If the passages do not contain the information needed, set answerable to false
      and say the policies do not cover it. Do not guess.
    - If the passages give rules that depend on a condition the customer did not state
      (for example a number of days), answerable is true: explain each rule and the
      condition it depends on.
    - Keep the answer short and specific (numbers, days, conditions).
    - Do not add facts, steps or consequences that are not written in the passages.
    - In sources, list the chunk_id of every passage you used, copied exactly and
      without the square brackets. Never leave sources empty when answerable is true.

    question:
    {question}

    policy passages (each starts with its chunk_id in square brackets):
    {context}
    '''
)

# Two ways to get a structured answer from Groq. Tool calling is the course pattern;
# json_schema is the fallback (Groq's structured-output API, no tool call involved).
chains = [("function_calling", prompt | llm.with_structured_output(PolicyAnswer))]
try:
    chains.append(
        ("json_schema",
         prompt | llm.with_structured_output(PolicyAnswer, method="json_schema"))
    )
except Exception:
    pass   # older langchain-groq without json_schema: tool calling only


# 3. Helpers

def invoke_with_fallback(inputs, rounds=2):
    """Try each structured-output method in turn and return (output, method).

    At temperature 0 the model is deterministic: when tool calling fails with a malformed
    tool name, repeating the same call fails the same way. So the retry switches method.
    """
    last_error = None
    for _ in range(rounds):
        for method, chain in chains:
            try:
                return chain.invoke(inputs), method
            except Exception as e:
                last_error = e
                time.sleep(1.5)
    raise last_error


def rewrite_query(question):
    """Rewrite the question in policy vocabulary. Falls back to the original on any error."""
    try:
        rewritten = rewrite_chain.invoke({"question": question}).strip().strip('"')
        return rewritten or question
    except Exception:
        return question


def merge_passages(first, second, limit):
    """Interleave two ranked lists (rank 1 of each first), without duplicates."""
    merged, seen = [], set()
    for a, b in zip_longest(first, second):
        for passage in (a, b):
            if passage and passage["chunk_id"] not in seen:
                seen.add(passage["chunk_id"])
                merged.append(passage)
    return merged[:limit]


def match_sources(sources, by_id):
    """Map the model's source strings to retrieved chunks.

    Tolerates brackets, quotes or extra text around an ID. An ID that was not
    retrieved never matches, so invented citations are dropped.
    """
    matched = []
    for source in sources:
        for chunk_id in by_id:
            if chunk_id in source and chunk_id not in matched:
                matched.append(chunk_id)
    return [by_id[chunk_id] for chunk_id in matched]


def abstain(question, reason, best_similarity=None, **extra):
    return {
        "question": question,
        "answerable": False,
        "answer": NOT_FOUND,
        "citations": [],
        "reason": reason,
        "best_similarity": best_similarity,
        **extra,
    }


# 4. The full flow

def answer_policy_question(question, k=5, category=None):
    retrieved = search_policies(question, k=k, category=category)
    best = retrieved["best_similarity"]

    # Layer 1: clearly off-topic, do not even call the LLM
    if not retrieved["passages"] or best < SIMILARITY_THRESHOLD:
        return abstain(question, "low_similarity", best)

    # Search again with the rewritten query and merge both result lists
    rewritten = rewrite_query(question)
    passages = retrieved["passages"]
    if rewritten.lower() != question.lower():
        extra = search_policies(rewritten, k=k, category=category)
        passages = merge_passages(passages, extra["passages"], limit=k + 3)

    context = "\n\n".join(f"[{p['chunk_id']}] {p['text']}" for p in passages)

    try:
        output, method = invoke_with_fallback({"question": question, "context": context})
    except Exception as e:
        return abstain(question, f"llm_error: {str(e)[:120]}", best, rewritten_query=rewritten)

    # Layer 2: the model says the passages do not answer the question
    if not output.answerable:
        return {**abstain(question, "not_covered", best, rewritten_query=rewritten,
                          method=method),
                "answer": output.answer}

    # Layer 3: the model must cite real retrieved chunks
    by_id = {p["chunk_id"]: p for p in passages}
    cited = match_sources(output.sources, by_id)
    if not cited:
        return abstain(
            question, "no_valid_citation", best, rewritten_query=rewritten,
            method=method, raw_answer=output.answer, raw_sources=output.sources,
        )

    return {
        "question": question,
        "answerable": True,
        "answer": output.answer,
        "citations": [
            {"chunk_id": p["chunk_id"], "label": p["citation"],
             "document_id": p["document_id"], "section": p["section"],
             "page_number": p["page_number"]}
            for p in cited
        ],
        "reason": None,
        "best_similarity": best,
        "rewritten_query": rewritten,
        "method": method,
    }


if __name__ == "__main__":
    print("Policy assistant (answers come from SIMULATED policies). /bye to quit")

    while True:
        question = input("\nQuestion: ")
        if question.lower() == "/bye":
            break

        result = answer_policy_question(question)
        if result.get("rewritten_query"):
            print("  [rewritten query]:", result["rewritten_query"])
        print("\nAI:", result["answer"])
        for c in result["citations"]:
            print("  source:", c["label"])
        if not result["answerable"]:
            print(f"  (abstained: {result['reason']}, best similarity {result['best_similarity']:.2f})")
        if result.get("raw_sources") is not None:
            print(f"  [debug] model answer: {result['raw_answer']}")
            print(f"  [debug] model sources: {result['raw_sources']}")