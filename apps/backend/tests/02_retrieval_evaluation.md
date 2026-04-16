# RAG Evaluation — Retrieval Quality

---

## Overview

The retrieval component is the first place the RAG pipeline can fail. A perfect LLM cannot compensate for a bad retriever — if the wrong chunks come back, the answer will be wrong regardless of generation quality.

**Retrieval evaluation answers:** Did we find the right information?

```
[User Query]
     │
     ▼
[Query Processing] ──► [Vector Search] ──► [Reranker] ──► [Top-K Chunks]
                                                                  │
                              ◄───────────────────────────────────┘
                              Evaluate: Are these chunks relevant?
```

This document covers evaluation of every component in the retrieval path. For generation-side evaluation see `02_generation_evaluation.md`.

---

## Context Relevance (The Core Retrieval Metric)

### Core Concept

**Context Relevance** measures whether the retrieved chunks actually contain the information needed to answer the query. It is a property of the `(query, retrieved_chunks)` pair — independent of what the LLM does with those chunks.

> **Analogy:** Before grading an essay, check that the student was given the right reference materials. If the library handed them the wrong books, the essay was doomed before it started.

### Scoring

**Without ground truth (LLM-as-a-Judge):**

```
SYSTEM: You are evaluating a RAG retriever.

USER:
## Query
{query}

## Retrieved Chunks
{chunks}

Does the retrieved context contain the information needed to answer the query?

Score 1–5:
5 = context directly and completely answers the query
4 = context contains the answer but requires minor inference
3 = context is related but incomplete — partial answer only
2 = context is tangentially related but insufficient
1 = context is irrelevant — retriever failure

Score: [1–5]
Reasoning: [one sentence]
```

**With ground truth (precision/recall):**

| Metric | Formula | What It Measures |
|---|---|---|
| **Precision@K** | Relevant chunks in top-K / K | Are the returned chunks actually relevant? (avoids noise) |
| **Recall@K** | Relevant chunks in top-K / total relevant | Did we find all the important chunks? (avoids gaps) |
| **MRR** | Mean Reciprocal Rank | Is the best chunk ranked first? |
| **NDCG@K** | Normalized Discounted Cumulative Gain | Is the ranking order correct? |

**Which to use:**
- Use **Precision@K** when context window is constrained — you can only use a few chunks, so every one must count
- Use **Recall@K** when missing information is more dangerous than noise (e.g., medical, legal)
- Use **MRR** when the top-1 result dominates (e.g., FAQ-style retrieval)

---

## Embedding Model Evaluation

### Core Concept

The embedding model determines whether semantically similar texts map to nearby vectors. A degraded or mismatched embedding model is the root cause of low Context Relevance that cannot be fixed by tuning `top_k`.

### How to Evaluate

**Benchmark on your domain data — not just MTEB:**

General benchmarks (MTEB, BEIR) measure general semantic similarity. Your domain may have terminology, jargon, or entity patterns that general models handle poorly. Always validate on in-domain pairs.

**Construct an evaluation set of (query, positive_chunk, negative_chunk) triples:**

```
Query:           "What is the cancellation fee for premium plans?"
Positive chunk:  "Premium subscribers incur a $25 fee if cancelled within 30 days."
Negative chunk:  "Free plan users can cancel anytime without penalty."
```

**Metrics:**

| Metric | Description |
|---|---|
| **Cosine similarity gap** | `sim(query, positive) - sim(query, negative)` — larger is better |
| **Top-1 accuracy** | % of queries where the positive chunk ranks #1 |
| **Top-K accuracy** | % of queries where the positive chunk appears in top-K |

**Signs your embedding model is failing:**
- Queries with domain-specific terminology return unrelated chunks
- Paraphrased queries return completely different results (low consistency)
- Cosine similarity gap < 0.1 on your evaluation triples

---

## Chunking Strategy Evaluation

### Core Concept

Chunking determines the granularity of what gets retrieved. A chunk that is too large dilutes relevance with unrelated content; a chunk too small loses the context needed to answer multi-sentence questions.

**The chunking evaluation question:** Given the query, does the retrieved chunk contain *exactly* the information needed — no more, no less?

### Evaluation Approach

**Chunk Attribution Score:** After retrieval, check what fraction of each returned chunk is actually used in the final answer.

```
Chunk:   "Our return policy is 30 days. We ship to 50 countries.
          Premium members get free shipping. Refunds take 5–7 days."

Query:   "How long do refunds take?"
Answer:  "Refunds take 5–7 days."

Attribution: 1 sentence used out of 4 → 25% utilization
             → This chunk is over-sized for this query type
```

Low attribution consistently → chunks too large (use smaller chunks or semantic splitting)
High attribution + missing info → chunks too small or boundary cut key sentences

**Diagnostic table:**

| Symptom | Chunk Size Issue | Fix |
|---|---|---|
| Answer is correct but citations are massive | Chunks too large | Reduce chunk size or use sliding window |
| Answer is missing key sentences | Chunks split mid-thought | Use semantic/sentence-aware splitting |
| Multi-hop queries always fail | Chunks too small, no cross-reference | Increase overlap or use parent-child chunking |
| Retrieval fast but low precision | Fixed-size chunks ignore structure | Switch to structural chunking (headers, sections) |

---

## Reranker Evaluation

### Core Concept

The reranker takes the top-K candidates from the vector search and reorders them. It is the "second opinion" step that catches cases where the bi-encoder (embedding model) ranked a less relevant chunk above a more relevant one.

**Evaluate the reranker independently from the retriever** — a retriever that finds the right chunks but ranks them poorly is a different failure mode than a retriever that misses them entirely.

### Metrics

| Metric | Description | Target |
|---|---|---|
| **NDCG improvement** | NDCG@K after reranking vs. before | Should be higher after reranking |
| **Rank change on positives** | Average rank of known-correct chunks before vs. after | Positive chunks should move up |
| **Precision@1 improvement** | Does the top-1 result improve? | Key for single-answer use cases |
| **Latency cost** | Reranker adds latency — measure P95 | Must stay within SLA |

### Failure Modes

| Symptom | Likely Cause |
|---|---|
| Reranker makes precision worse | Reranker not trained on your domain |
| Reranker helps precision but top-1 still wrong | Vector search missing the right chunk entirely (not a reranker problem) |
| Latency spikes under load | Reranker cross-encoder too large for batch size; switch to smaller model |

---

## Diagnostic Decision Table

Use this to identify which retrieval component to investigate when Context Relevance drops:

| Symptom | Context Relevance | Likely Component | First Thing to Check |
|---|---|---|---|
| Totally unrelated chunks returned | Very Low | Embedding model or index corruption | Run cosine similarity spot check on a known positive pair |
| Partially related but incomplete | Medium | Chunking strategy | Check chunk utilization score |
| Right content, wrong ranking | Medium | Reranker | Compare NDCG before/after reranking |
| Good single-topic, bad multi-hop | Low on complex queries | Chunk size too small | Increase overlap, try parent-child chunking |
| Domain-specific terms miss | Low | Embedding model domain gap | Fine-tune or swap to domain-specific embedding model |
| Keyword in doc but not retrieved | Low on exact terms | Vector-only, missing keyword recall | Add hybrid search (BM25 + dense) |
