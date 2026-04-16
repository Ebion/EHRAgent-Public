# Production Improvements

This document outlines the changes that would be made to move this project from a prototype to a production-ready system.

---

## 1. Replace Vector Store with FAISS (or pgvector)

**Current state:** In-memory or basic similarity search.

**Improvement:** Adopt FAISS for fast approximate nearest-neighbour search at scale.

**Further consideration:** If patient data is already moving to Postgres (see point 6), use **pgvector** instead — it eliminates a separate vector store, simplifies infra, and keeps retrieval co-located with patient records. Only reach for a managed store (Pinecone, Weaviate) if query volume justifies the operational overhead.

---

## 2. Better Evaluation Sets from Real Medical Data

**Current state:** Synthetic or hand-crafted eval questions with limited clinical grounding.

**Improvement:** Build eval sets from actual question-answer pairs derived from medical literature and clinical guidelines.

**Further consideration:**
- Use an LLM to generate synthetic Q&A pairs from source papers at scale, then have a clinician spot-check a sample — dramatically reduces manual effort.
- Separate evals by domain (diagnostics, medication, outcomes) so regressions are localised.
- Version eval sets alongside the codebase so you know which dataset a result was measured against.

---

## 3. Trim Tools and Separate Responsibilities via MCP

**Current state:** Tools are bundled in a single agent with broad scope.

**Improvement:** Audit each tool for frequency of use and necessity. Remove low-value tools and group related ones behind a dedicated **Model Context Protocol (MCP)** server.

**Further consideration:**
- Add explicit Pydantic validation on tool *inputs*, not just outputs — malformed tool calls are a primary failure mode in production.
- Document the expected input/output contract for each tool so evals can assert against it (see point 8).

---

## 4. Evaluate Agent SDK Flexibility

**Current state:** Single framework tightly coupled to one model provider.

**Improvement:** Evaluate whether switching to a more flexible SDK (e.g. **LangGraph**, raw Anthropic SDK with structured outputs) is worthwhile.

**Tradeoff analysis to consider:**
- LangGraph gives stateful, multi-agent graphs and model-agnostic routing — worth it if the agent needs to branch or hand off between specialists.
- Raw Anthropic SDK + `response_format` structured outputs gives maximum control with minimal abstraction.
- Migration cost: assess whether the current framework's abstractions are load-bearing before changing.

**Decision criteria:** Only change if you need multi-model routing, stateful workflows, or the current SDK is blocking a required feature.

---

## 5. RAG Ingestion at Scale with Cloud Storage

**Current state:** Single PDF ingested synchronously, stored locally.

**Improvement:** Support bulk ingestion of multiple PDFs backed by cloud storage (S3 or equivalent).

**Further consideration:**
- Move ingestion to an **async pipeline** (e.g. Celery, ARQ, or a queue-based worker) so PDF uploads do not block the API.
- Store raw PDFs in S3; store extracted chunks + embeddings in the vector store.
- Add a document registry (DB table) to track ingestion status, version, and source metadata — avoids re-ingesting unchanged files.

---

## 6. Move Patient Data into a Dedicated Database

**Current state:** Patient data stored in flat files or in-memory.

**Improvement:** Persist patient data in a proper relational database (PostgreSQL recommended).

**Critical production considerations:**
- **HIPAA compliance** (if US-based): encryption at rest and in transit, audit logging for all access, role-based access controls, data retention policies.
- Even outside the US, apply the same standards — patient data is high-sensitivity by default.
- Separate patient identity data from clinical data where possible to limit blast radius of a breach.

---

## 7. Stricter Pydantic Validations for LLM Output

**Current state:** Basic schema validation after the fact.

**Improvement:** Use `response_format` / structured outputs to *constrain* the LLM to valid schemas at generation time, not just validate after.

**Further consideration:**
- Define strict output schemas per tool and per agent response type.
- Add custom validators for domain-specific rules (e.g. valid ICD codes, dosage ranges).
- Fail fast and surface structured errors — do not silently pass malformed LLM output downstream.

---

## 8. Proper Base Evals and Tool Assertions

**Current state:** Ad hoc evaluation runs.

**Improvement:** Set up a suite of **base evals** — deterministic assertions that verify each tool is functioning correctly independent of LLM behaviour.

**Further consideration:**
- Base evals should run in CI on every PR, not just manually.
- Separate eval layers:
  1. **Unit evals** — tool returns expected output for known input (no LLM involved).
  2. **Integration evals** — agent uses the right tool for a given query.
  3. **End-to-end evals** — full response quality against the graded eval set.
- Add **regression evals**: record a baseline, alert when a metric drops below threshold.

---

## 9. Observability and LLM Tracing

Without tracing, debugging RAG retrieval failures or unexpected agent behaviour in production is guesswork.

**Recommended additions:**
- Integrate **Langfuse** or **LangSmith** for per-request tracing: which chunks were retrieved, which tool was called, what the LLM saw.
- Track retrieval quality metrics (e.g. MRR, recall@k) alongside generation quality.
- Set up alerts for latency spikes and error rate increases.

---

## 10. API Security — Rate Limiting and Authentication 

Before any real patient data is processed, the API needs:

- **Authentication**: at minimum API key auth; ideally OAuth2/JWT with scopes.
- **Rate limiting**: per-user and per-endpoint to prevent abuse and runaway LLM costs.
- **Input sanitisation**: guard against prompt injection via user-supplied content.

These are not optional for a medical data application.

---

## 11. Prompt Versioning

Prompts change over time and are a common source of silent regressions.

**Improvement:**
- Store prompts in versioned config files (already partially done) and tag eval results with the prompt version used.
- Treat prompt changes like code changes: review, test against evals, and roll back if metrics degrade.
